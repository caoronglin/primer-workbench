package api_test

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/caoronglin/primer/internal/api"
	"github.com/caoronglin/primer/internal/genome"
	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/security"
)

func setupTestServer(t *testing.T) http.Handler {
	t.Helper()
	cfg := primer3.DiscoverConfig()
	eng, err := primer3.NewEngine(cfg)
	if err != nil {
		t.Fatalf("NewEngine failed: %v", err)
	}
	t.Cleanup(eng.Close)

	srv, err := api.NewServer(t.TempDir(), eng)
	if err != nil {
		t.Fatalf("NewServer failed: %v", err)
	}
	return srv.Handler()
}

func postJSON(t *testing.T, h http.Handler, path string, body any) *httptest.ResponseRecorder {
	t.Helper()
	b, _ := json.Marshal(body)
	req := httptest.NewRequest(http.MethodPost, path, bytes.NewReader(b))
	req.Header.Set("Content-Type", "application/json")
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestFunctional_AllWorkflows(t *testing.T) {
	h := setupTestServer(t)

	// 1. Health & engine
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/health", nil))
	if rec.Code != 200 || !strings.Contains(rec.Body.String(), "2.6.1") {
		t.Fatalf("health check failed: code=%d body=%s", rec.Code, rec.Body.String())
	}

	// 2. Virtual restriction digest (EcoRI + BamHI on linear & circular)
	plasmid := "ATGCAAGAATTCTAGCGATCGATCGATGGATCCTAGCTAGCTAGCTAGC" + strings.Repeat("ACGTACGT", 40)
	dig := postJSON(t, h, "/api/v1/cloning/digest", map[string]any{
		"sequence": plasmid,
		"enzymes":  []string{"EcoRI", "BamHI"},
		"circular": true,
	})
	if dig.Code != 200 {
		t.Fatalf("digest failed: %d %s", dig.Code, dig.Body.String())
	}
	var digOut struct {
		Cuts      []any `json:"cuts"`
		Fragments []struct {
			Length int `json:"length"`
		} `json:"fragments"`
	}
	_ = json.Unmarshal(dig.Body.Bytes(), &digOut)
	if len(digOut.Cuts) != 2 || len(digOut.Fragments) != 2 {
		t.Fatalf("expected 2 cuts & 2 circular fragments, got %d / %d", len(digOut.Cuts), len(digOut.Fragments))
	}
	sumLen := digOut.Fragments[0].Length + digOut.Fragments[1].Length
	if sumLen != len(plasmid) {
		t.Fatalf("circular digest fragment sum %d != template length %d", sumLen, len(plasmid))
	}

	// 3. Circular outward amplification
	outward := postJSON(t, h, "/api/v1/cloning/outward-design", map[string]any{
		"sequence":     plasmid,
		"delete_start": 40,
		"delete_end":   100,
	})
	if outward.Code != 200 || !strings.Contains(outward.Body.String(), `"pairs"`) {
		t.Fatalf("outward design failed: %d %s", outward.Code, outward.Body.String())
	}

	// 4. Codon optimization + independent verification
	syn := postJSON(t, h, "/api/v1/synthesis/optimize", map[string]any{
		"input_type":      "protein",
		"sequence":        "MVSKGEELFTGVVPILVELDGDVNGHKFSVSGEGEGDATYGKLTLKFICTTGKLPVPWPTLVTTLTYGVQCFSRYPDHMKQHDFFKSAMPEGYVQERTIFFKDDGNYKTRAEVKFEGDTLVNRIELKGIDFKEDGNILGHKLEYNYNSHNVYIMADKQKNGIKVNFKIRHNIEDGSVQLADHYQQNTPIGDGPVLLPDNHYLSTQSALSKDPNEKRDHMVLLEFVTAAGITLGMDELYK",
		"host":            "ecoli",
		"avoid_enzymes":   []string{"EcoRI", "BamHI", "BsaI"},
		"max_homopolymer": 5,
	})
	if syn.Code != 200 {
		t.Fatalf("synthesis optimize failed: %d %s", syn.Code, syn.Body.String())
	}
	var synOut struct {
		Verification struct {
			ProteinIdentityExact bool     `json:"protein_identity_exact"`
			ForbiddenSitesFound  []string `json:"forbidden_sites_found"`
			Passed               bool     `json:"passed"`
		} `json:"verification"`
	}
	_ = json.Unmarshal(syn.Body.Bytes(), &synOut)
	if !synOut.Verification.ProteinIdentityExact || len(synOut.Verification.ForbiddenSitesFound) != 0 || !synOut.Verification.Passed {
		t.Fatalf("synthesis independent verification failed: %+v", synOut.Verification)
	}

	// 5. Demo genome install + O(1) region extraction
	inst := postJSON(t, h, "/api/v1/genome/resources/demo/install", map[string]any{})
	if inst.Code != 200 {
		t.Fatalf("demo genome install failed: %d %s", inst.Code, inst.Body.String())
	}
	var gMeta genome.GenomeMeta
	_ = json.Unmarshal(inst.Body.Bytes(), &gMeta)
	if gMeta.ID == "" || gMeta.TotalLength == 0 {
		t.Fatalf("invalid demo genome meta: %+v", gMeta)
	}
	regRec := httptest.NewRecorder()
	h.ServeHTTP(regRec, httptest.NewRequest(http.MethodGet, "/api/v1/genomes/"+gMeta.ID+"/region?start=0&end=100", nil))
	if regRec.Code != 200 || !strings.Contains(regRec.Body.String(), `"length":100`) {
		t.Fatalf("genome region read failed: %d %s", regRec.Code, regRec.Body.String())
	}
}

func TestSecurity_HardeningSuite(t *testing.T) {
	h := setupTestServer(t)

	// 1. Boulder-IO newline injection must be rejected
	inj := postJSON(t, h, "/api/v1/primer3/run", map[string]any{
		"params": map[string]string{
			"SEQUENCE_ID":       "bad\nPRIMER_TASK=pick_primer_list",
			"SEQUENCE_TEMPLATE": strings.Repeat("ACGT", 40),
		},
	})
	if inj.Code != http.StatusBadRequest {
		t.Errorf("Boulder-IO injection was NOT blocked: status=%d", inj.Code)
	}

	// 2. Path traversal in SafeJoin must be blocked
	if _, err := security.SafeJoin("/tmp/base", "../../etc/passwd"); err == nil {
		t.Errorf("path traversal was NOT blocked")
	}

	// 3. CSV formula injection must be escaped
	exp := postJSON(t, h, "/api/v1/analysis/export", map[string]any{
		"headers": []string{"ID", "Sequence"},
		"rows":    [][]string{{"=CMD|' /C calc'!A0", "+SUM(A1:A2)"}, {"-2+3", "@HYPERLINK(\"evil\")"}},
	})
	if exp.Code != 200 {
		t.Fatalf("export failed: %d", exp.Code)
	}
	body := exp.Body.String()
	if !strings.Contains(body, "'=CMD") || !strings.Contains(body, "'+SUM") || !strings.Contains(body, "'-2+3") || !strings.Contains(body, "'@HYPERLINK") {
		t.Errorf("CSV formula injection not escaped properly: %s", body)
	}

	// 4. Disallowed CORS origin must be rejected with 403
	req := httptest.NewRequest(http.MethodGet, "/api/v1/health", nil)
	req.Header.Set("Origin", "https://evil.attacker.example")
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusForbidden {
		t.Errorf("disallowed CORS origin not blocked: status=%d", rec.Code)
	}

	// 5. Security headers must be present
	req2 := httptest.NewRequest(http.MethodGet, "/api/v1/health", nil)
	rec2 := httptest.NewRecorder()
	h.ServeHTTP(rec2, req2)
	if rec2.Header().Get("X-Content-Type-Options") != "nosniff" || rec2.Header().Get("X-Frame-Options") != "DENY" {
		t.Errorf("missing security headers: %v", rec2.Header())
	}
}

func TestExtremePerformance_100kbFASTARandomAccess(t *testing.T) {
	store, err := genome.NewStore(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	// Build a 100,000 bp FASTA file
	var sb strings.Builder
	sb.WriteString(">chrTest_100kb synthetic chromosome\n")
	unit := "ACGTACGTACGTTGCATGCATGCAATCGATCGATCGATCGCCGGTTAACCGGTTAACGATCGATCGATCGATCGATCGAT" // 80 bp
	for i := 0; i < 1250; i++ {
		sb.WriteString(unit)
		sb.WriteByte('\n')
	}

	t0 := time.Now()
	meta, err := store.RegisterFromBytes("100kb_test", []byte(sb.String()), false)
	if err != nil {
		t.Fatalf("RegisterFromBytes failed: %v", err)
	}
	indexElapsed := time.Since(t0)
	if meta.TotalLength != 100_000 {
		t.Fatalf("expected 100000 bp, got %d", meta.TotalLength)
	}

	// Perform 500 O(1) random-access region reads
	t1 := time.Now()
	for i := 0; i < 500; i++ {
		start := int64((i * 197) % 99000)
		seq, err := store.GetRegion(meta.ID, "chrTest_100kb", start, start+250)
		if err != nil || len(seq) != 250 {
			t.Fatalf("random access %d failed: err=%v len=%d", i, err, len(seq))
		}
	}
	readElapsed := time.Since(t1)
	t.Logf("[PERF] 100kb FASTA indexed in %v; 500 O(1) random-access 250bp slices in %v (%.2f µs/slice)",
		indexElapsed, readElapsed, float64(readElapsed.Microseconds())/500.0)
}
