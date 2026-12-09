"""Orchestration entry point for the one-paste WhatsApp wizard.

The API routes and the CLI call only this module. The steps live in
:mod:`src.meta_onboarding.steps`, persistence in :mod:`src.meta_onboarding.store`
and failure mapping in :mod:`src.meta_onboarding.errors`; this facade keeps one
import for callers and one obvious place to read the order of the work.
"""

from __future__ import annotations

from src.meta_onboarding.errors import ServiceError, map_error
from src.meta_onboarding.status import (
    disconnect,
    install_facts,
    reset,
    skip,
    state,
    status,
)
from src.meta_onboarding.steps import (
    bind,
    discover,
    link,
    prove_inbound,
    register_number,
    register_webhook,
    save_secrets,
)
from src.meta_onboarding.store import app_secret_for_tenant

# Keep the private alias the tests and older callers use.
_map = map_error

__all__ = [
    "ServiceError",
    "app_secret_for_tenant",
    "bind",
    "discover",
    "disconnect",
    "install_facts",
    "link",
    "prove_inbound",
    "register_number",
    "register_webhook",
    "reset",
    "save_secrets",
    "skip",
    "state",
    "status",
]
