"""Tenant-scoped message templates. Templates never dispatch messages."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, field_validator

from src import storage
from src.tenant_scope import resolve_tenant

router = APIRouter(prefix="/api/message-templates", tags=["message-templates"])

class TemplateBody(BaseModel):
    name: str
    body: str

    @field_validator("name", "body")
    @classmethod
    def validate_text(cls, value: str, info):
        value = value.strip()
        limit = 120 if info.field_name == "name" else 1000
        if not value or len(value) > limit:
            raise ValueError(f"must contain 1 to {limit} characters")
        return value


def _tenant(request: Request) -> str:
    tenant = resolve_tenant(request)
    if not tenant:
        raise HTTPException(status_code=403, detail="no tenant")
    return tenant


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@router.get("")
def list_templates(request: Request) -> list[dict]:
    tenant = _tenant(request)
    with storage._conn() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id, name, body, created_at, updated_at FROM message_templates "
            "WHERE tenant_id=? ORDER BY name COLLATE NOCASE, id", (tenant,))]


@router.post("", status_code=201)
def create_template(request: Request, data: TemplateBody) -> dict:
    tenant = _tenant(request)
    now = _now()
    with storage._conn() as conn:
        cursor = conn.execute(
            "INSERT INTO message_templates (tenant_id,name,body,created_at,updated_at) VALUES (?,?,?,?,?)",
            (tenant, data.name, data.body, now, now))
        conn.commit()
        return {"id": cursor.lastrowid, "name": data.name, "body": data.body,
                "created_at": now, "updated_at": now}


@router.put("/{template_id}")
def update_template(request: Request, template_id: int, data: TemplateBody) -> dict:
    tenant = _tenant(request)
    now = _now()
    with storage._conn() as conn:
        cursor = conn.execute("UPDATE message_templates SET name=?,body=?,updated_at=? WHERE id=? AND tenant_id=?",
                              (data.name, data.body, now, template_id, tenant))
        if not cursor.rowcount:
            raise HTTPException(status_code=404, detail="template not found")
        row = conn.execute("SELECT id,name,body,created_at,updated_at FROM message_templates WHERE id=? AND tenant_id=?",
                           (template_id, tenant)).fetchone()
        conn.commit()
        return dict(row)


@router.delete("/{template_id}", status_code=204)
def delete_template(request: Request, template_id: int) -> Response:
    tenant = _tenant(request)
    with storage._conn() as conn:
        cursor = conn.execute("DELETE FROM message_templates WHERE id=? AND tenant_id=?", (template_id, tenant))
        if not cursor.rowcount:
            raise HTTPException(status_code=404, detail="template not found")
        conn.commit()
    return Response(status_code=204)
