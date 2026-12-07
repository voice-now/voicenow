"""DATA-POLICY — GET /api/policy (read-only, public metadata).

Kontrak: runs/DATA-POLICY/shared-contract.json §policy_metadata. Tidak ada
endpoint mutasi: default candidate/null; aktivasi hanya lewat
activate_policy_state runtime yang dilindungi (tidak dipanggil dari route
mana pun) dan dibaca di sini via effective_policy (tahan restart, tanpa
edit source).
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from src.policy_metadata import effective_policy

router = APIRouter(tags=["policy"])


@router.get("/api/policy")
def get_policy() -> JSONResponse:
    return JSONResponse(effective_policy())
