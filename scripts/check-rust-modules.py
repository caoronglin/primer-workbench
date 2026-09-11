#!/usr/bin/env python3
"""Fail when a Rust module file is not declared in its crate's `lib.rs`.

`primer-core` carried ~1900 lines of implementation and 29 unit tests in
`fasta.rs`, `kmer.rs`, `orf.rs` and `seq.rs` that were never part of the build,
because `lib.rs` never declared them. Everything still compiled, so nothing
caught it. This check makes that state impossible.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Files that are part of the crate but are not standalone modules.
NON_MODULE_FILES = {"lib.rs", "main.rs"}

DECL_RE = re.compile(r"^\s*(?:pub\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;", re.MULTILINE)


def check_crate(src_dir: Path) -> list[str]:
    lib = src_dir / "lib.rs"
    entry = lib if lib.is_file() else src_dir / "main.rs"
    if not entry.is_file():
        return []

    declared = set(DECL_RE.findall(entry.read_text(encoding="utf-8")))
    problems: list[str] = []
    for path in sorted(src_dir.rglob("*.rs")):
        relative = path.relative_to(src_dir)
        if path.name in NON_MODULE_FILES:
            continue
        # Files under a directory are declared by their parent module, not by
        # the crate root, so only check top-level module files.
        if len(relative.parts) > 1:
            continue
        if path.stem not in declared:
            problems.append(
                f"{path.relative_to(ROOT)}: not declared in {entry.relative_to(ROOT)} "
                f"(add `pub mod {path.stem};`)"
            )
    return problems


def main() -> int:
    crates = ROOT / "crates"
    if not crates.is_dir():
        print("crates/ not found", file=sys.stderr)
        return 2

    problems: list[str] = []
    for src_dir in sorted(crates.glob("*/src")):
        problems.extend(check_crate(src_dir))

    if problems:
        print("undeclared Rust modules:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    print("rust module declarations OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
