from __future__ import annotations

from types import SimpleNamespace

from primer3.web.services import design_specificity_workflow as workflow


class FakeBlast:
    def __init__(self, available=True):
        self.available_value = available
        self.calls = []

    def availability(self):
        return {"available": self.available_value, "version": "test"}

    def check_genome(self, **kwargs):
        self.calls.append(kwargs)
        return {"ok": True}


class FakeExecutor:
    def __init__(self):
        self.calls = []

    def submit(self, job_type, func, **kwargs):
        self.calls.append((job_type, func, kwargs))
        return SimpleNamespace(job_id="blast-job-1", status="pending")


def test_automatic_blast_is_queued_for_selected_genome(monkeypatch):
    blast = FakeBlast()
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow.queue_automatic_blast(
        executor=executor,
        design_job_id="design-job-1",
        genome_id="a" * 64,
        pairs=[{"left_seq": "ACGT", "right_seq": "TGCA"}],
        max_mismatches=2,
    )

    assert result["specificity_job_id"] == "blast-job-1"
    assert result["specificity_status"] == "pending"
    assert executor.calls[0][0] == "specificity_check"
    assert executor.calls[0][2]["metadata"]["parent_design_job_id"] == "design-job-1"
    assert executor.calls[0][2]["params"]["max_mismatches"] == 2


def test_automatic_blast_reports_unavailable_without_queuing(monkeypatch):
    blast = FakeBlast(available=False)
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow.queue_automatic_blast(
        executor=executor,
        design_job_id="design-job-1",
        genome_id="b" * 64,
        pairs=[{"left_seq": "ACGT", "right_seq": "TGCA"}],
    )

    assert result["specificity_status"] == "unavailable"
    assert executor.calls == []
