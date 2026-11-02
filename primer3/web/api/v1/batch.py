"""Batch design endpoints."""

import json
import logging

import pandas as pd
from fastapi import APIRouter, Request
from fastapi.responses import Response

from ...errors import NotFoundError, ValidationError
from ...input_limits import enforce_text_length
from ...primer3_args import validate_raw_primer3_args
from ...repositories.job_repository import get_job_repository
from ...services.batch_service import get_batch_service
from ...services.export_service import get_export_service
from ...services.quality_service import get_quality_service
from ...upload_limits import read_upload_limited
from ...workers import get_executor

logger = logging.getLogger(__name__)
router = APIRouter(tags=["batch"])


def _member_type_error(index: int, field: str, value, expected: str) -> ValidationError:
    """Build the 422 for a ``designs[i].<field>`` whose value type is unusable.

    The index and the dotted field name travel in ``details`` so a client can
    point at the offending row instead of guessing from the message.
    """
    return ValidationError(
        f"designs[{index}].{field} must be {expected}, got {type(value).__name__}",
        details={
            "field": f"designs[{index}].{field}",
            "index": index,
            "expected": expected,
            "actual": type(value).__name__,
        },
    )


def _batch_text_member(value, index: int, field: str) -> str:
    """Normalise a ``name`` / ``preset_id`` cell to text.

    ``batch_service.process_batch`` feeds these cells to ``str()`` for display
    only, so every scalar is fine; a list or dict is not, because it lands in a
    DataFrame column and ``pd.notna`` raises on it from a line outside the
    per-row ``try`` -- which fails the whole batch, not just the bad row.
    """
    if value is None or isinstance(value, str):
        return "" if value is None else value
    if isinstance(value, (int, float, bool)):
        return str(value)
    raise _member_type_error(index, field, value, "a string")


def _batch_product_bound(value, index: int, field: str) -> float:
    """Validate one product-size bound as a real number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _member_type_error(index, field, value, "a number")
    if value < 1:
        raise ValidationError(
            f"designs[{index}].{field} must be at least 1, got {value}",
            details={
                "field": f"designs[{index}].{field}",
                "index": index,
                "expected": "number >= 1",
                "actual": value,
            },
        )
    return value


def _parse_text_input(text: str) -> pd.DataFrame:
    """Parse pasted text (one sequence per line or FASTA) into a DataFrame."""
    rows = []
    current_name = None
    current_seq = []

    def flush():
        seq = "".join(current_seq).replace(" ", "").upper()
        if seq:
            rows.append({"name": current_name or f"seq_{len(rows)+1}", "sequence": seq})

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if current_name is not None or current_seq:
                flush()
            current_name = line[1:].strip() or None
            current_seq = []
        else:
            if current_name is None and not current_seq and "," in line:
                parts = [p.strip() for p in line.split(",", 1)]
                if len(parts) == 2 and len(parts[1]) > 3:
                    rows.append(
                        {
                            "name": parts[0] or f"seq_{len(rows) + 1}",
                            "sequence": parts[1].upper().replace(" ", ""),
                        }
                    )
                    continue
            current_seq.append(line)

    if current_name is not None or current_seq:
        flush()

    if not rows:
        raise ValidationError("No valid sequences found in input text")
    return pd.DataFrame(rows)


@router.post("/batch/design")
async def batch_design(request: Request):
    """Submit a batch design job.

    Accepts either:
    - multipart/form-data with a CSV/TSV file upload (field: file)
    - application/json with {"designs": [...]} or {"text": "..."}
    """
    executor = get_executor()
    service = get_batch_service()
    content_type = request.headers.get("content-type", "")

    table_data = None
    filename = "input.csv"
    params: dict = {}
    preset_id = "qpcr"

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upfile = form.get("file")
        if upfile is None or not hasattr(upfile, "filename"):
            raise ValidationError("No file uploaded. Send a 'file' field in multipart/form-data.")
        data = await read_upload_limited(upfile)
        filename = upfile.filename or "input.csv"
        table_data = data
        preset_id = str(form.get("preset_id", "qpcr"))
        sequence_column = str(form.get("sequence_column", "sequence"))
        name_column = str(form.get("name_column", "name"))
        params_json = str(form.get("params_json", "{}"))
        if params_json:
            try:
                parsed_params = json.loads(params_json)
            except json.JSONDecodeError:
                # Unchanged behaviour: malformed JSON falls back to defaults.
                parsed_params = {}
            if not isinstance(parsed_params, dict):
                raise ValidationError(
                    f"params_json must be a JSON object, got {type(parsed_params).__name__}",
                    details={
                        "field": "params_json",
                        "expected": "object",
                        "actual": type(parsed_params).__name__,
                    },
                )
            params = parsed_params
        params["sequence_column"] = sequence_column
        params["name_column"] = name_column
        params["filename"] = filename

    elif content_type.startswith("application/json"):
        try:
            body = await request.json()
        except Exception:
            raise ValidationError("Invalid JSON body")
        if not isinstance(body, dict):
            raise ValidationError("Request body must be a JSON object")

        preset_id = body.get("preset_id", "qpcr")
        designs = body.get("designs")
        if designs and isinstance(designs, list):
            rows = []
            for i, d in enumerate(designs):
                if not isinstance(d, dict):
                    raise ValidationError(
                        f"designs[{i}] must be a JSON object, got {type(d).__name__}",
                        details={
                            "field": f"designs[{i}]",
                            "index": i,
                            "expected": "object",
                            "actual": type(d).__name__,
                        },
                    )
                seq = d.get("sequence", "")
                if not seq:
                    continue
                row = {
                    "sequence": seq,
                    "name": _batch_text_member(d.get("name", f"seq_{i+1}"), i, "name"),
                }
                if d.get("preset_id"):
                    row["preset_id"] = _batch_text_member(d["preset_id"], i, "preset_id")
                if d.get("product_min") is not None and d.get("product_max") is not None:
                    product_min = _batch_product_bound(d["product_min"], i, "product_min")
                    product_max = _batch_product_bound(d["product_max"], i, "product_max")
                    if product_min > product_max:
                        raise ValidationError(
                            f"designs[{i}].product_min ({product_min}) must not exceed "
                            f"product_max ({product_max})",
                            details={
                                "field": f"designs[{i}].product_min",
                                "index": i,
                                "expected": "product_min <= product_max",
                                "actual": {"product_min": product_min, "product_max": product_max},
                            },
                        )
                    row["product_min"] = product_min
                    row["product_max"] = product_max
                rows.append(row)
            if not rows:
                raise ValidationError("No valid sequences in designs array")
            table_data = pd.DataFrame(rows)
            filename = "batch_input.json"
        elif body.get("text"):
            text = body["text"]
            if not isinstance(text, str):
                raise ValidationError(
                    f"text must be a string, got {type(text).__name__}",
                    details={"field": "text", "expected": "string", "actual": type(text).__name__},
                )
            table_data = _parse_text_input(text)
            filename = "paste_input.txt"
        else:
            raise ValidationError("Provide either a file upload (multipart) or JSON body with designs/text")
        params = body.get("params") if isinstance(body.get("params"), dict) else {}
        params["filename"] = filename
        params["sequence_column"] = "sequence"
        params["name_column"] = "name"
    else:
        raise ValidationError(
            f"Unsupported Content-Type: {content_type}. Use multipart/form-data or application/json."
        )

    if isinstance(params.get("global_args"), dict):
        try:
            validate_raw_primer3_args(params["global_args"], context="batch global_args")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
    params["preset_id"] = preset_id

    job = executor.submit(
        "batch_design",
        service.process_batch,
        metadata={"filename": filename, "genome_id": params.get("genome_id")},
        priority="background",
        table_data=table_data,
        params=params,
    )
    return {"job_id": job.job_id, "status": job.status}


@router.get("/batch/{job_id}")
def get_batch_job(request: Request, job_id: str):
    """Get batch job status and partial results."""
    repo = get_job_repository()
    job_dict = repo.get(job_id, owner_id=getattr(request.state, "job_owner", None))
    if not job_dict:
        raise NotFoundError("Job", job_id)

    # Add batch-specific summary if completed
    result = job_dict.get("result")
    if result and isinstance(result, dict):
        summary = {
            "total_rows": result.get("total_rows", 0),
            "successful_rows": result.get("successful_rows", 0),
            "failed_rows": result.get("failed_rows", 0),
            "total_pairs": sum(
                r.get("pair_count", 0)
                for r in result.get("rows", [])
                if r.get("status") == "ok"
            ),
        }
        rows_summary = []
        for r in result.get("rows", []):
            rows_summary.append({
                "row_id": r.get("row_id"),
                "name": r.get("name"),
                "status": r.get("status"),
                "error": r.get("error"),
                "pair_count": r.get("pair_count", 0),
                "pairs_preview": (r.get("pairs") or [])[:2],
            })
        job_dict["batch_summary"] = summary
        job_dict["rows_preview"] = rows_summary

    return job_dict


@router.post("/quality/analyze")
def quality_analyze(body: dict):
    """Analyze primer-pair quality and optional qPCR validation evidence."""
    service = get_quality_service()
    left_seq = body.get("left_sequence", "")
    right_seq = body.get("right_sequence", "")
    if not left_seq or not right_seq:
        raise ValidationError("Both left_sequence and right_sequence are required")
    enforce_text_length(left_seq, "left_sequence")
    enforce_text_length(right_seq, "right_sequence")

    supported = (
        "mv_conc", "dv_conc", "dntp_conc", "dna_conc", "temp_c",
        "dmso_conc", "dmso_fact", "formamide_conc", "max_nn_length", "max_loop",
        "tm_method", "salt_correction_method", "salt_corrections_method", "mismatch_rate",
    )
    thermo_params = {key: body[key] for key in supported if key in body}
    optional = {
        key: body[key]
        for key in (
            "left_tm", "right_tm", "left_gc", "right_gc", "product_size", "product_sequence", "assay_type",
            "efficiency_percent", "efficiency", "standard_curve_r2", "r2",
            "ntc_clean", "melt_curve_single_peak", "no_rt_control",
        )
        if key in body
    }
    return service.analyze_pair_quality(left_seq, right_seq, **thermo_params, **optional)


@router.post("/analysis/export")
def export_analysis(body: dict, format: str = "xlsx", analysis_type: str = "analysis"):
    """Export a completed quality or thermodynamic analysis as a workbook."""
    result = body.get("result")
    if not result:
        raise ValidationError("Analysis result is required for export")
    if isinstance(result, dict):
        result = {
            key: (json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, (dict, list)) else value)
            for key, value in result.items()
        }
    content, media_type, filename = get_export_service().export(result, format, f"primer3-{analysis_type.lower()}")
    return Response(content=content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/exports/{job_id}")
def export_results(request: Request, job_id: str, format: str = "csv", layout: str = "pairs"):
    """Export job results as CSV/TSV."""
    repo = get_job_repository()
    job = repo.get(job_id, owner_id=getattr(request.state, "job_owner", None))
    if not job:
        raise NotFoundError("Job", job_id)

    result = job.get("result") or {}
    data = result.get("data", result) if isinstance(result, dict) else result

    if not data:
        raise ValidationError(f"Job {job_id} has no results to export")

    export_svc = get_export_service()
    if format.lower() in ("xlsx", "excel") and layout.lower() in ("primers", "oligos") and isinstance(data, dict) and "pairs" in data:
        content = export_svc.to_xlsx(export_svc.primers_to_dataframe(data))
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"primer3-{job_id[:8]}-primers.xlsx"
    else:
        content, media_type, filename = export_svc.export(data, format, f"primer3-{job_id[:8]}")
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
