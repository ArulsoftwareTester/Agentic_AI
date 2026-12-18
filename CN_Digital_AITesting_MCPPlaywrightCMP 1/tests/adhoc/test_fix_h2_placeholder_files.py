"""Tests for Fix-H2 (Task 6.1 H-family, R6): FileRepository placeholder generation.

Background:
  H-family file-upload steps failed because BOTH the fixture file AND the
  file_template repository (manifest.json + files) are missing, so every
  FileRepository.resolve level fell through to FileNotFoundError. The old
  final fallback (Level 4: copy file_template/template) also died because the
  template file itself does not exist.

  Fix: Level 4b — generate a minimal VALID placeholder file from an extension
  whitelist (.txt/.csv/.tmx/.pdf/.xlsx/.docx). Extensions outside the
  whitelist still raise FileNotFoundError honestly.

Evidence: batch 8b1c117c H-family 15 file-upload cases — "file not found in
repository" (resolve all-levels miss).
"""

from __future__ import annotations

import os
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.file_repository import FileRepository  # noqa: E402


@pytest.fixture()
def empty_repo(tmp_path, monkeypatch):
    """A FileRepository whose manifest + repository + template are ALL absent
    (the exact evidence scenario), with generated files redirected to tmp."""
    template_dir = tmp_path / "file_template"
    template_dir.mkdir()
    repo_dir = template_dir / "repository"
    monkeypatch.setattr(FileRepository, "_TEMPLATE_DIR", str(template_dir))
    monkeypatch.setattr(FileRepository, "_REPO_DIR", str(repo_dir))
    monkeypatch.setattr(FileRepository, "_MANIFEST_PATH", str(repo_dir / "manifest.json"))
    old_instance = FileRepository._instance
    old_manifest = FileRepository._manifest
    FileRepository._instance = None
    FileRepository._manifest = None
    yield FileRepository()
    FileRepository._instance = old_instance
    FileRepository._manifest = old_manifest


# ── Whitelist extensions generate a usable placeholder ──────────────────

@pytest.mark.parametrize("file_name", [
    "demo.xlsx",
    "glossary.tmx",
    "report final.docx",
    "instructions.PDF",   # case-insensitive extension
    "notes.txt",
    "data.csv",
])
def test_placeholder_generated_for_whitelisted_ext(empty_repo, file_name):
    path = empty_repo.resolve(file_name)
    assert os.path.exists(path), f"placeholder not generated for {file_name}"
    assert os.path.getsize(path) > 0
    assert Path(path).name == f"generated_{file_name}"


def test_xlsx_placeholder_is_valid_ooxml_zip(empty_repo):
    path = empty_repo.resolve("demo.xlsx")
    with zipfile.ZipFile(path) as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
    assert names == {
        "[Content_Types].xml", "_rels/.rels", "xl/workbook.xml",
        "xl/_rels/workbook.xml.rels", "xl/worksheets/sheet1.xml",
    }


def test_docx_placeholder_is_valid_ooxml_zip(empty_repo):
    path = empty_repo.resolve("report final.docx")
    with zipfile.ZipFile(path) as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
    assert names == {"[Content_Types].xml", "_rels/.rels", "word/document.xml"}


def test_pdf_placeholder_has_pdf_structure(empty_repo):
    path = empty_repo.resolve("guide.pdf")
    data = Path(path).read_bytes()
    assert data.startswith(b"%PDF-1.4")
    assert data.rstrip().endswith(b"%%EOF")
    assert b"/Type /Catalog" in data


def test_tmx_placeholder_is_valid_xml(empty_repo):
    path = empty_repo.resolve("glossary.tmx")
    root = ET.parse(path).getroot()
    assert root.tag == "tmx"


def test_placeholder_generation_is_idempotent(empty_repo):
    p1 = empty_repo.resolve("demo.xlsx")
    p2 = empty_repo.resolve("demo.xlsx")
    assert p1 == p2
    assert os.path.exists(p1)


# ── Honest failures outside the whitelist ────────────────────────────────

@pytest.mark.parametrize("file_name", ["payload.exe", "archive.7z", "image_without_ext"])
def test_non_whitelisted_ext_still_raises(empty_repo, file_name):
    with pytest.raises(FileNotFoundError):
        empty_repo.resolve(file_name)


def test_empty_name_still_raises(empty_repo):
    with pytest.raises(FileNotFoundError):
        empty_repo.resolve("   ")


def test_existing_absolute_path_still_returned_directly(empty_repo, tmp_path):
    """Level 5 (absolute path) must not be affected by Fix-H2."""
    real = tmp_path / "real_upload.xlsx"
    real.write_bytes(b"PK\x03\x04 real content")
    assert empty_repo.resolve(str(real)) == str(real)
