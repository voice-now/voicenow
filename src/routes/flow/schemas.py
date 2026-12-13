"""Flow routes — request bodies.

Imported by :mod:`src.unified_server_flow_routes`; see the package docstring of
:mod:`src.routes.flow` for the split layout.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ------------------------------------------------------------------ models --


class FlowPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The step-list body (``flow``) is unchanged. A version-2 graph is saved
    # with ``flow_graph``; exactly one of the two must be present.
    flow: dict[str, Any] | None = None
    flow_graph: dict[str, Any] | None = None


class FlowMigrate(BaseModel):
    """Preview (``apply: False``) or write (``apply: True``) the converted graph."""

    model_config = ConfigDict(extra="forbid")
    apply: bool = False


class ApplyTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: str
    vertical: str = ""
    # Existing Studio/editor clients can apply a template without changing the contact.
    admin_phone: str = ""
    request_id: UUID | None = None
    replace_existing: bool = False


class OnboardingTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Deprecated client field, accepted for old dashboard bundles but ignored:
    # the business always comes from the verified session.
    tenant_id: UUID | None = None
    template: str
    admin_phone: str = Field(max_length=32)
    request_id: UUID


class FlowTest(BaseModel):
    """Uji agen: ucapan pelanggan yang akan diputar ulang (F8)."""

    utterances: list[str] = Field(default_factory=list, max_length=40)
    flow: dict[str, Any] | None = None


class FlowPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flow: dict[str, Any] | None = None


class AutomationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: str = ""
    status: str = "draft"


class AutomationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: dict[str, Any] | None = None
    status: str | None = None


class DryRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, str] = Field(default_factory=dict)
    sample: dict[str, Any] = Field(default_factory=dict)
