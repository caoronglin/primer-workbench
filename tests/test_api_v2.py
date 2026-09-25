"""Comprehensive tests for primer-web v2 API."""


# ---------------------------------------------------------------------------
# Health & engine
# ---------------------------------------------------------------------------
class TestHealthEngine:
    def test_health_ok(self, client):
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_ready(self, client):
        r = client.get("/api/v1/ready")
        assert r.status_code == 200
        assert r.json()["status"] in ("ready", "not_ready")

    def test_engine_bindings(self, client):
        r = client.get("/api/v1/engine")
        assert r.status_code == 200
        data = r.json()
        assert data["name"] == "primer-web"
        assert data["version"]
        # Bindings should be available (compiled for this Python)
        assert data["bindings_available"] is True
        assert data["default_engine"] == "bindings"


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------
class TestBlastAPI:
    def test_blast_status(self, client):
        r = client.get("/api/v1/specificity/blast/status")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data.get("available"), bool)
        assert "source" in data

    def test_blast_rejects_empty_pair_list(self, client):
        r = client.post("/api/v1/specificity/blast", json={"genome_id": "missing", "pairs": []})
        assert r.status_code == 422

    def test_blast_rejects_non_hash_genome_id(self, client):
        r = client.post(
            "/api/v1/specificity/blast",
            json={
                "genome_id": "玉米B73_V5_genome",
                "pairs": [{"left_sequence": "ACGTACGT", "right_sequence": "TGCATGCA"}],
            },
        )
        assert r.status_code == 422


class TestPresets:
    def test_list_presets(self, client):
        r = client.get("/api/v1/presets")
        assert r.status_code == 200
        data = r.json()
        assert "presets" in data
        assert data["count"] >= 5
        ids = [p["id"] for p in data["presets"]]
        assert "qpcr" in ids

    def test_presets_have_zh_and_en(self, client):
        r = client.get("/api/v1/presets")
        for p in r.json()["presets"]:
            assert "name_zh" in p or "name" in p
            assert "name_en" in p
            assert "global_args" in p
            assert isinstance(p["global_args"], dict)

    def test_get_single_preset(self, client):
        r = client.get("/api/v1/presets/qpcr")
        assert r.status_code == 200
        assert r.json()["id"] == "qpcr"

    def test_get_missing_preset_404(self, client):
        r = client.get("/api/v1/presets/does-not-exist-xyz")
        assert r.status_code == 404

    def test_create_preset(self, client):
        r = client.post("/api/v1/presets", json={
            "name_zh": "测试预设", "name_en": "Test preset",
            "global_args": {"PRIMER_OPT_TM": 61.0},
        })
        assert r.status_code in (200, 201)
        new_id = r.json()["id"]
        assert new_id
        # Clean up
        client.delete(f"/api/v1/presets/{new_id}")

    def test_delete_preset(self, client):
        # Create then delete
        r = client.post("/api/v1/presets", json={
            "id": "temp_delete_test",
            "name_zh": "临时", "name_en": "temp", "global_args": {},
        })
        pid = r.json()["id"]
        r = client.delete(f"/api/v1/presets/{pid}")
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# Sequence operations
# ---------------------------------------------------------------------------
class TestSequenceOps:
    def test_analyze(self, client, test_sequence):
        r = client.post("/api/v1/sequence/analyze", json={"sequence": test_sequence})
        assert r.status_code == 200
        data = r.json()
        assert data["length"] == len(test_sequence)
        assert 0 <= data["gc_percent"] <= 100
        assert isinstance(data["windows"], list)
        assert len(data["windows"]) > 0

    def test_analyze_rejects_empty(self, client):
        r = client.post("/api/v1/sequence/analyze", json={"sequence": ""})
        assert r.status_code in (400, 422)

    def test_reverse_complement(self, client):
        r = client.post("/api/v1/sequence/reverse-complement", json={"sequence": "ATCG"})
        assert r.status_code == 200
        assert r.json()["sequence"] == "CGAT"

    def test_filter(self, client):
        r = client.post("/api/v1/sequence/filter", json={"sequence": "atcgXXATCG"})
        assert r.status_code == 200
        data = r.json()
        assert data["filtered_sequence"] == "ATCGATCG"
        assert data["removed_characters"] == 2

    def test_extract(self, client, test_sequence):
        r = client.post("/api/v1/sequence/extract", json={
            "sequence": test_sequence, "start": 0, "end": 10
        })
        assert r.status_code == 200
        assert r.json()["length"] == 10


# ---------------------------------------------------------------------------
# Quality analysis
# ---------------------------------------------------------------------------
class TestQualityAnalysis:
    def test_quality_includes_mismatch_rate_in_score(self, client):
        payload = {"left_sequence": "ACGT" * 5, "right_sequence": "TGCA" * 5}
        clean = client.post("/api/v1/quality/analyze", json={**payload, "mismatch_rate": 0.0})
        mismatched = client.post("/api/v1/quality/analyze", json={**payload, "mismatch_rate": 0.25})

        assert clean.status_code == 200
        assert mismatched.status_code == 200
        assert clean.json()["metrics"]["mismatch_rate"]["score"] == 1.0
        assert mismatched.json()["metrics"]["mismatch_rate"]["score"] == 0.75
        assert mismatched.json()["overall_score"] < clean.json()["overall_score"]


# ---------------------------------------------------------------------------
# Primer design
# ---------------------------------------------------------------------------
class TestPrimerDesign:
    def test_design_returns_pairs(self, client, test_sequence):
        r = client.post("/api/v1/design", json={
            "sequence": test_sequence,
            "preset_id": "qpcr",
            "num_return": 3,
            "primer_tm_min": 55.0, "primer_tm_opt": 60.0, "primer_tm_max": 65.0,
            "product_size_ranges": [[80, 250]],
        })
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ok"
        assert data["pair_count"] >= 1
        pairs = data["pairs"]
        assert len(pairs) >= 1
        p = pairs[0]
        assert "left_seq" in p and "right_seq" in p
        assert p["product_sequence"]
        assert p["template_sequence"] == p["product_sequence"]
        assert p["left_end"] == p["left_start"] + p["left_length"]
        assert p["right_end"] == p["right_start"] + 1
        assert p["right_binding_start"] == p["right_start"] - p["right_length"] + 1
        assert len(p["left_seq"]) >= 10
        assert len(p["right_seq"]) >= 10
        assert 40 < p["left_tm"] < 80
        assert 40 < p["right_tm"] < 80
        assert p["product_size"] > 0
        assert p["quality"] in ("excellent", "good", "acceptable", "poor")

    def test_design_accepts_fasta_header_and_keeps_identity(self, client, test_sequence):
        fasta = ">gene-42 mRNA alpha\n" + test_sequence + "\n>ignored-record\n" + test_sequence
        r = client.post("/api/v1/design", json={"sequence": fasta, "num_return": 1})
        assert r.status_code == 200
        data = r.json()
        assert data["sequence_id"] == "gene-42"
        assert data["sequence_name"] == "gene-42 mRNA alpha"
        assert data["metrics"]["sequence_length"] == len(test_sequence)
        assert data["pairs"][0]["template_id"] == "gene-42"

    def test_design_with_sequence_too_short(self, client):
        r = client.post("/api/v1/design", json={
            "sequence": "AAAA", "num_return": 1,
        })
        # Should reject or return no_primers (not crash)
        assert r.status_code in (200, 422)

    def test_design_with_poly_a(self, client):
        seq = "A" * 200
        r = client.post("/api/v1/design", json={"sequence": seq, "num_return": 1})
        assert r.status_code == 200
        # Poly-A shouldn't produce valid primers
        assert r.json()["status"] in ("no_primers", "ok")

    def test_design_has_thermo_details(self, client, test_sequence):
        r = client.post("/api/v1/design", json={
            "sequence": test_sequence,
            "preset_id": "qpcr",
            "num_return": 2,
            "product_size_ranges": [[80, 250]],
        })
        assert r.status_code == 200
        p = r.json()["pairs"][0]
        assert p.get("left_thermo") is not None
        assert "tm" in p["left_thermo"]
        assert "hairpin_dg" in p["left_thermo"]


# ---------------------------------------------------------------------------
# Thermodynamics
# ---------------------------------------------------------------------------
class TestThermo:
    def test_single_primer_tm(self, client):
        r = client.post("/api/v1/thermo", json={"sequence": "ATCGATCGATCGATCGATCG"})
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data.get("tm"), (int, float))
        assert 30 < data["tm"] < 90

    def test_pair_thermo(self, client):
        r = client.post("/api/v1/thermo", json={
            "left_sequence": "ATCGATCGATCGATCGATCG",
            "right_sequence": "CGATCGATCGATCGATCGAT",
        })
        assert r.status_code == 200
        # Should return some thermo data
        data = r.json()
        assert data  # non-empty


# ---------------------------------------------------------------------------
# Legacy API backward compatibility
# ---------------------------------------------------------------------------
class TestLegacyAPI:
    def test_legacy_engine(self, client):
        r = client.get("/api/engine")
        assert r.status_code == 200

    def test_legacy_design(self, client, test_sequence):
        r = client.post("/api/design", json={"sequence": test_sequence[:200]})
        assert r.status_code == 200
        assert "pairs" in r.json()


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------
class TestFrontend:
    def test_index_served(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert "D509引物设计平台" in r.text

    def test_index_has_module_script(self, client):
        r = client.get("/")
        assert "/assets/index-" in r.text
        assert ".js" in r.text

    def test_main_js_loads(self, client):
        # Extract the main chunk name from index
        idx = client.get("/").text
        import re
        m = re.search(r'/assets/(index-[A-Za-z0-9_-]+\.js)', idx)
        assert m, "Could not find main JS chunk"
        r = client.get(f"/assets/{m.group(1)}")
        assert r.status_code == 200
        assert len(r.content) > 1000

    def test_css_loads(self, client):
        idx = client.get("/").text
        import re
        m = re.search(r'/assets/(index-[A-Za-z0-9_-]+\.css)', idx)
        assert m, "Could not find CSS chunk"
        r = client.get(f"/assets/{m.group(1)}")
        assert r.status_code == 200

    def test_docs_available(self, client):
        r = client.get("/docs")
        assert r.status_code == 200

    def test_openapi_valid(self, client):
        r = client.get("/openapi.json")
        assert r.status_code == 200
        spec = r.json()
        assert "paths" in spec
        # Check core endpoints are present
        assert "/api/v1/health" in spec["paths"]
        assert "/api/v1/design" in spec["paths"]
        assert "/api/v1/thermo" in spec["paths"]
        assert "/api/v1/presets" in spec["paths"]
        assert "/api/v1/sequence/analyze" in spec["paths"]
        assert "/api/v1/specificity/blast" in spec["paths"]


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------
class TestJobs:
    def test_list_jobs(self, client):
        r = client.get("/api/v1/jobs")
        assert r.status_code == 200
        assert isinstance(r.json().get("jobs", []), list)

    def test_get_nonexistent_job_404(self, client):
        r = client.get("/api/v1/jobs/nonexistent-job-id-xyz")
        assert r.status_code == 404

    def test_cancel_nonexistent_job(self, client):
        r = client.post("/api/v1/jobs/nonexistent-job-id-xyz/cancel")
        # Either 404 or 200 with cancelled=False is acceptable
        assert r.status_code in (200, 404)

    def test_jobs_filter_params(self, client):
        r = client.get("/api/v1/jobs", params={"status": "completed", "limit": 5})
        assert r.status_code == 200
        assert isinstance(r.json().get("jobs", []), list)


    def test_jobs_list_rejects_invalid_or_oversized_limits(self, client):
        assert client.get("/api/v1/jobs", params={"limit": "not-an-integer"}).status_code == 422
        assert client.get("/api/v1/jobs", params={"limit": 101}).status_code == 422

    def test_jobs_list_ignores_bulk_detail_escape_hatch(self, client, monkeypatch):
        from primer3.web.api.v1 import jobs as jobs_api

        calls = {}

        class CompactOnlyRepository:
            def list(self, **kwargs):
                calls.update(kwargs)
                return [{
                    "job_id": "compact-fixture",
                    "job_type": "primer_design",
                    "label": "fixture",
                    "status": "completed",
                    "progress": {"percent": 100, "message": "Completed", "stage": "", "items_processed": 0, "items_total": 0},
                    "created_at": "2026-08-30T00:00:00+00:00",
                    "started_at": "2026-08-30T00:00:00+00:00",
                    "completed_at": "2026-08-30T00:00:01+00:00",
                    "summary": {"pair_count": 1},
                    "has_result": True,
                    "has_error": False,
                    "has_metadata": True,
                    "result_storage": {"mode": "gzip_json"},
                    "resource_class": "cpu",
                    "queue_position": None,
                }]

        monkeypatch.setattr(jobs_api, "get_job_repository", lambda: CompactOnlyRepository())
        response = client.get("/api/v1/jobs", params={"include_details": "true"})

        assert response.status_code == 200
        assert "include_details" not in calls
        assert "result" not in response.json()["jobs"][0]
        assert "metadata" not in response.json()["jobs"][0]

# ---------------------------------------------------------------------------
# Error handling / validation
# ---------------------------------------------------------------------------
class TestErrorCases:
    def test_design_missing_sequence(self, client):
        r = client.post("/api/v1/design", json={})
        assert r.status_code == 422

    def test_design_sequence_too_short(self, client):
        r = client.post("/api/v1/design", json={"sequence": "ATCG"})
        # Pydantic min_length=10 -> 422
        assert r.status_code == 422

    def test_design_invalid_json(self, client):
        r = client.post(
            "/api/v1/design",
            content=b"not-json",
            headers={"Content-Type": "application/json"},
        )
        assert r.status_code == 422

    def test_analyze_missing_sequence(self, client):
        r = client.post("/api/v1/sequence/analyze", json={})
        assert r.status_code == 422

    def test_specificity_missing_fields(self, client):
        r = client.post("/api/v1/specificity/local", json={})
        assert r.status_code == 422

    def test_specificity_missing_pairs(self, client, test_sequence):
        r = client.post("/api/v1/specificity/local", json={"sequence": test_sequence})
        assert r.status_code == 422

    def test_export_nonexistent_job(self, client):
        r = client.get("/api/v1/exports/nonexistent-job-xyz", params={"format": "csv"})
        assert r.status_code == 404

    def test_get_nonexistent_genome(self, client):
        r = client.get("/api/v1/genomes/nonexistent-genome-xyz")
        assert r.status_code == 404

    def test_list_genomes(self, client):
        r = client.get("/api/v1/genomes")
        assert r.status_code == 200
        assert "genomes" in r.json()

    def test_batch_design_no_file(self, client):
        r = client.post("/api/v1/batch/design")
        assert r.status_code == 422

    def test_invalid_preset_used_in_design(self, client, test_sequence):
        # Invalid preset_id shouldn't crash; it may fall back or return error
        r = client.post("/api/v1/design", json={
            "sequence": test_sequence,
            "preset_id": "nonexistent_preset_xyz",
            "num_return": 1,
            "product_size_ranges": [[80, 250]],
        })
        # Either handles it gracefully or returns validation error
        assert r.status_code in (200, 404, 422)

    def test_reverse_complement_empty(self, client):
        r = client.post("/api/v1/sequence/reverse-complement", json={})
        assert r.status_code == 422

    def test_filter_empty(self, client):
        r = client.post("/api/v1/sequence/filter", json={})
        assert r.status_code == 422

    def test_extract_invalid_range(self, client, test_sequence):
        r = client.post("/api/v1/sequence/extract", json={
            "sequence": test_sequence, "start": -1, "end": 10,
        })
        assert r.status_code in (422, 400)

    def test_404_for_unknown_api_path(self, client):
        r = client.get("/api/v1/this-path-does-not-exist-xyz")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Specificity (local) endpoint
# ---------------------------------------------------------------------------
class TestSpecificityLocal:
    def test_local_specificity_finds_product(self, client, test_sequence):
        # Design a primer pair first, then check specificity locally
        d = client.post("/api/v1/design", json={
            "sequence": test_sequence,
            "preset_id": "qpcr",
            "num_return": 1,
            "product_size_ranges": [[80, 250]],
        })
        assert d.status_code == 200
        design_data = d.json()
        pairs = design_data.get("pairs", [])
        assert pairs, f"Deterministic test_sequence design returned no primers: {design_data}"
        p = pairs[0]
        r = client.post("/api/v1/specificity/local", json={
            "sequence": test_sequence,
            "pairs": [{
                "left_sequence": p["left_seq"],
                "right_sequence": p["right_seq"],
            }],
        })
        assert r.status_code == 200
        data = r.json()
        # Response contains `reports` (per-pair specificity data)
        assert "reports" in data or "pairs" in data or isinstance(data, list) or "results" in data
        reports = data.get("reports") or data.get("pairs") or data.get("results") or []
        assert len(reports) >= 1

    def test_local_specificity_rejects_bad_input(self, client):
        r = client.post("/api/v1/specificity/local", json={
            "sequence": "ATCG",
            "pairs": [],
        })
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# Genome upload endpoint (small in-memory FASTA)
# ---------------------------------------------------------------------------
class TestGenomeUpload:
    def test_genome_direct_upload_small_fasta(self, client):
        fasta_content = (
            ">test_contig_1\n"
            "ATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCG\n"
            ">test_contig_2\n"
            "GGGAAACCCTTTGGGAAACCCTTTGGGAAACCCTTTGGGAAACCCTTTGGGAAACCC\n"
        )
        files = {"file": ("test_genome.fa", fasta_content.encode(), "text/plain")}
        data = {"filename": "test_genome.fa"}
        r = client.post("/api/v1/uploads", files=files, data=data)
        # Should accept upload (may index synchronously fast for small file)
        assert r.status_code == 200
        resp = r.json()
        assert "upload" in resp
        assert "index_job" in resp
        upload = resp["upload"]
        assert "file_hash" in upload or "upload_id" in upload or "genome_id" in upload

    def test_genome_chunked_upload_init(self, client):
        r = client.post("/api/v1/uploads", data={
            "filename": "big_genome.fa",
            "file_size": 10_000_000,
        })
        assert r.status_code == 200
        assert "upload_id" in r.json()

    def test_genome_chunked_upload_missing_params(self, client):
        r = client.post("/api/v1/uploads", data={})
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# Batch design endpoint
# ---------------------------------------------------------------------------
class TestBatchDesign:
    def test_batch_design_with_csv(self, client, test_sequence):
        # Build a small CSV with two sequences
        csv = "name,sequence\n"
        csv += f"seq1,{test_sequence[:200]}\n"
        csv += f"seq2,{test_sequence[100:300]}\n"
        files = {"file": ("batch.csv", csv.encode(), "text/csv")}
        data = {
            "sequence_column": "sequence",
            "params_json": '{"num_return": 1, "product_size_ranges": [[80, 200]], "preset_id": "qpcr"}',
        }
        r = client.post("/api/v1/batch/design", files=files, data=data)
        # Accepts and returns a job id
        assert r.status_code == 200
        resp = r.json()
        assert "job_id" in resp
        assert "status" in resp


# ---------------------------------------------------------------------------
# Export endpoints
# ---------------------------------------------------------------------------
class TestExports:
    def _design_sync(self, client, test_sequence):
        """Design primers and return a completed-like result structure."""
        d = client.post("/api/v1/design", json={
            "sequence": test_sequence,
            "preset_id": "qpcr",
            "num_return": 2,
            "product_size_ranges": [[80, 250]],
        })
        assert d.status_code == 200
        return d.json()

    def test_export_service_csv(self, test_sequence):
        import csv
        import io

        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        # Build a synthetic design result
        result = {
            "status": "ok",
            "pair_count": 1,
            "pairs": [{
                "pair_id": 0,
                "left_seq": "ATCGATCGATCGATCGATCG",
                "right_seq": "CGATCGATCGATCGATCGAT",
                "left_start": 10, "left_length": 20,
                "right_start": 100, "right_length": 20,
                "product_size": 110,
                "left_tm": 60.0, "right_tm": 60.5,
                "left_gc": 50.0, "right_gc": 50.0,
                "pair_penalty": 0.5,
                "quality": "good",
            }],
        }
        content, media_type, filename = svc.export(result, "csv", "test")
        assert media_type == "text/csv"
        assert filename.endswith(".csv")
        assert b"left_seq" in content
        # Parse CSV
        reader = csv.DictReader(io.StringIO(content.decode()))
        rows = list(reader)
        assert len(rows) == 1
        assert rows[0]["left_seq"] == "ATCGATCGATCGATCGATCG"

    def test_export_service_tsv(self):
        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        result = {
            "pair_count": 1,
            "pairs": [{"pair_id": 0, "left_seq": "ATCG", "right_seq": "CGAT",
                       "quality": "good", "product_size": 100,
                       "left_tm": 60.0, "right_tm": 60.0,
                       "left_gc": 50.0, "right_gc": 50.0,
                       "pair_penalty": 0.1}],
        }
        content, media_type, filename = svc.export(result, "tsv", "test")
        assert "text/tab-separated-values" in media_type
        assert filename.endswith(".tsv")
        assert b"\t" in content

    def test_export_service_json(self):
        import json as j

        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        result = {"pair_count": 0, "pairs": [], "status": "no_primers"}
        content, media_type, filename = svc.export(result, "json", "test")
        assert media_type == "application/json"
        parsed = j.loads(content.decode())
        assert parsed["pair_count"] == 0

    def test_export_service_boulder(self):
        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        pairs = [{
            "left_seq": "ATCGATCG", "right_seq": "CGATCGAT",
            "left_start": 0, "left_length": 8,
            "right_start": 100, "right_length": 8,
        }]
        content, media_type, filename = svc.export(pairs, "boulder", "test")
        assert media_type == "text/plain"
        assert b"PRIMER_LEFT_0_SEQUENCE" in content
        assert content.rstrip().endswith(b"=")

    def test_export_invalid_format(self):
        import pytest as pt

        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        with pt.raises(Exception):
            svc.export({"pairs": []}, "xlsx_invalid_fmt", "test")


# ---------------------------------------------------------------------------
# Quality / metrics checks on design results
# ---------------------------------------------------------------------------
class TestDesignQuality:
    def test_design_metrics_present(self, client, test_sequence):
        r = client.post("/api/v1/design", json={
            "sequence": test_sequence,
            "preset_id": "qpcr",
            "num_return": 2,
            "product_size_ranges": [[80, 250]],
        })
        assert r.status_code == 200
        data = r.json()
        assert "metrics" in data
        metrics = data["metrics"]
        assert "sequence_length" in metrics
        assert "gc_content" in metrics
        assert metrics["sequence_length"] == len(test_sequence) or metrics["sequence_length"] > 0

    def test_design_all_pairs_have_quality(self, client, test_sequence):
        r = client.post("/api/v1/design", json={
            "sequence": test_sequence,
            "preset_id": "qpcr",
            "num_return": 3,
            "product_size_ranges": [[80, 250]],
        })
        data = r.json()
        assert data.get("status") == "ok" and data.get("pairs"), (
            f"Deterministic test_sequence design returned no primers: {data}"
        )
        for p in data["pairs"]:
            assert p["quality"] in ("excellent", "good", "acceptable", "poor")
            assert "pair_penalty" in p
            assert isinstance(p["pair_penalty"], (int, float))
            # Tm values should be within range
            assert 40 < p["left_tm"] < 80
            assert 40 < p["right_tm"] < 80
            # Primer lengths within min/max
            assert 10 <= p["left_length"] <= 40
            assert 10 <= p["right_length"] <= 40

    def test_design_poly_n_sequence(self, client):
        # Sequence with many N's should be handled without crashing
        seq = "N" * 50 + "ATCGATCGATCGATCGATCG" * 10 + "N" * 50
        r = client.post("/api/v1/design", json={
            "sequence": seq,
            "num_return": 1,
            "product_size_ranges": [[80, 200]],
        })
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# Additional static asset tests
# ---------------------------------------------------------------------------
class TestStaticAssets:
    def test_favicon(self, client):
        r = client.get("/favicon.ico")
        assert r.status_code in (200, 204)

    def test_spa_fallback_to_index(self, client):
        # Unknown non-API paths should fall back to index (SPA routing)
        r = client.get("/some/frontend/route")
        assert r.status_code == 200
        # Should serve HTML for SPA
        assert "html" in r.headers.get("content-type", "").lower() or "<!doctype" in r.text.lower() or "<html" in r.text.lower()

    def test_assets_immutable_cache(self, client):
        idx = client.get("/").text
        import re
        m = re.search(r'/assets/(index-[A-Za-z0-9_-]+\.js)', idx)
        if m:
            r = client.get(f"/assets/{m.group(1)}")
            assert r.status_code == 200
            # Hashed assets should be served
            assert len(r.content) > 0

    def test_multiple_js_chunks_exist(self, client):
        idx = client.get("/").text
        import re
        js_chunks = re.findall(r'/assets/([A-Za-z0-9_-]+\.js)', idx)
        # There should be multiple chunks (index, vendor, pages)
        assert len(js_chunks) >= 1
        # Each should load
        for chunk in js_chunks[:3]:
            r = client.get(f"/assets/{chunk}")
            assert r.status_code == 200
            assert len(r.content) > 100

    def test_api_path_not_spa_fallback(self, client):
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        # Should be JSON, not HTML
        assert r.headers.get("content-type", "").startswith("application/json")


# ---------------------------------------------------------------------------
# Preset CRUD additional
# ---------------------------------------------------------------------------
class TestPresetCRUD:
    def test_create_and_get_preset(self, client):
        r = client.post("/api/v1/presets", json={
            "id": "unittest_temp_preset",
            "name_zh": "单元测试预设", "name_en": "Unit Test Preset",
            "global_args": {"PRIMER_OPT_TM": 62.0},
        })
        assert r.status_code in (200, 201)
        rid = r.json()["id"]
        # Fetch it back
        r2 = client.get(f"/api/v1/presets/{rid}")
        assert r2.status_code == 200
        assert r2.json()["id"] == rid
        # Cleanup
        client.delete(f"/api/v1/presets/{rid}")

    def test_update_preset(self, client):
        # Create
        r = client.post("/api/v1/presets", json={
            "name_en": "UpdateTest", "global_args": {"PRIMER_OPT_TM": 60.0},
        })
        rid = r.json()["id"]
        # Update (PATCH)
        r2 = client.patch(f"/api/v1/presets/{rid}", json={
            "name_en": "UpdatedName",
            "global_args": {"PRIMER_OPT_TM": 63.0},
        })
        assert r2.status_code == 200
        # Cleanup
        client.delete(f"/api/v1/presets/{rid}")

    def test_default_presets_qpcr_exists(self, client):
        r = client.get("/api/v1/presets/qpcr")
        assert r.status_code == 200
        data = r.json()
        assert data["id"] == "qpcr"
        assert "global_args" in data

    def test_default_presets_list_has_common(self, client):
        r = client.get("/api/v1/presets")
        ids = {p["id"] for p in r.json()["presets"]}
        # At least qpcr should exist as a common preset
        assert "qpcr" in ids
        assert len(ids) >= 5


# ---------------------------------------------------------------------------
# Thermo endpoint additional
# ---------------------------------------------------------------------------
class TestThermoEdge:
    def test_thermo_invalid_sequence(self, client):
        # Empty/invalid sequence should result in a 422 validation error
        r = client.post("/api/v1/thermo", json={"sequence": ""})
        assert r.status_code == 422

    def test_thermo_single_primer_values(self, client):
        r = client.post("/api/v1/thermo", json={"sequence": "ATCGATCGATCGATCGATCG"})
        assert r.status_code == 200
        data = r.json()
        assert "tm" in data or "sequence" in data


# ---------------------------------------------------------------------------
# Sequence upload / FASTA parsing endpoint
# ---------------------------------------------------------------------------
class TestSequenceUpload:
    def test_fasta_upload(self, client):
        fasta = ">seq1\nATCGATCGATCGATCG\n>seq2\nGGGCCCAAATTT\n"
        files = {"file": ("seqs.fa", fasta.encode(), "text/plain")}
        r = client.post("/api/v1/sequence/upload", files=files)
        assert r.status_code == 200
        data = r.json()
        assert data["count"] == 2
        assert len(data["records"]) == 2
        assert data["records"][0]["id"] == "seq1"
        assert data["records"][1]["sequence"] == "GGGCCCAAATTT"

    def test_plain_sequence_upload(self, client):
        files = {"file": ("seq.txt", b"atcgATCGatcg", "text/plain")}
        r = client.post("/api/v1/sequence/upload", files=files)
        assert r.status_code == 200
        data = r.json()
        assert data["count"] == 1
        assert data["records"][0]["sequence"] == "ATCGATCGATCG"

    def test_empty_upload_rejected(self, client):
        files = {"file": ("empty.fa", b"", "text/plain")}
        r = client.post("/api/v1/sequence/upload", files=files)
        assert r.status_code in (400, 422)


# ---------------------------------------------------------------------------
# Legacy API additional coverage
# ---------------------------------------------------------------------------
class TestLegacyAPIExtra:
    def test_legacy_presets(self, client):
        r = client.get("/api/presets")
        assert r.status_code == 200
        assert "presets" in r.json()

    def test_legacy_analyze(self, client, test_sequence):
        r = client.post("/api/analyze", json={"sequence": test_sequence[:100]})
        assert r.status_code == 200
        assert "length" in r.json()

    def test_legacy_reverse_complement(self, client):
        r = client.post("/api/sequence/reverse-complement", json={"sequence": "ATCG"})
        assert r.status_code == 200
        assert r.json()["sequence"] == "CGAT"

    def test_legacy_filter(self, client):
        r = client.post("/api/sequence/filter", json={"sequence": "aTcGXX"})
        assert r.status_code == 200
        assert "filtered_sequence" in r.json()

    def test_legacy_extract(self, client, test_sequence):
        r = client.post("/api/sequence/extract", json={
            "sequence": test_sequence, "start": 0, "end": 10,
        })
        assert r.status_code == 200

    def test_legacy_thermo(self, client):
        r = client.post("/api/thermo", json={"sequence": "ATCGATCGATCGATCGATCG"})
        assert r.status_code == 200


class TestLegacyDesignSecurity:
    """The legacy /api/design route must enforce the same dangerous-raw-arg
    and length guards as /api/v1/design (regression: previously it passed the
    raw body straight to the service, letting Primer3 open client paths)."""

    def test_legacy_design_rejects_thermodynamic_parameter_path(self, client, test_sequence):
        r = client.post('/api/design', json={'sequence': test_sequence, 'global_args': {'PRIMER_THERMODYNAMIC_PARAMETERS_PATH': '/tmp'}})
        assert r.status_code == 422

    def test_legacy_design_rejects_mispriming_library(self, client, test_sequence):
        r = client.post('/api/design', json={'sequence': test_sequence, 'global_args': {'PRIMER_MISPRIMING_LIBRARY': '/etc/passwd'}})
        assert r.status_code == 422

    def test_legacy_design_rejects_mishyb_library(self, client, test_sequence):
        r = client.post('/api/design', json={'sequence': test_sequence, 'global_args': {'PRIMER_MISHYB_LIBRARY': '/etc/passwd'}})
        assert r.status_code == 422

    def test_legacy_design_rejects_raw_region_override(self, client, test_sequence):
        r = client.post('/api/design', json={'sequence': test_sequence, 'seq_args': {'SEQUENCE_TARGET': [0, 1]}})
        assert r.status_code == 422

    def test_legacy_design_rejects_template_override(self, client, test_sequence):
        r = client.post('/api/design', json={'sequence': test_sequence, 'seq_args': {'SEQUENCE_TEMPLATE': 'ATTACK'}})
        assert r.status_code == 422

    def test_legacy_design_rejects_too_long_sequence(self, client):
        from primer3.web.schemas.design import MAX_DESIGN_SEQUENCE_LENGTH
        r = client.post('/api/design', json={'sequence': 'A' * (MAX_DESIGN_SEQUENCE_LENGTH + 1)})
        assert r.status_code == 422

    def test_legacy_design_short_sequence_rejected(self, client):
        r = client.post('/api/design', json={'sequence': 'AAAC'})
        assert r.status_code == 422

    def test_legacy_design_valid_sequence_still_works(self, client, test_sequence):
        # Backward compatibility: a well-formed design request must still succeed.
        r = client.post('/api/design', json={'sequence': test_sequence[:200]})
        assert r.status_code == 200
        assert "pairs" in r.json()

class TestDesignRequestValidation:
    def test_rejects_inverted_cross_field_ranges(self, client, test_sequence):
        r = client.post('/api/v1/design', json={'sequence': test_sequence, 'primer_size_min': 25, 'primer_size_opt': 20})
        assert r.status_code == 422

    def test_rejects_out_of_bounds_region(self, client, test_sequence):
        r = client.post('/api/v1/design', json={'sequence': test_sequence, 'target_regions': [{'start': 0, 'length': len(test_sequence) + 1}]})
        assert r.status_code == 422

    def test_rejects_raw_template_override(self, client, test_sequence):
        r = client.post('/api/v1/design', json={'sequence': test_sequence, 'seq_args': {'SEQUENCE_TEMPLATE': 'ATTACK'}})
        assert r.status_code == 422

class TestRawArgAndOperationSafety:
    def test_rejects_thermodynamic_parameter_path(self, client, test_sequence):
        r = client.post('/api/v1/design', json={'sequence': test_sequence, 'global_args': {'PRIMER_THERMODYNAMIC_PARAMETERS_PATH': '/tmp'}})
        assert r.status_code == 422

    def test_unknown_primer3_operation_is_reported_before_sequence_validation(self, client):
        r = client.post('/api/v1/primer3/run', json={'operation': 'not_real'})
        assert r.status_code == 422
        assert 'Unsupported' in r.json()['error']['message']

class TestRegionCoordinateSafety:
    def test_region_bounds_use_cleaned_sequence_length(self, client):
        # Invalid symbols/whitespace are removed before Primer3 coordinates apply.
        r = client.post('/api/v1/design', json={'sequence': 'A'*20 + '!!!!', 'target_regions': [{'start': 20, 'length': 1}]})
        assert r.status_code == 422

    def test_raw_region_args_cannot_bypass_typed_validation(self, client, test_sequence):
        r = client.post('/api/v1/design', json={'sequence': test_sequence, 'seq_args': {'SEQUENCE_TARGET': [0, 1]}})
        assert r.status_code == 422
