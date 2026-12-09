"""One-paste WhatsApp onboarding for a self-hosted install.

The package keeps one responsibility per module:

* :mod:`src.meta_onboarding.state` — stages, transitions, storage, idempotency;
* :mod:`src.meta_onboarding.discover` — the four WABA discovery paths;
* :mod:`src.meta_onboarding.subscribe` — ``subscribed_apps`` write and read-back;
* :mod:`src.meta_onboarding.webhook` — app-level webhook registration and read-back;
* :mod:`src.meta_onboarding.verify` — shape checks, ``debug_token``, public URL probe;
* :mod:`src.meta_onboarding.service` — orchestration, the only module routes and the
  CLI call;
* :mod:`src.meta_onboarding.cli` — ``python -m src.meta_onboarding``.

Nothing in this package logs, returns or stores a raw token, App secret or PIN.
"""

from __future__ import annotations

__all__ = ["cli", "discover", "service", "state", "subscribe", "verify", "webhook"]
