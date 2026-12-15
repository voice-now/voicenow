"""Facade router OSS Agent Studio.

Route handler berada di :mod:`src.routes.agent.studio`. Modul tipis ini
mengekspor ``router`` dan helper penyimpanan tenant yang dapat di-patch test,
serta meneruskan resolusi tenant ketat dari :mod:`src.routes.agent.shared`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from src.routes.agent import shared as _shared
from src.tenant_scope import TenantResolutionError, resolve_tenant_strict

_ORIGINAL_RESOLVER = resolve_tenant_strict


def _iso_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _tenant_row(tenant_id: str) -> dict[str, Any] | None:
    return _shared._fetch_tenant_row(tenant_id)


def _patch_tenant(tenant_id: str, cols: dict[str, Any]) -> bool:
    return _shared._update_tenant_cols(tenant_id, cols)


def _tid_or_http(request: Any) -> str:
    """Resolusi tenant ketat; patch ``resolve_tenant_strict`` tetap dihormati."""
    resolver = resolve_tenant_strict
    if resolver is _ORIGINAL_RESOLVER:
        return _shared._tid_or_http(request)
    try:
        return resolver(request)
    except TenantResolutionError as exc:
        if exc.kind == "infra":
            raise HTTPException(
                status_code=503,
                detail="tenant store unreachable — reload the page",
            ) from None
        raise HTTPException(status_code=403, detail="no tenant") from None


from src.routes.agent.studio import (  # noqa: E402, F401 - re-exported namespace
    BlueprintBody,
    RunTestsBody,
    TemplateApplyBody,
    _LLM_PRESET_CODES,
    _LLM_PRESET_ROWS,
    _PLAN_KEY,
    _PLAN_VALUE,
    _TESTING_LIMIT_KEY,
    _blueprint_of,
    _execute_scenario,
    _oss_features,
    _parse_blueprint,
    _synthesize_blueprint,
    _template_for_vertical,
    apply_template,
    compile_procedures,
    create_procedure,
    create_test,
    delete_procedure,
    delete_test,
    get_blueprint,
    get_template,
    insights_evaluations,
    insights_topics,
    list_llm_presets,
    list_procedures,
    list_templates,
    list_test_results,
    list_tests,
    publish_blueprint,
    put_blueprint,
    router,
    run_tests,
    update_procedure,
    update_test,
)
