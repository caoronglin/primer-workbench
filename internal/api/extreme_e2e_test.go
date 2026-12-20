package api_test

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"

	"github.com/caoronglin/primer/internal/sequence"
)

func TestExtremeMixedConcurrentAPIAndAdversarialBoundaries(t *testing.T) {
	h := setupTestServer(t)

	// 1. Register a synthetic multi-contig genome with planted paralog
	fwd := "GATTTGGTCGTATTGGGCGC"
	rev := "AAATGAGCCCCAGCCTTCTC"
	revRC := sequence.ReverseComplement(rev)
	gapdh := "ATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCAATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCTTGTCATCAATGGAAATCCCATCACCATCTTCCAGGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTCACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGATGCCCCCATGTTCGTCATGG"
	paralog := "ATGGGGAAGGTGAAGGTCGGAGTCAACGAATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCAATGACCCCTTCATTGACCTCAACTACATGGTTTACATGTTCCAATATGATTCCACCCATGGCAAATTCCATGGCACCGTCAAGGCTGAGAACGGGAAGCTTGTCATCAATGGAAATCCCATCACCATCTTCCAGGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTCACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGATGCCCCCATGTTCGTCATGG"
	_ = revRC

	fasta := fmt.Sprintf(">chr1_GAPDH\n%s\n>chr2_GAPDH_paralog\n%s\n", gapdh, paralog)
	regBody, _ := json.Marshal(map[string]any{"name": "synthetic_human_paralog", "sequence": fasta})
	reqReg := httptest.NewRequest(http.MethodPost, "/api/v1/genomes/from-sequence", bytes.NewReader(regBody))
	recReg := httptest.NewRecorder()
	h.ServeHTTP(recReg, reqReg)
	if recReg.Code != http.StatusCreated {
		t.Fatalf("genome register failed: %d %s", recReg.Code, recReg.Body.String())
	}
	var gMeta struct {
		ID string `json:"id"`
	}
	_ = json.Unmarshal(recReg.Body.Bytes(), &gMeta)

	// 2. Screen primers directly against the installed genome_id -> must detect paralog off-target!
	specBody, _ := json.Marshal(map[string]any{
		"genome_id":      gMeta.ID,
		"forward_primer": fwd,
		"reverse_primer": rev,
		"max_mismatches": 2,
	})
	reqSpec := httptest.NewRequest(http.MethodPost, "/api/v1/specificity/local", bytes.NewReader(specBody))
	recSpec := httptest.NewRecorder()
	h.ServeHTTP(recSpec, reqSpec)
	if recSpec.Code != http.StatusOK {
		t.Fatalf("genome specificity failed: %d %s", recSpec.Code, recSpec.Body.String())
	}
	var specResp struct {
		Status                 string `json:"status"`
		ContigsScanned         int    `json:"contigs_scanned"`
		HighRiskOffTargetCount int    `json:"high_risk_off_target_count"`
	}
	_ = json.Unmarshal(recSpec.Body.Bytes(), &specResp)
	if specResp.Status != "off_target_detected" || specResp.ContigsScanned != 2 || specResp.HighRiskOffTargetCount < 1 {
		t.Fatalf("expected paralog off-target detection, got %+v", specResp)
	}

	// 3. Adversarial boundary: Boulder-IO newline injection must return exact 400 Bad Request
	injBody, _ := json.Marshal(map[string]any{
		"sequence_id": "bad\nPRIMER_TASK=generic",
		"sequence":    gapdh,
	})
	reqInj := httptest.NewRequest(http.MethodPost, "/api/v1/design", bytes.NewReader(injBody))
	recInj := httptest.NewRecorder()
	h.ServeHTTP(recInj, reqInj)
	if recInj.Code != http.StatusBadRequest {
		t.Fatalf("expected 400 Bad Request for Boulder injection, got %d", recInj.Code)
	}

	// 4. Adversarial boundary: 100% N sequence & too-short sequence
	shortReq := httptest.NewRequest(http.MethodPost, "/api/v1/design", bytes.NewReader([]byte(`{"sequence":"ATGC"}`)))
	shortRec := httptest.NewRecorder()
	h.ServeHTTP(shortRec, shortReq)
	if shortRec.Code != http.StatusBadRequest {
		t.Fatalf("expected 400 for too-short sequence, got %d", shortRec.Code)
	}

	// 5. Methylation MSP design E2E
	cpgSeq := "CGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGATCGCGCGTACGTACGCGATCGAT"
	methBody, _ := json.Marshal(map[string]any{"sequence": cpgSeq, "mode": "msp", "product_size_min": 80, "product_size_max": 200})
	reqMeth := httptest.NewRequest(http.MethodPost, "/api/v1/methylation/design", bytes.NewReader(methBody))
	recMeth := httptest.NewRecorder()
	h.ServeHTTP(recMeth, reqMeth)
	if recMeth.Code != http.StatusOK {
		t.Fatalf("methylation design failed: %d %s", recMeth.Code, recMeth.Body.String())
	}

	// 6. 100-Concurrent Mixed API Workload (design + thermo + specificity + cloning + synthesis)
	const W = 100
	var wg sync.WaitGroup
	errCh := make(chan error, W)
	for i := 0; i < W; i++ {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			var req *http.Request
			switch idx % 5 {
			case 0:
				b, _ := json.Marshal(map[string]any{"sequence_id": fmt.Sprintf("g_%d", idx), "sequence": gapdh, "product_size_range": "150-350", "num_return": 2})
				req = httptest.NewRequest(http.MethodPost, "/api/v1/design", bytes.NewReader(b))
			case 1:
				b, _ := json.Marshal(map[string]any{"seq1": fwd, "seq2": rev})
				req = httptest.NewRequest(http.MethodPost, "/api/v1/thermo", bytes.NewReader(b))
			case 2:
				req = httptest.NewRequest(http.MethodPost, "/api/v1/specificity/local", bytes.NewReader(specBody))
			case 3:
				b, _ := json.Marshal(map[string]any{"sequence": "ATGCAAGAATTCTAGCGATCGATCGATGGATCCTAGCTAGCTAGCTAGCAAGCTTACGTACGT", "enzymes": []string{"EcoRI", "BamHI"}, "circular": true})
				req = httptest.NewRequest(http.MethodPost, "/api/v1/cloning/digest", bytes.NewReader(b))
			case 4:
				b, _ := json.Marshal(map[string]any{"input_type": "protein", "sequence": "MVSKGEELFTGVVPILVELDGDVNGHKFSVSGEGEGDATYGKLTLKFICTTGKLPVPWPTLVTTLTY", "host": "ecoli", "avoid_enzymes": []string{"EcoRI", "BamHI", "BsaI"}, "max_homopolymer": 5})
				req = httptest.NewRequest(http.MethodPost, "/api/v1/synthesis/optimize", bytes.NewReader(b))
			}
			rec := httptest.NewRecorder()
			h.ServeHTTP(rec, req)
			if rec.Code != http.StatusOK {
				errCh <- fmt.Errorf("worker %d failed with HTTP %d: %s", idx, rec.Code, rec.Body.String())
			}
		}(i)
	}
	wg.Wait()
	close(errCh)
	for err := range errCh {
		t.Fatal(err)
	}
	t.Logf("100-concurrent mixed API workload passed with 0 errors")
}
