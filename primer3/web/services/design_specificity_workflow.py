"""Automatic whole-genome specificity workflow for completed primer designs."""
from __future__ import annotations

from typing import Any

from .blast_service import get_blast_service
from .bowtie_service import get_bowtie_service

# Owner decision (2026-09-17): when the two genome-wide engines disagree, the
# NCBI BLAST+ verdict governs because it is the gapped aligner. Bowtie 1 stays
# in the pipeline for speed and for ungapped amplicon evidence.
AUTHORITATIVE_ENGINE = "NCBI BLAST+"


def _index_status(service: Any, genome_id: str) -> dict[str, Any]:
    """Read index readiness without building; workers still revalidate before scanning."""
    try:
        return service.index_status(genome_id)
    except Exception as exc:
        return {"status": "unknown", "error": str(exc)}


def _run_blast_specificity(*, genome_id: str, pairs: list[dict[str, Any]], params: dict[str, Any], job=None) -> dict[str, Any]:
    """Prepare the reusable BLAST database before running a queued scan."""
    service = get_blast_service()
    service.prepare_genome_database(genome_id, job=job)
    return service.check_genome(genome_id=genome_id, pairs=pairs, params=params, job=job)


def _run_bowtie_specificity(*, genome_id: str, pairs: list[dict[str, Any]], params: dict[str, Any], job=None) -> dict[str, Any]:
    """Prepare the reusable Bowtie index before running a queued scan."""
    service = get_bowtie_service()
    service.prepare_genome_index(genome_id, job=job)
    return service.check_genome(genome_id=genome_id, pairs=pairs, params=params, job=job)


def queue_automatic_blast(
    *,
    executor: Any,
    design_job_id: str,
    genome_id: str | None,
    pairs: list[dict[str, Any]],
    max_mismatches: int = 0,
    prefilter_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Queue genome-wide BLAST for a successful design when a genome is selected.

    The design request remains synchronous, while the potentially long BLAST
    database/search work runs as a persisted JobExecutor job."""
    if not genome_id:
        return {
            "specificity_status": "not_requested",
            "specificity_message": "No indexed reference genome was selected.",
            "blast_status": "not_requested",
        }
    if not pairs:
        return {
            "specificity_status": "skipped",
            "specificity_message": "No primer pairs were produced, so BLAST was skipped.",
            "blast_status": "skipped",
        }

    blast = get_blast_service()
    availability = blast.availability()
    if not availability.get("available"):
        return {
            "specificity_status": "unavailable",
            "specificity_error": availability.get("error") or "Local NCBI BLAST+ is unavailable.",
            "blast_status": "unavailable",
            "blast_error": availability.get("error") or "Local NCBI BLAST+ is unavailable.",
            "specificity_index_status": {"blast": "unavailable"},
        }

    index_state = _index_status(blast, genome_id)
# Reuse the combined workflow's normalization so the BLAST-only default
    # keeps the design coordinates and builds ``expected_target`` exactly like
    # the Bowtie path; without it every product is ``unclassified`` and
    # ``summary.on_target_pairs`` stays 0.
    normalized_pairs = _normalise_combined_pairs(pairs)
    job = executor.submit(
        "specificity_check",
        _run_blast_specificity,
        metadata={
            "genome_id": genome_id,
            "pair_count": len(normalized_pairs),
            "primer3_candidate_count": (prefilter_metadata or {}).get("input_count"),
            "screening_prefilter": prefilter_metadata,
            "index_preparation": "before_scan",
            "index_status": {"blast": index_state},
            "engine": "NCBI BLAST+",
            "automatic": True,
            "parent_design_job_id": design_job_id,
        },
        priority="normal",
        dedupe_key=f"automatic-blast:{design_job_id}:{genome_id}:{max_mismatches}",
        genome_id=genome_id,
        pairs=normalized_pairs,
        params={
            "max_mismatches": max(0, min(5, int(max_mismatches))),
            "site_limit": 100,
            "max_amplicon_length": 5000,
        },
    )
    return {
        "specificity_job_id": job.job_id,
        "specificity_status": job.status or "queued",
        "specificity_engine": "NCBI BLAST+",
        "specificity_message": "Whole-genome BLAST specificity verification queued; the reusable database will be checked first.",
        "blast_status": job.status or "queued",
        "specificity_index_status": {"blast": index_state.get("status", "unknown")},
        "blast_scope": "whole_genome",
        "blast_message": "Whole-genome BLAST specificity verification queued; the reusable database will be checked first.",
    }


def queue_automatic_bowtie(
    *,
    executor: Any,
    design_job_id: str,
    genome_id: str | None,
    pairs: list[dict[str, Any]],
    max_mismatches: int = 2,
    prefilter_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Queue Bowtie 1 whole-genome specificity when local scoring was skipped."""
    if not genome_id:
        return {
            "specificity_status": "not_requested",
            "specificity_message": "No indexed reference genome was selected.",
            "bowtie_status": "not_requested",
        }
    if not pairs:
        return {
            "specificity_status": "skipped",
            "specificity_message": "No primer pairs were produced, so Bowtie was skipped.",
            "bowtie_status": "skipped",
        }

    bowtie = get_bowtie_service()
    availability = bowtie.availability()
    if not availability.get("available"):
        return {
            "specificity_status": "unavailable",
            "specificity_engine": "Bowtie 1",
            "specificity_error": availability.get("error") or "Bowtie 1 is unavailable.",
            "bowtie_status": "unavailable",
            "bowtie_error": availability.get("error") or "Bowtie 1 is unavailable.",
            "specificity_index_status": {"bowtie": "unavailable"},
        }

    index_state = _index_status(bowtie, genome_id)
    normalized_pairs = []
    for index, pair in enumerate(pairs):
        normalized = {
            "pair_id": pair.get("pair_id", index),
            "left_sequence": pair.get("left_seq") or pair.get("left_sequence") or "",
            "right_sequence": pair.get("right_seq") or pair.get("right_sequence") or "",
        }
        # Preserve design coordinates so the asynchronous whole-genome result
        # can distinguish the intended amplicon from other valid products.
        for key in ("genome_seqid", "expected_seqid", "left_genomic_start", "right_genomic_end", "left_start", "right_start", "product_size"):
            if pair.get(key) is not None:
                normalized[key] = pair[key]
        normalized_pairs.append(normalized)
    job = executor.submit(
        "specificity_check",
        _run_bowtie_specificity,
        metadata={
            "genome_id": genome_id,
            "pair_count": len(normalized_pairs),
            "primer3_candidate_count": (prefilter_metadata or {}).get("input_count"),
            "screening_prefilter": prefilter_metadata,
            "index_preparation": "before_scan",
            "index_status": {"bowtie": index_state},
            "engine": "Bowtie 1",
            "automatic": True,
            "parent_design_job_id": design_job_id,
        },
        priority="normal",
        dedupe_key=f"automatic-bowtie:{design_job_id}:{genome_id}:{max_mismatches}",
        genome_id=genome_id,
        pairs=normalized_pairs,
        params={
            "max_mismatches": max(0, min(3, int(max_mismatches))),
            "site_limit": 100,
        },
    )
    return {
        "specificity_job_id": job.job_id,
        "specificity_status": job.status or "queued",
        "specificity_engine": "Bowtie 1",
        "specificity_message": "Whole-genome Bowtie specificity verification queued; the reusable index will be checked first.",
        "bowtie_status": job.status or "queued",
        "specificity_index_status": {"bowtie": index_state.get("status", "unknown")},
        "bowtie_scope": "whole_genome",
        "bowtie_message": "Whole-genome Bowtie specificity verification queued; the reusable index will be checked first.",
    }


def _expected_target_for_blast(pair: dict[str, Any]) -> dict[str, Any] | None:
    """Build the expected amplicon coordinate object consumed by BLAST."""
    existing = pair.get("expected_target")
    if isinstance(existing, dict):
        return existing
    try:
        left_start = pair.get("left_genomic_start")
        right_end = pair.get("right_genomic_end")
        seqid = pair.get("genome_seqid") or pair.get("expected_seqid")
        # Coordinates without the chromosome do not identify a unique target.
        if left_start is None or right_end is None or not seqid:
            return None
        expected = {
            "seqid": seqid,
            "left_start": int(left_start),
            "right_end": int(right_end),
        }
        if pair.get("product_size") is not None:
            expected["product_size"] = int(round(float(pair["product_size"])))
        return expected
    except (TypeError, ValueError):
        return None


def _normalise_combined_pairs(pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize one pair list for both Bowtie and BLAST workers."""
    normalized_pairs = []
    for index, pair in enumerate(pairs):
        normalized = {
            "pair_id": pair.get("pair_id", index),
            "left_sequence": pair.get("left_seq") or pair.get("left_sequence") or "",
            "right_sequence": pair.get("right_seq") or pair.get("right_sequence") or "",
        }
        for key in ("genome_seqid", "expected_seqid", "left_genomic_start", "right_genomic_end", "left_start", "right_start", "product_size"):
            if pair.get(key) is not None:
                normalized[key] = pair[key]
        expected = _expected_target_for_blast(pair)
        if expected:
            normalized["expected_target"] = expected
        normalized_pairs.append(normalized)
    return normalized_pairs


def _run_combined_specificity(
    *,
    genome_id: str,
    pairs: list[dict[str, Any]],
    engines: list[str],
    bowtie_params: dict[str, Any],
    blast_params: dict[str, Any],
    job=None,
) -> dict[str, Any]:
    """Run every available genome-wide specificity engine in one persisted job.

    NCBI BLAST+ is the authoritative engine for the combined verdict: it is a
    gapped aligner, so it also covers indel/paralog sites that the ungapped
    Bowtie 1 path cannot screen (owner decision, plan.md 2026-09-16 Batch D).
    Both engines still run, and both keep their own reports.
    """
    results: list[dict[str, Any]] = []
    result_names: list[str] = []
    errors: dict[str, str] = {}
    if "bowtie" in engines:
        try:
            if job is not None and hasattr(job, "cancellation_token"):
                job.cancellation_token.check()
            bowtie_service = get_bowtie_service()
            bowtie_service.prepare_genome_index(genome_id, job=job)
            bowtie_result = bowtie_service.check_genome(
                genome_id=genome_id, pairs=pairs, params=bowtie_params, job=job,
            )
            results.append(bowtie_result)
            result_names.append(bowtie_result.get("engine") or "Bowtie 1")
        except Exception as exc:
            errors["bowtie"] = str(exc)
    if "blast" in engines:
        try:
            if job is not None and hasattr(job, "cancellation_token"):
                job.cancellation_token.check()
            blast_service = get_blast_service()
            blast_service.prepare_genome_database(genome_id, job=job)
            blast_result = blast_service.check_genome(
                genome_id=genome_id, pairs=pairs, params=blast_params, job=job,
            )
            results.append(blast_result)
            result_names.append(blast_result.get("engine") or "NCBI BLAST+")
        except Exception as exc:
            errors["blast"] = str(exc)
    if not results:
        detail = "; ".join(f"{name}: {message}" for name, message in errors.items())
        raise RuntimeError(f"All automatic genome-wide specificity engines failed{(': ' + detail) if detail else '.'}")
    engine_labels = {"bowtie": "Bowtie 1", "blast": "NCBI BLAST+"}
    requested_engines = [engine_labels[name] for name in engines]
    engine_status = {
        label: ("failed" if key in errors else "completed")
        for key, label in engine_labels.items()
        if key in engines
    }
    return {
        "engine": " + ".join(result_names),
        "engines": result_names,
        "requested_engines": requested_engines,
        # Authoritative engine for the combined specificity verdict. Consumers
        # must not silently upgrade a not_screened engine, but when BLAST has
        # screened a pair its verdict governs (owner decision: BLAST takes
        # precedence, including for gapped/indel sites).
        "authoritative_engine": AUTHORITATIVE_ENGINE,
        "engine_authority": {label: (label == AUTHORITATIVE_ENGINE) for label in result_names},
        "engine_status": engine_status,
        "scope": "whole_genome",
        "genome_id": genome_id,
        "results": results,
        "errors": errors,
        "summary": {name: result.get("summary") for name, result in zip(result_names, results)},
    }


def queue_automatic_specificity(
    *,
    executor: Any,
    design_job_id: str,
    genome_id: str | None,
    pairs: list[dict[str, Any]],
    max_bowtie_mismatches: int = 2,
    max_blast_mismatches: int = 0,
    prefilter_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Queue Bowtie and BLAST together for silent whole-genome verification."""
    if not genome_id:
        return {
            "specificity_status": "not_requested",
            "specificity_message": "No indexed reference genome was selected.",
            "bowtie_status": "not_requested",
            "blast_status": "not_requested",
        }
    if not pairs:
        return {
            "specificity_status": "skipped",
            "specificity_message": "No primer pairs were produced, so genome-wide specificity was skipped.",
            "bowtie_status": "skipped",
            "blast_status": "skipped",
        }

    services = {
        "bowtie": (get_bowtie_service(), "Bowtie 1", "Bowtie 1 is unavailable."),
        "blast": (get_blast_service(), "NCBI BLAST+", "Local NCBI BLAST+ is unavailable."),
    }
    available_engines = []
    unavailable = {}
    index_states: dict[str, dict[str, Any]] = {}
    for key, (service, _label, default_error) in services.items():
        try:
            availability = service.availability()
        except Exception as exc:
            availability = {"available": False, "error": str(exc)}
        if availability.get("available"):
            available_engines.append(key)
            index_states[key] = _index_status(service, genome_id)
        else:
            unavailable[key] = availability.get("error") or default_error
            index_states[key] = {"status": "unavailable", "error": unavailable[key]}

    if not available_engines:
        return {
            "specificity_status": "unavailable",
            "specificity_engine": "Bowtie 1 + NCBI BLAST+",
            "specificity_message": "Whole-genome Bowtie and BLAST verification could not be started.",
            "specificity_error": "; ".join(f"{key}: {message}" for key, message in unavailable.items()),
            "bowtie_status": "unavailable",
            "blast_status": "unavailable",
            "bowtie_error": unavailable.get("bowtie"),
            "blast_error": unavailable.get("blast"),
            "specificity_index_status": {key: state.get("status", "unknown") for key, state in index_states.items()},
        }

    normalized_pairs = _normalise_combined_pairs(pairs)
    labels = {"bowtie": "Bowtie 1", "blast": "NCBI BLAST+"}
    label_text = " + ".join(labels[key] for key in available_engines)
    job = executor.submit(
        "specificity_check",
        _run_combined_specificity,
        metadata={
            "genome_id": genome_id,
            "pair_count": len(normalized_pairs),
            "primer3_candidate_count": (prefilter_metadata or {}).get("input_count"),
            "screening_prefilter": prefilter_metadata,
            "index_preparation": "before_scan",
            "index_status": index_states,
            "engine": label_text,
            "engines": [labels[key] for key in available_engines],
            "automatic": True,
            "parent_design_job_id": design_job_id,
        },
        priority="normal",
        dedupe_key=(
            f"automatic-combined:{design_job_id}:{genome_id}:"
            f"{','.join(available_engines)}:{max_bowtie_mismatches}:{max_blast_mismatches}"
        ),
        genome_id=genome_id,
        pairs=normalized_pairs,
        engines=available_engines,
        bowtie_params={"max_mismatches": max(0, min(3, int(max_bowtie_mismatches))), "site_limit": 100},
        blast_params={
            "max_mismatches": max(0, min(5, int(max_blast_mismatches))),
            "site_limit": 100,
            "max_amplicon_length": 5000,
        },
    )
    status = job.status or "queued"
    if "blast" not in available_engines:
        message = "Bowtie evidence queued; BLAST is unavailable, so no authoritative specificity verdict is possible."
    elif "bowtie" not in available_engines:
        message = "Whole-genome BLAST verification queued; optional Bowtie evidence is unavailable."
    else:
        message = "Whole-genome Bowtie and BLAST verification queued; reusable indexes will be checked before both scans."
    response = {
        "specificity_job_id": job.job_id,
        "specificity_job_ids": [{"job_id": job.job_id, "engine": label_text}],
        "specificity_status": status,
        "specificity_index_status": {key: state.get("status", "unknown") for key, state in index_states.items()},
        "specificity_engine": label_text,
        "specificity_authoritative_engine": AUTHORITATIVE_ENGINE,
        "specificity_message": message,
        "bowtie_status": status if "bowtie" in available_engines else "unavailable",
        "bowtie_scope": "whole_genome" if "bowtie" in available_engines else None,
        "bowtie_message": "Whole-genome Bowtie verification queued for background ranking." if "bowtie" in available_engines else None,
        "bowtie_summary": None,
        "bowtie_error": unavailable.get("bowtie"),
        "blast_status": status if "blast" in available_engines else "unavailable",
        "blast_scope": "whole_genome" if "blast" in available_engines else None,
        "blast_message": "Whole-genome BLAST verification queued for background ranking." if "blast" in available_engines else None,
        "blast_summary": None,
        "blast_error": unavailable.get("blast"),
    }
    if unavailable:
        response["specificity_error"] = "; ".join(f"{key}: {message}" for key, message in unavailable.items())
    return response
