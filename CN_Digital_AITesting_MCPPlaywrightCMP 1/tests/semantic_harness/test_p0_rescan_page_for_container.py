"""P-Fix-ExecutabilityContractGate Task 3 (2026-08-09): Unit tests for
``rescan_page_for_container`` in ``_30_probe/source_probe.py``.

Verifies the A-repair tier's on-demand re-scan interface:
  - Idempotent: existing container in snapshot → True without changes
  - New table found in page source → snapshot updated → True
  - New modal found in page source → snapshot updated → True
  - Container truly missing in page source → False (no snapshot change)
  - Unknown container_type → False
  - Page not found in any project → False

The tests build a fake ``notes/{project}/harness/`` tree inside ``tmp_path``
and monkey-patch ``source_probe._REPO_ROOT`` so the auto-detection logic
finds the fake project without touching the real repo.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import pytest

from semantic_harness._30_probe import source_probe


# ── Fixtures ────────────────────────────────────────────────────────────────


_ANTD_IMPORT = "import { Table, Modal, Tabs, Form, Button } from 'antd';\n"


@pytest.fixture
def fake_repo(tmp_path: Path, monkeypatch) -> Path:
    """Build a fake notes/{project}/harness/ tree under tmp_path.

    Creates:
      - notes/myproj/harness/snapshot.json   (caller-modifiable)
      - notes/myproj/harness/element_registry.json  (page→source_file)
      - notes/myproj/harness/src/<page>.tsx  (page source with JSX markers)

    Patches ``source_probe._REPO_ROOT`` to ``tmp_path`` so auto-detection
    finds the fake project.

    Returns the harness directory Path.
    """
    harness_dir = tmp_path / "notes" / "myproj" / "harness"
    harness_dir.mkdir(parents=True)
    src_dir = harness_dir / "src"
    src_dir.mkdir()

    monkeypatch.setattr(source_probe, "_REPO_ROOT", tmp_path)
    return harness_dir


def _write_page_source(
    harness_dir: Path, page: str, jsx_body: str
) -> Path:
    """Write a fake page source .tsx file + register it in element_registry.

    The file always starts with the antd import so framework detection
    (snapshot_builder._detect_framework_from_source) identifies it as antd
    and produces ``.ant-*`` (default prefix) selectors.

    Args:
        harness_dir: Path to notes/{project}/harness/.
        page: Page name (e.g. "Account").
        jsx_body: JSX body to embed (e.g. "<Table columns={cols} />").

    Returns:
        Absolute path to the written source file.
    """
    src_file = harness_dir / "src" / f"{page}.tsx"
    src_file.write_text(_ANTD_IMPORT + jsx_body, encoding="utf-8")

    registry_path = harness_dir / "element_registry.json"
    registry: list = []
    if registry_path.exists():
        try:
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            registry = []
    registry.append({
        "page": page,
        "element_type": "button",
        "label": "dummy",
        "source_file": str(src_file),
    })
    registry_path.write_text(
        json.dumps(registry, indent=2), encoding="utf-8"
    )
    return src_file


def _write_snapshot(harness_dir: Path, snapshot: Dict[str, Any]) -> Path:
    """Write a snapshot.json (project-level framework snapshot)."""
    snapshot_path = harness_dir / "snapshot.json"
    snapshot_path.write_text(
        json.dumps(snapshot, indent=2), encoding="utf-8"
    )
    return snapshot_path


def _read_snapshot(harness_dir: Path) -> Dict[str, Any]:
    """Read back snapshot.json for assertions."""
    return json.loads(
        (harness_dir / "snapshot.json").read_text(encoding="utf-8")
    )


# ── Test: idempotent — existing container → True, no changes ────────────────


def test_existing_container_is_idempotent(fake_repo: Path):
    """Snapshot already has table.container with a real selector → True, no write."""
    harness_dir = fake_repo
    _write_page_source(harness_dir, "Account", "<Table columns={cols} />")
    original_snapshot = {
        "project": "myproj",
        "snapshot": {
            "table": {
                "container": ".ant-table",
                "row": ".ant-table-row",
            }
        },
    }
    snapshot_path = _write_snapshot(harness_dir, original_snapshot)
    original_mtime = snapshot_path.stat().st_mtime_ns

    result = source_probe.rescan_page_for_container("Account", "table")

    assert result is True
    # File must NOT have been rewritten (idempotent).
    assert snapshot_path.stat().st_mtime_ns == original_mtime
    # Content unchanged.
    assert _read_snapshot(harness_dir) == original_snapshot


# ── Test: new table found → snapshot updated → True ─────────────────────────


def test_new_table_found_updates_snapshot(fake_repo: Path):
    """Page source has <Table> but snapshot lacks table key → add it → True."""
    harness_dir = fake_repo
    _write_page_source(harness_dir, "Account", "<Table columns={cols} />")
    _write_snapshot(harness_dir, {
        "project": "myproj",
        "snapshot": {},
    })

    result = source_probe.rescan_page_for_container("Account", "table")

    assert result is True
    snapshot = _read_snapshot(harness_dir)
    table_entry = snapshot["snapshot"]["table"]
    # Framework detection reads the antd import → .ant-* selectors.
    assert table_entry["container"] == ".ant-table"
    assert "row" in table_entry
    assert "cell" in table_entry
    assert "header" in table_entry


def test_placeholder_container_is_rebuilt(fake_repo: Path):
    """Snapshot has table.container='table' (bare HTML, placeholder) → rebuild."""
    harness_dir = fake_repo
    _write_page_source(harness_dir, "Account", "<Table columns={cols} />")
    _write_snapshot(harness_dir, {
        "project": "myproj",
        "snapshot": {
            "table": {"container": "table"},  # bare HTML tag = placeholder
        },
    })

    result = source_probe.rescan_page_for_container("Account", "table")

    assert result is True
    snapshot = _read_snapshot(harness_dir)
    # Placeholder should have been replaced with a real framework selector.
    assert snapshot["snapshot"]["table"]["container"] == ".ant-table"


# ── Test: new modal found → snapshot updated → True ─────────────────────────


def test_new_modal_found_updates_snapshot(fake_repo: Path):
    """Page source has <Modal> but snapshot lacks dialog key → add it → True."""
    harness_dir = fake_repo
    _write_page_source(
        harness_dir, "Settings", "<Modal title='Edit' visible={true} />"
    )
    _write_snapshot(harness_dir, {
        "project": "myproj",
        "snapshot": {},
    })

    result = source_probe.rescan_page_for_container("Settings", "modal")

    assert result is True
    snapshot = _read_snapshot(harness_dir)
    dialog_entry = snapshot["snapshot"]["dialog"]
    # antd dialog selector includes .ant-modal + [role='dialog'] fallback.
    assert "ant-modal" in dialog_entry["container"]
    assert "dialog" in dialog_entry["container"]


def test_drawer_counts_as_modal_container(fake_repo: Path):
    """<Drawer> is a modal-class container → 'modal' rescan finds it."""
    harness_dir = fake_repo
    _write_page_source(
        harness_dir, "Panel", "<Drawer visible={true} title='Detail' />"
    )
    _write_snapshot(harness_dir, {"project": "myproj", "snapshot": {}})

    result = source_probe.rescan_page_for_container("Panel", "modal")

    assert result is True
    snapshot = _read_snapshot(harness_dir)
    assert "dialog" in snapshot["snapshot"]


# ── Test: container truly missing in page source → False ────────────────────


def test_container_truly_missing_returns_false(fake_repo: Path):
    """Page source has NO <Table> → False, snapshot unchanged."""
    harness_dir = fake_repo
    # Source has only a Form — no Table marker.
    _write_page_source(
        harness_dir, "Account", "<Form name='login'><Button>Save</Button></Form>"
    )
    original_snapshot = {"project": "myproj", "snapshot": {}}
    _write_snapshot(harness_dir, original_snapshot)

    result = source_probe.rescan_page_for_container("Account", "table")

    assert result is False
    # Snapshot unchanged.
    assert _read_snapshot(harness_dir) == original_snapshot


def test_modal_missing_when_only_table_present(fake_repo: Path):
    """Page has <Table> but no <Modal> → rescan('modal') returns False."""
    harness_dir = fake_repo
    _write_page_source(harness_dir, "List", "<Table columns={cols} />")
    original_snapshot = {"project": "myproj", "snapshot": {}}
    _write_snapshot(harness_dir, original_snapshot)

    result = source_probe.rescan_page_for_container("List", "modal")

    assert result is False
    assert _read_snapshot(harness_dir) == original_snapshot


# ── Test: unknown container_type → False ────────────────────────────────────


def test_unknown_container_type_returns_false(fake_repo: Path):
    """Unknown container_type → False + warning logged."""
    harness_dir = fake_repo
    _write_page_source(harness_dir, "Account", "<Table columns={cols} />")
    _write_snapshot(harness_dir, {"project": "myproj", "snapshot": {}})

    result = source_probe.rescan_page_for_container("Account", "accordion")

    assert result is False


# ── Test: page not found → False ────────────────────────────────────────────


def test_page_not_found_returns_false(fake_repo: Path):
    """No project has the page → False."""
    harness_dir = fake_repo
    # Only 'Account' page exists; querying 'NonExistent' must fail.
    _write_page_source(harness_dir, "Account", "<Table columns={cols} />")
    _write_snapshot(harness_dir, {"project": "myproj", "snapshot": {}})

    result = source_probe.rescan_page_for_container("NonExistent", "table")

    assert result is False


# ── Test: tab_list and form containers ──────────────────────────────────────


def test_tab_list_found_updates_snapshot(fake_repo: Path):
    """Page source has <Tabs> → 'tab_list' rescan finds it → True."""
    harness_dir = fake_repo
    _write_page_source(
        harness_dir, "Dashboard", "<Tabs items={tabs} defaultActiveKey='1' />"
    )
    _write_snapshot(harness_dir, {"project": "myproj", "snapshot": {}})

    result = source_probe.rescan_page_for_container("Dashboard", "tab_list")

    assert result is True
    snapshot = _read_snapshot(harness_dir)
    assert snapshot["snapshot"]["tabs"]["container"] == ".ant-tabs"


def test_form_found_updates_snapshot(fake_repo: Path):
    """Page source has <Form> → 'form' rescan finds it → True."""
    harness_dir = fake_repo
    _write_page_source(
        harness_dir, "Login", "<Form name='login' layout='vertical' />"
    )
    _write_snapshot(harness_dir, {"project": "myproj", "snapshot": {}})

    result = source_probe.rescan_page_for_container("Login", "form")

    assert result is True
    snapshot = _read_snapshot(harness_dir)
    form_entry = snapshot["snapshot"]["form"]
    assert form_entry["container"] == ".ant-form"
    assert "item_label" in form_entry
    assert "input_field" in form_entry


# ── Test: snapshot file missing → created ───────────────────────────────────


def test_snapshot_file_missing_is_created(fake_repo: Path):
    """No snapshot.json exists → created with the container → True."""
    harness_dir = fake_repo
    _write_page_source(harness_dir, "Account", "<Table columns={cols} />")
    # Intentionally do NOT write snapshot.json.

    result = source_probe.rescan_page_for_container("Account", "table")

    assert result is True
    snapshot = _read_snapshot(harness_dir)
    assert snapshot["snapshot"]["table"]["container"] == ".ant-table"
    assert snapshot["project"] == "myproj"


# ── Test: multi-project isolation ───────────────────────────────────────────


def test_multi_project_isolation(tmp_path: Path, monkeypatch):
    """Two projects with same page name → correct project's source is scanned."""
    monkeypatch.setattr(source_probe, "_REPO_ROOT", tmp_path)

    # Project A: Account page HAS a table.
    harness_a = tmp_path / "notes" / "projA" / "harness"
    harness_a.mkdir(parents=True)
    (harness_a / "src").mkdir()
    src_a = harness_a / "src" / "Account.tsx"
    src_a.write_text(_ANTD_IMPORT + "<Table columns={cols} />", encoding="utf-8")
    (harness_a / "element_registry.json").write_text(
        json.dumps([{"page": "Account", "source_file": str(src_a)}]),
        encoding="utf-8",
    )
    (harness_a / "snapshot.json").write_text(
        json.dumps({"project": "projA", "snapshot": {}}), encoding="utf-8"
    )

    # Project B: Account page has NO table (only a Form).
    harness_b = tmp_path / "notes" / "projB" / "harness"
    harness_b.mkdir(parents=True)
    (harness_b / "src").mkdir()
    src_b = harness_b / "src" / "Account.tsx"
    src_b.write_text(
        _ANTD_IMPORT + "<Form name='login' />", encoding="utf-8"
    )
    (harness_b / "element_registry.json").write_text(
        json.dumps([{"page": "Account", "source_file": str(src_b)}]),
        encoding="utf-8",
    )
    (harness_b / "snapshot.json").write_text(
        json.dumps({"project": "projB", "snapshot": {}}), encoding="utf-8"
    )

    # Sorted iteration picks projA first → table found → True.
    result = source_probe.rescan_page_for_container("Account", "table")
    assert result is True
    # projA snapshot updated, projB untouched.
    snap_a = json.loads((harness_a / "snapshot.json").read_text(encoding="utf-8"))
    snap_b = json.loads((harness_b / "snapshot.json").read_text(encoding="utf-8"))
    assert "table" in snap_a["snapshot"]
    assert "table" not in snap_b["snapshot"]


# ── Contract: _CONTAINER_MAP covers the 4 spec'd container types ────────────


def test_container_map_covers_spec_container_types():
    """The _CONTAINER_MAP must cover all 4 spec'd container types."""
    expected = {"table", "modal", "tab_list", "form"}
    assert set(source_probe._CONTAINER_MAP.keys()) == expected
