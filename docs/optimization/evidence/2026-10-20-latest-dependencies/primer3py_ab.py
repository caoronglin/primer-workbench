"""A/B regression probe for the vendored primer3-py update.

The probe is intentionally deterministic: every input is a literal, and every
float is rounded before it is serialised, so two runs on the same machine are
comparable byte for byte.  It is used twice: once against the pre-update
(vendored 2.3.0 + local patches) build, once against the post-update build.
The diff between the two JSON documents is the regression record.

Usage:
    .venv/bin/python docs/optimization/evidence/2026-10-20-latest-dependencies/primer3py_ab.py out.json
"""

from __future__ import annotations

import json
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor

import primer3

TEMPLATE = (
    "GGCTAGCTAGCTAGCTAGCATCGATCGATCGATCGTAGCTAGCTAGCATCGATCGATCGATCG"
    "ATCGTAGCTAGCATCGATCGATCGATCGTAGCTAGCATCGATCGATCGTAGCTAGCTAGCTA"
    "GCTAGCATCGATCGATCGATCGTAGCTAGCTAGCATCGATCGATCGATCGATCGTAGCTAGC"
)
THERMO_SEQS = [
    "ACGTACGTACGTACGTACGT",
    "GCGCGCGCGCGCGCGCGCGC",
    "ATTTATTTATTTATTTATTT",
    "GATTACAGATTACAGATTAC",
]
SHORT_SEQ = "ACGTAC"  # shorter than the oligotm lookup-table stride
# Primers taken from the template itself, so the engine never rejects them
# with "Specified left primer not in sequence".
LEFT_PRIMER = TEMPLATE[20:40]
RIGHT_PRIMER = TEMPLATE[180:200]


def _round(value):
    if isinstance(value, float):
        return round(value, 9)
    if isinstance(value, dict):
        return {str(k): _round(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_round(v) for v in value]
    if hasattr(value, "_asdict"):
        return {str(k): _round(v) for k, v in sorted(value._asdict().items(), key=lambda kv: str(kv[0]))}
    if hasattr(value, "__dict__"):
        return {
            str(k): _round(v)
            for k, v in sorted(vars(value).items(), key=lambda kv: str(kv[0]))
            if not str(k).startswith("_")
        }
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    return repr(value)


def _design(seq_args, global_args):
    return _round(primer3.bindings.design_primers(dict(seq_args), dict(global_args)))


def probe_design() -> dict:
    seq_args = {
        "SEQUENCE_ID": "ab_probe",
        "SEQUENCE_TEMPLATE": TEMPLATE,
    }
    global_args = {
        "PRIMER_TASK": "pick_pcr_primers",
        "PRIMER_NUM_RETURN": 3,
        "PRIMER_MIN_SIZE": 18,
        "PRIMER_OPT_SIZE": 20,
        "PRIMER_MAX_SIZE": 24,
        "PRIMER_MIN_TM": 57.0,
        "PRIMER_OPT_TM": 60.0,
        "PRIMER_MAX_TM": 63.0,
        "PRIMER_MIN_GC": 40.0,
        "PRIMER_MAX_GC": 60.0,
        "PRIMER_PRODUCT_SIZE_RANGE": [[100, 200]],
        "PRIMER_EXPLAIN_FLAG": 1,
        "PRIMER_SALT_MONOVALENT": 50.0,
        "PRIMER_DNA_CONC": 50.0,
    }
    out = {"pick_pcr_primers": _design(seq_args, global_args)}

    generic = dict(global_args)
    generic["PRIMER_TASK"] = "generic"
    generic["PRIMER_PICK_LEFT_PRIMER"] = 1
    generic["PRIMER_PICK_RIGHT_PRIMER"] = 1
    generic["PRIMER_PICK_INTERNAL_OLIGO"] = 1
    generic["SEQUENCE_PRIMER"] = LEFT_PRIMER
    out["generic"] = _design(seq_args, generic)

    check_args = dict(global_args)
    check_args["PRIMER_TASK"] = "check_primers"
    check_args["SEQUENCE_PRIMER"] = LEFT_PRIMER
    out["check_primers"] = _design(seq_args, check_args)

    forced = dict(global_args)
    forced["PRIMER_PICK_LEFT_PRIMER"] = 1
    forced["PRIMER_PICK_RIGHT_PRIMER"] = 1
    forced["PRIMER_PICK_INTERNAL_OLIGO"] = 0
    forced["SEQUENCE_LEFT_PRIMER"] = LEFT_PRIMER
    forced["SEQUENCE_RIGHT_PRIMER"] = RIGHT_PRIMER
    out["forced_pair"] = _design(seq_args, forced)
    return out


def probe_thermo() -> dict:
    out = {}
    for seq in THERMO_SEQS:
        key = seq
        out[key] = {
            "tm": _round(primer3.calc_tm(seq)),
            "hairpin": _round(primer3.calc_hairpin(seq, output_structure=True)),
            "homodimer": _round(primer3.calc_homodimer(seq, output_structure=True)),
            "heterodimer": _round(primer3.calc_heterodimer(seq, THERMO_SEQS[1], output_structure=True)),
            "end_stability": _round(primer3.calc_end_stability(seq, THERMO_SEQS[2])),
        }
    return out


def probe_short_oligo() -> dict:
    """Short oligos walk past the oligotm lookup table stride."""
    try:
        return {"tm": _round(primer3.calc_tm(SHORT_SEQ))}
    except Exception as exc:  # noqa: BLE001 - the record must survive any engine error
        return {"error": f"{type(exc).__name__}: {exc}"}


def probe_non_ascii() -> dict:
    """Upstream 2.3.1 fixed an out-of-bounds lookup for non-ASCII input."""
    try:
        return {"tm": _round(primer3.calc_tm("ACGTACGTÄCGTACGT"))}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}


def probe_empty_seq_args() -> dict:
    """Upstream 2.3.1 rejects an empty seq_args instead of dereferencing NULL."""
    try:
        primer3.bindings.design_primers({}, {"PRIMER_TASK": "generic"})
    except Exception as exc:  # noqa: BLE001
        return {"raised": f"{type(exc).__name__}: {exc}"}
    return {"raised": None}


def probe_thread_safety() -> dict:
    """The local patch serialises the process-global thermo state.

    The same design must return the same payload whether it ran alone or
    concurrently with other designs and thermo calls.
    """
    seq_args = {
        "SEQUENCE_ID": "ab_probe_threaded",
        "SEQUENCE_TEMPLATE": TEMPLATE,
    }
    global_args = {
        "PRIMER_TASK": "check_primers",
        "PRIMER_NUM_RETURN": 2,
        "PRIMER_PRODUCT_SIZE_RANGE": [[100, 200]],
        "SEQUENCE_PRIMER": LEFT_PRIMER,
    }
    serial = _design(seq_args, global_args)

    def one(_index: int) -> dict:
        payload = _design(seq_args, global_args)
        for seq in THERMO_SEQS:
            primer3.calc_tm(seq)
            primer3.calc_hairpin(seq)
        return payload

    with ThreadPoolExecutor(max_workers=4) as pool:
        concurrent = list(pool.map(one, range(8)))

    return {
        "matches_serial": all(payload == serial for payload in concurrent),
        "payload": serial,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: primer3py_ab.py OUT.json", file=sys.stderr)
        return 2
    record: dict = {
        "primer3_version": getattr(primer3, "__version__", "unknown"),
        "python": sys.version.split()[0],
    }
    for name, probe in (
        ("design", probe_design),
        ("thermo", probe_thermo),
        ("short_oligo", probe_short_oligo),
        ("non_ascii", probe_non_ascii),
        ("empty_seq_args", probe_empty_seq_args),
        ("thread_safety", probe_thread_safety),
    ):
        try:
            record[name] = probe()
        except Exception as exc:  # noqa: BLE001 - the record must survive any engine error
            record[name] = {"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()[-800:]}
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(f"wrote {sys.argv[1]} (primer3 {record['primer3_version']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
