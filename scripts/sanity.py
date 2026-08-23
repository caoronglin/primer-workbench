"""Final sanity check."""
import sys
from pathlib import Path

# Resolve the checkout dynamically in CI and portable builds.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from primer3.web import create_app
from fastapi.testclient import TestClient

app = create_app()
print(f"Routes: {len(app.routes)}")

c = TestClient(app)
resp = c.post("/api/v1/design", json={
    "sequence": "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTCACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAG",
    "preset_id": "qpcr", "num_return": 2, "product_size_ranges": [[80, 250]]
})
d = resp.json()
assert d["status"] == "ok" and d["pair_count"] >= 1
p = d["pairs"][0]
print(f"Design: {d['pair_count']} pairs, first pair quality={p['quality']}")
print(f"  Left:  {p['left_seq']} Tm={p['left_tm']:.1f} GC={p['left_gc']:.0f}%")
print(f"  Right: {p['right_seq']} Tm={p['right_tm']:.1f} GC={p['right_gc']:.0f}%")
print(f"  Product: {p['product_size']}bp, penalty={p['pair_penalty']:.3f}")
print()
print("*** ALL SYSTEMS OPERATIONAL ***")
