#!/usr/bin/env bash
# Run the release gates used before committing and tagging a release.
# This script builds the canonical frontend, verifies synced assets, compiles
# native extensions, runs tests, and verifies wheel/sdist contents.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PYTHON_BIN="${PYTHON_BIN:-python3}"
# shellcheck source=scripts/pnpm-env.sh
. "$ROOT/scripts/pnpm-env.sh"
primer_pnpm_env "$ROOT"

ASSET_SNAPSHOT="$(mktemp -d)"
cleanup_release_gate() { rm -rf "$ASSET_SNAPSHOT"; }
trap cleanup_release_gate EXIT
cp -a primer3/web_assets/. "$ASSET_SNAPSHOT/"

VERSION="$($PYTHON_BIN -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
echo "==> Release gate for primer-web $VERSION"

echo "==> Ensuring Python build tooling"
"$PYTHON_BIN" -m pip install --upgrade --quiet --disable-pip-version-check \
  "setuptools>=84.2.0" "wheel>=0.48.0" "build>=1.6.1"

case "$(uname -s):$(uname -m)" in
  Linux:x86_64|Linux:amd64) TOOL_PLATFORM="linux-x86_64" ;;
  Darwin:x86_64) TOOL_PLATFORM="macos-x86_64" ;;
  *) TOOL_PLATFORM="" ;;
esac
if [[ -n "$TOOL_PLATFORM" ]]; then
  echo "==> Preparing bundled BLAST+ tools ($TOOL_PLATFORM)"
  "$PYTHON_BIN" scripts/prepare_tools.py --platform "$TOOL_PLATFORM"
else
  echo "==> Skipping native BLAST+ preparation on $(uname -s)/$(uname -m)"
fi

if [[ ! -x frontend/node_modules/.bin/eslint || ! -x frontend/node_modules/.bin/vite ]]; then
  echo "==> Installing frontend dependencies"
  pnpm --dir frontend install --frozen-lockfile
fi

echo "==> Frontend lint, tests, and build"
pnpm --dir frontend run lint \
  && pnpm --dir frontend run test:run --pool=threads --maxWorkers=1 \
  && pnpm --dir frontend run build
node scripts/check-frontend-budget.mjs
node scripts/sync-web-assets.mjs
diff -rq "$ASSET_SNAPSHOT" primer3/web_assets

echo "==> Native Primer3 build"
make -C primer3/src/libprimer3 clean all
"$PYTHON_BIN" setup.py build_ext --inplace
"$PYTHON_BIN" -c 'import primer3.p3helpers, primer3.thermoanalysis'

echo "==> Static checks (Ruff)"
"$PYTHON_BIN" -m ruff check primer3 tests
"$PYTHON_BIN" scripts/check-version-sync.py

echo "==> Backend tests"
"$PYTHON_BIN" -m pytest tests/ -q

echo "==> Wheel and source distribution"
rm -rf build dist
"$PYTHON_BIN" -m build
WHEEL="$(find dist -maxdepth 1 -name "*.whl" -print -quit)"
SDIST="$(find dist -maxdepth 1 -name "*.tar.gz" -print -quit)"
test -n "$WHEEL" && test -n "$SDIST"
"$PYTHON_BIN" scripts/verify-wheel.py "$WHEEL"
"$PYTHON_BIN" scripts/verify-sdist.py "$SDIST"
git diff --check

echo "==> Release gate passed: $VERSION"
