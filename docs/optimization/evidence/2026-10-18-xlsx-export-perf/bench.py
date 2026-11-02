"""A/B benchmark + equivalence for XLSX export of 1,000 primer pairs."""
import argparse, io, json, random, statistics, time
from pathlib import Path

from openpyxl import load_workbook

from primer3.web.services.export_service import ExportService

WORK = Path(__file__).parent
SEED = 20261018

def pairs(n=1000):
    rng = random.Random(SEED)
    out = []
    for i in range(n):
        pair = {
            "pair_id": i,
            "left_seq": "".join(rng.choice("ACGT") for _ in range(20)),
            "right_seq": "".join(rng.choice("ACGT") for _ in range(20)),
            "left_tm": round(rng.uniform(55, 65), 2),
            "right_tm": round(rng.uniform(55, 65), 2),
            "left_gc": round(rng.uniform(35, 65), 2),
            "right_gc": round(rng.uniform(35, 65), 2),
            "product_size": rng.randrange(80, 500),
            "penalty": round(rng.uniform(0, 5), 3),
            "quality": "ok",
            "left_genomic_start": rng.randrange(0, 100000),
            "left_genomic_end": 0, "right_genomic_start": 0, "right_genomic_end": 0,
            "product_sequence": "".join(rng.choice("ACGT") for _ in range(rng.randrange(80, 500))),
            "template_sequence": "", "left_strand": "+", "right_strand": "-",
            "genome_seqid": "chr1", "coordinate_system": "0-based-half-open",
            "template_id": f"t{i}", "template_name": "=formula-name" if i < 10 else (f"-neg-{i}" if i < 20 else f"sample-{i}"),
            "left_length": 20, "right_length": 20,
            "internal_seq": "", "internal_start": None, "internal_length": None, "internal_tm": None, "internal_gc": None,
        }
        pair["left_genomic_end"] = pair["left_genomic_start"] + 20
        pair["right_genomic_start"] = pair["left_genomic_end"] + rng.randrange(20, 300)
        pair["right_genomic_end"] = pair["right_genomic_start"] + 20
        out.append(pair)
    return out

def percentile(values, pct):
    s = sorted(values); idx = min(len(s) - 1, max(0, int(round(pct / 100 * (len(s) - 1)))))
    return s[idx]

def cells(blob):
    wb = load_workbook(io.BytesIO(blob), read_only=True)
    ws = wb["Primers"]
    return [[c.value for c in row] for row in ws.iter_rows()]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("before", "after"), required=True)
    ap.add_argument("--trials", type=int, default=9)
    args = ap.parse_args()
    svc = ExportService()
    df = svc.pairs_to_dataframe(pairs())
    times = []
    blob = None
    for _ in range(args.trials):
        t0 = time.perf_counter(); blob = svc.to_xlsx(df); times.append((time.perf_counter() - t0) * 1000)
    wb_cells = cells(blob)
    out = {"mode": args.mode, "trials": args.trials, "file_bytes": len(blob),
           "p50_ms": percentile(times, 50), "p95_ms": percentile(times, 95),
           "rows": len(wb_cells), "cols": len(wb_cells[0]) if wb_cells else 0,
           "first_row": wb_cells[0][:6], "sample_row": wb_cells[500][:6],
           "last_row": wb_cells[-1][:6]}
    before = WORK / "before.xlsx"
    if args.mode == "before":
        before.write_bytes(blob); out["saved_baseline"] = str(before)
    else:
        base_cells = cells(before.read_bytes())
        out["cells_identical_to_baseline"] = base_cells == wb_cells
    (WORK / f"result-{args.mode}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
