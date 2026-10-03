"""P1 regression: JobExecutor lock-order deadlock between _persist and cleanup.

``_persist`` runs while the caller may already hold ``_lock`` (``submit`` holds
it through ``self._condition``, and terminal transitions persist under it) and
``_persist`` calls ``cleanup_expired`` for terminal jobs. ``cleanup_expired``
used to acquire ``_history_cleanup_lock`` first and only then ``_lock``, so two
threads could deadlock AB-BA:

    T1 holds ``_lock``            -> waits for ``_history_cleanup_lock``
    T2 holds ``_history_cleanup_lock`` -> waits for ``_lock``

Every test here is wall-clock bounded with ``join(timeout=...)`` so a deadlock
fails the test instead of hanging the suite forever.
"""
import json
import threading
from datetime import UTC, datetime, timedelta

from primer3.web.workers.executor import JobExecutor


def _make_executor(tmp_path, monkeypatch, **kwargs) -> JobExecutor:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    return JobExecutor(**kwargs)


def _write_terminal_envelope(executor: JobExecutor, job_id: str, completed_at: datetime) -> None:
    payload = {
        "job_id": job_id,
        "status": "completed",
        "created_at": completed_at.isoformat(),
        "completed_at": completed_at.isoformat(),
    }
    (executor._jobs_dir / f"{job_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_persist_under_lock_does_not_deadlock_with_cleanup(tmp_path, monkeypatch):
    """Force the exact AB-BA interleaving: T1 _lock -> history, T2 history -> _lock."""
    executor = _make_executor(tmp_path, monkeypatch, max_workers=1)
    # record_terminal first (default 168h TTL must not prune the seed file).
    terminal = executor.record_terminal("sync-op")
    executor._job_ttl_hours = 1
    now = datetime.now(UTC)
    # A genuinely expired envelope so the cleanup thread reaches its ``with self._lock``
    # critical section where it must wait for the persist thread.
    _write_terminal_envelope(executor, "expired-seed", now - timedelta(hours=2))

    t2_in_history_critical = threading.Event()
    t1_holds_lock = threading.Event()
    original_header = executor._history_header

    def patched_header(job_file):
        if threading.current_thread().name == "t2-cleanup" and not t2_in_history_critical.is_set():
            # This runs while the cleanup thread holds the history lock.
            t2_in_history_critical.set()
            # Give T1 a bounded window to grab _lock and start blocking on the
            # history lock; in the fixed order T2 already owns _lock so this
            # wait simply times out.
            t1_holds_lock.wait(1.5)
        return original_header(job_file)

    executor._history_header = patched_header

    t1_errors: list[BaseException] = []
    t2_errors: list[BaseException] = []

    def t1_persist_under_lock():
        try:
            with executor._condition:  # holds _lock, exactly like submit()/dedupe
                t1_holds_lock.set()
                executor._persist(terminal)  # terminal -> cleanup_expired()
        except BaseException as exc:  # pragma: no cover - surfaced by assertion
            t1_errors.append(exc)

    def t2_cleanup():
        try:
            executor.cleanup_expired()
        except BaseException as exc:  # pragma: no cover - surfaced by assertion
            t2_errors.append(exc)

    cleanup_thread = threading.Thread(target=t2_cleanup, name="t2-cleanup", daemon=True)
    cleanup_thread.start()
    assert t2_in_history_critical.wait(3), "cleanup thread never entered the history critical section"

    persist_thread = threading.Thread(target=t1_persist_under_lock, name="t1-persist", daemon=True)
    persist_thread.start()

    persist_thread.join(5)
    cleanup_thread.join(5)

    assert not persist_thread.is_alive(), "T1 deadlocked holding _lock while waiting for the history lock"
    assert not cleanup_thread.is_alive(), "T2 deadlocked holding the history lock while waiting for _lock"
    assert t1_errors == []
    assert t2_errors == []

    executor.shutdown(wait=False)


def test_concurrent_dedupe_submit_and_terminal_persist_all_complete(tmp_path, monkeypatch):
    """Stress the submit/_persist/cleanup paths with many threads and rounds."""
    executor = _make_executor(tmp_path, monkeypatch, max_workers=4, queue_size=64)
    executor._job_ttl_hours = 1
    executor._history_max_records = 5
    now = datetime.now(UTC)
    for index in range(12):
        _write_terminal_envelope(executor, f"seed-{index}", now - timedelta(hours=2))

    def work(job):
        for _ in range(3):
            job.progress.update(percent=50, message="half")
        return "ok"

    def submitter():
        for _ in range(40):
            futures = [
                executor.submit(
                    "stress",
                    work,
                    metadata={"owner_id": "tester"},
                    dedupe_key="shared-key",
                )
                for _ in range(4)
            ]
            for submitted in futures:
                submitted._future.result(timeout=15)

    threads = [threading.Thread(target=submitter, name=f"submitter-{index}", daemon=True) for index in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)

    assert all(not thread.is_alive() for thread in threads), "deadlock detected among concurrent submitters"
    executor.shutdown(wait=False)


def test_cleanup_expired_keeps_ttl_and_max_records_semantics(tmp_path, monkeypatch):
    """Protective test: the retention policy and its return value stay intact."""
    executor = _make_executor(tmp_path, monkeypatch, max_workers=1)
    now = datetime.now(UTC)
    executor._job_ttl_hours = 2
    executor._history_max_records = 0
    for index in range(3):
        _write_terminal_envelope(executor, f"old-{index}", now - timedelta(hours=5))
    _write_terminal_envelope(executor, "fresh", now)

    assert executor.cleanup_expired(now=now) == 3
    assert {path.stem for path in executor._jobs_dir.glob("*.json")} == {"fresh"}

    # max_records trims the oldest terminal records beyond the retention cap.
    executor._job_ttl_hours = 0
    executor._history_max_records = 2
    for index in range(5):
        _write_terminal_envelope(executor, f"rec-{index}", now + timedelta(seconds=index))

    assert executor.cleanup_expired(now=now) == 4
    assert {path.stem for path in executor._jobs_dir.glob("*.json")} == {"rec-3", "rec-4"}
    assert executor.cleanup_expired(now=now) == 0

    executor.shutdown(wait=False)
