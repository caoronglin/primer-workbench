import json
import threading

import pytest

from primer3.web.errors import JobQueueFullError
from primer3.web.workers.executor import BoundedThreadPoolExecutor, JobExecutor


def test_bounded_fifo_admission_and_queue_metrics(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=1)
    started = threading.Event()
    release = threading.Event()

    def blocking_job(job):
        started.set()
        assert release.wait(5)
        return "first"

    try:
        first = executor.submit("blocking", blocking_job)
        assert started.wait(2)
        second = executor.submit("queued", lambda job: "second")

        assert second.queue_position == 1
        stats = executor.queue_stats()
        assert {key: stats[key] for key in (
            "max_workers", "queue_size", "capacity", "queued", "running",
            "in_flight", "available_slots", "accepting",
        )} == {
            "max_workers": 1,
            "queue_size": 1,
            "capacity": 2,
            "queued": 1,
            "running": 1,
            "in_flight": 2,
            "available_slots": 0,
            "accepting": True,
        }
        assert stats["resources"]["cpu"] == {"running": 1, "limit": 1, "available": 0}
        with pytest.raises(JobQueueFullError) as error:
            executor.submit("rejected", lambda job: "third")
        assert error.value.status_code == 429
        assert error.value.error_code == "job_queue_full"
        assert error.value.details["queued"] == 1
    finally:
        release.set()
        first._future.result(timeout=5)
        second._future.result(timeout=5)
        executor.shutdown()


def test_cancelling_a_queued_job_frees_a_queue_slot(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=1)
    started = threading.Event()
    release = threading.Event()

    def blocking_job(job):
        started.set()
        assert release.wait(5)
        return "first"

    try:
        first = executor.submit("blocking", blocking_job)
        assert started.wait(2)
        queued = executor.submit("queued", lambda job: "queued")
        assert executor.cancel(queued.job_id) is True
        assert queued.status == "cancelled"
        assert executor.queue_stats()["queued"] == 0
        replacement = executor.submit("replacement", lambda job: "replacement")
        release.set()
        assert first._future.result(timeout=5) == "first"
        assert replacement._future.result(timeout=5) == "replacement"
        assert queued._future.cancelled()
        assert executor.queue_stats()["in_flight"] == 0
    finally:
        release.set()
        executor.shutdown()


def test_resource_lane_skips_blocked_external_work_for_cpu_job(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(
        max_workers=2,
        queue_size=2,
        resource_limits={"external": 1},
    )
    external_started = threading.Event()
    release_external = threading.Event()
    cpu_started = threading.Event()

    def external_job(job):
        external_started.set()
        assert release_external.wait(5)
        return "external"

    def cpu_job(job):
        cpu_started.set()
        return "cpu"

    try:
        first_external = executor.submit("specificity_check", external_job)
        assert external_started.wait(2)
        second_external = executor.submit("specificity_check", lambda job: "second external")
        cpu = executor.submit("batch_design", cpu_job)

        # The second external job is still blocked by its lane limit, but the
        # CPU job can use the other worker instead of suffering head-of-line
        # blocking behind it.
        assert cpu_started.wait(2)
        assert executor.queue_stats()["resources"]["external"]["running"] == 1
        assert cpu._future.result(timeout=5) == "cpu"
        release_external.set()
        assert first_external._future.result(timeout=5) == "external"
        assert second_external._future.result(timeout=5) == "second external"
    finally:
        release_external.set()
        executor.shutdown()


def test_progress_persistence_is_rate_limited_but_terminal_state_is_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, progress_persist_interval=60)
    persist_calls = []
    persist = executor._persist

    def spy(job):
        persist_calls.append(job.to_dict())
        persist(job)

    executor._persist = spy

    def progress_job(job):
        for index in range(10):
            job.progress.update(percent=index, items_processed=index, items_total=10)
        return {"ok": True}

    try:
        job = executor.submit("progress", progress_job)
        assert job._future.result(timeout=5) == {"ok": True}
        assert job.status == "completed"
        assert job.progress.to_dict()["percent"] == 100
        # Initial queue/start snapshots plus a throttled progress snapshot and
        # terminal snapshots are expected, not one fsync per progress update.
        assert len(persist_calls) < 10
        assert persist_calls[-1]["status"] == "completed"
    finally:
        executor.shutdown()



def test_bounded_io_pool_rejects_excess_offloads():
    pool = BoundedThreadPoolExecutor(max_workers=1, queue_size=1)
    started = threading.Event()
    release = threading.Event()

    def blocking():
        started.set()
        assert release.wait(5)
        return "first"

    try:
        first = pool.submit(blocking)
        assert started.wait(2)
        second = pool.submit(lambda: "second")
        with pytest.raises(JobQueueFullError):
            pool.submit(lambda: "rejected")
        release.set()
        assert first.result(timeout=5) == "first"
        assert second.result(timeout=5) == "second"
        assert pool.queue_stats()["in_flight"] == 0
    finally:
        release.set()
        pool.shutdown(wait=True)



def test_direct_future_cancellation_terminalizes_queued_job(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=1)
    started = threading.Event()
    release = threading.Event()

    def blocking_job(job):
        started.set()
        assert release.wait(5)
        return "first"

    try:
        first = executor.submit("blocking", blocking_job)
        assert started.wait(2)
        queued = executor.submit("queued", lambda job: "never")
        assert queued._future.cancel() is True
        assert queued.status == "cancelled"
        assert queued._future.cancelled()
        assert executor.queue_stats()["in_flight"] == 1
        release.set()
        assert first._future.result(timeout=5) == "first"
    finally:
        release.set()
        executor.shutdown()


def test_non_wait_shutdown_interrupts_queued_jobs_and_resolves_futures(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=1)
    started = threading.Event()
    release = threading.Event()

    def blocking_job(job):
        started.set()
        assert release.wait(5)
        return "first"

    first = executor.submit("blocking", blocking_job)
    assert started.wait(2)
    queued = executor.submit("queued", lambda job: "never")
    executor.shutdown(wait=False)
    try:
        assert queued.status == "interrupted"
        assert queued._future.done()
        assert queued._future.cancelled()
        persisted = json.loads((tmp_path / "jobs" / f"{queued.job_id}.json").read_text())
        assert persisted["status"] == "interrupted"
        assert executor.queue_stats()["queued"] == 0
        assert executor.queue_stats()["in_flight"] == 1
    finally:
        release.set()
        assert first._future.result(timeout=5) == "first"
