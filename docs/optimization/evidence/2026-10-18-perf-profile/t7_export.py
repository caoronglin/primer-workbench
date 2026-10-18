"""Target 7 — CSV / XLSX export of 1,000 primer pairs.

Splits pairs_to_dataframe, the formula-escaping pass and the serializer so
"escaping is not dominant" is a measurement rather than an assumption.

Run:  .venv/bin/python .tool-tmp/perf-profile/t7_export.py
"""
from __future__ import annotations

import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t7" / "data")

from primer3.web.services import export_service as ES  # noqa: E402
from primer3.web.services.export_service import ExportService  # noqa: E402

PAIRS = 1000
REPEATS = 10


def make_pairs(seed: int = C.SEED, count: int = PAIRS) -> list[dict]:
    rng = random.Random(seed)

    def seq(n: int) -> str:
        return "".join(rng.choices("ACGT", k=n))

    pairs = []
    for i in range(count):
        product = seq(rng.randrange(300, 900))
        start = rng.randrange(0, 2000)
        pairs.append({
            "pair_id": f"pair_{i:06d}", "left_seq": seq(20), "right_seq": seq(20),
            "left_start": start, "left_end": start + 20, "left_length": 20,
            "right_start": start + 200, "right_end": start + 220, "right_length": 20,
            "product_size": len(product), "product_sequence": product,
            "left_strand": "+", "right_strand": "-", "genome_seqid": "chr1",
            "coordinate_system": "template", "template_id": "t1", "template_name": "Perf 2kb",
            "left_tm": 59.5, "right_tm": 60.1, "left_gc": 50.0, "right_gc": 48.5,
            "pair_penalty": 0.12, "rank": i, "quality": 0.99, "quality_score": 0.99,
            "primer3_score": 0.01, "validation_score": 1.0, "validation_status": "pass",
            "tm_diff": 0.6, "tm_diff_risk": "ok", "compl_any": 0.0, "compl_end": 0.0,
            "left_hairpin_dg": -3.1, "right_hairpin_dg": -2.4,
            "left_homodimer_dg": -5.2, "right_homodimer_dg": -4.8, "heterodimer_dg": -3.0,
        })
    # A handful of formula-injection-looking values, as a real payload would carry.
    for i, pair in enumerate(pairs[:20]):
        pair["template_name"] = "=SUM(A1:A9)" if i % 2 == 0 else "+1234"
    return pairs


def timed(fn, repeats: int) -> dict:
    wall, cpu = [], []
    for _ in range(repeats):
        t0, c0 = time.perf_counter(), time.process_time()
        out = fn()
        wall.append((time.perf_counter() - t0) * 1000)
        cpu.append((time.process_time() - c0) * 1000)
    return {"wall_ms": C.summarize(wall), "cpu_ms": C.summarize(cpu), "output": out}


def main() -> None:
    service = ExportService()
    pairs = make_pairs()

    frame = timed(lambda: service.pairs_to_dataframe(pairs, template_sequence="ACGT" * 500), REPEATS)
    df = frame.pop("output")
    escape = timed(lambda: ES._escape_spreadsheet_frame(df), REPEATS)
    escaped_df = escape.pop("output")
    csv = timed(lambda: service.to_csv(df), REPEATS)
    csv_bytes = csv.pop("output")
    tsv = timed(lambda: service.to_tsv(df), REPEATS)
    tsv_bytes = tsv.pop("output")
    xlsx = timed(lambda: service.to_xlsx(df), REPEATS)
    xlsx_bytes = xlsx.pop("output")
    xlsx_warm = timed(lambda: service.to_xlsx(df), 3)
    xlsx_warm.pop("output")
    direct_csv = timed(lambda: df.to_csv(index=False).encode("utf-8"), REPEATS)
    direct_csv.pop("output")

    C.save("t7_export", {
        "target": "7_export_csv_xlsx", "synthetic": True,
        "dataset": {"generator": "random.Random(20261018)", "pairs": PAIRS,
                    "note": "20 of 1000 pairs carry '=' / '+' leading template names to exercise escaping"},
        "rows": int(df.shape[0]), "columns": int(df.shape[1]),
        "pairs_to_dataframe": frame,
        "escape_spreadsheet_frame": escape,
        "to_csv_total": csv,
        "to_csv_bytes": len(csv_bytes),
        "to_tsv_total": tsv,
        "to_tsv_bytes": len(tsv_bytes),
        "to_xlsx_total": xlsx,
        "to_xlsx_bytes": len(xlsx_bytes),
        "to_xlsx_repeat": xlsx_warm,
        "pandas_to_csv_no_escaping_baseline": direct_csv,
        "escaping_share_of_csv_pct_p50": round(
            100 * escape["wall_ms"]["p50"] / csv["wall_ms"]["p50"], 1),
        "xlsx_bytes": len(xlsx_bytes),
        "escaped_frame_equals_input_shape": escaped_df.shape == df.shape,
    })
    print(f"rows={df.shape[0]} cols={df.shape[1]} csv={len(csv_bytes)} B "
          f"({csv['wall_ms']['p50']} ms) xlsx={len(xlsx_bytes)} B ({xlsx['wall_ms']['p50']} ms) "
          f"escape={escape['wall_ms']['p50']} ms")


if __name__ == "__main__":
    main()
