"""Ticket routes — request bodies.

Imported by :mod:`src.unified_server_tickets_routes`; see the package docstring
of :mod:`src.routes.tickets` for the split layout.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class CreateTicketBody(BaseModel):
    vertical: str = "villa"
    call_id: str | None = None
    slots: dict[str, Any]
    confirmed: bool = False


class UpdateTicketBody(BaseModel):
    slots: dict[str, Any] | None = None
    status: str | None = None
    notes: str | None = None


class ManualCallFollowupBody(BaseModel):
    outcome: str
    note: str
    idempotency_key: str


class WaIntentBody(BaseModel):
    action: str
    message: str | None = None
    idempotency_key: str
    set_ticket_status: bool | None = None
    # Flag klarifikasi yang direview staf di UI (draft server menandainya).
    # Disimpan di intent supaya pengiriman ulang pesan klarifikasi TIDAK
    # menaikkan status tiket ke confirmed (bug ditemukan E2E 24 Okt).
    clarification: bool | None = None


class WaIntentReviseBody(BaseModel):
    message: str


class WaIntentResolveBody(BaseModel):
    outcome: str
    note: str | None = None


class WaIntentContainerBody(BaseModel):
    """Body proxy host→container (addressing by call_id; auth = bearer tenant)."""
    ticket_call_id: str
    ticket_source: str | None = None
    action: str
    message: str | None = None
    idempotency_key: str
    created_by: str | None = None  # DIABAIKAN di container — audit dari JWT (R4)
    set_ticket_status: bool | None = None
    clarification: bool | None = None


class WaIntentContainerReviseBody(BaseModel):
    """Body proxy host→container utk revisi intent pending."""
    ticket_call_id: str
    ticket_source: str | None = None
    message: str


class WaIntentContainerResolveBody(BaseModel):
    """Body proxy host→container utk rekonsiliasi staf."""
    ticket_call_id: str
    ticket_source: str | None = None
    outcome: str
    note: str | None = None


# --- container-addressed (diproxy host; addressing by call_id) ---------------


class TicketSourceBody(BaseModel):
    ticket_call_id: str
    ticket_source: str


class TicketStateBody(TicketSourceBody):
    changes: UpdateTicketBody
