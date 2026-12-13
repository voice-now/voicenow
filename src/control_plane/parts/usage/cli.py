"""Usage — the ``python -m src.control_plane.usage`` command line.

Part of the :mod:`src.control_plane.usage` split; the facade re-exports every name here.
"""

from __future__ import annotations

import json

from src.control_plane.parts.usage.config import SPOOL_PATH
from src.control_plane.parts.usage.metering import flush_spool

# ---------------------------------------------------------------------------
# cli: python -m src.control_plane.usage flush
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="python -m src.control_plane.usage", description="Usage spool flush")
    sub = p.add_subparsers(dest="cmd", required=True)
    fl = sub.add_parser("flush", help="drain cache/usage_spool.jsonl into usage_events")
    fl.set_defaults(func=lambda _a: _cli_flush())
    sp = sub.add_parser("spool", help="show spool entries")
    sp.set_defaults(func=lambda _a: _cli_spool())
    args = p.parse_args(argv)
    return args.func(args)


def _cli_flush() -> int:
    res = flush_spool()
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("remaining", 0) == 0 else 1


def _cli_spool() -> int:
    if not SPOOL_PATH.exists():
        print(json.dumps({"entries": 0, "path": str(SPOOL_PATH)}))
        return 0
    lines = [l for l in SPOOL_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(json.dumps({"entries": len(lines), "path": str(SPOOL_PATH)}))
    for l in lines[:20]:
        print(l)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
