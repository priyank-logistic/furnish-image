import os

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, FileResponse

from .db import (
    DATABASE_URL,
    fetch_job_details,
    fetch_last_generation,
    get_company_generation_quota,
    normalize_company_id,
    resolve_image_path,
)

router = APIRouter(tags=["Image usage and last generation"])


@router.get("/companies/{company_id}/generation-usage")
def get_generation_usage_for_company(company_id: str):
    if not DATABASE_URL:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": "DB not configured"},
        )
    normalized = normalize_company_id(company_id)
    if not normalized:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "company_id is required"},
        )
    quota = get_company_generation_quota(normalized)
    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "company_id": normalized,
            **quota,
        },
    )


@router.get("/companies/{company_id}/last-generation")
def get_last_generation_for_company(
    company_id: str,
    job_type: str | None = Query(
        None,
        description="Optional filter: curtain, sofa, wall, sofa-placement/simple/left, ...",
    ),
):
    if not DATABASE_URL:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": "DB not configured"},
        )
    normalized = normalize_company_id(company_id)
    if not normalized:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "company_id is required"},
        )

    job = fetch_last_generation(normalized, job_type=job_type.strip() if job_type else None)
    if not job:
        return JSONResponse(
            status_code=404,
            content={
                "status": "error",
                "message": "No generation found for this company",
            },
        )

    status = job["status"]
    base = {
        "company_id": normalized,
        "job_id": job["job_id"],
        "job_type": job["job_type"],
        "created_at": job["created_at"],
    }

    if status in ("pending", "processing"):
        return JSONResponse(
            status_code=200,
            content={
                "status": status,
                "message": f"Job is {status}",
                **base,
                "estimated_completion_seconds": job["estimated_completion_seconds"],
                "remaining_seconds": job["remaining_seconds"],
            },
        )

    if status == "failed":
        return JSONResponse(
            status_code=200,
            content={
                "status": "failed",
                "message": job.get("error_message") or "Job failed",
                **base,
            },
        )

    if status == "completed":
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                **base,
                "image_url": f"/jobs/{job['job_id']}/output",
            },
        )

    return JSONResponse(
        status_code=200,
        content={
            "status": status,
            "message": f"Unknown job status: {status}",
            **base,
        },
    )


@router.get("/jobs/{job_id}/output")
def get_job_output_image(job_id: str):
    job = fetch_job_details(job_id)
    if not job:
        return JSONResponse(
            status_code=404,
            content={"status": "error", "message": "Job not found"},
        )

    status, err, output_filename, _type = job

    if status in ("pending", "processing"):
        return JSONResponse(
            status_code=200,
            content={"status": status, "message": f"Job is {status}"},
        )

    if status == "failed":
        return JSONResponse(
            status_code=200,
            content={"status": "failed", "message": err or "Job failed"},
        )

    if status != "completed" or not output_filename:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": "Output filename is missing."},
        )

    file_path = resolve_image_path(output_filename)
    if file_path and os.path.exists(file_path):
        return FileResponse(file_path)

    return JSONResponse(
        status_code=404,
        content={"status": "error", "message": "Output image file not found on disk."},
    )
