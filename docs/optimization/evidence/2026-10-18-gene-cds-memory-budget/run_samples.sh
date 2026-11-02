#!/usr/bin/env bash
# Collect one bench sample per process into raw_samples.jsonl.
# Usage: run_samples.sh <output-jsonl>
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCH="$HERE/bench_gene_cds.py"
ROOT="$(cd "$HERE/../../../.." && pwd)"
PY="$ROOT/.venv/bin/python"
OUT="${1:-$HERE/raw_samples.jsonl}"
: > "$OUT"

for gene in Zm00001eb000010 Zm00001eb100000 Zm00001eb300000; do
  for mode in single-pass two-pass; do
    for run in 1 2 3; do
      "$PY" "$BENCH" --mode "$mode" --gene "$gene" >> "$OUT" || echo "FAILED $mode $gene run$run" >&2
    done
  done
done

"$PY" "$BENCH" --mode default >> "$OUT" || echo "FAILED default" >&2
wc -l "$OUT"
