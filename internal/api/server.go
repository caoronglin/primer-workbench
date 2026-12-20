package api

import (
	"bytes"
	"context"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"os"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/caoronglin/primer/internal/cloning"
	"github.com/caoronglin/primer/internal/genome"
	"github.com/caoronglin/primer/internal/jobs"
	"github.com/caoronglin/primer/internal/methylation"
	"github.com/caoronglin/primer/internal/presets"
	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/security"
	"github.com/caoronglin/primer/internal/sequence"
	"github.com/caoronglin/primer/internal/specificity"
	"github.com/caoronglin/primer/internal/synthesis"
	"github.com/caoronglin/primer/web"
)

const AppVersion = "4.0.0"

// Server holds all domain services for the Primer3 Workbench REST API.
type Server struct {
	Engine  *primer3.Engine
	Genomes *genome.Store
	Presets *presets.Store
	Jobs    *jobs.Manager
	DataDir string
	Started time.Time
}

// NewServer creates and wires all backend services.
func NewServer(dataDir string, eng *primer3.Engine) (*Server, error) {
	gs, err := genome.NewStore(dataDir)
	if err != nil {
		return nil, err
	}
	ps, err := presets.NewStore(dataDir)
	if err != nil {
		return nil, err
	}
	jm, err := jobs.NewManager(dataDir)
	if err != nil {
		return nil, err
	}
	return &Server{
		Engine:  eng,
		Genomes: gs,
		Presets: ps,
		Jobs:    jm,
		DataDir: dataDir,
		Started: time.Now().UTC(),
	}, nil
}

// Handler builds the full HTTP mux with security middleware and embedded SPA fallback.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()

	// Health & engine
	mux.HandleFunc("GET /api/v1/health", s.handleHealth)
	mux.HandleFunc("GET /api/v1/ready", s.handleHealth)
	mux.HandleFunc("GET /api/v1/engine", s.handleEngine)

	// Primer3 core & design
	mux.HandleFunc("GET /api/v1/primer3/params", s.handlePrimer3Params)
	mux.HandleFunc("POST /api/v1/primer3/run", s.handlePrimer3Run)
	mux.HandleFunc("POST /api/v1/design", s.handleDesign)
	mux.HandleFunc("POST /api/v1/thermo", s.handleThermo)

	// Batch & export
	mux.HandleFunc("POST /api/v1/batch/design", s.handleBatchDesign)
	mux.HandleFunc("POST /api/v1/analysis/export", s.handleExportCSV)

	// Sequence utilities
	mux.HandleFunc("POST /api/v1/sequence/analyze", s.handleSeqAnalyze)
	mux.HandleFunc("POST /api/v1/sequence/reverse-complement", s.handleSeqRevComp)
	mux.HandleFunc("POST /api/v1/sequence/translate", s.handleSeqTranslate)
	mux.HandleFunc("POST /api/v1/sequence/orfs", s.handleSeqORFs)
	mux.HandleFunc("POST /api/v1/sequence/motifs", s.handleSeqMotifs)
	mux.HandleFunc("POST /api/v1/sequence/upload", s.handleSeqUpload)
	mux.HandleFunc("POST /api/v1/local-data/catalog", s.handleLocalDataCatalog)

	// Cloning & outward circular amplification
	mux.HandleFunc("GET /api/v1/cloning/enzymes", s.handleCloningEnzymes)
	mux.HandleFunc("POST /api/v1/cloning/digest", s.handleCloningDigest)
	mux.HandleFunc("POST /api/v1/cloning/scan", s.handleCloningScan)
	mux.HandleFunc("POST /api/v1/cloning/outward-design", s.handleOutwardDesign)

	// Synthesis & Methylation
	mux.HandleFunc("POST /api/v1/synthesis/optimize", s.handleSynthesisOptimize)
	mux.HandleFunc("POST /api/v1/methylation/design", s.handleMethylationDesign)

	// Specificity
	mux.HandleFunc("GET /api/v1/specificity/blast/status", s.handleBlastStatus)
	mux.HandleFunc("GET /api/v1/specificity/bowtie/status", s.handleBowtieStatus)
	mux.HandleFunc("POST /api/v1/specificity/local", s.handleSpecificityLocal)
	mux.HandleFunc("GET /api/v1/specificity/tools", s.handleSpecificityTools)
	mux.HandleFunc("POST /api/v1/maintenance/cleanup", s.handleMaintenanceCleanup)

	// Genomes & annotations
	mux.HandleFunc("GET /api/v1/genomes", s.handleGenomeList)
	mux.HandleFunc("GET /api/v1/genomes/grouped", s.handleGenomeGrouped)
	mux.HandleFunc("POST /api/v1/genomes", s.handleGenomeUpload)
	mux.HandleFunc("POST /api/v1/genomes/from-sequence", s.handleGenomeFromSeq)
	mux.HandleFunc("GET /api/v1/genome/resources", s.handleGenomeResources)
	mux.HandleFunc("POST /api/v1/genome/resources/{id}/install", s.handleGenomeInstallDemo)
	mux.HandleFunc("GET /api/v1/genomes/{id}", s.handleGenomeGet)
	mux.HandleFunc("PATCH /api/v1/genomes/{id}", s.handleGenomeRename)
	mux.HandleFunc("DELETE /api/v1/genomes/{id}", s.handleGenomeDelete)
	mux.HandleFunc("GET /api/v1/genomes/{id}/region", s.handleGenomeRegion)
	mux.HandleFunc("POST /api/v1/genomes/{id}/annotations", s.handleGenomeAttachAnnotations)
	mux.HandleFunc("POST /api/v1/genomes/{id}/supporting-files", s.handleGenomeSupportingFiles)
	mux.HandleFunc("GET /api/v1/genomes/{id}/tracks", s.handleGenomeTracks)
	mux.HandleFunc("DELETE /api/v1/genomes/{id}/tracks/{track}", s.handleGenomeDeleteTrack)
	mux.HandleFunc("GET /api/v1/genomes/{id}/features", s.handleGenomeFeatures)
	mux.HandleFunc("GET /api/v1/genomes/{id}/feature-types", s.handleGenomeFeatureTypes)
	mux.HandleFunc("POST /api/v1/genomes/{id}/cds/extract", s.handleGenomeExtractCDS)

	// Presets
	mux.HandleFunc("GET /api/v1/presets", s.handlePresetsList)
	mux.HandleFunc("POST /api/v1/presets", s.handlePresetsSave)
	mux.HandleFunc("DELETE /api/v1/presets/{id}", s.handlePresetsDelete)

	// Jobs & SSE
	mux.HandleFunc("GET /api/v1/jobs", s.handleJobsList)
	mux.HandleFunc("GET /api/v1/jobs/{id}", s.handleJobsGet)
	mux.HandleFunc("POST /api/v1/jobs/{id}/cancel", s.handleJobsCancel)
	mux.HandleFunc("GET /api/v1/jobs/{id}/events", s.handleJobsSSE)
	s.registerParityRoutes(mux)
	s.registerAdvancedRoutes(mux)

	// Embedded React 19 + Tailwind CSS v4 frontend
	if assets, err := web.Assets(); err == nil {
		fileServer := http.FileServer(http.FS(assets))
		mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
			if strings.HasPrefix(r.URL.Path, "/api/") {
				writeError(w, http.StatusNotFound, "endpoint not found")
				return
			}
			clean := strings.TrimPrefix(r.URL.Path, "/")
			if clean == "" {
				clean = "index.html"
			}
			if _, err := fs.Stat(assets, clean); err != nil {
				// SPA fallback to index.html
				r2 := r.Clone(r.Context())
				r2.URL.Path = "/"
				fileServer.ServeHTTP(w, r2)
				return
			}
			fileServer.ServeHTTP(w, r)
		})
	}

	// 64 MB max request body (sufficient for FASTA uploads, protects against DoS)
	return security.Middleware(64<<20, mux)
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, code int, msg string) {
	writeJSON(w, code, map[string]any{"error": msg, "status": code})
}

func decodeJSON(r *http.Request, dst any) error {
	dec := json.NewDecoder(r.Body)
	return dec.Decode(dst)
}

func (s *Server) handleHealth(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"status":         "ok",
		"version":        AppVersion,
		"engine":         "primer3-c",
		"engine_version": s.Engine.Version(),
		"runtime":        runtime.Version(),
		"uptime_sec":     int(time.Since(s.Started).Seconds()),
	})
}

func (s *Server) handleEngine(w http.ResponseWriter, r *http.Request) {
	cfg := s.Engine.Config()
	writeJSON(w, http.StatusOK, map[string]any{
		"version":           AppVersion,
		"primer3_version":   s.Engine.Version(),
		"backend":           "golang-primer3-c",
		"gui_framework":     "mygo",
		"pool_size":         cfg.PoolSize,
		"has_oligotm":       cfg.OligoTmBin != "",
		"has_ntthal":        cfg.NtthalBin != "",
		"has_amplicon3":     cfg.Amplicon3Bin != "",
		"blast":             specificity.CheckBLAST(),
		"bowtie":            specificity.CheckBowtie(),
	})
}

func (s *Server) handlePrimer3Params(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write(primer3.ParamsRegistryJSON)
}

func (s *Server) handlePrimer3Run(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Params     map[string]string `json:"params"`
		IncludeRaw bool              `json:"include_raw"`
	}
	if err := decodeJSON(r, &body); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON: "+err.Error())
		return
	}
	raw, err := s.Engine.RunBoulder(r.Context(), primer3.Record(body.Params))
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res := primer3.ParseDesignResult(raw, body.Params["SEQUENCE_TEMPLATE"], s.Engine.Version(), body.IncludeRaw)
	writeJSON(w, http.StatusOK, res)
}

type DesignRequest struct {
	SequenceID        string            `json:"sequence_id"`
	Sequence          string            `json:"sequence"`
	Task              string            `json:"task"`
	PickLeft          *bool             `json:"pick_left"`
	PickRight         *bool             `json:"pick_right"`
	PickInternal      *bool             `json:"pick_internal"`
	NumReturn         int               `json:"num_return"`
	ProductSizeRange  string            `json:"product_size_range"`
	OptSize           int               `json:"opt_size"`
	MinSize           int               `json:"min_size"`
	MaxSize           int               `json:"max_size"`
	OptTm             float64           `json:"opt_tm"`
	MinTm             float64           `json:"min_tm"`
	MaxTm             float64           `json:"max_tm"`
	MaxDiffTm         float64           `json:"max_diff_tm"`
	MinGC             float64           `json:"min_gc"`
	MaxGC             float64           `json:"max_gc"`
	GCClamp           int               `json:"gc_clamp"`
	MaxPolyX          int               `json:"max_poly_x"`
	MaxEndStability   float64           `json:"max_end_stability"`
	SaltMonovalent    float64           `json:"salt_monovalent"`
	SaltDivalent      float64           `json:"salt_divalent"`
	DntpConc          float64           `json:"dntp_conc"`
	DnaConc           float64           `json:"dna_conc"`
	DmsoConc          float64           `json:"dmso_conc"`
	AnnealingTemp     float64           `json:"annealing_temp"`
	Target            string            `json:"target"`
	ExcludedRegion    string            `json:"excluded_region"`
	IncludedRegion    string            `json:"included_region"`
	OverhangLeft      string            `json:"overhang_left"`
	OverhangRight     string            `json:"overhang_right"`
	LowercaseMasking  bool              `json:"lowercase_masking"`
	ScreenSpecificity  bool              `json:"screen_specificity"`
	SpecificityEngine  string            `json:"specificity_engine"`   // "auto" (default), "builtin", "seqkit"
	SpecificityMaxMM   *int              `json:"specificity_max_mm"`   // default 2 (pointer preserves explicit 0)
	SpecificityMax3PMM *int              `json:"specificity_max_3p_mm"` // optional strict 3'-end 5bp mismatch cap
	ScreenTopN         int               `json:"screen_top_n"`         // default up to 5 returned pairs
	GenomeID           string            `json:"genome_id"`
	RawParams          map[string]string `json:"raw_params"`
}

func (s *Server) buildDesignRecord(req DesignRequest) (primer3.Record, string, error) {
	tmpl, err := sequence.CleanDNA(req.Sequence, req.LowercaseMasking)
	if err != nil {
		return nil, "", err
	}
	if len(tmpl) < 36 {
		return nil, "", fmt.Errorf("template sequence too short (%d bp; minimum 36 bp)", len(tmpl))
	}
	if len(tmpl) > 200_000 {
		return nil, "", fmt.Errorf("template sequence too long (%d bp; maximum 200,000 bp)", len(tmpl))
	}
	if req.MinSize > 0 && req.MaxSize > 0 && req.MinSize > req.MaxSize {
		return nil, "", fmt.Errorf("invalid primer size range: min_size (%d) > max_size (%d)", req.MinSize, req.MaxSize)
	}
	if req.MinTm > 0 && req.MaxTm > 0 && req.MinTm > req.MaxTm {
		return nil, "", fmt.Errorf("invalid Tm range: min_tm (%.2f) > max_tm (%.2f)", req.MinTm, req.MaxTm)
	}
	if req.MinGC > 0 && req.MaxGC > 0 && req.MinGC > req.MaxGC {
		return nil, "", fmt.Errorf("invalid GC range: min_gc (%.2f) > max_gc (%.2f)", req.MinGC, req.MaxGC)
	}

	seqID := req.SequenceID
	if seqID == "" {
		seqID = "query_1"
	}
	task := req.Task
	if task == "" {
		task = "generic"
	}
	numRet := req.NumReturn
	if numRet <= 0 || numRet > 20 {
		numRet = 5
	}
	prodRange := req.ProductSizeRange
	if prodRange == "" {
		if len(tmpl) < 120 {
			prodRange = fmt.Sprintf("50-%d", len(tmpl))
		} else {
			prodRange = "100-500"
		}
	}

	boolStr := func(p *bool, def bool) string {
		v := def
		if p != nil {
			v = *p
		}
		if v {
			return "1"
		}
		return "0"
	}

	rec := primer3.Record{
		"SEQUENCE_ID":                         seqID,
		"SEQUENCE_TEMPLATE":                   tmpl,
		"PRIMER_TASK":                         task,
		"PRIMER_PICK_LEFT_PRIMER":             boolStr(req.PickLeft, true),
		"PRIMER_PICK_RIGHT_PRIMER":            boolStr(req.PickRight, true),
		"PRIMER_PICK_INTERNAL_OLIGO":          boolStr(req.PickInternal, false),
		"PRIMER_NUM_RETURN":                   strconv.Itoa(numRet),
		"PRIMER_PRODUCT_SIZE_RANGE":           prodRange,
		"PRIMER_EXPLAIN_FLAG":                 "1",
		"PRIMER_SECONDARY_STRUCTURE_ALIGNMENT": "1",
		"PRIMER_FIRST_BASE_INDEX":             "0",
		"PRIMER_THERMODYNAMIC_OLIGO_ALIGNMENT": "1",
		"PRIMER_MAX_SELF_ANY_TH":              "45.00",
		"PRIMER_MAX_SELF_END_TH":              "35.00",
		"PRIMER_PAIR_MAX_COMPL_ANY_TH":        "45.00",
		"PRIMER_PAIR_MAX_COMPL_END_TH":        "35.00",
		"PRIMER_MAX_HAIRPIN_TH":               "47.00",
		"PRIMER_TM_FORMULA":                   "1",
		"PRIMER_SALT_CORRECTIONS":             "1",
		"PRIMER_OPT_SIZE":                     strconv.Itoa(defaultInt(req.OptSize, 20)),
		"PRIMER_MIN_SIZE":                     strconv.Itoa(defaultInt(req.MinSize, 18)),
		"PRIMER_MAX_SIZE":                     strconv.Itoa(defaultInt(req.MaxSize, 27)),
		"PRIMER_OPT_TM":                       fmt.Sprintf("%.2f", defaultFloat(req.OptTm, 60.0)),
		"PRIMER_MIN_TM":                       fmt.Sprintf("%.2f", defaultFloat(req.MinTm, 57.0)),
		"PRIMER_MAX_TM":                       fmt.Sprintf("%.2f", defaultFloat(req.MaxTm, 63.0)),
		"PRIMER_PAIR_MAX_DIFF_TM":             fmt.Sprintf("%.2f", defaultFloat(req.MaxDiffTm, 3.0)),
		"PRIMER_MIN_GC":                       fmt.Sprintf("%.2f", defaultFloat(req.MinGC, 35.0)),
		"PRIMER_MAX_GC":                       fmt.Sprintf("%.2f", defaultFloat(req.MaxGC, 65.0)),
		"PRIMER_MAX_POLY_X":                   strconv.Itoa(defaultInt(req.MaxPolyX, 5)),
		"PRIMER_GC_CLAMP":                     strconv.Itoa(req.GCClamp),
		"PRIMER_MAX_END_STABILITY":            fmt.Sprintf("%.2f", defaultFloat(req.MaxEndStability, 9.0)),
		"PRIMER_SALT_MONOVALENT":              fmt.Sprintf("%.2f", defaultFloat(req.SaltMonovalent, 50.0)),
		"PRIMER_SALT_DIVALENT":                fmt.Sprintf("%.2f", defaultFloat(req.SaltDivalent, 1.5)),
		"PRIMER_DNTP_CONC":                    fmt.Sprintf("%.2f", defaultFloat(req.DntpConc, 0.6)),
		"PRIMER_DNA_CONC":                     fmt.Sprintf("%.2f", defaultFloat(req.DnaConc, 50.0)),
		"PRIMER_DMSO_CONC":                    fmt.Sprintf("%.2f", req.DmsoConc),
	}

	if req.AnnealingTemp > 0 {
		rec["PRIMER_ANNEALING_TEMP"] = fmt.Sprintf("%.2f", req.AnnealingTemp)
	}
	if req.Target != "" {
		rec["SEQUENCE_TARGET"] = strings.TrimSpace(req.Target)
	}
	if req.ExcludedRegion != "" {
		rec["SEQUENCE_EXCLUDED_REGION"] = strings.TrimSpace(req.ExcludedRegion)
	}
	if req.IncludedRegion != "" {
		rec["SEQUENCE_INCLUDED_REGION"] = strings.TrimSpace(req.IncludedRegion)
	}
	if req.OverhangLeft != "" {
		rec["SEQUENCE_OVERHANG_LEFT"] = strings.ToUpper(strings.TrimSpace(req.OverhangLeft))
	}
	if req.OverhangRight != "" {
		rec["SEQUENCE_OVERHANG_RIGHT"] = strings.ToUpper(strings.TrimSpace(req.OverhangRight))
	}
	if req.LowercaseMasking {
		rec["PRIMER_LOWERCASE_MASKING"] = "1"
	} else {
		rec["PRIMER_LOWERCASE_MASKING"] = "0"
	}

	for k, v := range req.RawParams {
		if k != "" && v != "" {
			rec[k] = v
		}
	}
	for k, v := range rec {
		if _, err := security.SanitizeBoulderKey(k); err != nil {
			return nil, "", err
		}
		if _, err := security.SanitizeBoulderValue(v); err != nil {
			return nil, "", err
		}
	}
	return rec, tmpl, nil
}

func (s *Server) handleDesign(w http.ResponseWriter, r *http.Request) {
	var req DesignRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON: "+err.Error())
		return
	}
	rec, tmpl, err := s.buildDesignRecord(req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}

	t0 := time.Now()
	raw, err := s.Engine.RunBoulder(r.Context(), rec)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	res := primer3.ParseDesignResult(raw, tmpl, s.Engine.Version(), false)

	// Run amplicon melt curve and multi-pair specificity screening concurrently
	var meltCurve []primer3.MeltPoint
	var topAmpTm float64
	specStatus := "not_requested"
	var localSpec *specificity.LocalReport
	var pairSpecs []specificity.PairSpecificitySummary
	var toolDecision *specificity.ToolDecision
	recommendedIdx := 0

	var wg sync.WaitGroup
	if len(res.Pairs) > 0 && res.Pairs[0].AmpliconSeq != "" {
		wg.Add(1)
		go func() {
			defer wg.Done()
			tp := primer3.ThermoParams{
				MvConc:   defaultFloat(req.SaltMonovalent, 50.0),
				DvConc:   defaultFloat(req.SaltDivalent, 1.5),
				DntpConc: defaultFloat(req.DntpConc, 0.6),
				DnaConc:  defaultFloat(req.DnaConc, 50.0),
			}
			topAmpTm, meltCurve = s.Engine.Thermo().CalcAmpliconMeltCurve(r.Context(), res.Pairs[0].AmpliconSeq, tp)
			if res.Pairs[0].ProductTm == 0 {
				res.Pairs[0].ProductTm = topAmpTm
			}
		}()
	}

	if req.ScreenSpecificity && len(res.Pairs) > 0 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			maxMM := 2
			if req.SpecificityMaxMM != nil {
				maxMM = *req.SpecificityMaxMM
				if maxMM < 0 {
					maxMM = 0
				}
			}
			opts := specificity.Options{
				MaxMismatches:    maxMM,
				MinAmplicon:      50,
				MaxAmplicon:      5000,
				CheckSelfPriming: true,
			}
			if req.SpecificityMax3PMM != nil {
				opts.Max3PrimeMM = *req.SpecificityMax3PMM
				opts.Enforce3PMax = true
			}
			screenN := req.ScreenTopN
			if screenN <= 0 || screenN > 5 {
				screenN = 5
			}
			if screenN > len(res.Pairs) {
				screenN = len(res.Pairs)
			}
			batchInputs := make([]specificity.PrimerPairInput, screenN)
			for i := 0; i < screenN; i++ {
				batchInputs[i] = specificity.PrimerPairInput{
					Index:   i,
					Forward: res.Pairs[i].Left.Sequence,
					Reverse: res.Pairs[i].Right.Sequence,
				}
			}

			var reports []*specificity.LocalReport
			if req.GenomeID != "" {
				if g, ok := s.Genomes.Get(req.GenomeID); ok && g.FastaPath != "" {
					dec := specificity.SelectTool(g.FastaPath, opts, req.SpecificityEngine)
					toolDecision = &dec
					if dec.Selected == "seqkit" {
						reports = make([]*specificity.LocalReport, screenN)
						for i, bi := range batchInputs {
							if lr, _, lerr := specificity.SelectAndScreen(r.Context(), g.FastaPath, bi.Forward, bi.Reverse, opts, "seqkit"); lerr == nil {
								reports[i] = lr
							}
						}
					} else if reps, berr := specificity.ScreenFASTAFileBatch(r.Context(), g.FastaPath, batchInputs, opts); berr == nil {
						reports = reps
					}
				}
			} else {
				dec := specificity.SelectTool("", opts, req.SpecificityEngine)
				toolDecision = &dec
				reports = make([]*specificity.LocalReport, screenN)
				var lwg sync.WaitGroup
				lwg.Add(screenN)
				for i, bi := range batchInputs {
					go func(idx int, inp specificity.PrimerPairInput) {
						defer lwg.Done()
						if lr, lerr := specificity.ScreenLocalWithOptions(r.Context(), tmpl, inp.Forward, inp.Reverse, opts); lerr == nil {
							reports[idx] = lr
						}
					}(i, bi)
				}
				lwg.Wait()
			}

			// Summarize all screened pairs and auto-recommend the highest-ranked unique-amplicon pair
			foundUnique := false
			for i, lr := range reports {
				if lr == nil {
					continue
				}
				ampCount := len(lr.Amplicons)
				offCount := 0
				if ampCount > 1 {
					offCount = ampCount - 1
				}
				pairSpecs = append(pairSpecs, specificity.PairSpecificitySummary{
					PairIndex:     i,
					Status:        lr.Status,
					AmpliconCount: ampCount,
					OffTargetHits: offCount,
					Engine:        lr.Engine,
					ElapsedMs:     lr.ElapsedMs,
				})
				if !foundUnique && ampCount == 1 {
					recommendedIdx = i
					foundUnique = true
				}
			}
			if len(reports) > 0 && reports[recommendedIdx] != nil {
				localSpec = reports[recommendedIdx]
				specStatus = localSpec.Status
			} else if len(reports) > 0 && reports[0] != nil {
				localSpec = reports[0]
				specStatus = localSpec.Status
			}
		}()
	}
	wg.Wait()

	// If specificity screening promoted a different pair than Pair 0, align melt curve & amplicon_tm to the recommended pair
	if recommendedIdx > 0 && recommendedIdx < len(res.Pairs) && res.Pairs[recommendedIdx].AmpliconSeq != "" {
		tp := primer3.ThermoParams{
			MvConc:   defaultFloat(req.SaltMonovalent, 50.0),
			DvConc:   defaultFloat(req.SaltDivalent, 1.5),
			DntpConc: defaultFloat(req.DntpConc, 0.6),
			DnaConc:  defaultFloat(req.DnaConc, 50.0),
		}
		topAmpTm, meltCurve = s.Engine.Thermo().CalcAmpliconMeltCurve(r.Context(), res.Pairs[recommendedIdx].AmpliconSeq, tp)
		if res.Pairs[recommendedIdx].ProductTm == 0 {
			res.Pairs[recommendedIdx].ProductTm = topAmpTm
		}
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"design":                 res,
		"template_length":        len(tmpl),
		"template_stats":         sequence.Analyze(tmpl),
		"amplicon_tm":            topAmpTm,
		"melt_curve":             meltCurve,
		"melt_curve_pair_index":  recommendedIdx,
		"specificity_status":     specStatus,
		"local_specificity":      localSpec,
		"pair_specificities":     pairSpecs,
		"recommended_pair_index": recommendedIdx,
		"specificity_tool":       toolDecision,
		"elapsed_ms":             float64(time.Since(t0).Microseconds()) / 1000.0,
	})
}

func dgRiskLevel(dgKcal float64, warnThresh, highThresh float64) string {
	if dgKcal <= highThresh {
		return "high"
	}
	if dgKcal <= warnThresh {
		return "warning"
	}
	return "ok"
}

func (s *Server) handleThermo(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Seq1          string               `json:"seq1"`
		Seq2          string               `json:"seq2"`
		Sequence      string               `json:"sequence"`
		LeftSequence  string               `json:"left_sequence"`
		RightSequence string               `json:"right_sequence"`
		MvConc        float64              `json:"mv_conc"`
		DvConc        float64              `json:"dv_conc"`
		DntpConc      float64              `json:"dntp_conc"`
		DnaConc       float64              `json:"dna_conc"`
		Params        primer3.ThermoParams `json:"params"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON: "+err.Error())
		return
	}
	raw1 := strings.TrimSpace(req.Seq1)
	if raw1 == "" {
		raw1 = strings.TrimSpace(req.LeftSequence)
	}
	if raw1 == "" {
		raw1 = strings.TrimSpace(req.Sequence)
	}
	raw2 := strings.TrimSpace(req.Seq2)
	if raw2 == "" {
		raw2 = strings.TrimSpace(req.RightSequence)
	}

	s1, err := sequence.CleanDNA(raw1, false)
	if err != nil {
		writeError(w, http.StatusBadRequest, "seq1: "+err.Error())
		return
	}
	p := req.Params
	if p.MvConc == 0 && req.MvConc > 0 {
		p.MvConc = req.MvConc
	}
	if p.DvConc == 0 && req.DvConc > 0 {
		p.DvConc = req.DvConc
	}
	if p.DntpConc == 0 && req.DntpConc > 0 {
		p.DntpConc = req.DntpConc
	}
	if p.DnaConc == 0 && req.DnaConc > 0 {
		p.DnaConc = req.DnaConc
	}
	if p.MvConc == 0 && p.DvConc == 0 && p.DntpConc == 0 && p.DnaConc == 0 {
		p = primer3.DefaultThermoParams()
	} else {
		p = p.Normalize()
	}

	th := s.Engine.Thermo()
	tm1, err := th.CalcTm(r.Context(), s1, p)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	hp1, _ := th.CalcHairpin(r.Context(), s1, p)
	hd1, _ := th.CalcHomodimer(r.Context(), s1, p)
	end1 := primer3.CalcEndStability(s1)
	hp1Kcal := hp1.DG / 1000.0
	hd1Kcal := hd1.DG / 1000.0

	leftView := map[string]any{
		"sequence":                s1,
		"length":                  len(s1),
		"gc_percent":              primer3.CalcGCPercent(s1),
		"tm":                      tm1,
		"end_stability":           end1,
		"end_stability_kcal_per_mol": end1,
		"hairpin":                 hp1,
		"homodimer":               hd1,
		"hairpin_dg":              hp1Kcal,
		"hairpin_tm":              hp1.Tm,
		"hairpin_risk":            dgRiskLevel(hp1Kcal, -2.0, -4.0),
		"homodimer_dg":            hd1Kcal,
		"homodimer_tm":            hd1.Tm,
		"homodimer_risk":          dgRiskLevel(hd1Kcal, -5.0, -9.0),
	}

	resp := map[string]any{
		"seq1":                       leftView,
		"tm":                         tm1,
		"hairpin_dg":                 hp1Kcal,
		"hairpin_tm":                 hp1.Tm,
		"hairpin_risk":               dgRiskLevel(hp1Kcal, -2.0, -4.0),
		"homodimer_dg":               hd1Kcal,
		"homodimer_tm":               hd1.Tm,
		"homodimer_risk":             dgRiskLevel(hd1Kcal, -5.0, -9.0),
		"end_stability_kcal_per_mol": end1,
		"params":                     p,
		"thermo_parameters": map[string]any{
			"engine": "libprimer3 2.6.1 (SantaLucia 1998)",
			"units":  "kcal/mol (UI fields); cal/mol (raw ntthal structs)",
			"conditions": map[string]any{
				"mv_conc":   p.MvConc,
				"dv_conc":   p.DvConc,
				"dntp_conc": p.DntpConc,
				"dna_conc":  p.DnaConc,
			},
		},
	}

	if raw2 != "" {
		s2, err := sequence.CleanDNA(raw2, false)
		if err != nil {
			writeError(w, http.StatusBadRequest, "seq2: "+err.Error())
			return
		}
		tm2, _ := th.CalcTm(r.Context(), s2, p)
		hp2, _ := th.CalcHairpin(r.Context(), s2, p)
		hd2, _ := th.CalcHomodimer(r.Context(), s2, p)
		het, _ := th.CalcHeterodimer(r.Context(), s1, s2, p)
		end2 := primer3.CalcEndStability(s2)
		hp2Kcal := hp2.DG / 1000.0
		hd2Kcal := hd2.DG / 1000.0
		hetKcal := het.DG / 1000.0
		tmDiff := tm1 - tm2
		if tmDiff < 0 {
			tmDiff = -tmDiff
		}
		rightView := map[string]any{
			"sequence":                   s2,
			"length":                     len(s2),
			"gc_percent":                 primer3.CalcGCPercent(s2),
			"tm":                         tm2,
			"end_stability":              end2,
			"end_stability_kcal_per_mol": end2,
			"hairpin":                    hp2,
			"homodimer":                  hd2,
			"hairpin_dg":                 hp2Kcal,
			"hairpin_tm":                 hp2.Tm,
			"hairpin_risk":               dgRiskLevel(hp2Kcal, -2.0, -4.0),
			"homodimer_dg":               hd2Kcal,
			"homodimer_tm":               hd2.Tm,
			"homodimer_risk":             dgRiskLevel(hd2Kcal, -5.0, -9.0),
		}
		resp["seq2"] = rightView
		resp["left"] = leftView
		resp["right"] = rightView
		resp["heterodimer"] = het
		resp["heterodimer_dg"] = hetKcal
		resp["heterodimer_tm"] = het.Tm
		resp["heterodimer_risk"] = dgRiskLevel(hetKcal, -5.0, -9.0)
		resp["tm_diff"] = tmDiff
		resp["end_stability_left_kcal_per_mol"] = end1
		resp["end_stability_right_kcal_per_mol"] = end2
	}
	writeJSON(w, http.StatusOK, resp)
}

func (s *Server) handleBatchDesign(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Items  []DesignRequest `json:"items"`
		Fasta  string          `json:"fasta"`
		Common DesignRequest   `json:"common"`
		Async  bool            `json:"async"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON: "+err.Error())
		return
	}

	items := req.Items
	if len(items) == 0 && strings.TrimSpace(req.Fasta) != "" {
		recs, err := sequence.ParseFASTA(req.Fasta, req.Common.LowercaseMasking)
		if err != nil {
			writeError(w, http.StatusBadRequest, err.Error())
			return
		}
		for _, rec := range recs {
			item := req.Common
			item.SequenceID = rec.ID
			item.Sequence = rec.Sequence
			items = append(items, item)
		}
	}
	if len(items) == 0 {
		writeError(w, http.StatusBadRequest, "no batch items provided")
		return
	}
	if len(items) > 500 {
		writeError(w, http.StatusBadRequest, "maximum 500 items per batch")
		return
	}

	runBatch := func(ctx context.Context, onProg func(int, string)) (any, error) {
		type rowResult struct {
			Index      int                   `json:"index"`
			SequenceID string                `json:"sequence_id"`
			Status     string                `json:"status"`
			Error      string                `json:"error,omitempty"`
			Result     *primer3.DesignResult `json:"result,omitempty"`
		}
		results := make([]rowResult, len(items))
		var wg sync.WaitGroup
		sem := make(chan struct{}, s.Engine.Config().PoolSize)
		var doneCount int
		var mu sync.Mutex

		for i, item := range items {
			wg.Add(1)
			go func(idx int, it DesignRequest) {
				defer wg.Done()
				sem <- struct{}{}
				defer func() { <-sem }()

				rec, tmpl, err := s.buildDesignRecord(it)
				if err != nil {
					results[idx] = rowResult{Index: idx, SequenceID: it.SequenceID, Status: "error", Error: err.Error()}
				} else {
					raw, rerr := s.Engine.RunBoulder(ctx, rec)
					if rerr != nil {
						results[idx] = rowResult{Index: idx, SequenceID: it.SequenceID, Status: "error", Error: rerr.Error()}
					} else {
						parsed := primer3.ParseDesignResult(raw, tmpl, s.Engine.Version(), false)
						st := "ok"
						errMsg := parsed.Error
						if parsed.PairCount == 0 {
							st = "no_primers"
							if errMsg == "" {
								errMsg = parsed.PairExplain
							}
						}
						results[idx] = rowResult{Index: idx, SequenceID: parsed.SequenceID, Status: st, Error: errMsg, Result: parsed}
					}
				}
				mu.Lock()
				doneCount++
				p := (doneCount * 100) / len(items)
				mu.Unlock()
				if onProg != nil {
					onProg(p, fmt.Sprintf("Processed %d/%d sequences", doneCount, len(items)))
				}
			}(i, item)
		}
		wg.Wait()

		okCount := 0
		for _, r := range results {
			if r.Status == "ok" {
				okCount++
			}
		}
		return map[string]any{
			"total":   len(results),
			"success": okCount,
			"failed":  len(results) - okCount,
			"rows":    results,
		}, nil
	}

	if req.Async {
		job := s.Jobs.Submit("batch_design", fmt.Sprintf("Batch design (%d sequences)", len(items)), runBatch)
		writeJSON(w, http.StatusAccepted, job)
		return
	}
	res, err := runBatch(r.Context(), nil)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleExportCSV(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Headers []string   `json:"headers"`
		Rows    [][]string `json:"rows"`
		Filename string    `json:"filename"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON: "+err.Error())
		return
	}
	var buf bytes.Buffer
	cw := csv.NewWriter(&buf)
	if len(req.Headers) > 0 {
		safeHdr := make([]string, len(req.Headers))
		for i, h := range req.Headers {
			safeHdr[i] = security.SanitizeCSVCell(h)
		}
		_ = cw.Write(safeHdr)
	}
	for _, row := range req.Rows {
		safeRow := make([]string, len(row))
		for i, cell := range row {
			safeRow[i] = security.SanitizeCSVCell(cell)
		}
		_ = cw.Write(safeRow)
	}
	cw.Flush()

	fname := "primers-export.csv"
	if req.Filename != "" && security.ValidateID(strings.TrimSuffix(req.Filename, ".csv")) == nil {
		fname = strings.TrimSuffix(req.Filename, ".csv") + ".csv"
	}
	w.Header().Set("Content-Type", "text/csv; charset=utf-8")
	w.Header().Set("Content-Disposition", fmt.Sprintf(`attachment; filename="%s"`, fname))
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write(buf.Bytes())
}

func (s *Server) handleSeqAnalyze(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence string `json:"sequence"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	clean, err := sequence.CleanDNA(req.Sequence, true)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"stats": sequence.Analyze(clean),
		"gc3":   sequence.CalcGC3(clean),
	})
}

func (s *Server) handleSeqRevComp(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence string `json:"sequence"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	clean, err := sequence.CleanDNA(req.Sequence, true)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"reverse_complement": sequence.ReverseComplement(clean),
		"length":             len(clean),
	})
}

func (s *Server) handleSeqTranslate(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence string `json:"sequence"`
		ToStop   bool   `json:"to_stop"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	clean, err := sequence.CleanDNA(req.Sequence, false)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	prot := sequence.Translate(clean, req.ToStop)
	writeJSON(w, http.StatusOK, map[string]any{"protein": prot, "length_aa": len(prot)})
}

func (s *Server) handleSeqORFs(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence string `json:"sequence"`
		MinAA    int    `json:"min_aa"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	clean, err := sequence.CleanDNA(req.Sequence, false)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	orfs := sequence.FindORFs(clean, req.MinAA)
	writeJSON(w, http.StatusOK, map[string]any{"orfs": orfs, "count": len(orfs)})
}

func (s *Server) handleSeqMotifs(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence    string `json:"sequence"`
		Motif       string `json:"motif"`
		BothStrands bool   `json:"both_strands"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	clean, err := sequence.CleanDNA(req.Sequence, false)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	hits := sequence.FindMotifs(clean, req.Motif, req.BothStrands)
	writeJSON(w, http.StatusOK, map[string]any{"hits": hits, "count": len(hits)})
}

func (s *Server) handleCloningEnzymes(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"available": true,
		"count":     len(cloning.EnzymeCatalog),
		"enzymes":   cloning.EnzymeCatalog,
	})
}

func (s *Server) handleCloningScan(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence string `json:"sequence"`
		Circular bool   `json:"circular"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := cloning.ScanAllEnzymes(req.Sequence, req.Circular)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleCloningDigest(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence   string   `json:"sequence"`
		TemplateID string   `json:"template_id"`
		SeqID      string   `json:"seqid"`
		Enzymes    []string `json:"enzymes"`
		Circular   *bool    `json:"circular"`
		Topology   string   `json:"topology"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	isCircular := false
	if req.Circular != nil {
		isCircular = *req.Circular
	} else if strings.EqualFold(strings.TrimSpace(req.Topology), "circular") {
		isCircular = true
	}
	seq := strings.TrimSpace(req.Sequence)
	if seq == "" && strings.TrimSpace(req.TemplateID) != "" {
		if g, ok := s.Genomes.Get(req.TemplateID); ok && g.FastaPath != "" {
			seqid := strings.TrimSpace(req.SeqID)
			if seqid == "" && len(g.Contigs) > 0 {
				seqid = g.Contigs[0].Name
			}
			if sub, err := s.Genomes.GetRegion(req.TemplateID, seqid, 0, 500_000); err == nil && sub != "" {
				seq = sub
			}
		}
	}
	res, err := cloning.Digest(seq, req.Enzymes, isCircular)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleOutwardDesign(w http.ResponseWriter, r *http.Request) {
	var req cloning.OutwardRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := cloning.DesignOutward(r.Context(), s.Engine, req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleSynthesisOptimize(w http.ResponseWriter, r *http.Request) {
	var req synthesis.OptimizeRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := synthesis.Optimize(req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleMethylationDesign(w http.ResponseWriter, r *http.Request) {
	var req methylation.Request
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := methylation.Design(r.Context(), s.Engine, req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleBlastStatus(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, specificity.CheckBLAST())
}

func (s *Server) handleBowtieStatus(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, specificity.CheckBowtie())
}

func (s *Server) handleSpecificityLocal(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Template         string `json:"template"`
		GenomeID         string `json:"genome_id"`
		ForwardPrimer    string `json:"forward_primer"`
		ReversePrimer    string `json:"reverse_primer"`
		MaxMismatches    int    `json:"max_mismatches"`
		Max3PrimeMM      *int   `json:"max_3p_mismatches"`
		MinAmplicon      int    `json:"min_amplicon"`
		MaxAmplicon      int    `json:"max_amplicon"`
		CheckSelfPriming *bool  `json:"check_self_priming"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	checkSelf := true
	if req.CheckSelfPriming != nil {
		checkSelf = *req.CheckSelfPriming
	}
	opts := specificity.Options{
		MaxMismatches:    req.MaxMismatches,
		MinAmplicon:      req.MinAmplicon,
		MaxAmplicon:      req.MaxAmplicon,
		CheckSelfPriming: checkSelf,
	}
	if req.Max3PrimeMM != nil {
		opts.Max3PrimeMM = *req.Max3PrimeMM
		opts.Enforce3PMax = true
	}
	var (
		res *specificity.LocalReport
		err error
	)
	if strings.TrimSpace(req.GenomeID) != "" {
		g, ok := s.Genomes.Get(req.GenomeID)
		if !ok {
			writeError(w, http.StatusNotFound, "genome not found")
			return
		}
		res, err = specificity.ScreenFASTAFile(r.Context(), g.FastaPath, req.ForwardPrimer, req.ReversePrimer, opts)
	} else {
		res, err = specificity.ScreenLocalWithOptions(r.Context(), req.Template, req.ForwardPrimer, req.ReversePrimer, opts)
	}
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleGenomeList(w http.ResponseWriter, r *http.Request) {
	list := s.Genomes.List()
	writeJSON(w, http.StatusOK, map[string]any{"genomes": list, "total": len(list)})
}

func (s *Server) handleGenomeFromSeq(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Name     string `json:"name"`
		Sequence string `json:"sequence"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	meta, err := s.Genomes.RegisterFromBytes(req.Name, []byte(req.Sequence), false)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, meta)
}

func (s *Server) handleGenomeGrouped(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, s.Genomes.ListGroupedBySpecies())
}

func (s *Server) handleGenomeInstallDemo(w http.ResponseWriter, r *http.Request) {
	resID := r.PathValue("id")
	meta, err := s.Genomes.InstallResource(resID)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, meta)
}

func (s *Server) handleGenomeGet(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	g, ok := s.Genomes.Get(id)
	if !ok {
		writeError(w, http.StatusNotFound, "genome not found")
		return
	}
	writeJSON(w, http.StatusOK, g)
}

func (s *Server) handleGenomeDelete(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := s.Genomes.Delete(id); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"deleted": id})
}

func (s *Server) handleGenomeRegion(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	q := r.URL.Query()
	seqID := q.Get("seqid")
	start, _ := strconv.ParseInt(q.Get("start"), 10, 64)
	end, _ := strconv.ParseInt(q.Get("end"), 10, 64)
	seq, err := s.Genomes.GetRegion(id, seqID, start, end)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"genome_id": id,
		"seqid":     seqID,
		"start":     start,
		"end":       start + int64(len(seq)),
		"length":    len(seq),
		"sequence":  seq,
	})
}

func (s *Server) handleGenomeUpload(w http.ResponseWriter, r *http.Request) {
	if err := r.ParseMultipartForm(128 << 20); err != nil {
		writeError(w, http.StatusBadRequest, "invalid multipart form: "+err.Error())
		return
	}
	file, header, err := r.FormFile("file")
	if err != nil {
		file, header, err = r.FormFile("fasta")
		if err != nil {
			writeError(w, http.StatusBadRequest, "missing FASTA file field (file or fasta)")
			return
		}
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, 128<<20))
	if err != nil {
		writeError(w, http.StatusBadRequest, "failed reading uploaded file: "+err.Error())
		return
	}
	name := strings.TrimSpace(r.FormValue("name"))
	if name == "" {
		name = header.Filename
	}
	lower := strings.ToLower(header.Filename)
	isGzip := strings.HasSuffix(lower, ".gz") || strings.HasSuffix(lower, ".bgz") || strings.HasSuffix(lower, ".bgzf") || (len(data) >= 2 && data[0] == 0x1f && data[1] == 0x8b)
	meta, err := s.Genomes.RegisterWithOptions(name, data, isGzip, genome.RegisterOptions{
		Species:       strings.TrimSpace(r.FormValue("species")),
		SpeciesCommon: strings.TrimSpace(r.FormValue("species_common")),
		SpeciesGroup:  strings.TrimSpace(r.FormValue("species_group")),
		Assembly:      strings.TrimSpace(r.FormValue("assembly")),
	})
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, meta)
}

func (s *Server) handleGenomeResources(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{"resources": s.Genomes.BundledResources()})
}

func (s *Server) handleGenomeRename(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var req struct {
		Name          string `json:"name"`
		Species       string `json:"species"`
		SpeciesCommon string `json:"species_common"`
		SpeciesGroup  string `json:"species_group"`
		Assembly      string `json:"assembly"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	meta, err := s.Genomes.UpdateMeta(id, req.Name, req.Species, req.SpeciesCommon, req.SpeciesGroup, req.Assembly)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, meta)
}

func (s *Server) handleGenomeFeatureTypes(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	counts := s.Genomes.FeatureTypes(id, r.URL.Query().Get("seqid"))
	writeJSON(w, http.StatusOK, map[string]any{"genome_id": id, "feature_types": counts})
}

func (s *Server) handleGenomeExtractCDS(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var req struct {
		GeneID string `json:"gene_id"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := s.Genomes.ExtractCDS(id, req.GeneID)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleGenomeAttachAnnotations(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	ct := r.Header.Get("Content-Type")
	var opts genome.TrackAttachOptions
	if strings.HasPrefix(ct, "multipart/form-data") {
		if err := r.ParseMultipartForm(64 << 20); err != nil {
			writeError(w, http.StatusBadRequest, "invalid multipart form: "+err.Error())
			return
		}
		file, header, err := r.FormFile("file")
		if err != nil {
			writeError(w, http.StatusBadRequest, "missing annotation file field")
			return
		}
		defer file.Close()
		raw, err := io.ReadAll(io.LimitReader(file, 64<<20))
		if err != nil {
			writeError(w, http.StatusBadRequest, err.Error())
			return
		}
		role := strings.TrimSpace(r.FormValue("annotation_role"))
		if role == "" || role == "reference" {
			role = strings.TrimSpace(r.FormValue("role"))
		}
		if role == "" {
			role = "gene"
		}
		format := strings.TrimSpace(r.FormValue("format"))
		if format == "" {
			format = strings.TrimSpace(r.FormValue("annotation_type"))
		}
		opts = genome.TrackAttachOptions{
			TrackKey: strings.TrimSpace(r.FormValue("track")),
			Label:    strings.TrimSpace(r.FormValue("label")),
			Role:     role,
			Format:   format,
			Filename: header.Filename,
			Data:     raw,
			Append:   r.FormValue("append") == "true",
		}
	} else {
		var req struct {
			Track    string `json:"track"`
			Label    string `json:"label"`
			Role     string `json:"role"`
			Format   string `json:"format"`
			Filename string `json:"filename"`
			Content  string `json:"content"`
			Append   bool   `json:"append"`
		}
		if err := decodeJSON(r, &req); err != nil {
			writeError(w, http.StatusBadRequest, err.Error())
			return
		}
		opts = genome.TrackAttachOptions{
			TrackKey: req.Track,
			Label:    req.Label,
			Role:     req.Role,
			Format:   req.Format,
			Filename: req.Filename,
			Data:     []byte(req.Content),
			Append:   req.Append,
		}
	}
	n, err := s.Genomes.AttachTrack(id, opts)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	g, _ := s.Genomes.Get(id)
	writeJSON(w, http.StatusOK, map[string]any{
		"genome_id":     id,
		"feature_count": n,
		"tracks":        g.AnnotationTracks,
	})
}

func (s *Server) handleGenomeSupportingFiles(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := r.ParseMultipartForm(128 << 20); err != nil {
		writeError(w, http.StatusBadRequest, "invalid multipart form: "+err.Error())
		return
	}
	attached := map[string]int{}
	fields := []struct {
		formKey string
		role    string
		track   string
		fmtKey  string
	}{
		{"annotation", "gene", "gene", "annotation_type"},
		{"repeat_annotation", "repeat", "repeat", "repeat_annotation_type"},
		{"cdna_annotation", "cdna", "cdna", "cdna_annotation_type"},
		{"vcf_annotation", "vcf", "vcf", "vcf_annotation_type"},
		{"custom_annotation", "custom", strings.TrimSpace(r.FormValue("custom_track_name")), "custom_annotation_type"},
	}
	for _, f := range fields {
		file, header, err := r.FormFile(f.formKey)
		if err != nil {
			continue
		}
		raw, rerr := io.ReadAll(io.LimitReader(file, 64<<20))
		_ = file.Close()
		if rerr != nil {
			writeError(w, http.StatusBadRequest, rerr.Error())
			return
		}
		n, aerr := s.Genomes.AttachTrack(id, genome.TrackAttachOptions{
			TrackKey: f.track,
			Role:     f.role,
			Format:   strings.TrimSpace(r.FormValue(f.fmtKey)),
			Filename: header.Filename,
			Data:     raw,
		})
		if aerr != nil {
			writeError(w, http.StatusBadRequest, f.formKey+": "+aerr.Error())
			return
		}
		attached[f.role] = n
	}
	g, ok := s.Genomes.Get(id)
	if !ok {
		writeError(w, http.StatusNotFound, "genome not found")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"genome_id": id,
		"attached":  attached,
		"genome":    g,
	})
}

func (s *Server) handleGenomeTracks(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	g, ok := s.Genomes.Get(id)
	if !ok {
		writeError(w, http.StatusNotFound, "genome not found")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"genome_id": id,
		"tracks":    g.AnnotationTracks,
	})
}

func (s *Server) handleGenomeDeleteTrack(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	track := r.PathValue("track")
	if err := s.Genomes.DeleteTrack(id, track); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"genome_id": id, "deleted_track": track})
}

func (s *Server) handleGenomeFeatures(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	q := r.URL.Query()
	start, _ := strconv.Atoi(q.Get("start"))
	end, _ := strconv.Atoi(q.Get("end"))
	page, _ := strconv.Atoi(q.Get("page"))
	pageSize, _ := strconv.Atoi(q.Get("page_size"))
	if pageSize <= 0 {
		pageSize, _ = strconv.Atoi(q.Get("limit"))
	}
	res := s.Genomes.QueryFeaturesPaged(id, q.Get("seqid"), q.Get("type"), q.Get("track"), q.Get("strand"), q.Get("q"), start, end, page, pageSize)
	writeJSON(w, http.StatusOK, map[string]any{
		"features":  res.Features,
		"count":     len(res.Features),
		"total":     res.Total,
		"page":      res.Page,
		"page_size": res.PageSize,
	})
}

func (s *Server) handlePresetsList(w http.ResponseWriter, r *http.Request) {
	list := s.Presets.List()
	writeJSON(w, http.StatusOK, map[string]any{"presets": list, "total": len(list)})
}

func (s *Server) handlePresetsSave(w http.ResponseWriter, r *http.Request) {
	var p presets.Preset
	if err := decodeJSON(r, &p); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	saved, err := s.Presets.Save(p)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, saved)
}

func (s *Server) handlePresetsDelete(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if err := s.Presets.Delete(id); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"deleted": id})
}

func (s *Server) handleJobsList(w http.ResponseWriter, r *http.Request) {
	list := s.Jobs.List()
	writeJSON(w, http.StatusOK, map[string]any{"jobs": list, "total": len(list)})
}

func (s *Server) handleJobsGet(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	j, ok := s.Jobs.Get(id)
	if !ok {
		writeError(w, http.StatusNotFound, "job not found")
		return
	}
	writeJSON(w, http.StatusOK, j)
}

func (s *Server) handleJobsCancel(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	ok := s.Jobs.Cancel(id)
	writeJSON(w, http.StatusOK, map[string]any{"id": id, "cancelled": ok})
}

func (s *Server) handleJobsSSE(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	flusher, ok := w.(http.Flusher)
	if !ok {
		writeError(w, http.StatusInternalServerError, "streaming unsupported")
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")

	ch, unsub := s.Jobs.Subscribe(id)
	defer unsub()

	send := func(j jobs.Job) {
		b, _ := json.Marshal(j)
		_, _ = io.WriteString(w, "data: "+string(b)+"\n\n")
		flusher.Flush()
	}
	if cur, exists := s.Jobs.Get(id); exists {
		send(*cur)
		if cur.Status == jobs.StatusCompleted || cur.Status == jobs.StatusFailed || cur.Status == jobs.StatusCancelled {
			return
		}
	}
	for {
		select {
		case <-r.Context().Done():
			return
		case j := <-ch:
			send(j)
			if j.Status == jobs.StatusCompleted || j.Status == jobs.StatusFailed || j.Status == jobs.StatusCancelled {
				return
			}
		}
	}
}

func defaultInt(v, def int) int {
	if v == 0 {
		return def
	}
	return v
}

func defaultFloat(v, def float64) float64 {
	if v == 0 {
		return def
	}
	return v
}

func (s *Server) handleSpecificityTools(w http.ResponseWriter, r *http.Request) {
	genomeID := strings.TrimSpace(r.URL.Query().Get("genome_id"))
	preferred := strings.TrimSpace(r.URL.Query().Get("engine"))
	fastaPath := ""
	if genomeID != "" {
		if g, ok := s.Genomes.Get(genomeID); ok {
			fastaPath = g.FastaPath
		}
	}
	opts := specificity.Options{MaxMismatches: 2, CheckSelfPriming: true}
	dec := specificity.SelectTool(fastaPath, opts, preferred)
	writeJSON(w, http.StatusOK, map[string]any{
		"recommendation": dec,
		"tools": map[string]any{
			"builtin": map[string]any{
				"available": true,
				"engine":    "pigeonhole-simd-3p",
				"strengths": "Strict 3'-end 5bp mismatch weighting, F-F/R-R self-priming, single-pass multi-pair streaming",
			},
			"seqkit": specificity.CheckSeqKit(),
			"blast":  specificity.CheckBLAST(),
			"bowtie": specificity.CheckBowtie(),
		},
	})
}

func (s *Server) handleMaintenanceCleanup(w http.ResponseWriter, r *http.Request) {
	var req struct {
		MaxJobAgeHours  float64 `json:"max_job_age_hours"`
		MaxTempAgeHours float64 `json:"max_temp_age_hours"`
		ClearToolCache  bool    `json:"clear_tool_cache"`
	}
	_ = decodeJSON(r, &req)
	jobAge := 24 * time.Hour
	if req.MaxJobAgeHours > 0 {
		jobAge = time.Duration(req.MaxJobAgeHours * float64(time.Hour))
	}
	tempAge := time.Hour
	if req.MaxTempAgeHours > 0 {
		tempAge = time.Duration(req.MaxTempAgeHours * float64(time.Hour))
	}
	pruned, remaining := s.Jobs.Prune(jobAge)
	removed, reclaimed := jobs.CleanupTempFiles(s.DataDir, tempAge)
	if req.ClearToolCache {
		specificity.ClearToolCache()
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"status":             "ok",
		"pruned_jobs":        pruned,
		"remaining_jobs":     remaining,
		"removed_temp_files": removed,
		"reclaimed_bytes":    reclaimed,
		"tool_cache_cleared": req.ClearToolCache,
	})
}

func (s *Server) handleSeqUpload(w http.ResponseWriter, r *http.Request) {
	if err := r.ParseMultipartForm(32 << 20); err != nil {
		writeError(w, http.StatusBadRequest, "invalid multipart upload: "+err.Error())
		return
	}
	file, hdr, err := r.FormFile("file")
	if err != nil {
		writeError(w, http.StatusBadRequest, "missing file field")
		return
	}
	defer file.Close()
	raw, err := io.ReadAll(io.LimitReader(file, 16<<20))
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	// Strip FASTA header lines if present before DNA cleaning
	var bodyLines []string
	for _, line := range strings.Split(string(raw), "\n") {
		trimmed := strings.TrimSpace(line)
		if trimmed == "" || strings.HasPrefix(trimmed, ">") {
			continue
		}
		bodyLines = append(bodyLines, trimmed)
	}
	cleaned, err := sequence.CleanDNA(strings.Join(bodyLines, ""), false)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"filename": hdr.Filename,
		"sequence": cleaned,
		"length":   len(cleaned),
		"stats":    sequence.Analyze(cleaned),
	})
}

func (s *Server) handleLocalDataCatalog(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Directory string `json:"directory"`
	}
	_ = decodeJSON(r, &req)
	baseDir := s.DataDir
	if baseDir == "" {
		baseDir = "."
	}
	targetDir := baseDir
	if sub := strings.TrimSpace(req.Directory); sub != "" {
		if safe, err := security.SafeJoin(baseDir, sub); err == nil {
			targetDir = safe
		}
	}
	type catalogEntry struct {
		Name      string `json:"name"`
		SizeBytes int64  `json:"size_bytes"`
		IsDir     bool   `json:"is_dir"`
	}
	items := make([]catalogEntry, 0)
	if entries, err := os.ReadDir(targetDir); err == nil {
		for _, e := range entries {
			if strings.HasPrefix(e.Name(), ".") {
				continue
			}
			var sz int64
			if info, err := e.Info(); err == nil {
				sz = info.Size()
			}
			items = append(items, catalogEntry{Name: e.Name(), SizeBytes: sz, IsDir: e.IsDir()})
		}
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"directory": targetDir,
		"files":     items,
		"count":     len(items),
	})
}
