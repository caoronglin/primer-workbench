from __future__ import annotations

from types import SimpleNamespace

from primer3.web.services import design_specificity_workflow as workflow


class FakeBlast:
    def __init__(self, available=True):
        self.available_value = available
        self.calls = []
        self.prepare_calls = []

    def availability(self):
        return {"available": self.available_value, "version": "test"}

    def index_status(self, genome_id):
        return {"status": "ready", "scope": "whole_genome"}

    def prepare_genome_database(self, genome_id, job=None):
        self.prepare_calls.append(genome_id)
        return {"status": "ready", "engine": "NCBI BLAST+"}

    def check_genome(self, **kwargs):
        self.calls.append(kwargs)
        return {"engine": "NCBI BLAST+", "reports": [], "summary": {}}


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
        pairs=[{"pair_id": "candidate-3", "left_seq": "ACGT", "right_seq": "TGCA"}],
        max_mismatches=2,
    )

    assert result["specificity_job_id"] == "blast-job-1"
    assert executor.calls[0][2]["pairs"][0]["pair_id"] == "candidate-3"
    assert result["specificity_status"] == "pending"
    assert result["specificity_index_status"] == {"blast": "ready"}
    assert executor.calls[0][0] == "specificity_check"
    assert executor.calls[0][2]["metadata"]["parent_design_job_id"] == "design-job-1"
    assert executor.calls[0][2]["params"]["max_mismatches"] == 2
    assert executor.calls[0][2]["priority"] == "normal"
    assert executor.calls[0][2]["dedupe_key"].startswith("automatic-blast:design-job-1:")


def test_standalone_blast_worker_prepares_database(monkeypatch):
    blast = FakeBlast()
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow._run_blast_specificity(
        genome_id="a" * 64,
        pairs=[{"left_sequence": "ACGT", "right_sequence": "TGCA"}],
        params={},
    )

    assert result["engine"] == "NCBI BLAST+"
    assert blast.prepare_calls == ["a" * 64]
    assert len(blast.calls) == 1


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


class FakeBowtie:
    def __init__(self, available=True):
        self.available_value = available
        self.calls = []
        self.prepare_calls = []

    def availability(self):
        return {"available": self.available_value, "version": "1.3.1"}

    def index_status(self, genome_id):
        return {"status": "ready", "scope": "whole_genome"}

    def prepare_genome_index(self, genome_id, job=None):
        self.prepare_calls.append(genome_id)
        return {"status": "ready", "engine": "Bowtie 1"}

    def check_genome(self, **kwargs):
        self.calls.append(kwargs)
        return {"engine": "Bowtie 1", "reports": [], "summary": {}}


def test_automatic_bowtie_is_queued_for_selected_genome(monkeypatch):
    bowtie = FakeBowtie()
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)

    result = workflow.queue_automatic_bowtie(
        executor=executor,
        design_job_id="design-job-2",
        genome_id="c" * 64,
        pairs=[{
            "pair_id": 4,
            "left_seq": "ACGTACGT",
            "right_seq": "TGCATGCA",
            "genome_seqid": "chr1",
            "left_genomic_start": 101,
            "right_genomic_end": 220,
            "product_size": 120,
        }],
        max_mismatches=3,
    )

    assert result["specificity_engine"] == "Bowtie 1"
    assert result["specificity_status"] == "pending"
    assert result["specificity_index_status"] == {"bowtie": "ready"}
    assert executor.calls[0][2]["params"]["max_mismatches"] == 3
    assert executor.calls[0][2]["pairs"][0]["pair_id"] == 4
    assert executor.calls[0][2]["pairs"][0]["genome_seqid"] == "chr1"
    assert executor.calls[0][2]["pairs"][0]["left_genomic_start"] == 101


def test_standalone_bowtie_worker_prepares_index(monkeypatch):
    bowtie = FakeBowtie()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)

    result = workflow._run_bowtie_specificity(
        genome_id="c" * 64,
        pairs=[{"left_sequence": "ACGT", "right_sequence": "TGCA"}],
        params={},
    )

    assert result["engine"] == "Bowtie 1"
    assert bowtie.prepare_calls == ["c" * 64]
    assert len(bowtie.calls) == 1


def test_automatic_bowtie_reports_unavailable_without_queuing(monkeypatch):
    bowtie = FakeBowtie(available=False)
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)

    result = workflow.queue_automatic_bowtie(
        executor=executor,
        design_job_id="design-job-3",
        genome_id="d" * 64,
        pairs=[{"left_seq": "ACGTACGT", "right_seq": "TGCATGCA"}],
    )

    assert result["specificity_status"] == "unavailable"
    assert executor.calls == []


def test_automatic_specificity_queues_bowtie_and_blast_together(monkeypatch):
    bowtie = FakeBowtie()
    blast = FakeBlast()
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow.queue_automatic_specificity(
        executor=executor,
        design_job_id="design-job-4",
        genome_id="e" * 64,
        pairs=[{
            "pair_id": 7,
            "left_seq": "ACGTACGT",
            "right_seq": "TGCATGCA",
            "genome_seqid": "chr1",
            "left_genomic_start": 101,
            "right_genomic_end": 220,
            "product_size": 120,
        }],
        max_bowtie_mismatches=3,
        max_blast_mismatches=2,
    )

    assert result["specificity_job_id"] == "blast-job-1"
    assert result["specificity_engine"] == "Bowtie 1 + NCBI BLAST+"
    assert result["specificity_authoritative_engine"] == "NCBI BLAST+"
    assert result["bowtie_status"] == "pending"
    assert result["blast_status"] == "pending"
    assert len(executor.calls) == 1
    job_type, function, kwargs = executor.calls[0]
    assert job_type == "specificity_check"
    assert function is workflow._run_combined_specificity
    assert kwargs["engines"] == ["bowtie", "blast"]
    assert kwargs["bowtie_params"]["max_mismatches"] == 3
    assert kwargs["blast_params"]["max_mismatches"] == 2
    assert kwargs["priority"] == "normal"
    assert kwargs["dedupe_key"].startswith("automatic-combined:design-job-4:")
    assert "ACGTACGT" not in kwargs["dedupe_key"]
    assert kwargs["metadata"]["index_preparation"] == "before_scan"
    assert kwargs["metadata"]["index_status"] == {
        "bowtie": {"status": "ready", "scope": "whole_genome"},
        "blast": {"status": "ready", "scope": "whole_genome"},
    }
    assert kwargs["pairs"][0]["expected_target"] == {
        "seqid": "chr1", "left_start": 101, "right_end": 220, "product_size": 120,
    }


def test_automatic_specificity_keeps_blast_result_when_bowtie_fails(monkeypatch):
    class FailingBowtie(FakeBowtie):
        def check_genome(self, **kwargs):
            self.calls.append(kwargs)
            raise RuntimeError("bowtie test failure")

    bowtie = FailingBowtie()
    blast = FakeBlast()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow._run_combined_specificity(
        genome_id="f" * 64,
        pairs=[{"pair_id": 0, "left_sequence": "ACGTACGT", "right_sequence": "TGCATGCA"}],
        engines=["bowtie", "blast"],
        bowtie_params={"max_mismatches": 2},
        blast_params={"max_mismatches": 0},
    )

    assert [item["engine"] for item in result["results"]] == ["NCBI BLAST+"]
    assert result["errors"] == {"bowtie": "bowtie test failure"}
    assert result["requested_engines"] == ["Bowtie 1", "NCBI BLAST+"]
    assert result["engine_status"] == {"Bowtie 1": "failed", "NCBI BLAST+": "completed"}
    assert bowtie.prepare_calls == ["f" * 64]
    assert blast.prepare_calls == ["f" * 64]
    assert len(blast.calls) == 1


def test_automatic_specificity_runs_available_engines_and_keeps_partial_results(monkeypatch):
    bowtie = FakeBowtie()
    blast = FakeBlast()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow._run_combined_specificity(
        genome_id="f" * 64,
        pairs=[{"pair_id": 0, "left_sequence": "ACGTACGT", "right_sequence": "TGCATGCA"}],
        engines=["bowtie", "blast"],
        bowtie_params={"max_mismatches": 2},
        blast_params={"max_mismatches": 0},
    )

    assert [item["engine"] for item in result["results"]] == ["Bowtie 1", "NCBI BLAST+"]
    assert result["engines"] == ["Bowtie 1", "NCBI BLAST+"]
    assert result["requested_engines"] == ["Bowtie 1", "NCBI BLAST+"]
    # Owner decision: BLAST governs the combined verdict (gapped aligner).
    assert result["authoritative_engine"] == "NCBI BLAST+"
    assert result["engine_authority"] == {"Bowtie 1": False, "NCBI BLAST+": True}
    assert result["engine_status"] == {"Bowtie 1": "completed", "NCBI BLAST+": "completed"}
    assert result["errors"] == {}
    assert bowtie.prepare_calls == ["f" * 64]
    assert blast.prepare_calls == ["f" * 64]
    assert len(bowtie.calls) == 1
    assert len(blast.calls) == 1


def test_blast_only_preserves_expected_target_and_genomic_context(monkeypatch):
    """The default BLAST-only route must distinguish the intended amplicon."""
    blast = FakeBlast()
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    workflow.queue_automatic_blast(
        executor=executor,
        design_job_id="design-with-coordinates",
        genome_id="a" * 64,
        pairs=[{
            "pair_id": 17,
            "left_seq": "ACGTACGT",
            "right_seq": "TGCATGCA",
            "genome_seqid": "chr1",
            "left_genomic_start": 101,
            "right_genomic_end": 220,
            "product_size": 120,
        }],
    )

    pairs = executor.calls[0][2]["pairs"]
    assert len(pairs) == 1
    assert pairs[0]["pair_id"] == 17
    assert pairs[0]["left_sequence"] == "ACGTACGT"
    assert pairs[0]["right_sequence"] == "TGCATGCA"
    assert pairs[0]["expected_target"] == {
        "seqid": "chr1", "left_start": 101, "right_end": 220, "product_size": 120,
    }
    assert pairs[0]["left_genomic_start"] == 101


def test_blast_only_keeps_explicit_target_without_synthesizing_unknown_target(monkeypatch):
    blast = FakeBlast()
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)
    explicit = {"seqid": "chr2", "left_start": 10, "right_end": 100, "size_tolerance": 2}

    workflow.queue_automatic_blast(
        executor=executor,
        design_job_id="design-with-explicit-target",
        genome_id="a" * 64,
        pairs=[
            {"pair_id": "explicit", "left_seq": "ACGTACGT", "right_seq": "TGCATGCA",
             "expected_target": explicit},
            {"pair_id": "unknown", "left_seq": "ACGTACGT", "right_seq": "TGCATGCA"},
        ],
    )

    submitted = executor.calls[0][2]["pairs"]
    assert submitted[0]["expected_target"] == explicit
    assert "expected_target" not in submitted[1]


def test_bowtie_only_availability_cannot_be_promoted_to_authoritative(monkeypatch):
    bowtie = FakeBowtie()
    blast = FakeBlast(available=False)
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow.queue_automatic_specificity(
        executor=executor,
        design_job_id="design-without-blast",
        genome_id="b" * 64,
        pairs=[{"left_seq": "ACGTACGT", "right_seq": "TGCATGCA"}],
    )

    assert executor.calls[0][2]["engines"] == ["bowtie"]
    assert result["specificity_authoritative_engine"] == workflow.AUTHORITATIVE_ENGINE
    assert result["bowtie_status"] == "pending"
    assert result["blast_status"] == "unavailable"
    assert "no authoritative specificity verdict" in result["specificity_message"]


def test_blast_only_availability_uses_accurate_queue_message(monkeypatch):
    bowtie = FakeBowtie(available=False)
    blast = FakeBlast()
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_bowtie_service", lambda: bowtie)
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)

    result = workflow.queue_automatic_specificity(
        executor=executor,
        design_job_id="design-without-bowtie",
        genome_id="c" * 64,
        pairs=[{"left_seq": "ACGTACGT", "right_seq": "TGCATGCA"}],
    )

    assert executor.calls[0][2]["engines"] == ["blast"]
    assert result["specificity_authoritative_engine"] == workflow.AUTHORITATIVE_ENGINE
    assert result["blast_status"] == "pending"
    assert result["bowtie_status"] == "unavailable"
    assert "optional Bowtie evidence is unavailable" in result["specificity_message"]


def test_automatic_blast_does_not_invent_target_without_chromosome(monkeypatch):
    blast = FakeBlast()
    executor = FakeExecutor()
    monkeypatch.setattr(workflow, "get_blast_service", lambda: blast)
    workflow.queue_automatic_blast(
        executor=executor,
        design_job_id="no-chromosome",
        genome_id="a" * 64,
        pairs=[{
            "left_seq": "ACGTACGT", "right_seq": "TGCATGCA",
            "left_genomic_start": 101, "right_genomic_end": 220,
            "product_size": 120,
        }],
    )
    assert "expected_target" not in executor.calls[0][2]["pairs"][0]
