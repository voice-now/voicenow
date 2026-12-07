"""KB-01 — modul tulis-ber-versi bersama (src/kb_versioned.py).

Kontrak:
- write_versioned: snapshot NNNN.yaml bertambah, `version: N` di-inject,
  knowledge.bak backup current lama, current ditulis atomik.
- _write_versioned knowledge_routes mendelegasikan ke modul ini (perilaku
  sama — test_knowledge_admin_gate yang men-pin jalur admin tetap hijau).
- CLI python -m src.kb_versioned: stdin YAML → tulis di path default → cetak
  `version=N`.
"""
from pathlib import Path

import yaml

from src.kb_versioned import write_versioned


def _setup(tmp_path: Path, existing_versions: int = 0):
    kb = tmp_path / "knowledge.yaml"
    kvd = tmp_path / "knowledge_versions"
    kb.write_text("version: 0\nidentity:\n  name: Villa Uji\n", encoding="utf-8")
    for i in range(1, existing_versions + 1):
        kvd.mkdir(parents=True, exist_ok=True)
        (kvd / f"{i:04d}.yaml").write_text(f"version: {i}\nidentity:\n  name: v{i}\n", encoding="utf-8")
    return kb, kvd


def test_pertama_menulis_versi_1(tmp_path):
    kb, kvd = _setup(tmp_path)
    n = write_versioned(kb, kvd, "identity:\n  name: Villa Uji\n  verbosity: seimbang\n")
    assert n == 1
    data = yaml.safe_load(kb.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["identity"]["name"] == "Villa Uji"
    assert (kvd / "0001.yaml").read_text(encoding="utf-8") == kb.read_text(encoding="utf-8")


def test_versi_bertambah_dan_bak(tmp_path):
    kb, kvd = _setup(tmp_path, existing_versions=3)
    lama = kb.read_text(encoding="utf-8")
    n = write_versioned(kb, kvd, "identity:\n  name: Villa Baru\n")
    assert n == 4
    assert (kvd / "0004.yaml").exists()
    assert (kb.parent / "knowledge.bak").read_text(encoding="utf-8") == lama
    data = yaml.safe_load(kb.read_text(encoding="utf-8"))
    assert data["version"] == 4 and data["identity"]["name"] == "Villa Baru"
    # snapshot lama tidak tersentuh
    assert yaml.safe_load((kvd / "0003.yaml").read_text(encoding="utf-8"))["version"] == 3


def test_yml_tanpa_kb_lama_tanpa_bak(tmp_path):
    kb = tmp_path / "knowledge.yaml"  # belum ada
    kvd = tmp_path / "knowledge_versions"
    n = write_versioned(kb, kvd, "identity:\n  name: Baru\n")
    assert n == 1
    assert not (tmp_path / "knowledge.bak").exists()
    assert kb.exists()


def test_current_utuh_bila_yaml_tak_valid(tmp_path):
    """YAML tidak valid → exception sebelum menulis; current & versi utuh."""
    kb, kvd = _setup(tmp_path)
    sebelum = kb.read_text(encoding="utf-8")
    try:
        write_versioned(kb, kvd, "identity: [pecah")
        raised = False
    except Exception:
        raised = True
    assert raised
    assert kb.read_text(encoding="utf-8") == sebelum
    assert list(kvd.glob("*.yaml")) == [], "snapshot tak boleh tertulis saat gagal"


def test_cli_main_tulis_ke_path_default(tmp_path, monkeypatch, capsys):
    """CLI: stdin → tulis di DEFAULT paths (diarahkan ke tmp via chdir+monkeypatch)."""
    import io
    import sys

    from src import kb_versioned

    kb = tmp_path / "data" / "knowledge.yaml"
    kb.parent.mkdir(parents=True)
    kb.write_text("version: 0\nidentity:\n  name: lama\n", encoding="utf-8")
    monkeypatch.setattr(kb_versioned, "DEFAULT_KB_PATH", kb)
    monkeypatch.setattr(kb_versioned, "DEFAULT_VERSIONS_DIR", tmp_path / "data" / "knowledge_versions")
    monkeypatch.setattr(sys, "stdin", io.StringIO("identity:\n  name: baru\n"))
    rc = kb_versioned._main()
    out = capsys.readouterr().out.strip()
    assert rc == 0 and out == "version=1"
    assert yaml.safe_load(kb.read_text(encoding="utf-8"))["identity"]["name"] == "baru"


def test_cli_main_stdin_kosong_rc2(tmp_path, monkeypatch, capsys):
    import io
    import sys

    from src import kb_versioned

    monkeypatch.setattr(kb_versioned, "DEFAULT_KB_PATH", tmp_path / "kb.yaml")
    monkeypatch.setattr(kb_versioned, "DEFAULT_VERSIONS_DIR", tmp_path / "vers")
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert kb_versioned._main() == 2
