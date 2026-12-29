"""Save measurement uploads under storage/[{tenant}/]{company}/measurement/{project}/{tablesheet|notebook}/."""

from __future__ import annotations

import os
import re
from datetime import datetime

from api.db import STORAGE_DIR, company_storage_prefix, file_ext, normalize_company_id


def _safe_segment(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (value or "").strip())
    return cleaned.strip("._") or "unknown"


def doc_type_folder(doc_type: str) -> str:
    return "notebook" if doc_type.upper() == "NOTEBOOK" else "tablesheet"


def save_measurement_image(
    company_id: str,
    project_id: str,
    doc_type: str,
    file_obj,
    filename: str | None,
    tenant_id: str | None = None,
) -> str:
    """
    Write upload to:
      storage/[{tenant_id}/]{company_id}/measurement/{project_id}/{tablesheet|notebook}/{YYYYMMDD_HHMMSS}.ext
    Returns relative path from storage/.
    """
    company_id = normalize_company_id(company_id) or _safe_segment(company_id)
    project_id = _safe_segment(project_id)
    folder = doc_type_folder(doc_type)
    ext = file_ext(filename, ".png")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"{stamp}{ext}"
    rel_path = os.path.join(
        company_storage_prefix(company_id, tenant_id), "measurement", project_id, folder, name
    )
    abs_path = os.path.join(STORAGE_DIR, rel_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with open(abs_path, "wb") as out:
        out.write(file_obj.read() if hasattr(file_obj, "read") else file_obj)
    return rel_path
