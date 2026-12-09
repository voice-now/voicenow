from __future__ import annotations


class RetentionError(Exception):
    """Kondisi yang membatalkan seluruh operasi (bukan skip per target)."""

