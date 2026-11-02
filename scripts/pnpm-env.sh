#!/usr/bin/env bash
# Shared pnpm environment for every effective entry point in this repository.
#
# pnpm is the only supported JavaScript package manager here (see
# frontend/package.json `packageManager`), and the lock file is
# frontend/pnpm-lock.yaml.
#
# pnpm 12 already keeps its content-addressable store inside the checkout
# (<repo>/.pnpm-store) whenever the user-level store cannot be hard-linked
# from, so no store override is needed. It does take its cross-process
# operation locks from $XDG_RUNTIME_DIR, and on hosts where that directory is
# read-only — the restricted sandboxes this repository is built in — every
# install fails with ERR_PNPM_STORE_DIR_OPEN_OPERATION_LOCK.
# When the inherited runtime directory is missing or unwritable, it is
# redirected into the checkout instead.
#
# The writability probe must be a real write: `test -w` only inspects the
# permission bits, and a read-only mount (a tmpfs mounted `ro`, which is how
# /run/user/<uid> is mounted in the restricted sandboxes) still reports as
# writable. Probing with a write is what actually detects that condition.
#
# Usage:  . "$(dirname "$0")/pnpm-env.sh"   # then call primer_pnpm_env <repo-root>

primer_pnpm_env() {
  local root="$1"

  if [ -z "${XDG_RUNTIME_DIR:-}" ]; then
    export XDG_RUNTIME_DIR="$root/.tool-tmp/xdg-runtime"
    mkdir -p "$XDG_RUNTIME_DIR"
  elif ! ( : > "$XDG_RUNTIME_DIR/.primer-pnpm-write-probe" ) 2>/dev/null; then
    # The inherited runtime directory exists but cannot be written to.
    export XDG_RUNTIME_DIR="$root/.tool-tmp/xdg-runtime"
    mkdir -p "$XDG_RUNTIME_DIR"
  else
    rm -f "$XDG_RUNTIME_DIR/.primer-pnpm-write-probe"
  fi

  # Keep the npm-compatible cache inside the checkout as well; it is only used
  # by tooling that still shells out to npm.
  export npm_config_cache="${npm_config_cache:-${NPM_CONFIG_CACHE:-$root/.npm-cache}}"
  mkdir -p "$npm_config_cache"
}
