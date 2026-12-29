import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from api.db import save_measurement_job, storage_abs_path
from api.gpu import gpu_is_available
from api.measurement_service.extractors import analyze_document
from api.measurement_service.storage import save_measurement_image
from api.tenant import tenant_id_form

router = APIRouter(prefix="/measurement", tags=["Measurement"])


class AreaOut(BaseModel):
    reference_text: str = ""
    measurement_unit: str = ""
    width: str = ""
    height: str = ""
    quantity: int = 1
    note: str = ""


class RoomOut(BaseModel):
    area_name: str
    areas: list[AreaOut]


class AnalyzeResponse(BaseModel):
    project_id: str
    company_id: str
    rooms: list[RoomOut]


@router.post("/analyze", response_model=AnalyzeResponse, summary="Extract measurements from an image")
async def analyze(
    file: UploadFile = File(..., description="Measurement sheet or notebook photo"),
    doc_type: str = Form("NOTEBOOK", description="Type NOTEBOOK or TABLESHEET"),
    project_id: str = Form(..., description="Project ID"),
    company_id: str = Form(..., description="Company ID"),
    tenant_id: str | None = Depends(tenant_id_form),
):
    ok, _gpu_msg = gpu_is_available()
    if not ok:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "message": (
                    "Measurement reading is temporarily unavailable due to high demand. "
                    "Please try again in a few minutes."
                ),
            },
        )

    doc_type = (doc_type or "").strip().upper()
    if doc_type not in ("NOTEBOOK", "TABLESHEET"):
        raise HTTPException(
            status_code=400,
            detail='doc_type must be "NOTEBOOK" or "TABLESHEET"',
        )

    project_id = (project_id or "").strip()
    company_id = (company_id or "").strip()
    if not project_id or not company_id:
        raise HTTPException(
            status_code=400,
            detail="project_id and company_id are required",
        )

    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=400,
            detail=f"Expected an image file, got content_type={file.content_type!r}",
        )

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    measurement_id = str(uuid.uuid4())
    image_path = save_measurement_image(
        company_id,
        project_id,
        doc_type,
        contents,
        file.filename,
        tenant_id=tenant_id,
    )

    abs_image = storage_abs_path(image_path)
    rooms = analyze_document(abs_image, doc_type)  # type: ignore[arg-type]
    if rooms is None:
        raise HTTPException(status_code=422, detail="Model did not return valid JSON")

    payload = {
        "project_id": project_id,
        "company_id": company_id,
        "rooms": rooms,
    }
    save_measurement_job(
        measurement_id,
        company_id,
        project_id,
        doc_type,
        image_path,
        payload,
        tenant_id=tenant_id,
    )
    return AnalyzeResponse(**payload)
