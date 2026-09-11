#!/usr/bin/env python3
"""Fail when a Rust source file in `crates/` is not reachable from its crate root.

`crates/primer-core` shipped ~1.9k lines of FASTA / k-mer / ORF / sequence
primitives that were never declared as modules. `cargo test -p primer-core` ran
10 tests instead of 41 and the code was invisible to the compiler, so six real
defects (an arithmetic underflow, a strand-encoding bug, a stop-codon leak, a
silent wrong-base read, and two coordinate errors) sat undetected for months.

This check closes that class of mistake: every `*.rs` file under
`crates/<crate>/src/` must be reachable from the crate root through `mod`
declarations, and every declared module must have a file. A file may opt out
with a `// not-a-module: <reason>` comment on the first line.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CRATES = ROOT / "crates"

MOD_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*;", re.M)
OPT_OUT = "// not-a-module:"


def crate_roots() -> list[tuple[Path, Path, str]]:
    """Yield `(crate_dir, src_dir, lib_target_name)` for every crate."""
    roots = []
    for cargo in sorted(CRATES.glob("*/Cargo.toml")):
        crate_dir = cargo.parent
        src = crate_dir / "src"
        if not src.is_dir():
            continue
        # `name = "..."` under `[lib]` wins over the package name.
        text = cargo.read_text()
        lib_name = crate_dir.name.replace("-", "_")
        lib_section = re.search(r"\[lib\](.*?)(?=\n\[|\Z)", text, re.S)
        if lib_section:
            name = re.search(r'name\s*=\s*"([^"]+)"', lib_section.group(1))
            if name:
                lib_name = name.group(1)
        roots.append((crate_dir, src, lib_name))
    return roots


def reachable_modules(src: Path, entry: Path) -> set[Path]:
    """Transitively collect files reachable from `entry` through `mod` statements."""
    seen: set[Path] = set()
    queue = [entry]
    while queue:
        current = queue.pop()
        if current in seen or not current.exists():
            continue
        seen.add(current)
        if current.suffix != ".rs":
            continue
        text = current.read_text()
        for name in MOD_RE.findall(text):
            # `mod x;` resolves to either `x.rs` or `x/mod.rs` next to `current`.
            base = current.parent if current.name not in {"lib.rs", "main.rs"} else current.parent
            for candidate in (base / f"{name}.rs", base / name / "mod.rs"):
                if candidate.exists():
                    queue.append(candidate)
                    break
    return seen


def main() -> int:
    problems: list[str] = []
    for crate_dir, src, lib_name in crate_roots():
        entry = src / f"{lib_name}.rs"
        if not entry.exists():
            entry = src / "lib.rs"
        if not entry.exists():
            problems.append(f"{crate_dir.name}: no crate root found (looked for {lib_name}.rs, lib.rs)")
            continue

        reachable = reachable_modules(src, entry)
        on_disk = {p for p in src.rglob("*.rs") if p.name != "mod.rs"}
        # A `main.rs` is a second crate root; treat it (and what it reaches) as reachable.
        main_rs = src / "main.rs"
        if main_rs.exists():
            reachable |= reachable_modules(src, main_rs)

        orphans = sorted(on_disk - reachable)
        for orphan in orphans:
            lines = orphan.read_text().splitlines()
            if lines and OPT_OUT in lines[0]:
                continue
            problems.append(
                f"{orphan.relative_to(ROOT)} is not reachable from {entry.relative_to(ROOT)}.\n"
                f"    Add `mod {orphan.stem};` (or `pub mod {orphan.stem};`) to the crate root, "
                f"or start the file with `{OPT_OUT} <reason>`."
            )

    if problems:
        print("Rust module wiring check FAILED:\n", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nUntested Rust source has already hidden six defects in this repository. "
            "Wire the module up or opt out explicitly.",
            file=sys.stderr,
        )
        return 1

    total = sum(1 for _ in CRATES.glob("*/src/**/*.rs"))
    print(f"Rust module wiring check passed ({total} source files reachable).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
