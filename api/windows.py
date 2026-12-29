import os
import shutil
import tempfile
import uuid
from fastapi import APIRouter, Depends, UploadFile, File, Form
from fastapi.responses import JSONResponse, FileResponse
from .db import (
    log_job_to_db,
    fetch_job_details,
    company_may_generate,
    save_job_input_images,
    resolve_image_path,
    storage_abs_path,
    job_image_relpath,
    file_ext,
    ROOT_DIR,
)
from .gpu import gpu_is_available
from .tenant import tenant_id_form
from .zebra_compose import compose_zebra_bands

router = APIRouter(tags=["Windows"])

_VALID_TYPES = frozenset({"american", "roller", "zebra_roller"})

# Temporary: dump composed zebra designs here for visual QA
# _ZEBRA_TEST_DIR = os.path.join(ROOT_DIR, "zebra_test_design")

_STATUS_MSG = {
    "pending":    "Job is queued and waiting to be processed.",
    "processing": "Job is currently being processed by ComfyUI.",
    "completed":  "Image generation completed successfully.",
    "failed":     "Image generation failed.",
}


def _save_extra_ref(rel_dir: str, role: str, upload: UploadFile) -> str:
    """Save an extra reference upload (e.g. reference_a) into an existing job folder."""
    upload.file.seek(0)
    rel = job_image_relpath(rel_dir, role, file_ext(upload.filename))
    with open(storage_abs_path(rel), "wb") as f:
        f.write(upload.file.read())
    return rel


@router.post("/windows-edit")
async def process_windows_edit(
    source_image: UploadFile = File(..., description="Room image containing the window"),
    reference_image: UploadFile = File(..., description="Reference fabric / covering design (fabric A for zebra_roller)"),
    curtain_type: str = Form(..., description="Window covering style: american | roller | zebra_roller"),
    company_id: str | None = Form(None),
    tenant_id: str | None = Depends(tenant_id_form),
    reference_image_1: UploadFile | None = File(
        None,
        description="Second fabric (required when curtain_type=zebra_roller)",
    ),
):
    """
    Apply a window covering to the source room using the reference fabric look.
    curtain_type selects the prompt and storage folder:
      - american → windows/american + prompts/windows/american.txt
      - roller → windows/roller + prompts/windows/roller.txt
      - zebra_roller → compose reference_image + reference_image_1 into a
        banded design; storage windows/zebra_roller + prompts/windows/zebra_roller.txt
    """
    curtain_type = (curtain_type or "").strip().lower()
    if curtain_type not in _VALID_TYPES:
        return JSONResponse(
            status_code=400,
            content={
                "status": "error",
                "message": "curtain_type must be 'american', 'roller', or 'zebra_roller'",
            },
        )

    if curtain_type == "zebra_roller" and reference_image_1 is None:
        return JSONResponse(
            status_code=400,
            content={
                "status": "error",
                "message": "reference image 2 is required for zebraroller",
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

    job_type = f"windows/{curtain_type}"

    try:
        job_id = str(uuid.uuid4())

        if curtain_type == "zebra_roller":
            reference_image.file.seek(0)
            reference_image_1.file.seek(0)
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                composed_path = tmp.name
            try:
                compose_zebra_bands(
                    reference_image.file,
                    reference_image_1.file,
                    composed_path,
                )
                # Temporary QA copy of the composed design (1.png, 2.png, ...)
                # os.makedirs(_ZEBRA_TEST_DIR, exist_ok=True)
                # existing = [
                #     int(f[:-4])
                #     for f in os.listdir(_ZEBRA_TEST_DIR)
                #     if f.endswith(".png") and f[:-4].isdigit()
                # ]
                # next_n = max(existing, default=0) + 1
                # shutil.copy2(
                #     composed_path,
                #     os.path.join(_ZEBRA_TEST_DIR, f"{next_n}.png"),
                # )
                source_img_name, ref_img_name = save_job_input_images(
                    company_id,
                    job_id,
                    source_image.file,
                    source_image.filename,
                    job_type=job_type,
                    ref_src_path=composed_path,
                    tenant_id=tenant_id,
                )
            finally:
                if os.path.exists(composed_path):
                    os.unlink(composed_path)

            # Keep original fabrics for audit alongside the composed reference
            rel_dir = os.path.dirname(source_img_name)
            _save_extra_ref(rel_dir, "reference_a", reference_image)
            _save_extra_ref(rel_dir, "reference_b", reference_image_1)
        else:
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
                "message": "Windows job queued",
                "job_id": job_id,
                "curtain_type": curtain_type,
                "estimated_completion_seconds": estimate,
            },
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})


@router.get("/windows-by-job/{job_id}")
def get_windows_by_job(job_id: str):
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
                "message": "Windows image file not found on disk.",
            },
        )

    return JSONResponse(
        status_code=200,
        content={
            "status": status,
            "message": _STATUS_MSG.get(status, f"Unknown job status: {status}"),
        },
    )
