import sys, types
from pathlib import Path
SOURCE = Path(__file__).with_name("fasta_stream_baseline.py")
def load_old_module():
    name = "primer3.web.genome._fasta_stream_baseline"
    module = types.ModuleType(name)
    module.__package__ = "primer3.web.genome"
    sys.modules[name] = module
    exec(compile(SOURCE.read_text(encoding="utf-8"), str(SOURCE), "exec"), module.__dict__)
    return module
