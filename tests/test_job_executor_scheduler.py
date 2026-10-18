import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from primer3.web.errors import JobQueueFullError
from primer3.web.workers.executor import BoundedThreadPoolExecutor, Job, JobExecutor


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
        assert stats["resources"]["cpu"] == {
            "queued": 1,
            "blocked_queued": 1,
            "running": 1,
            "limit": 1,
            "available": 0,
        }
        assert stats["priorities"]["normal"]["queued"] == 1
        assert stats["priorities"]["normal"]["running"] == 1
        with pytest.raises(JobQueueFullError) as error:
            executor.submit("rejected", lambda job: "third")
        assert error.value.status_code == 429
        assert error.value.error_code == "job_queue_full"
        assert error.value.headers == {"Retry-After": "1"}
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


def test_priority_dispatches_interactive_before_normal_and_background(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=3, priority_aging_seconds=60)
    started = threading.Event()
    release = threading.Event()
    order = []

    def blocker(job):
        started.set()
        assert release.wait(5)
        return "blocker"

    def record(name):
        def run(job):
            order.append(name)
            return name

        return run

    try:
        first = executor.submit("blocker", blocker)
        assert started.wait(2)
        background = executor.submit("background", record("background"), priority="background")
        normal = executor.submit("normal", record("normal"), priority="normal")
        interactive = executor.submit("interactive", record("interactive"), priority="interactive")

        assert interactive.queue_position == 1
        assert normal.queue_position == 2
        assert background.queue_position == 3
        release.set()
        assert first._future.result(timeout=5) == "blocker"
        assert interactive._future.result(timeout=5) == "interactive"
        assert normal._future.result(timeout=5) == "normal"
        assert background._future.result(timeout=5) == "background"
        assert order == ["interactive", "normal", "background"]
    finally:
        release.set()
        executor.shutdown()


def test_priority_aging_promotes_old_background_work_without_sleep(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=2, priority_aging_seconds=10)
    started = threading.Event()
    release = threading.Event()
    order = []

    def blocker(job):
        started.set()
        assert release.wait(5)

    try:
        first = executor.submit("blocker", blocker)
        assert started.wait(2)
        background = executor.submit(
            "background", lambda job: order.append("background"), priority="background"
        )
        interactive = executor.submit(
            "interactive", lambda job: order.append("interactive"), priority="interactive"
        )
        with executor._condition:
            item = next(item for item in executor._pending if item.job is background)
            object.__setattr__(item, "enqueued_at", item.enqueued_at - 20)
            executor._reindex_pending_locked()
        assert background.queue_position == 1

        release.set()
        first._future.result(timeout=5)
        background._future.result(timeout=5)
        interactive._future.result(timeout=5)
        assert order == ["background", "interactive"]
    finally:
        release.set()
        executor.shutdown()


def test_active_dedupe_is_owner_scoped_and_released_at_terminal_state(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=3)
    started = threading.Event()
    release = threading.Event()
    executions = 0

    def blocking(job):
        nonlocal executions
        executions += 1
        started.set()
        assert release.wait(5)
        return executions

    try:
        first = executor.submit(
            "specificity_check",
            blocking,
            metadata={"owner_id": "owner-a"},
            dedupe_key="stable-request-id",
        )
        assert started.wait(2)
        duplicate = executor.submit(
            "specificity_check",
            blocking,
            metadata={"owner_id": "owner-a"},
            dedupe_key="stable-request-id",
        )
        other_owner = executor.submit(
            "specificity_check",
            lambda job: "other",
            metadata={"owner_id": "owner-b"},
            dedupe_key="stable-request-id",
        )

        assert duplicate is first
        assert other_owner.job_id != first.job_id
        assert first.deduplicated_submissions == 1
        stats = executor.queue_stats()
        assert stats["submissions"] == {"accepted": 2, "rejected": 0, "deduplicated": 1}
        assert stats["active_dedupe_keys"] == 2
        owner_a_stats = executor.owner_queue_stats("owner-a")
        owner_b_stats = executor.owner_queue_stats("owner-b")
        assert owner_a_stats["scope"] == "owner"
        assert (owner_a_stats["running"], owner_a_stats["queued"]) == (1, 0)
        assert owner_a_stats["active_dedupe_keys"] == 1
        assert owner_a_stats["submissions"]["deduplicated"] == 1
        assert owner_a_stats["available_slots"] is None
        assert (owner_b_stats["running"], owner_b_stats["queued"]) == (0, 1)
        assert owner_b_stats["submissions"]["deduplicated"] == 0
        assert executor.owner_queue_stats(None)["in_flight"] == 0

        assert other_owner.cancel() is True
        replacement = executor.submit(
            "specificity_check",
            lambda job: "replacement",
            metadata={"owner_id": "owner-b"},
            dedupe_key="stable-request-id",
        )
        assert replacement.job_id != other_owner.job_id
        release.set()
        assert first._future.result(timeout=5) == 1
        assert replacement._future.result(timeout=5) == "replacement"
        with executor._condition:
            assert executor._condition.wait_for(lambda: executor._in_flight == 0, timeout=2)

        rerun = executor.submit(
            "specificity_check",
            lambda job: "rerun",
            metadata={"owner_id": "owner-a"},
            dedupe_key="stable-request-id",
        )
        assert rerun.job_id != first.job_id
        assert rerun._future.result(timeout=5) == "rerun"
        assert executions == 1
    finally:
        release.set()
        executor.shutdown()


def test_invalid_scheduler_inputs_do_not_consume_capacity(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=0)
    try:
        with pytest.raises(ValueError, match="Unsupported job priority"):
            executor.submit("invalid", lambda job: None, priority="urgent")
        with pytest.raises(ValueError, match="must not exceed 4096 UTF-8 bytes"):
            executor.submit("invalid", lambda job: None, dedupe_key="x" * 4097)
        with pytest.raises(ValueError, match="must not exceed 4096 UTF-8 bytes"):
            executor.submit("invalid", lambda job: None, dedupe_key="😀" * 1025)
        assert executor.queue_stats()["in_flight"] == 0
        assert executor.list_jobs() == []
    finally:
        executor.shutdown()


def test_status_projection_never_loads_result_or_exposes_metadata():
    job = Job(
        "job-id",
        "batch_design",
        metadata={"sequence": "ACGT" * 1000, "owner_id": "owner-a"},
        priority="background",
    )
    job.status = "completed"
    job.result = None
    job._result_loader = lambda: (_ for _ in ()).throw(AssertionError("result archive loaded"))

    status = job.to_status_dict()

    assert status["status"] == "completed"
    assert status["priority"] == "background"
    assert "result" not in status
    assert "metadata" not in status
    assert "sequence" not in json.dumps(status)



def test_concurrent_duplicate_submissions_share_one_slot(tmp_path, monkeypatch):
    """A burst of requests for one owner's same task is admitted only once."""
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=0)
    participants = 16
    barrier = threading.Barrier(participants)
    release = threading.Event()
    executions = 0
    started = threading.Event()

    def work(job):
        nonlocal executions
        executions += 1
        started.set()
        assert release.wait(10)
        return "ok"

    def submit():
        barrier.wait(timeout=10)
        return executor.submit(
            "specificity_check", work,
            metadata={"owner_id": "same-owner"},
            dedupe_key="same-genome-same-input",
        )

    try:
        with ThreadPoolExecutor(max_workers=participants) as callers:
            jobs = list(callers.map(lambda _: submit(), range(participants)))
        assert len({job.job_id for job in jobs}) == 1
        assert started.wait(5)
        stats = executor.queue_stats()
        assert stats["submissions"] == {
            "accepted": 1, "rejected": 0, "deduplicated": participants - 1,
        }
        assert stats["in_flight"] == 1
        assert jobs[0].deduplicated_submissions == participants - 1
    finally:
        release.set()
        executor.shutdown()
    assert executions == 1


def test_reuse_active_requires_matching_owner_and_active_dedupe_key(tmp_path, monkeypatch):
    from primer3.web.job_owner import reset_job_owner, set_job_owner

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    executor = JobExecutor(max_workers=1, queue_size=1)
    release = threading.Event()

    def blocking(job):
        assert release.wait(10)
        return True

    job = None
    try:
        token = set_job_owner("owner-a")
        try:
            job = executor.submit("genome_upload", blocking, dedupe_key="upload-finalize:example")
            assert executor.reuse_active("genome_upload", "upload-finalize:example") is job
            assert job.deduplicated_submissions == 1
            assert executor.reuse_active("other_type", "upload-finalize:example") is None
        finally:
            reset_job_owner(token)
        for owner in ("owner-b", None):
            token = set_job_owner(owner)
            try:
                assert executor.reuse_active("genome_upload", "upload-finalize:example") is None
            finally:
                reset_job_owner(token)
        release.set()
        job._future.result(timeout=5)
        token = set_job_owner("owner-a")
        try:
            assert executor.reuse_active("genome_upload", "upload-finalize:example") is None
        finally:
            reset_job_owner(token)
    finally:
        release.set()
        executor.shutdown()
