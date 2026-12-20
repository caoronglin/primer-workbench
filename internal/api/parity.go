package api

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/caoronglin/primer/internal/cloning"
	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/sequence"
	"github.com/caoronglin/primer/internal/specificity"
)

// chunkedUploadSession tracks a resumable multi-chunk genome upload.
type chunkedUploadSession struct {
	ID       string
	Filename string
	Name     string
	Dir      string
	Created  time.Time
}

var (
	uploadMu       sync.Mutex
	uploadSessions = map[string]*chunkedUploadSession{}
)

func (s *Server) registerParityRoutes(mux *http.ServeMux) {
	// Job queue stats & batch job lookup
	mux.HandleFunc("GET /api/v1/jobs/queue", s.handleJobsQueue)
	mux.HandleFunc("GET /api/v1/batch/{id}", s.handleJobsGet)

	// Quality review (Primer3 C thermo + sequence rules)
	mux.HandleFunc("POST /api/v1/quality/analyze", s.handleQualityAnalyze)

	// SeqKit + Genome + BLAST/Bowtie specificity parity
	mux.HandleFunc("GET /api/v1/specificity/seqkit/status", s.handleSeqKitStatus)
	mux.HandleFunc("POST /api/v1/specificity/seqkit", s.handleSpecificitySeqKit)
	mux.HandleFunc("POST /api/v1/specificity/genome", s.handleSpecificityGenome)
	mux.HandleFunc("POST /api/v1/specificity/blast", s.handleSpecificityExternalStub("blastn"))
	mux.HandleFunc("POST /api/v1/specificity/bowtie", s.handleSpecificityExternalStub("bowtie"))

	// Async circular outward design job
	mux.HandleFunc("POST /api/v1/cloning/outward-design/jobs", s.handleOutwardDesignJob)

	// Presets single-item get & patch
	mux.HandleFunc("GET /api/v1/presets/{id}", s.handlePresetGet)
	mux.HandleFunc("PATCH /api/v1/presets/{id}", s.handlePresetPatch)

	// Sequence utility parity
	mux.HandleFunc("POST /api/v1/sequence/extract", s.handleSeqExtract)
	mux.HandleFunc("POST /api/v1/sequence/filter", s.handleSeqFilter)
	mux.HandleFunc("POST /api/v1/sequence/gc3", s.handleSeqGC3)

	// Promoter primer design & synthesis save-to-template
	mux.HandleFunc("POST /api/v1/promoters/design", s.handlePromoterDesign)
	mux.HandleFunc("POST /api/v1/synthesis/jobs/{id}/save-template", s.handleSynthesisSaveTemplate)

	// Chunked resumable uploads for large genomes
	mux.HandleFunc("POST /api/v1/uploads", s.handleUploadInit)
	mux.HandleFunc("POST /api/v1/uploads/{id}/chunks", s.handleUploadChunk)
	mux.HandleFunc("POST /api/v1/uploads/{id}/complete", s.handleUploadComplete)
	mux.HandleFunc("DELETE /api/v1/uploads/{id}", s.handleUploadDelete)
}

func (s *Server) handleJobsQueue(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, s.Jobs.QueueStats())
}

func (s *Server) handleSeqKitStatus(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, specificity.CheckSeqKit())
}

func (s *Server) handleSpecificityExternalStub(tool string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var st specificity.ToolStatus
		if tool == "blastn" {
			st = specificity.CheckBLAST()
		} else {
			st = specificity.CheckBowtie()
		}
		if !st.Available {
			writeJSON(w, http.StatusServiceUnavailable, map[string]any{
				"status":  "unavailable",
				"tool":    tool,
				"message": st.Message,
			})
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{
			"status":  "available",
			"tool":    tool,
			"binary":  st.Binary,
			"version": st.Version,
		})
	}
}

func (s *Server) handleSpecificitySeqKit(w http.ResponseWriter, r *http.Request) {
	var req struct {
		GenomeID      string `json:"genome_id"`
		Template      string `json:"template"`
		Forward       string `json:"forward"`
		Reverse       string `json:"reverse"`
		MaxMismatches int    `json:"max_mismatches"`
		Max3PrimeMM   *int   `json:"max_3p_mismatches"`
		MinAmplicon   int    `json:"min_amplicon"`
		MaxAmplicon   int    `json:"max_amplicon"`
		Fallback      bool   `json:"fallback"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	opts := specificity.Options{
		MaxMismatches: req.MaxMismatches,
		MinAmplicon:   req.MinAmplicon,
		MaxAmplicon:   req.MaxAmplicon,
	}
	if req.Max3PrimeMM != nil {
		opts.Max3PrimeMM = *req.Max3PrimeMM
		opts.Enforce3PMax = true
	}
	fastaPath := ""
	var cleanup func()
	if req.GenomeID != "" {
		g, ok := s.Genomes.Get(req.GenomeID)
		if !ok {
			writeError(w, http.StatusNotFound, "genome not found")
			return
		}
		fastaPath = g.FastaPath
	} else if strings.TrimSpace(req.Template) != "" {
		tmp, err := os.CreateTemp("", "primer-seqkit-*.fa")
		if err != nil {
			writeError(w, http.StatusInternalServerError, err.Error())
			return
		}
		content := strings.TrimSpace(req.Template)
		if !strings.HasPrefix(content, ">") {
			content = ">template\n" + content + "\n"
		}
		_, _ = tmp.WriteString(content)
		_ = tmp.Close()
		fastaPath = tmp.Name()
		cleanup = func() { _ = os.Remove(tmp.Name()) }
		defer cleanup()
	} else {
		writeError(w, http.StatusBadRequest, "genome_id or template is required")
		return
	}

	rep, err := specificity.ScreenWithSeqKit(r.Context(), fastaPath, req.Forward, req.Reverse, opts)
	if err != nil {
		if req.Fallback {
			rep2, err2 := specificity.ScreenFASTAFile(r.Context(), fastaPath, req.Forward, req.Reverse, opts)
			if err2 != nil {
				writeError(w, http.StatusBadRequest, err2.Error())
				return
			}
			rep2.Note = "SeqKit unavailable; fell back to built-in pigeonhole-SIMD 3'-anchor engine. " + rep2.Note
			writeJSON(w, http.StatusOK, rep2)
			return
		}
		writeJSON(w, http.StatusServiceUnavailable, map[string]any{
			"status":  "unavailable",
			"engine":  "seqkit-amplicon",
			"message": err.Error(),
		})
		return
	}
	writeJSON(w, http.StatusOK, rep)
}

func (s *Server) handleSpecificityGenome(w http.ResponseWriter, r *http.Request) {
	var req struct {
		GenomeID      string `json:"genome_id"`
		Forward       string `json:"forward"`
		Reverse       string `json:"reverse"`
		Engine        string `json:"engine"` // "auto", "builtin", "seqkit"
		MaxMismatches int    `json:"max_mismatches"`
		Max3PrimeMM   *int   `json:"max_3p_mismatches"`
		MinAmplicon   int    `json:"min_amplicon"`
		MaxAmplicon   int    `json:"max_amplicon"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	g, ok := s.Genomes.Get(req.GenomeID)
	if !ok {
		writeError(w, http.StatusNotFound, "genome not found")
		return
	}
	opts := specificity.Options{
		MaxMismatches:    req.MaxMismatches,
		MinAmplicon:      req.MinAmplicon,
		MaxAmplicon:      req.MaxAmplicon,
		CheckSelfPriming: true,
	}
	if req.Max3PrimeMM != nil {
		opts.Max3PrimeMM = *req.Max3PrimeMM
		opts.Enforce3PMax = true
	}
	rep, _, err := specificity.SelectAndScreen(r.Context(), g.FastaPath, req.Forward, req.Reverse, opts, req.Engine)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, rep)
}

func (s *Server) handleQualityAnalyze(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Forward string `json:"forward"`
		Reverse string `json:"reverse"`
		Left    string `json:"left"`
		Right   string `json:"right"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	fwd := strings.TrimSpace(req.Forward)
	if fwd == "" {
		fwd = strings.TrimSpace(req.Left)
	}
	rev := strings.TrimSpace(req.Reverse)
	if rev == "" {
		rev = strings.TrimSpace(req.Right)
	}
	if fwd == "" {
		writeError(w, http.StatusBadRequest, "forward primer is required")
		return
	}
	tp := primer3.DefaultThermoParams()
	fwdTm, err := s.Engine.Thermo().CalcTm(r.Context(), fwd, tp)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	fwdGC := primer3.CalcGCPercent(fwd)
	fwdHP, _ := s.Engine.Thermo().CalcHairpin(r.Context(), fwd, tp)
	var warnings []string
	if fwdGC < 35 || fwdGC > 65 {
		warnings = append(warnings, fmt.Sprintf("Forward GC %.1f%% outside 35-65%%", fwdGC))
	}
	if fwdHP.Tm > 45 {
		warnings = append(warnings, fmt.Sprintf("Forward hairpin Tm %.1f°C > 45°C", fwdHP.Tm))
	}
	resp := map[string]any{
		"forward": map[string]any{"sequence": fwd, "tm": fwdTm, "gc_percent": fwdGC, "hairpin": fwdHP},
	}
	if rev != "" {
		revTm, err := s.Engine.Thermo().CalcTm(r.Context(), rev, tp)
		if err != nil {
			writeError(w, http.StatusBadRequest, err.Error())
			return
		}
		revGC := primer3.CalcGCPercent(rev)
		revHP, _ := s.Engine.Thermo().CalcHairpin(r.Context(), rev, tp)
		hetero, _ := s.Engine.Thermo().CalcHeterodimer(r.Context(), fwd, rev, tp)
		if revGC < 35 || revGC > 65 {
			warnings = append(warnings, fmt.Sprintf("Reverse GC %.1f%% outside 35-65%%", revGC))
		}
		if revHP.Tm > 45 {
			warnings = append(warnings, fmt.Sprintf("Reverse hairpin Tm %.1f°C > 45°C", revHP.Tm))
		}
		diff := fwdTm - revTm
		if diff < 0 {
			diff = -diff
		}
		if diff > 3.0 {
			warnings = append(warnings, fmt.Sprintf("Pair ΔTm %.2f°C exceeds 3.0°C", diff))
		}
		resp["reverse"] = map[string]any{"sequence": rev, "tm": revTm, "gc_percent": revGC, "hairpin": revHP}
		resp["heterodimer"] = hetero
		resp["delta_tm"] = diff
	}
	verdict := "pass"
	if len(warnings) > 0 {
		verdict = "warn"
	}
	resp["verdict"] = verdict
	resp["warnings"] = warnings
	writeJSON(w, http.StatusOK, resp)
}

func (s *Server) handleOutwardDesignJob(w http.ResponseWriter, r *http.Request) {
	var req cloning.OutwardRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	job := s.Jobs.Submit("outward-design", "Circular Outward PCR Design", func(ctx context.Context, update func(int, string)) (any, error) {
		update(20, "Running Primer3 C outward design")
		return cloning.DesignOutward(ctx, s.Engine, req)
	})
	writeJSON(w, http.StatusAccepted, job)
}

func (s *Server) handlePresetGet(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	for _, p := range s.Presets.List() {
		if p.ID == id {
			writeJSON(w, http.StatusOK, p)
			return
		}
	}
	writeError(w, http.StatusNotFound, "preset not found")
}

func (s *Server) handlePresetPatch(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var found bool
	var cur = s.Presets.List()
	var targetIdx = -1
	for i, p := range cur {
		if p.ID == id {
			found = true
			targetIdx = i
			break
		}
	}
	if !found {
		writeError(w, http.StatusNotFound, "preset not found")
		return
	}
	var patch struct {
		Name        string         `json:"name"`
		Description string         `json:"description"`
		Params      map[string]string `json:"params"`
	}
	if err := decodeJSON(r, &patch); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	p := cur[targetIdx]
	if strings.TrimSpace(patch.Name) != "" {
		p.Name = strings.TrimSpace(patch.Name)
	}
	if patch.Description != "" {
		p.Description = patch.Description
	}
	if patch.Params != nil {
		p.Params = patch.Params
	}
	saved, err := s.Presets.Save(p)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, saved)
}

func (s *Server) handleSeqExtract(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence string `json:"sequence"`
		Start    int    `json:"start"`
		End      int    `json:"end"`
		RevComp  bool   `json:"reverse_complement"`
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
	if req.Start < 0 {
		req.Start = 0
	}
	if req.End <= 0 || req.End > len(clean) {
		req.End = len(clean)
	}
	if req.Start >= req.End {
		writeError(w, http.StatusBadRequest, "invalid [start, end) range")
		return
	}
	sub := clean[req.Start:req.End]
	if req.RevComp {
		sub = sequence.ReverseComplement(sub)
	}
	writeJSON(w, http.StatusOK, map[string]any{"start": req.Start, "end": req.End, "length": len(sub), "sequence": sub})
}

func (s *Server) handleSeqFilter(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Fasta  string  `json:"fasta"`
		MinLen int     `json:"min_length"`
		MaxLen int     `json:"max_length"`
		MinGC  float64 `json:"min_gc"`
		MaxGC  float64 `json:"max_gc"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	if req.MaxGC <= 0 {
		req.MaxGC = 100
	}
	recs, err := sequence.ParseFASTA(req.Fasta, false)
	if err != nil { writeError(w, http.StatusBadRequest, err.Error()); return }
	type keptRec struct {
		ID       string  `json:"id"`
		Length   int     `json:"length"`
		GC       float64 `json:"gc"`
		Sequence string  `json:"sequence"`
	}
	var kept []keptRec
	for _, rec := range recs {
		st := sequence.Analyze(rec.Sequence)
		if st.Length < req.MinLen {
			continue
		}
		if req.MaxLen > 0 && st.Length > req.MaxLen {
			continue
		}
		if st.GCPercent < req.MinGC || st.GCPercent > req.MaxGC {
			continue
		}
		kept = append(kept, keptRec{ID: rec.ID, Length: st.Length, GC: st.GCPercent, Sequence: rec.Sequence})
	}
	writeJSON(w, http.StatusOK, map[string]any{"total": len(recs), "kept": len(kept), "records": kept})
}

func (s *Server) handleSeqGC3(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Sequence string `json:"sequence"`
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
	writeJSON(w, http.StatusOK, map[string]any{"length": len(clean), "gc3": sequence.CalcGC3(clean)})
}

func (s *Server) handlePromoterDesign(w http.ResponseWriter, r *http.Request) {
	var req struct {
		GenomeID   string `json:"genome_id"`
		SeqID      string `json:"seqid"`
		TSS        int64  `json:"tss"`
		Upstream   int64  `json:"upstream"`
		Downstream int64  `json:"downstream"`
		Strand     string `json:"strand"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	if req.Upstream <= 0 {
		req.Upstream = 500
	}
	start := req.TSS - req.Upstream
	if start < 0 {
		start = 0
	}
	end := req.TSS + req.Downstream
	if end <= start {
		end = start + 500
	}
	seq, err := s.Genomes.GetRegion(req.GenomeID, req.SeqID, start, end)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	if req.Strand == "-" {
		seq = sequence.ReverseComplement(seq)
	}
	rawRes, err := s.Engine.RunBoulder(r.Context(), primer3.Record{
		"SEQUENCE_ID":       fmt.Sprintf("promoter_%s_%d_%d", req.SeqID, start, end),
		"SEQUENCE_TEMPLATE": seq,
		"PRIMER_TASK":       "generic",
	})
	design := primer3.ParseDesignResult(rawRes, seq, s.Engine.Version(), false)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"genome_id": req.GenomeID,
		"seqid":     req.SeqID,
		"start":     start,
		"end":       end,
		"length":    len(seq),
		"design":    design,
	})
}

func (s *Server) handleSynthesisSaveTemplate(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	j, ok := s.Jobs.Get(id)
	if !ok {
		writeError(w, http.StatusNotFound, "job not found")
		return
	}
	if j.Status != "completed" {
		writeError(w, http.StatusBadRequest, "only completed synthesis jobs can be saved as templates")
		return
	}
	var req struct {
		Name     string `json:"name"`
		Sequence string `json:"sequence"`
	}
	_ = decodeJSON(r, &req)
	seq := strings.TrimSpace(req.Sequence)
	if seq == "" {
		if m, ok := j.Result.(map[string]any); ok {
			if s2, ok := m["optimized_dna"].(string); ok {
				seq = s2
			}
		}
	}
	if seq == "" {
		writeError(w, http.StatusBadRequest, "no optimized sequence available to save")
		return
	}
	name := strings.TrimSpace(req.Name)
	if name == "" {
		name = "synthesis_" + id
	}
	meta, err := s.Genomes.RegisterFromBytes(name, []byte(">"+name+"\n"+seq+"\n"), false)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, meta)
}

func (s *Server) handleUploadInit(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Filename string `json:"filename"`
		Name     string `json:"name"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	id := fmt.Sprintf("upl_%d", time.Now().UnixNano())
	dir, err := os.MkdirTemp("", "primer-upl-*")
	if err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	uploadMu.Lock()
	uploadSessions[id] = &chunkedUploadSession{
		ID:       id,
		Filename: req.Filename,
		Name:     req.Name,
		Dir:      dir,
		Created:  time.Now().UTC(),
	}
	uploadMu.Unlock()
	writeJSON(w, http.StatusCreated, map[string]any{"upload_id": id, "filename": req.Filename})
}

func (s *Server) handleUploadChunk(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	uploadMu.Lock()
	sess, ok := uploadSessions[id]
	uploadMu.Unlock()
	if !ok {
		writeError(w, http.StatusNotFound, "upload session not found")
		return
	}
	idx := r.URL.Query().Get("index")
	if idx == "" {
		idx = r.Header.Get("X-Chunk-Index")
	}
	if idx == "" {
		idx = fmt.Sprintf("%d", time.Now().UnixNano())
	}
	data, err := io.ReadAll(io.LimitReader(r.Body, 32<<20))
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	chunkPath := filepath.Join(sess.Dir, fmt.Sprintf("chunk_%08s", idx))
	if err := os.WriteFile(chunkPath, data, 0o600); err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"upload_id": id, "bytes": len(data)})
}

func (s *Server) handleUploadComplete(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	uploadMu.Lock()
	sess, ok := uploadSessions[id]
	if ok {
		delete(uploadSessions, id)
	}
	uploadMu.Unlock()
	if !ok {
		writeError(w, http.StatusNotFound, "upload session not found")
		return
	}
	defer os.RemoveAll(sess.Dir)
	entries, err := os.ReadDir(sess.Dir)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	names := make([]string, 0, len(entries))
	for _, e := range entries {
		names = append(names, e.Name())
	}
	sort.Strings(names)
	var assembled []byte
	for _, n := range names {
		b, err := os.ReadFile(filepath.Join(sess.Dir, n))
		if err != nil {
			writeError(w, http.StatusInternalServerError, err.Error())
			return
		}
		assembled = append(assembled, b...)
	}
	name := strings.TrimSpace(sess.Name)
	if name == "" {
		name = sess.Filename
	}
	lower := strings.ToLower(sess.Filename)
	isGzip := strings.HasSuffix(lower, ".gz") || strings.HasSuffix(lower, ".bgzf") || (len(assembled) >= 2 && assembled[0] == 0x1f && assembled[1] == 0x8b)
	meta, err := s.Genomes.RegisterFromBytes(name, assembled, isGzip)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, meta)
}

func (s *Server) handleUploadDelete(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	uploadMu.Lock()
	sess, ok := uploadSessions[id]
	if ok {
		delete(uploadSessions, id)
	}
	uploadMu.Unlock()
	if ok {
		_ = os.RemoveAll(sess.Dir)
	}
	writeJSON(w, http.StatusOK, map[string]any{"deleted": id})
}
