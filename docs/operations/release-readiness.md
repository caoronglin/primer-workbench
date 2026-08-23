# Release readiness — v2.0.0

## Scope

This release supports local, single-user use through the Python CLI, a
loopback-bound Docker Compose service, and the Linux portable artifact built by
GitHub Actions. It does not claim support for public, multi-tenant, clinical,
or diagnostic deployment.

## Required release gate

Run the following from a clean checkout before creating a release tag:

```bash
python -m pip install -e ".[dev]"
python -m pytest tests/ -q
(cd frontend && npm ci && npm run lint && npm run test:run && npm run build)
node scripts/sync-web-assets.mjs
python -m build
python scripts/verify-wheel.py "$(find dist -maxdepth 1 -name '*.whl' -print -quit)"
python scripts/verify-sdist.py "$(find dist -maxdepth 1 -name '*.tar.gz' -print -quit)"
```

For a portable Linux release, build on the oldest supported Linux environment:

```bash
bash scripts/build-portable.sh
```

The GitHub release workflow targets Ubuntu 22.04. A locally built portable
binary inherits the glibc requirement of its build host; do not claim broader
compatibility without testing that target.

## Publish checklist

1. Ensure `main` is clean and all release inputs are committed.
2. Run the release gate above and retain its logs.
3. Create an annotated `v2.0.0` tag (or the next semantic version).
4. Push `main` and the tag. The tag workflow builds, smoke-tests, checksums,
   and attaches the Linux portable artifact to the GitHub Release.
5. Record the artifact SHA-256 from the release assets.

## Operations

- Compose defaults to a loopback-only host mapping. Keep it that way unless an
  authenticated TLS reverse proxy is in place.
- Back up the Docker volume or `PRIMER_DATA_DIR` before upgrades. There is no
  automatic migration/rollback facility in v2.0.0.
- `/api/v1/health` is liveness; `/api/v1/ready` is the container readiness
  probe. Monitor both plus process/container restart counts in the surrounding
  platform.
