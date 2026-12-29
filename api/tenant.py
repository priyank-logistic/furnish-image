"""Optional tenant_id request parameter, shared by all endpoints."""

from fastapi import Form, HTTPException, Query

from .db import normalize_tenant_id

_DESCRIPTION = "Optional tenant ID. When omitted, data is scoped by company_id only."


def _parse(tenant_id: str | None) -> str | None:
    try:
        return normalize_tenant_id(tenant_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def tenant_id_form(
    tenant_id: str | None = Form(None, description=_DESCRIPTION),
) -> str | None:
    return _parse(tenant_id)


def tenant_id_query(
    tenant_id: str | None = Query(None, description=_DESCRIPTION),
) -> str | None:
    return _parse(tenant_id)
