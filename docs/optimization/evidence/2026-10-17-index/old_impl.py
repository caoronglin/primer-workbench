"""Load the HEAD (pre-change) fasta_stream module without touching the worktree.

The source is executed with ``__package__ = "primer3.web.genome"`` so its
relative imports resolve exactly as the real module's do.  This gives the
differential harness the genuine old ``index_fasta`` including its unbounded
``readline`` loop.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

SOURCE = Path(__file__).with_name("old_fasta_stream_src.py")


def load_old_module() -> types.ModuleType:
    name = "primer3.web.genome._old_fasta_stream_for_parity"
    module = types.ModuleType(name)
    module.__package__ = "primer3.web.genome"
    sys.modules[name] = module
    exec(compile(SOURCE.read_text(encoding="utf-8"), str(SOURCE), "exec"), module.__dict__)
    return module
