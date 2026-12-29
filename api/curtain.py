import os
import uuid
import psycopg2
from fastapi import APIRouter, Depends, UploadFile, File, Form
from fastapi.responses import JSONResponse, FileResponse
from .db import (
    log_job_to_db,
    fetch_job_details,
    delete_job_files,
    company_may_generate,
    save_job_input_images,
    resolve_image_path,
    DATABASE_URL
)
from .gpu import gpu_is_available
from .tenant import tenant_id_form

router = APIRouter(tags=["Curtain"])

# Status messages shown per job state
_STATUS_MSG = {
    "pending":    "Job is queued and waiting to be processed.",
    "processing": "Job is currently being processed by ComfyUI.",
    "completed":  "Image generation completed successfully.",
    "failed":     "Image generation failed.",
}

@router.post("/curtain-edit")
async def process_curtain_edit(
    source_image: UploadFile = File(...),
    reference_image: UploadFile = File(...),
    company_id: str | None = Form(None),
    tenant_id: str | None = Depends(tenant_id_form),
):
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

    try:
        job_id = str(uuid.uuid4())
        source_img_name, ref_img_name = save_job_input_images(
            company_id,
            job_id,
            source_image.file,
            source_image.filename,
            job_type="curtain",
            ref_file=reference_image.file,
            ref_filename=reference_image.filename,
            tenant_id=tenant_id,
        )

        estimate = log_job_to_db(
            job_id,
            source_img_name,
            ref_img_name,
            job_type="curtain",
            company_id=company_id,
            tenant_id=tenant_id,
        )
        return JSONResponse(
            status_code=200,
            content={
                "status": "pending",
                "message": "Curtain job queued",
                "job_id": job_id,
                "estimated_completion_seconds": estimate,
            },
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

# @router.get("/curtain-status/{job_id}")
# def get_curtain_status(job_id: str):
    """Poll the current processing status of a curtain-edit job."""
    job = fetch_job_details(job_id)
    if not job:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Job not found"})

    status, error_msg, output_filename, _type = job
    response = {
        "job_id": job_id,
        "status": status,
        "message": _STATUS_MSG.get(status, status),
    }
    if status == "completed" and output_filename:
        response["output_image"] = output_filename
    if status == "failed" and error_msg:
        response["error"] = error_msg
    return JSONResponse(status_code=200, content=response)


@router.get("/curtain-by-job/{job_id}")
def get_curtain_by_job(job_id: str):
    job = fetch_job_details(job_id)

    if not job:
        return JSONResponse(
            status_code=404,
            content={
                "status": "error",
                "message": "Job not found"
            }
        )

    status, err, output_filename, _type = job

    # Pending or Processing
    if status in ["pending", "processing"]:
        return JSONResponse(
            status_code=200,
            content={
                "status": status,
                "message": f"Job is {status}"
            }
        )

    # Failed
    if status == "failed":
        return JSONResponse(
            status_code=200,
            content={
                "status": "failed",
                "message": err or "Job failed"
            }
        )

    # Completed
    if status == "completed":
        if not output_filename:
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": "Output filename is missing."
                }
            )

        file_path = resolve_image_path(output_filename)

        if file_path and os.path.exists(file_path):
            return FileResponse(file_path)

        return JSONResponse(
            status_code=404,
            content={
                "status": "error",
                "message": "Curtain image file not found on disk."
            }
        )

    # Unknown status
    return JSONResponse(
        status_code=200,
        content={
            "status": status,
            "message": f"Unknown job status: {status}"
        }
    )
# @router.delete("/curtain/{job_id}")
# def delete_curtain_job(job_id: str):
#     if not DATABASE_URL:
#         return JSONResponse(status_code=500, content={"status": "error", "message": "DB not configured"})
#     try:
#         conn = psycopg2.connect(DATABASE_URL)
#         cursor = conn.cursor()
#         cursor.execute("SELECT source_image_filename, reference_image_filename, output_image_filename FROM image_jobs WHERE id = %s", (job_id,))
#         job = cursor.fetchone()
        
#         if not job:
#             cursor.close()
#             conn.close()
#             return JSONResponse(status_code=404, content={"status": "error", "message": "Job not found"})
            
#         source_image, reference_image, output_image = job
#         cursor.execute("DELETE FROM image_jobs WHERE id = %s", (job_id,))
#         conn.commit()
#         cursor.close()
#         conn.close()
        
#         delete_job_files(source_image, reference_image, output_image)
#         return JSONResponse(status_code=200, content={"status": "success", "message": "Curtain job and images deleted"})
#     except Exception as e:
#         return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})
