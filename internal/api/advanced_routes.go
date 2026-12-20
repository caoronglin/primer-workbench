package api

import (
	"io"
	"net/http"
	"strconv"
	"strings"

	"github.com/caoronglin/primer/internal/assays"
	"github.com/caoronglin/primer/internal/assembly"
	"github.com/caoronglin/primer/internal/cloning"
	"github.com/caoronglin/primer/internal/multiplex"
	"github.com/caoronglin/primer/internal/sanger"
)

func (s *Server) registerAdvancedRoutes(mux *http.ServeMux) {
	// 1. Gibson & Golden Gate Assembly
	mux.HandleFunc("POST /api/v1/assembly/gibson", s.handleAssemblyGibson)
	mux.HandleFunc("POST /api/v1/assembly/golden-gate", s.handleAssemblyGoldenGate)

	// 2. Multiplex PCR Cross-Dimer Matrix & Panel Selector
	mux.HandleFunc("POST /api/v1/multiplex/matrix", s.handleMultiplexMatrix)
	mux.HandleFunc("POST /api/v1/multiplex/select", s.handleMultiplexSelect)

	// 3. Sanger (.ab1 / FASTQ / FASTA) Chromatogram & Clone Verification
	mux.HandleFunc("POST /api/v1/sanger/align", s.handleSangerAlign)

	// 4. Exon-Exon Junction RT-qPCR & SNP ARMS/KASP Genotyping
	mux.HandleFunc("POST /api/v1/assays/exon-junction", s.handleAssayExonJunction)
	mux.HandleFunc("POST /api/v1/assays/snp-arms", s.handleAssaySNPArms)

	// 5. Plasmid Common Feature Library & Auto-Annotation (GenePad 314-feature MIT library)
	mux.HandleFunc("GET /api/v1/cloning/features", s.handlePlasmidFeatures)
	mux.HandleFunc("POST /api/v1/cloning/annotate", s.handlePlasmidAnnotate)
}

func (s *Server) handleAssemblyGibson(w http.ResponseWriter, r *http.Request) {
	var req assembly.GibsonRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := assembly.DesignGibson(r.Context(), s.Engine.Thermo(), req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleAssemblyGoldenGate(w http.ResponseWriter, r *http.Request) {
	var req assembly.GoldenGateRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := assembly.DesignGoldenGate(r.Context(), s.Engine.Thermo(), req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleMultiplexMatrix(w http.ResponseWriter, r *http.Request) {
	var req multiplex.MatrixRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := multiplex.ComputeMatrix(r.Context(), s.Engine.Thermo(), req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleMultiplexSelect(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Loci       []multiplex.LocusCandidates `json:"loci"`
		MaxDimerDG float64                     `json:"max_dimer_dg"`
		MaxDimerTm float64                     `json:"max_dimer_tm"`
	}
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := multiplex.SelectCompatiblePanel(r.Context(), s.Engine.Thermo(), req.Loci, req.MaxDimerDG, req.MaxDimerTm)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleSangerAlign(w http.ResponseWriter, r *http.Request) {
	ct := r.Header.Get("Content-Type")
	var readBytes []byte
	var ref string
	minQ := 20

	if strings.HasPrefix(ct, "multipart/form-data") {
		if err := r.ParseMultipartForm(32 << 20); err != nil {
			writeError(w, http.StatusBadRequest, "invalid multipart form: "+err.Error())
			return
		}
		file, _, err := r.FormFile("file")
		if err != nil {
			writeError(w, http.StatusBadRequest, "missing .ab1 / FASTQ / FASTA file field")
			return
		}
		defer file.Close()
		readBytes, err = io.ReadAll(io.LimitReader(file, 32<<20))
		if err != nil {
			writeError(w, http.StatusBadRequest, err.Error())
			return
		}
		ref = r.FormValue("reference")
		if v, err := strconv.Atoi(r.FormValue("min_q")); err == nil && v > 0 {
			minQ = v
		}
	} else {
		var req struct {
			Read      string `json:"read"`
			Reference string `json:"reference"`
			MinQ      int    `json:"min_q"`
		}
		if err := decodeJSON(r, &req); err != nil {
			writeError(w, http.StatusBadRequest, err.Error())
			return
		}
		readBytes = []byte(req.Read)
		ref = req.Reference
		if req.MinQ > 0 {
			minQ = req.MinQ
		}
	}

	res, err := sanger.AlignToReference(readBytes, ref, minQ)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleAssayExonJunction(w http.ResponseWriter, r *http.Request) {
	var req assays.ExonJunctionRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := assays.DesignExonJunction(r.Context(), s.Engine, s.Genomes, req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleAssaySNPArms(w http.ResponseWriter, r *http.Request) {
	var req assays.SNPArmsRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := assays.DesignSNPArms(r.Context(), s.Engine.Thermo(), req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handlePlasmidFeatures(w http.ResponseWriter, r *http.Request) {
	cat := r.URL.Query().Get("category")
	q := r.URL.Query().Get("q")
	includeSeq := r.URL.Query().Get("include_sequence") == "true" || r.URL.Query().Get("include_sequence") == "1"
	res, err := cloning.ListPlasmidFeatures(cat, q, includeSeq)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handlePlasmidAnnotate(w http.ResponseWriter, r *http.Request) {
	var req cloning.AnnotateRequest
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	res, err := cloning.AnnotatePlasmid(req)
	if err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}
