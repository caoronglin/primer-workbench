# Bundled bioinformatics tools

This directory is the single project-local home for third-party command-line
tools used by Primer3 Workbench. It is intentionally split by tool so the
Python services, PyInstaller bundle, Docker image, and portable releases use the
same layout:

```text
bin/
├── blast/       # NCBI BLAST+ archives or staged blastn/makeblastdb
├── bowtie/      # optional Bowtie 1 + bowtie-build
├── samtools/    # optional samtools/HTSlib faidx
└── seqkit/      # optional SeqKit faidx fallback
```

Large archives and platform binaries are not committed to Git.

- `scripts/prepare_tools.py` downloads and validates the matching NCBI
  BLAST+ archive into `bin/blast/` during release builds.
- CI keeps the downloaded archives in an Actions cache and packages only the
  host-platform archive.
- Local installations may stage an executable at `bin/<tool>/<platform>/bin/`;
  runtime discovery also accepts `bin/<tool>/` and the legacy
  `env/bowtie/bin/` location.
- The optional FASTA indexers remain opt-in/auto-detected; SeqKit is not an
  aligner and must not be used as a BLAST or Bowtie replacement.

The archive URL, version, and required executable names are recorded in
`tools-manifest.json`. Do not put API keys or private download URLs in this
directory.
