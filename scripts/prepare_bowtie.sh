#!/usr/bin/env bash
# Provision the pinned Bowtie 1.3.1 toolchain used by the B1 real-engine gate.
#
# The B1 benchmark baseline requires the CI engine to be *configured* — an
# explicitly resolved, version-pinned binary pair — rather than whatever the
# distribution happens to ship. GitHub Actions satisfies this with a pinned
# bioconda environment; on CNB we install the same upstream release into a
# fixed prefix and export PRIMER_BOWTIE_BIN / PRIMER_BOWTIE_BUILD.
#
# The official Linux bundle ships `bowtie` and `bowtie-build` as Python
# wrappers that exec `bowtie-align-{s,l}` / `bowtie-build-{s,l}` found next to
# the wrapper itself, so the whole dispatch set must stay in one directory.
#
# Usage (CI, single shell session):
#   eval "$(bash scripts/prepare_bowtie.sh --print-env)"
# The --print-env form is required because the pipeline shell may be dash,
# which lacks `source`, and because `bash -c '. script'` would isolate the
# exported variables in a subshell.
set -euo pipefail

BOWTIE_VERSION="${BOWTIE_VERSION:-1.3.1}"
BOWTIE_PREFIX="${BOWTIE_PREFIX:-/opt/bowtie1}"
BOWTIE_ARCH="${BOWTIE_ARCH:-linux-x86_64}"
BOWTIE_SRC_URL="${BOWTIE_SRC_URL:-https://github.com/BenLangmead/bowtie/releases/download/v${BOWTIE_VERSION}/bowtie-${BOWTIE_VERSION}-${BOWTIE_ARCH}.zip}"

log() { printf '==> %s\n' "$*" >&2; }

bin_dir="$BOWTIE_PREFIX/bin"
binary="$bin_dir/bowtie"
builder="$bin_dir/bowtie-build"

# Every binary the wrappers may dispatch to. Copied together so `bowtie` can
# resolve its sibling executables without relying on PATH.
BOWTIE_BINARIES=(
  bowtie bowtie-build
  bowtie-align-s bowtie-align-l
  bowtie-build-s bowtie-build-l
  bowtie-inspect bowtie-inspect-s bowtie-inspect-l
)

install_bowtie() {
  log "Installing pinned Bowtie ${BOWTIE_VERSION} (${BOWTIE_ARCH}) into ${BOWTIE_PREFIX}"
  local tmp
  tmp="$(mktemp -d)"
  # shellcheck disable=SC2064
  trap "rm -rf '$tmp'" RETURN

  local archive="$tmp/bowtie.zip"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 3 --retry-delay 2 -o "$archive" "$BOWTIE_SRC_URL"
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O "$archive" "$BOWTIE_SRC_URL"
  else
    echo "ERROR: curl or wget is required to fetch Bowtie ${BOWTIE_VERSION}" >&2
    return 1
  fi

  python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$archive" "$tmp/extract"

  local src
  src="$(find "$tmp/extract" -maxdepth 2 -type d -name "bowtie-*" -print -quit)"
  [[ -n "$src" ]] || { echo "ERROR: unexpected Bowtie archive layout" >&2; return 1; }

  # The zip keeps no executable bits, so restore them explicitly after copying.
  mkdir -p "$bin_dir"
  local name copied=0
  for name in "${BOWTIE_BINARIES[@]}"; do
    if [[ -f "$src/$name" ]]; then
      cp "$src/$name" "$bin_dir/$name"
      chmod 0755 "$bin_dir/$name"
      copied=$((copied + 1))
    fi
  done
  [[ "$copied" -ge 4 ]] || { echo "ERROR: incomplete Bowtie bundle in $src" >&2; return 1; }
  [[ -x "$binary" && -x "$builder" ]] || { echo "ERROR: bowtie/bowtie-build missing after install" >&2; return 1; }
}

if [[ ! -x "$binary" || ! -x "$builder" ]]; then
  install_bowtie
fi

if ! "$binary" --version 2>&1 | grep -Fq "$BOWTIE_VERSION"; then
  echo "ERROR: Bowtie at $binary is not version ${BOWTIE_VERSION}" >&2
  "$binary" --version >&2 2>&1 || true
  exit 1
fi
if ! "$builder" --version 2>&1 | grep -Fq "$BOWTIE_VERSION"; then
  echo "ERROR: bowtie-build at $builder is not version ${BOWTIE_VERSION}" >&2
  exit 1
fi

if [[ "${1:-}" == "--print-env" ]]; then
  printf 'export PRIMER_BOWTIE_BIN=%q\n' "$binary"
  printf 'export PRIMER_BOWTIE_BUILD=%q\n' "$builder"
else
  export PRIMER_BOWTIE_BIN="$binary"
  export PRIMER_BOWTIE_BUILD="$builder"
fi
log "Bowtie ${BOWTIE_VERSION} ready: $binary"
