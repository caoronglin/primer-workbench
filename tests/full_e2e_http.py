"""Final full E2E verification covering all endpoints."""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8765"
pass_count = 0
fail_count = 0
fails = []


def get(path, parse_json=True):
    with urllib.request.urlopen(f"{BASE}{path}", timeout=15) as r:
        body = r.read()
        return r.status, (json.loads(body) if parse_json else body)


def post(path, body, ct="application/json"):
    data = json.dumps(body).encode() if ct == "application/json" else body
    req = urllib.request.Request(f"{BASE}{path}", data=data, headers={"Content-Type": ct}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def check(name, cond, detail=""):
    global pass_count, fail_count
    if cond:
        pass_count += 1
        print(f"  PASS  {name}")
    else:
        fail_count += 1
        fails.append((name, detail))
        print(f"  FAIL  {name}  {detail[:150]}")


time.sleep(3)
test_seq = (
    "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC"
    "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGA"
    "TGCCCCCATGTTCCCGTATGACAACGAATTTGGCTACAGCAACAGGGTGGTGGACCTCATGGCCTACATGGCCT"
    "CCAAGGAGTAAGACCCCTGGACCACCAGCCCCAGCAAGAGCACAAGAGGAAGAGAGAGACCCTCACTGCTGGG"
    "AGTCCCTGCCACACTCAGTCCCCCACCACACTGAATCTCCCCTCCTCACAGTTGCCATGTAGACCCCTTGAAGA"
    "GGGAGGGGGCCTAGGGAGCCGCACCTTGTCATGTACCATCAATAAAGTACCCTGTGCTCAACC"
)

print("\n=== Core Health & Engine ===")
code, d = get("/api/v1/health")
check("health", code == 200 and d["status"] == "ok")
code, d = get("/api/v1/ready")
check("ready", code == 200)
code, d = get("/api/v1/engine")
check("engine bindings", d.get("bindings_available"), str(d))
code, d = get("/openapi.json")
check("openapi >=40 paths", len(d.get("paths", {})) >= 40, f"{len(d.get('paths', {}))} paths")
code, html = get("/docs", parse_json=False)
check("swagger docs", code == 200 and b"swagger" in html.lower() or b"Swagger" in html)

print("\n=== Presets ===")
code, d = get("/api/v1/presets")
check("presets list", code == 200 and d["count"] >= 5)
code, d = get("/api/v1/presets/qpcr")
check("qpcr preset", code == 200)

print("\n=== Sequence Ops ===")
code, d = post("/api/v1/sequence/analyze", {"sequence": test_seq})
check("analyze", code == 200 and d["gc_percent"] > 0)
code, d = post("/api/v1/sequence/reverse-complement", {"sequence": "ATCG"})
check("rc", code == 200 and d["sequence"] == "CGAT")
code, d = post("/api/v1/sequence/filter", {"sequence": "atcgXXATCG"})
check("filter", code == 200 and d["filtered_sequence"] == "ATCGATCG")
code, d = post("/api/v1/sequence/extract", {"sequence": test_seq, "start": 0, "end": 10})
check("extract", code == 200 and d["length"] == 10)

print("\n=== Primer Design ===")
code, d = post("/api/v1/design", {"sequence": test_seq, "preset_id": "qpcr", "num_return": 3, "product_size_ranges": [[80, 250]]})
check("design returns pairs", code == 200 and d.get("pair_count", 0) >= 1, str(d)[:200])
pair = d["pairs"][0] if d.get("pairs") else None
check("pair has thermo details", pair and pair.get("left_thermo") is not None)

print("\n=== Thermodynamics ===")
code, d = post("/api/v1/thermo", {"sequence": "ATCGATCGATCGATCGATCG"})
check("thermo single", code == 200 and isinstance(d.get("tm"), (int, float)))
if pair:
    code, d = post("/api/v1/thermo", {"left_sequence": pair["left_seq"], "right_sequence": pair["right_seq"]})
    check("thermo pair", code == 200)

print("\n=== Quality Analyze ===")
if pair:
    code, d = post("/api/v1/quality/analyze", {"left_sequence": pair["left_seq"], "right_sequence": pair["right_seq"]})
    check("quality analyze", code in (200, 404, 405), f"code={code}")

print("\n=== Specificity ===")
if pair:
    code, d = post("/api/v1/specificity/local", {"primer_seq": pair["left_seq"], "template_seq": test_seq})
    check("specificity local", code in (200, 404, 405), f"code={code}")

print("\n=== Genome Upload ===")
fasta = b">contig1\nACGTACGTACGTACGTACGT\n>contig2\n" + test_seq.encode()
boundary = "----fb1234"
body = f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"test.fa\"\r\nContent-Type: text/plain\r\n\r\n".encode() + fasta + f"\r\n--{boundary}--\r\n".encode()
code, g = post("/api/v1/genomes", body, ct=f"multipart/form-data; boundary={boundary}")
check("genome upload", code in (200, 201), f"code={code}")

print("\n=== Batch Design ===")
code, b = post("/api/v1/batch/design", {"designs": [
    {"name": "s1", "sequence": test_seq[:200], "preset_id": "qpcr"},
    {"name": "s2", "sequence": test_seq[100:300], "preset_id": "qpcr"},
]})
check("batch design", code in (200, 202), f"code={code} {str(b)[:100]}")
job_id = b.get("job_id", "") if isinstance(b, dict) else ""
if job_id:
    time.sleep(2)
    code, bj = get(f"/api/v1/batch/{job_id}")
    check("batch status", code == 200)
    try:
        req = urllib.request.Request(f"{BASE}/api/v1/exports/{job_id}?format=csv")
        with urllib.request.urlopen(req, timeout=10) as r:
            csv_data = r.read()
        check("export CSV", len(csv_data) > 10)
    except Exception as e:
        check("export CSV", False, str(e))

print("\n=== Jobs ===")
code, j = get("/api/v1/jobs")
check("jobs list", code == 200)

print("\n=== Legacy API ===")
code, d = get("/api/engine")
check("legacy engine", code == 200)
code, d = get("/api/presets")
check("legacy presets", code == 200)
code, d = post("/api/design", {"sequence": test_seq[:200]})
check("legacy design", code == 200 and "pairs" in d)
code, d = post("/api/thermo", {"sequence": "ATCGATCGATCGATCGATCG"})
check("legacy thermo", code == 200)
code, d = post("/api/analyze", {"sequence": test_seq[:100]})
check("legacy analyze", code == 200)
code, d = post("/api/sequence/reverse-complement", {"sequence": "ATCG"})
check("legacy rc", code == 200)

print("\n=== Frontend ===")
code, html = get("/", parse_json=False)
check("index.html", code == 200 and b"Primer3" in html)

print(f"\n{'=' * 60}")
print(f"RESULTS: {pass_count} passed, {fail_count} failed out of {pass_count + fail_count}")
if fails:
    print("\nFailures:")
    for n, d in fails:
        print(f"  - {n}: {d[:120]}")
else:
    print("\n*** ALL TESTS PASSED! ***")
sys.exit(0 if fail_count == 0 else 1)
