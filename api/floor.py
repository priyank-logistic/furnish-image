import os
import uuid
from fastapi import APIRouter, Depends, UploadFile, File, Form
from fastapi.responses import JSONResponse, FileResponse
from .db import (
    log_job_to_db,
    fetch_job_details,
    company_may_generate,
    save_job_input_images,
    resolve_image_path,
)
from .gpu import gpu_is_available
from .tenant import tenant_id_form

router = APIRouter(tags=["Floor"])

_VALID_TYPES = frozenset({"tiles", "wooden"})

_STATUS_MSG = {
    "pending":    "Job is queued and waiting to be processed.",
    "processing": "Job is currently being processed by ComfyUI.",
    "completed":  "Image generation completed successfully.",
    "failed":     "Image generation failed.",
}


@router.post("/floor-edit")
async def process_floor_edit(
    source_image: UploadFile = File(..., description="Room image containing the floor"),
    reference_image: UploadFile = File(..., description="Reference flooring material / design"),
    floor_type: str = Form(..., description="Flooring style: tiles | wooden"),
    company_id: str | None = Form(None),
    tenant_id: str | None = Depends(tenant_id_form),
):
    """
    Replace the floor in the source room using the reference flooring look.
    floor_type selects the prompt and storage folder:
      - tiles → floor/tiles + prompts/floor/tiles.txt
      - wooden → floor/wooden + prompts/floor/wooden.txt
    """
    floor_type = (floor_type or "").strip().lower()
    if floor_type not in _VALID_TYPES:
        return JSONResponse(
            status_code=400,
            content={
                "status": "error",
                "message": "floor_type must be 'tiles' or 'wooden'",
            },
        )

    ok, gpu_msg = gpu_is_available()
    if not ok:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "message": gpu_msg},
        )

    allowed, quota, limit_err = company_may_generate(company_id, tenant_id)
    if not allowed:
        status_code = 400 if limit_err == "company_id is required" else 429
        body = {"status": "error", "message": limit_err}
        if quota:
            body.update(used=quota["used"], max=quota["max"], remaining=quota["remaining"])
        return JSONResponse(status_code=status_code, content=body)

    job_type = f"floor/{floor_type}"

    try:
        job_id = str(uuid.uuid4())
        source_img_name, ref_img_name = save_job_input_images(
            company_id,
            job_id,
            source_image.file,
            source_image.filename,
            job_type=job_type,
            ref_file=reference_image.file,
            ref_filename=reference_image.filename,
            tenant_id=tenant_id,
        )

        estimate = log_job_to_db(
            job_id,
            source_img_name,
            ref_img_name,
            job_type=job_type,
            company_id=company_id,
            tenant_id=tenant_id,
        )
        return JSONResponse(
            status_code=200,
            content={
                "status": "pending",
                "message": "Floor job queued",
                "job_id": job_id,
                "floor_type": floor_type,
                "estimated_completion_seconds": estimate,
            },
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})


@router.get("/floor-by-job/{job_id}")
def get_floor_by_job(job_id: str):
    job = fetch_job_details(job_id)

    if not job:
        return JSONResponse(
            status_code=404,
            content={
                "status": "error",
                "message": "Job not found",
            },
        )

    status, err, output_filename, _type = job

    if status in ["pending", "processing"]:
        return JSONResponse(
            status_code=200,
            content={
                "status": status,
                "message": f"Job is {status}",
            },
        )

    if status == "failed":
        return JSONResponse(
            status_code=200,
            content={
                "status": "failed",
                "message": err or "Job failed",
            },
        )

    if status == "completed":
        if not output_filename:
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": "Output filename is missing.",
                },
            )

        file_path = resolve_image_path(output_filename)

        if file_path and os.path.exists(file_path):
            return FileResponse(file_path)

        return JSONResponse(
            status_code=404,
            content={
                "status": "error",
                "message": "Floor image file not found on disk.",
            },
        )

    return JSONResponse(
        status_code=200,
        content={
            "status": status,
            "message": _STATUS_MSG.get(status, f"Unknown job status: {status}"),
        },
    )
