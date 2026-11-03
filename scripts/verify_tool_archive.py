#!/usr/bin/env python3
"""Verify a pinned external tool archive before it is reused or extracted."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tool_archive import (
    ArchiveIntegrityError,
    load_manifest,
    validate_blast_archive,
    validate_bowtie_archive,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", choices=("bowtie", "blast"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("--platform", choices=("linux-x86_64", "windows-x86_64", "macos-x86_64"))
    args = parser.parse_args()

    manifest = load_manifest()
    if args.tool == "bowtie":
        if args.platform not in (None, "linux-x86_64"):
            parser.error("Bowtie 1.3.1 is configured only for linux-x86_64")
        digest = manifest["bowtie"]["sha256"]
        validate_bowtie_archive(args.archive, digest)
    else:
        if args.platform is None:
            parser.error("BLAST verification requires --platform")
        spec = manifest["blast"]["platforms"][args.platform]
        validate_blast_archive(args.archive, spec["sha256"])

    # A log line, not machine-readable output: `prepare_bowtie.sh --print-env`
    # is consumed by `eval "$(...)"`, so a stray stdout line would be run as a
    # shell command and abort the pipeline with "not found".
    print(f"Verified {args.tool} archive: {args.archive}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ArchiveIntegrityError as exc:
        print(f"Archive verification failed: {exc}", file=sys.stderr)
        sys.exit(1)
