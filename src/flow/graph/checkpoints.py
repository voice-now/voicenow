"""The process-wide checkpoint store for graph conversations (run 2c5).

The timer tick has always opened its own checkpoint file (``--checkpoints``).
An inbound turn needs one too, or the next message in the conversation cannot
resume the thread it started. This module is that seam: one SQLite file per
process, named by ``FLOW_CHECKPOINTS_PATH`` (default
``data/flow_checkpoints.sqlite``), opened once and shared by every turn.

The file holds checkpoints for every tenant; isolation is the thread key
(``f"{tenant_id}:{conversation_id}"``, see :mod:`src.flow.graph.identity`), not
the file. An operator who runs ``scripts/flow_timers_tick.py`` must point its
``--checkpoints`` at the same file so a timer resumes the thread the entry point
started; inbound timers are stored in the separate timer store
(``FLOW_TIMERS_PATH``, see :func:`src.flow.graph.timers.process_scheduler`), and
the tick resolves that store through :func:`src.flow.graph.timers.store_path` -
the same function the inbound scheduler uses, with no separate flag.

A store that cannot be opened is not swallowed here: the caller decides. The
orchestrator already treats a broken Flow as "answer with the model", while a
test that passes an explicit path gets the real error.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite import SqliteSaver

#: Environment variable that points every process at the checkpoint store.
STORE_ENV_VAR = "FLOW_CHECKPOINTS_PATH"

#: Store used when nothing is configured.
DEFAULT_STORE_PATH = "data/flow_checkpoints.sqlite"

_LOCK = threading.Lock()
_SAVERS: dict[str, SqliteSaver] = {}


def store_path(path: str | Path | None = None) -> Path:
    """The checkpoint store a process should use: explicit, configured, or default."""
    raw = str(path if path is not None else os.environ.get(STORE_ENV_VAR, "")).strip()
    return Path(raw) if raw else Path(DEFAULT_STORE_PATH)


def checkpointer(path: str | Path | None = None) -> BaseCheckpointSaver:
    """The shared saver for ``path`` (created on first use)."""
    target = store_path(path)
    key = str(target)
    with _LOCK:
        saver = _SAVERS.get(key)
        if saver is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(
                str(target), timeout=30.0, check_same_thread=False
            )
            saver = SqliteSaver(conn)
            saver.setup()
            _SAVERS[key] = saver
        return saver


def reset(path: str | Path | None = None) -> None:
    """Close and forget the cached saver(s); tests and shutdown only."""
    with _LOCK:
        targets = [str(store_path(path))] if path is not None else list(_SAVERS)
        for key in targets:
            saver: Any = _SAVERS.pop(key, None)
            if saver is not None:
                try:
                    saver.conn.close()
                except sqlite3.Error:  # pragma: no cover - close on a dead handle
                    pass


__all__ = [
    "DEFAULT_STORE_PATH",
    "STORE_ENV_VAR",
    "checkpointer",
    "reset",
    "store_path",
]
