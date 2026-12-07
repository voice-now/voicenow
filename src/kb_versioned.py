"""KB-01 — tulis knowledge.yaml ber-versi: snapshot NNNN.yaml + .bak + atomic replace.

Satu implementasi untuk dua pemanggil:
- ``src.unified_server_knowledge_routes._write_versioned`` (jalur admin PUT /api/knowledge
  di dalam container/server) — path dari resolver runtime.
- ``src.control_plane.provision.docker_exec_write_knowledge_versioned`` (roll-out
  re-render) — memanggil modul ini DI DALAM container via
  ``docker exec -i <cname> uv run --no-sync python -m src.kb_versioned``.

Prinsip KB derived state (Opsi A): roll-out menulis ulang KB dari render;
snapshot ber-versi = jaring rollback atas kondisi sebelumnya.
"""
from __future__ import annotations

from pathlib import Path

# Path default konteks container (provision menulis di sini via python -m).
DEFAULT_KB_PATH = Path("/app/data/knowledge.yaml")
DEFAULT_VERSIONS_DIR = Path("/app/data/knowledge_versions")


def _list_versions(versions_dir: Path) -> list[int]:
    if not versions_dir.is_dir():
        return []
    return sorted(int(p.stem) for p in versions_dir.glob("[0-9][0-9][0-9][0-9].yaml"))


def write_versioned(kb_path: Path, versions_dir: Path, yaml_text: str) -> int:
    """Tulis snapshot NNNN.yaml bertambah + current atomik. Return nomor versi.

    version N = max(NNNN yang ada) + 1, mulai 0001. Snapshot dan current
    identik, dengan ``version: N`` di-inject ke YAML-nya.
    """
    import os
    import sys
    import tempfile

    import yaml as _yaml

    data = _yaml.safe_load(yaml_text) or {}
    versions = _list_versions(versions_dir)
    n = versions[-1] + 1 if versions else 1
    data["version"] = n
    text = _yaml.safe_dump(data, allow_unicode=True, sort_keys=False)

    versions_dir.mkdir(parents=True, exist_ok=True)
    (versions_dir / f"{n:04d}.yaml").write_text(text, encoding="utf-8")

    if kb_path.exists():
        try:
            bak = kb_path.parent / "knowledge.bak"
            bak.write_text(kb_path.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError as e:
            print(f"[kb_versioned] backup current gagal (lanjut): {e}", file=sys.stderr)

    fd, tmp = tempfile.mkstemp(dir=str(kb_path.parent), suffix=".yaml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, kb_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return n


def _main() -> int:
    """CLI dalam-container: YAML dari stdin → tulis ber-versi → cetak version=N."""
    import sys

    text = sys.stdin.read()
    if not text.strip():
        print("[kb_versioned] stdin kosong — tidak ada yang ditulis", file=sys.stderr)
        return 2
    n = write_versioned(DEFAULT_KB_PATH, DEFAULT_VERSIONS_DIR, text)
    print(f"version={n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
