"""Export local candidate snapshots; never overwrite a reviewed lock file."""

import argparse
import hashlib
import itertools
import json
from importlib.metadata import version

from Bio.Data import CodonTable
from dnachisel import CodonOptimize

parser = argparse.ArgumentParser()
parser.add_argument("output", help="New candidate JSON path; existing files are protected")
args = parser.parse_args()
data = {"source_versions": {name: version(name) for name in ("dnachisel", "biopython")}, "usage": {}, "genetic": {}}
for species in ("e_coli", "s_cerevisiae"):
    raw = CodonOptimize(species=species).codon_usage_table
    table = {aa: dict(sorted(codons.items())) for aa, codons in sorted(raw.items()) if len(aa) == 1}
    data["usage"][species] = {"table": table, "sha256": hashlib.sha256(repr(table).encode()).hexdigest()}
code = CodonTable.unambiguous_dna_by_id[2]
codons = {"".join(bases): code.forward_table.get("".join(bases), "*") for bases in itertools.product("ACGT", repeat=3)}
data["genetic"]["2"] = {
    "name": code.names[0],
    "codons": codons,
    "sha256": hashlib.sha256(json.dumps(codons, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
    "start_codons": sorted(code.start_codons),
    "stop_codons": sorted(code.stop_codons),
}
with open(args.output, "x", encoding="utf-8") as output:
    json.dump(data, output, indent=2, sort_keys=True)
    output.write("\n")
print(
    json.dumps(
        {
            "usage": {key: value["sha256"] for key, value in data["usage"].items()},
            "genetic_2": data["genetic"]["2"]["sha256"],
        },
        indent=2,
    )
)
