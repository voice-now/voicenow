#!/usr/bin/env python3
"""Regenerate ``tests/golden/prompt_golden.json`` from the current prompt layer.

Run only for a deliberate, committed prompt change: the fixture is the
behaviour lock for the prompt-layer refactor. Usage::

    python scripts/regen_prompt_golden.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "golden" / "prompt_golden.json"


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from tests.prompt_golden_cases import render_all

    rendered = render_all()
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(
        json.dumps(rendered, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {len(rendered)} golden cases to {FIXTURE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
