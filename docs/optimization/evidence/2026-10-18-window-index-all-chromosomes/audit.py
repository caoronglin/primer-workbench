#!/usr/bin/env python
"""Window-index vs forced-full-partition randomized audit on real B73 v5.

Extends the round-43 single-chromosome audit
(``../2026-10-18-window-index-random-audit/audit.py``) to **every** sequence in
the real B73 v5 upload, on both annotation tracks (``reference`` and ``repeat``).

Method (unchanged in spirit from round 43, now applied per chromosome):

* window-index path  — ``GenomeService._load_feature_window`` untouched;
* full-partition path — ``svc._load_feature_window = lambda *a, **k: None`` so
  ``_iter_annotation_features`` always falls back to
  ``_load_feature_file`` -> ``_load_partitioned_features`` (whole partition).

For each window both paths are compared on ``total`` and on the first page's
``feature_id`` order (``page=1``, ``page_size=50``, ``include_ancestors=True``).

Read-only dataset
-----------------
The real upload directory is never written. Window indexes are a *derived*
cache that ``_load_feature_window`` publishes into
``<store>/window_index/`` on first use, so this script runs against a symlink
overlay of the upload tree whose only real directories are the two
``window_index/`` folders. Every partition file, the manifests, the FASTA and
``fasta_index.json`` are symlinks to the real bytes (same inodes, same
``stat()`` results), so both code paths see the real data. The overlay also
gets its own empty ``.annotation-write.lock`` so no flock touches the real one.

Usage
-----
    env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy \\
        -u HTTPS_PROXY -u https_proxy OPENBLAS_NUM_THREADS=1 \\
        .venv/bin/python audit.py [--tracks reference,repeat] [--max-seqids N]
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import random
import resource
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))

GID = '52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11'
REAL_UPLOADS = REPO / 'primer-data/uploads'
REAL_GENOME_DIR = REAL_UPLOADS / GID[:2] / GID
DEFAULT_OVERLAY = Path(os.environ.get(
    'PRIMER_AUDIT_OVERLAY',
    # Inside the workspace so it survives between runs; covered by the
    # ``primer-data*/`` rule in .gitignore, so it never shows up in git status.
    REPO / 'primer-data-audit-overlay',
))
HERE = Path(__file__).resolve().parent

RETRYABLE = ("can't start new thread", 'resource temporarily unavailable')
PAGE_SIZE = 50
GIB = 1024 ** 3


# ----------------------------------------------------------------------
# Read-only overlay
# ----------------------------------------------------------------------
def build_overlay(root: Path) -> dict:
    """Materialize a symlink mirror of the real upload tree under ``root``."""
    target = root / GID[:2] / GID
    target.mkdir(parents=True, exist_ok=True)
    linked = 0
    copied_lock = False
    for entry in sorted(REAL_GENOME_DIR.iterdir()):
        dest = target / entry.name
        if entry.is_dir() and entry.name.endswith('_features_by_seqid'):
            dest.mkdir(exist_ok=True)
            for item in sorted(entry.iterdir()):
                if item.name == 'window_index':
                    continue
                link = dest / item.name
                if not link.exists() and not link.is_symlink():
                    link.symlink_to(item)
                    linked += 1
            # Real directory: derived window indexes are published here.
            widx = dest / 'window_index'
            widx.mkdir(exist_ok=True)
            real_widx = entry / 'window_index'
            if real_widx.is_dir():
                for item in sorted(real_widx.iterdir()):
                    link = widx / item.name
                    if not link.exists() and not link.is_symlink():
                        link.symlink_to(item)
                        linked += 1
        elif entry.name == '.annotation-write.lock':
            # Private lock file: flock on the real one is never needed.
            if not dest.exists():
                dest.touch()
            copied_lock = True
        else:
            if not dest.exists() and not dest.is_symlink():
                dest.symlink_to(entry)
                linked += 1
    return {'overlay_root': str(root), 'symlinks': linked, 'private_lock': copied_lock}


def manifest_counts(genome_dir: Path, kind: str) -> dict:
    path = genome_dir / f'{kind}_features_by_seqid' / 'manifest.json'
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    return {seqid: int(entry.get('count', 0)) for seqid, entry in (data.get('seqids') or {}).items()}


# ----------------------------------------------------------------------
# Windows
# ----------------------------------------------------------------------
def build_windows(length: int, rng: random.Random, random_windows: int) -> list[tuple[int, int]]:
    """Boundary windows first, then seeded random windows; order-preserving dedupe."""
    windows: list[tuple[int, int]] = [
        (1, 1),                                   # single base at the very start
        (max(1, length - 4999), length),          # 5 kb tail window
        (length, length),                         # single base at the very end
    ]
    spans = (1, 2, 50, 500, 2000, 10000, 100000)
    for _ in range(random_windows):
        start = rng.randint(1, max(1, length - 2000))
        windows.append((start, min(length, start + rng.choice(spans))))
    seen: set[tuple[int, int]] = set()
    unique: list[tuple[int, int]] = []
    for window in windows:
        if window[0] < 1 or window[1] < window[0] or window not in seen:
            seen.add(window)
            unique.append(window)
    return unique


def run_query(svc, seqid: str, start: int, end: int, track: str, full: bool):
    original = svc._load_feature_window
    if full:
        svc._load_feature_window = lambda *a, **k: None
    try:
        t0 = time.perf_counter()
        page = svc.get_features(
            GID, seqid=seqid, region_start=start, region_end=end,
            page=1, page_size=PAGE_SIZE, annotation_track=track,
            include_ancestors=True,
        )
        return page, (time.perf_counter() - t0) * 1000.0
    finally:
        svc._load_feature_window = original


def compare(fast: dict, full: dict) -> dict:
    fast_ids = [item['feature_id'] for item in fast['items']]
    full_ids = [item['feature_id'] for item in full['items']]
    same_total = fast['total'] == full['total']
    same_order = fast_ids == full_ids
    if same_total and same_order:
        verdict = 'same'
    elif same_total:
        verdict = 'order_only'
    elif sorted(fast_ids) == sorted(full_ids):
        verdict = 'count_only'
    else:
        verdict = 'content'
    return {
        'verdict': verdict,
        'fast_total': fast['total'],
        'full_total': full['total'],
        'fast_page_len': len(fast_ids),
        'full_page_len': len(full_ids),
        'fast_ancestors': (fast.get('annotation_context') or {}).get('ancestors_included'),
        'full_ancestors': (full.get('annotation_context') or {}).get('ancestors_included'),
    }


def rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def current_rss_mb() -> float:
    try:
        with open('/proc/self/statm', encoding='utf-8') as handle:
            pages = int(handle.read().split()[1])
        return pages * os.sysconf('SC_PAGE_SIZE') / (1024.0 * 1024.0)
    except (OSError, ValueError, IndexError):  # pragma: no cover
        return float('nan')


def clear_caches(svc) -> None:
    svc._feature_cache.clear()
    getattr(svc, '_feature_cache_versions', {}).clear()
    getattr(svc, '_feature_cache_bytes', {}).clear()
    idx_cache = getattr(svc, '_window_index_cache', None)
    if idx_cache is not None:
        idx_cache.clear()
        svc._window_index_cache_bytes = 0
    gc.collect()


def audit_seqid(svc, seqid: str, track: str, windows):
    """Run every window through both paths and classify each comparison."""
    rows = []
    for start, end in windows:
        fast, fast_ms = run_query(svc, seqid, start, end, track, full=False)
        full, full_ms = run_query(svc, seqid, start, end, track, full=True)
        row = compare(fast, full)
        row.update({
            'window': [start, end],
            'fast_ms': round(fast_ms, 2),
            'full_ms': round(full_ms, 2),
            'ancestors_same': row['fast_ancestors'] == row['full_ancestors'],
        })
        rows.append(row)
    return rows


def verify_path_distinctness(svc, samples: list[dict]) -> dict:
    """Prove the two compared arms really are different code paths.

    Without this, "0 mismatches" could be vacuous: if ``_load_feature_window``
    silently returned ``None`` the "fast" arm would just *be* the full-partition
    arm. For each sample the byte-offset reader is traced:

    * window arm — ``_load_feature_window`` must be called, must return a
      non-``None`` window read, and ``read_window_features`` must run;
    * full arm — ``_load_feature_window`` must be bypassed entirely, so
      ``read_window_features`` must never run.
    """
    module = sys.modules['primer3.web.services.genome_service']
    original_reader = module.read_window_features
    original_window = svc._load_feature_window
    reads = {'window_reads': 0}
    calls = {'calls': 0, 'fallbacks': 0, 'features_returned': 0}
    per_call: list[dict] = []
    # The kind that actually carries features for each track; the other kinds the
    # iterator asks for (bed/cds on the reference track) have no store on disk and
    # are expected to fall back to an empty full-partition read.
    expected_kind = {'reference': 'gff', 'repeat': 'repeat'}

    def traced_reader(*args, **kwargs):
        reads['window_reads'] += 1
        return original_reader(*args, **kwargs)

    def traced_window(*args, **kwargs):
        result = original_window(*args, **kwargs)
        kind = args[1] if len(args) > 1 else kwargs.get('kind')
        calls['calls'] += 1
        if result is None:
            calls['fallbacks'] += 1
        else:
            calls['features_returned'] += len(result)
        per_call.append({'kind': kind, 'none': result is None, 'n': 0 if result is None else len(result)})
        return result

    module.read_window_features = traced_reader
    svc._load_feature_window = traced_window
    checks = []
    try:
        for sample in samples:
            for full in (False, True):
                clear_caches(svc)
                if full:
                    svc._load_feature_window = lambda *a, **k: None
                before = dict(calls)
                before_reads = reads['window_reads']
                before_calls = len(per_call)
                run_query(svc, sample['seqid'], sample['window'][0], sample['window'][1],
                          sample['track'], full=full)
                svc._load_feature_window = traced_window
                window_calls = calls['calls'] - before['calls']
                byte_reads = reads['window_reads'] - before_reads
                kinds = {}
                for record in per_call[before_calls:]:
                    slot = kinds.setdefault(record['kind'], {'calls': 0, 'fallbacks': 0, 'features': 0})
                    slot['calls'] += 1
                    slot['fallbacks'] += 1 if record['none'] else 0
                    slot['features'] += record['n']
                wanted = expected_kind[sample['track']]
                served = (
                    not full
                    and byte_reads > 0
                    and wanted in kinds
                    and kinds[wanted]['calls'] > 0
                    and kinds[wanted]['fallbacks'] == 0
                    and kinds[wanted]['features'] > 0
                )
                checks.append({
                    'track': sample['track'],
                    'seqid': sample['seqid'],
                    'arm': 'full' if full else 'window',
                    'window_load_calls': window_calls,
                    'window_fallbacks': calls['fallbacks'] - before['fallbacks'],
                    'window_features_returned': calls['features_returned'] - before['features_returned'],
                    'byte_offset_reads': byte_reads,
                    'per_kind': kinds,
                    'distinct': full and window_calls == 0 and byte_reads == 0,
                    'served': served,
                })
    finally:
        module.read_window_features = original_reader
        svc._load_feature_window = original_window
        clear_caches(svc)
    return {
        'note': 'window arm must serve a real byte-offset read for the kind that owns '
                'the store (reference=gff, repeat=repeat); full arm must never touch '
                '_load_feature_window or read_window_features',
        'checks': checks,
        'window_arm_all_served': bool(checks) and all(c['served'] for c in checks if c['arm'] == 'window'),
        'full_arm_all_distinct': bool(checks) and all(c['distinct'] for c in checks if c['arm'] == 'full'),
    }


def write_partial(out: Path, track: str, position: int, total: int, rows, mismatches, skipped, errors) -> None:
    """Dump in-progress evidence so an interrupted run is not lost."""
    partial = {
        'partial': True,
        'note': 'in-progress snapshot written every 25 sequences; the authoritative '
                'record is result.json, which is only written when the run finishes',
        'written_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'track': track,
        'progress': f'{position}/{total}',
        'seqids_done': len(rows),
        'queries_done': sum(row['queries'] for row in rows),
        'mismatches_so_far': sum(1 for m in mismatches if m.get('track') == track),
        'peak_rss_mb': round(rss_mb(), 1),
        'mismatches': [m for m in mismatches if m.get('track') == track],
        'skipped': skipped,
        'errors': errors,
        'per_seqid': rows,
    }
    target = out.with_suffix('.partial.json')
    temporary = target.with_suffix('.partial.json.tmp')
    temporary.write_text(json.dumps(partial, indent=2, ensure_ascii=False), encoding='utf-8')
    temporary.replace(target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tracks', default='reference,repeat')
    parser.add_argument('--max-seqids', type=int, default=0, help='limit per track (0 = all)')
    parser.add_argument('--only-seqids', default='', help='comma separated seqid filter')
    parser.add_argument('--random-windows', type=int, default=20)
    parser.add_argument('--overlay', default=str(DEFAULT_OVERLAY))
    parser.add_argument('--out', default=str(HERE / 'result.json'))
    parser.add_argument('--fresh-overlay', action='store_true')
    args = parser.parse_args()
    out = Path(args.out)
    if out.with_suffix('.partial.json').exists():
        out.with_suffix('.partial.json').unlink()

    from primer3.web.repositories.upload_repository import UploadRepository
    from primer3.web.services.genome_service import GenomeService
    from primer3.web.storage.uploads import UploadStorage

    overlay_root = Path(args.overlay)
    if args.fresh_overlay and overlay_root.exists():
        shutil.rmtree(overlay_root)
    overlay = build_overlay(overlay_root)
    overlay_genome_dir = overlay_root / GID[:2] / GID
    print(f'[overlay] {overlay}', flush=True)

    svc = GenomeService(upload_repo=UploadRepository(UploadStorage(overlay_root)))
    svc._feature_cache_max_bytes = GIB

    index, fasta_path = svc._load_index(GID)
    seq_lengths = {seqid: int(entry.length) for seqid, entry in index.entries.items()}
    print(f'[index] {len(seq_lengths)} sequences from {fasta_path.name}', flush=True)

    counts = {
        'reference': manifest_counts(overlay_genome_dir, 'gff'),
        'repeat': manifest_counts(overlay_genome_dir, 'repeat'),
    }
    fingerprint = {}
    for kind in ('gff', 'repeat'):
        path = overlay_genome_dir / f'{kind}_features_by_seqid' / 'manifest.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        fingerprint[kind] = {
            'generation': data.get('generation'),
            'feature_count': data.get('feature_count'),
            'seqids': len(data.get('seqids') or {}),
        }

    only = {s for s in args.only_seqids.split(',') if s}
    wanted_tracks = [t.strip() for t in args.tracks.split(',') if t.strip()]

    result = {
        'audit': 'window-index vs full-partition randomized parity, all real B73 v5 sequences',
        'round': 44,
        'extends': 'docs/optimization/evidence/2026-10-18-window-index-random-audit',
        'started_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'dataset': {
            'genome_id': GID,
            'real_uploads_dir': str(REAL_UPLOADS),
            'fasta': fasta_path.name,
            'fasta_size': fasta_path.stat().st_size,
            'sequences_in_fasta_index': len(seq_lengths),
            'manifest': fingerprint,
        },
        'environment': {
            'python': platform.python_version(),
            'platform': platform.platform(),
            'processor_count': os.cpu_count(),
            'feature_cache_max_bytes': svc._feature_cache_max_bytes,
            'page_size': PAGE_SIZE,
            'random_windows_per_seqid': args.random_windows,
            'seed_rule': 'random.Random(f"window-audit:{track}:{seqid}:20261018")',
            'git_head': subprocess.run(['git', '-C', str(REPO), 'rev-parse', 'HEAD'],
                                       capture_output=True, text=True).stdout.strip(),
            'git_dirty_files': len(subprocess.run(['git', '-C', str(REPO), 'status', '--porcelain'],
                                                  capture_output=True, text=True).stdout.splitlines()),
            'cmd': ' '.join(sys.argv),
        },
        'read_only_overlay': overlay,
        'tracks': {},
        'mismatches': [],
        'skipped': [],
        'errors': [],
    }

    for track in wanted_tracks:
        # The repeat track only exists where the repeat manifest carries the seqid;
        # the reference track follows the gff (reference annotation) store.
        available = counts.get(track) or {}
        # The reference track follows the gff store but is still audited on every
        # FASTA sequence: a sequence with no reference record must return the same
        # empty page from both arms. The repeat track exists only where the repeat
        # manifest carries the sequence, so it is limited to those.
        seqids = list(seq_lengths) if track == 'reference' else [s for s in seq_lengths if s in available]
        absent = sorted(s for s in seq_lengths if s not in available)
        seqids.sort(key=lambda s: (available.get(s, 0), s))
        if only:
            seqids = [s for s in seqids if s in only]
        if args.max_seqids:
            seqids = seqids[: args.max_seqids]

        track_rows = []
        track_fast_ms: list[float] = []
        track_full_ms: list[float] = []
        mismatches = 0
        queries = 0
        started = time.time()
        for position, seqid in enumerate(seqids, start=1):
            length = seq_lengths[seqid]
            feature_count = int(available.get(seqid, 0))
            if length < 1:
                result['skipped'].append({'track': track, 'seqid': seqid, 'reason': 'zero-length sequence'})
                continue
            rng = random.Random(f'window-audit:{track}:{seqid}:20261018')
            windows = build_windows(length, rng, args.random_windows)
            store_dir = overlay_genome_dir / ('repeat_features_by_seqid' if track == 'repeat'
                                              else 'gff_features_by_seqid')
            manifest = json.loads((store_dir / 'manifest.json').read_text(encoding='utf-8'))
            entry = (manifest.get('seqids') or {}).get(seqid) or {}
            idx_file = store_dir / 'window_index' / (str(entry.get('file', '')).replace('.json', '.idx'))
            idx_existed = idx_file.exists()
            clear_caches(svc)
            rss_before = current_rss_mb()
            attempt = 0
            while True:
                try:
                    rows = audit_seqid(svc, seqid, track, windows)
                    break
                except Exception as exc:  # noqa: BLE001 - evidence run must not die
                    text = str(exc)
                    if any(marker in text.lower() for marker in RETRYABLE) and attempt == 0:
                        attempt += 1
                        print(f'[retry] {track} {seqid}: {text}', flush=True)
                        clear_caches(svc)
                        time.sleep(5.0)
                        continue
                    result['errors'].append({
                        'track': track, 'seqid': seqid, 'attempt': attempt,
                        'error': f'{type(exc).__name__}: {text}',
                    })
                    result['skipped'].append({
                        'track': track, 'seqid': seqid, 'features': feature_count,
                        'reason': f'{type(exc).__name__}: {text}'[:400],
                    })
                    print(f'[error] {track} {seqid}: {type(exc).__name__}: {text}', flush=True)
                    rows = None
                    break
            if rows is None:
                continue
            fast_vals = [row['fast_ms'] for row in rows]
            full_vals = [row['full_ms'] for row in rows]
            track_fast_ms.extend(fast_vals)
            track_full_ms.extend(full_vals)
            queries += len(rows)
            bad = [row for row in rows if row['verdict'] != 'same']
            mismatches += len(bad)
            for row in bad:
                result['mismatches'].append({
                    'track': track, 'seqid': seqid, 'length': length, **row,
                })
            track_rows.append({
                'seqid': seqid,
                'length': length,
                'features_in_store': feature_count,
                'has_store_entry': seqid in available,
                'queries': len(rows),
                'mismatches': len(bad),
                'window_index_preexisting': idx_existed,
                'fast_p50_ms': round(statistics.median(fast_vals), 2),
                'full_p50_ms': round(statistics.median(full_vals), 2),
                'fast_cold_ms': fast_vals[0],
                'full_cold_ms': full_vals[0],
                'max_total': max(row['fast_total'] for row in rows),
                'rss_mb_before': round(rss_before, 1),
                'rss_mb_after': round(current_rss_mb(), 1),
            })
            if position % 10 == 0 or position == len(seqids) or feature_count > 100000:
                print(f'[{track}] {position}/{len(seqids)} {seqid} len={length} feats={feature_count} '
                      f'q={len(rows)} mism={len(bad)} fast_p50={statistics.median(fast_vals):.1f}ms '
                      f'full_p50={statistics.median(full_vals):.1f}ms rss={current_rss_mb():.0f}MB',
                      flush=True)
            if position % 25 == 0:
                # A killed run still leaves usable evidence behind.
                write_partial(out, track, position, len(seqids), track_rows, result['mismatches'],
                              result['skipped'], result['errors'])
        elapsed = time.time() - started
        fast_sorted = sorted(track_fast_ms)
        full_sorted = sorted(track_full_ms)
        result['tracks'][track] = {
            'seqids_tested': len(track_rows),
            'seqids_skipped': len([s for s in result['skipped'] if s['track'] == track]),
            'seqids_without_store_entry_tested': len([r for r in track_rows if not r['has_store_entry']]),
            'fasta_sequences_absent_from_store': len(absent),
            'queries': queries,
            'windows_per_seqid': args.random_windows + 3,
            'mismatches': mismatches,
            'all_same': mismatches == 0,
            'fast_p50_ms': round(statistics.median(fast_sorted), 2) if fast_sorted else None,
            'fast_p95_ms': round(fast_sorted[int(len(fast_sorted) * 0.95)], 2) if fast_sorted else None,
            'full_p50_ms': round(statistics.median(full_sorted), 2) if full_sorted else None,
            'full_p95_ms': round(full_sorted[int(len(full_sorted) * 0.95)], 2) if full_sorted else None,
            'elapsed_seconds': round(elapsed, 1),
            'peak_rss_mb': round(rss_mb(), 1),
            'representative': _representative(track_rows),
            'per_seqid': track_rows,
        }
        print(f'[done] {track}: seqids={len(track_rows)} queries={queries} '
              f'mismatches={mismatches} fast_p50={result["tracks"][track]["fast_p50_ms"]}ms '
              f'full_p50={result["tracks"][track]["full_p50_ms"]}ms elapsed={elapsed:.0f}s', flush=True)
        clear_caches(svc)

    result['finished_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    result['peak_rss_mb'] = round(rss_mb(), 1)
    # Prove the compared arms are genuinely distinct before reporting parity.
    samples = []
    for track in wanted_tracks:
        rows = result['tracks'].get(track, {}).get('per_seqid') or []
        if not rows:
            continue
        ordered = sorted(rows, key=lambda r: r['features_in_store'])
        for label, row in (('largest', ordered[-1]), ('mid', ordered[len(ordered) // 2]),
                           ('smallest', ordered[0])):
            if any(s['track'] == track and s['seqid'] == row['seqid']
                   and s['label'] == label for s in samples):
                continue
            samples.append({
                'track': track, 'label': label, 'seqid': row['seqid'],
                'features_in_store': row['features_in_store'],
                'window': [1, min(row['length'], 100000)],
            })
    result['path_distinctness'] = verify_path_distinctness(svc, samples)
    print(f'[distinctness] window_arm_all_served='
          f'{result["path_distinctness"]["window_arm_all_served"]} '
          f'full_arm_all_distinct={result["path_distinctness"]["full_arm_all_distinct"]}', flush=True)
    result['summary'] = {
        'tracks': sorted(result['tracks']),
        'seqids_tested': sum(t['seqids_tested'] for t in result['tracks'].values()),
        'queries': sum(t['queries'] for t in result['tracks'].values()),
        'mismatches': sum(t['mismatches'] for t in result['tracks'].values()),
        'skipped': len(result['skipped']),
        'errors': len(result['errors']),
    }
    out = Path(args.out)
    temporary = out.with_name(out.name + '.tmp')
    temporary.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    temporary.replace(out)
    partial = out.with_suffix('.partial.json')
    if partial.exists():
        partial.unlink()
    print(json.dumps(result['summary'], indent=2), flush=True)
    print(f'[written] {out}', flush=True)
    return 0


def _representative(rows: list[dict]) -> dict:
    """A few labelled data points: smallest / mid / largest by stored feature count."""
    if not rows:
        return {}
    ordered = sorted(rows, key=lambda r: r['features_in_store'])
    return {
        'smallest': dict(ordered[0]),
        'mid': dict(ordered[len(ordered) // 2]),
        'largest': dict(ordered[-1]),
        'largest_three': [dict(row) for row in ordered[-3:]],
    }


if __name__ == '__main__':
    raise SystemExit(main())
