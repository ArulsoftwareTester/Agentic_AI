"""Manifest consistency tests — Phase 2 Task 4 (semantic_layer_manifest fix).

Verifies that ``semantic_layer_manifest.json`` is regenerated from live
sources on every pipeline run, instead of being cached from a stale run.

Background (the bug this file guards against):
  - The shipped ``semantic_layer_manifest.json`` was generated at 12:02 with
    only 13 nav-menu doc pages and ``intent_hints_count`` = 0 for almost
    every page, while ``intent_hints.json`` had 29 pages with real intents.
  - Root cause: ``_build_manifest`` derived its page list from
    ``nav_menu_inventory.dropdown_children`` (nav-menu-reachable pages only)
    and ``finalizer.py`` did not refresh the manifest when the pipeline was
    re-run with a newer ``element_registry`` / ``intent_hints``.

Fix coverage (Phase 2 Task 4):
  - SubTask 4.1: ``total_pages`` and ``pages[*].page`` come from distinct
    ``page`` field of ``element_registry`` (Phase 2A), not nav_menu.
  - SubTask 4.2: ``pages[*].intent_hints_count`` comes from real
    ``intent_hints.json`` statistics (``len(intent_hints[page])``).
  - SubTask 4.3: ``generated_at`` is the current time (UTC ISO), refreshed
    every pipeline run — never a cached timestamp from a previous run.
  - SubTask 4.4: this test file.

Per SOP §"Step 6: 修复 + 验证 + 补 Unit Test": each test covers the fix's
behavior + boundary conditions + regression guard against the original bug.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

# Add scripts/ to sys.path so the semantic_harness package is importable.
# (tests/semantic_harness/conftest.py also does this, but we keep the
# explicit insert for self-containment — matches the pattern in
# tests/adhoc/test_phase2_semantic_layer.py.)
_HERE = Path(__file__).resolve().parent  # .../tests/semantic_harness
_PROJECT_ROOT = _HERE.parent.parent  # .../CN_Digital_AITesting_MCPPlaywrightCMP
_SCRIPTS_DIR = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._55_semantic_layer.finalizer import (  # noqa: E402
    _build_manifest,
    _collect_pages_from_element_registry,
    finalize,
)
from semantic_harness._65_dryrun.snapshot_builder import build_snapshot  # noqa: E402


# ── ISO timestamp regex ────────────────────────────────────────────────────
# Matches "2026-08-02T12:34:56.789012+00:00" (datetime.now(timezone.utc).isoformat())
_ISO_UTC_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?\+00:00$"
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def small_element_registry() -> list:
    """A small element_registry with 3 distinct pages (one duplicate + one
    missing-page entry to test dedup + skip behavior)."""
    return [
        {"element_id": "e1", "page": "Home", "element_type": "button", "label": "Save"},
        {"element_id": "e2", "page": "Home", "element_type": "button", "label": "Cancel"},
        {"element_id": "e3", "page": "Settings", "element_type": "form_field", "label": "Name"},
        {"element_id": "e4", "page": "Dashboard", "element_type": "table_column", "label": "Status"},
        # Duplicate page entry (should be deduped)
        {"element_id": "e5", "page": "Dashboard", "element_type": "button", "label": "Refresh"},
        # Entry with missing/empty page field (should be skipped)
        {"element_id": "e6", "page": "", "element_type": "button", "label": "Orphan"},
        {"element_id": "e7", "element_type": "button", "label": "NoPageField"},
    ]


@pytest.fixture
def small_intent_hints() -> dict:
    """intent_hints dict with varying counts per page.

    Counts are intentionally distinct (3 / 0 / 2) so a zero-fill bug would
    be caught immediately. ``Settings`` has ZERO intents to guard against
    "missing key → 0" being silently swapped with "missing key → skipped".
    """
    return {
        "Home": [
            {"action": "click", "target": {"label": "Save"}},
            {"action": "click", "target": {"label": "Cancel"}},
            {"action": "verify", "target": {"label": "Title"}},
        ],
        "Dashboard": [
            {"action": "click", "target": {"label": "Refresh"}},
            {"action": "verify", "target": {"label": "Status"}},
        ],
        # "Settings" deliberately absent from intent_hints → count must be 0
    }


# ── SubTask 4.1: total_pages from element_registry distinct pages ──────────

def test_collect_pages_from_element_registry_returns_distinct_sorted_pages(
    small_element_registry,
):
    """_collect_pages_from_element_registry returns the sorted set of
    distinct page names; empty/missing page fields are skipped."""
    pages = _collect_pages_from_element_registry(small_element_registry)
    # 3 distinct pages: Home, Settings, Dashboard — sorted alphabetically.
    assert pages == ["Dashboard", "Home", "Settings"]


def test_collect_pages_from_element_registry_empty_input():
    """Empty element_registry → empty page list (no crash)."""
    assert _collect_pages_from_element_registry([]) == []


def test_collect_pages_from_element_registry_skips_non_dict_entries():
    """Non-dict entries (e.g. None / str) are skipped gracefully — guards
    against malformed registries crashing the manifest build."""
    registry = [
        {"page": "Home"},
        None,
        "not a dict",
        {"page": "Settings"},
    ]
    assert _collect_pages_from_element_registry(registry) == ["Home", "Settings"]


def test_manifest_total_pages_matches_element_registry_distinct_pages(
    small_element_registry, small_intent_hints,
):
    """SubTask 4.1: manifest ``total_pages`` equals the number of distinct
    pages in element_registry — NOT the number of nav_menu pages.

    Regression guard: the original bug used nav_menu_inventory pages (13
    doc pages) while element_registry had 19 real app pages. This test
    ensures the manifest count tracks element_registry.
    """
    manifest = _build_manifest(
        project="test_consistency",
        element_registry=small_element_registry,
        intent_hints=small_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    # 3 distinct pages in small_element_registry (Home, Settings, Dashboard)
    assert manifest["total_pages"] == 3
    assert len(manifest["pages"]) == 3


def test_manifest_pages_list_uses_element_registry_page_names(
    small_element_registry, small_intent_hints,
):
    """SubTask 4.1: manifest ``pages[*].page`` are the distinct page names
    from element_registry (sorted), not from nav_menu_inventory."""
    manifest = _build_manifest(
        project="test_consistency",
        element_registry=small_element_registry,
        intent_hints=small_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    page_names = [p["page"] for p in manifest["pages"]]
    assert page_names == ["Dashboard", "Home", "Settings"]


def test_manifest_total_pages_zero_when_element_registry_empty(small_intent_hints):
    """Edge case: empty element_registry → total_pages == 0 and pages == [].
    The manifest is still valid (just empty) — no crash, no fake pages."""
    manifest = _build_manifest(
        project="test_consistency",
        element_registry=[],
        intent_hints=small_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    assert manifest["total_pages"] == 0
    assert manifest["pages"] == []


# ── SubTask 4.2: intent_hints_count from intent_hints.json ─────────────────

def test_manifest_intent_hints_count_matches_intent_hints_json(
    small_element_registry, small_intent_hints,
):
    """SubTask 4.2: ``pages[*].intent_hints_count`` equals the actual number
    of intents in intent_hints.json for that page — NOT zero-filled.

    Regression guard: the original manifest had intent_hints_count=0 for
    almost every page despite intent_hints.json containing real intents.
    """
    manifest = _build_manifest(
        project="test_consistency",
        element_registry=small_element_registry,
        intent_hints=small_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    counts = {p["page"]: p["intent_hints_count"] for p in manifest["pages"]}
    # Home has 3 intents in the fixture
    assert counts["Home"] == 3, (
        f"Home intent_hints_count must be 3 (real count), got {counts['Home']}"
    )
    # Dashboard has 2 intents
    assert counts["Dashboard"] == 2, (
        f"Dashboard intent_hints_count must be 2 (real count), got {counts['Dashboard']}"
    )
    # Settings is absent from intent_hints → count must be 0 (not skipped)
    assert counts["Settings"] == 0, (
        f"Settings intent_hints_count must be 0 (page present in registry "
        f"but absent from intent_hints), got {counts['Settings']}"
    )


def test_manifest_intent_hints_count_independent_of_nav_menu(
    small_element_registry, small_intent_hints,
):
    """Regression guard: intent_hints_count is derived purely from
    intent_hints.json, with NO dependency on nav_menu_inventory. The
    _build_manifest function doesn't even take nav_menu as a parameter."""
    # Build manifest with intent_hints that have counts unrelated to any
    # nav_menu structure — counts must still match intent_hints.json.
    custom_intent_hints = {
        "Home": [{"action": "click"}] * 7,  # 7 intents
        "Settings": [{"action": "click"}] * 4,  # 4 intents
        "Dashboard": [{"action": "click"}] * 11,  # 11 intents
    }
    manifest = _build_manifest(
        project="test_consistency",
        element_registry=small_element_registry,
        intent_hints=custom_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    counts = {p["page"]: p["intent_hints_count"] for p in manifest["pages"]}
    assert counts == {"Home": 7, "Settings": 4, "Dashboard": 11}


# ── SubTask 4.3: generated_at is current time ──────────────────────────────

def test_manifest_generated_at_is_current_utc_time(
    small_element_registry, small_intent_hints,
):
    """SubTask 4.3: ``generated_at`` is the current UTC time in ISO format —
    not a cached timestamp from a previous run.

    Bounds: t_before <= generated_at <= t_after (within the test call
    window). Avoids flakiness from sleep.
    """
    t_before = datetime.now(timezone.utc)
    manifest = _build_manifest(
        project="test_consistency",
        element_registry=small_element_registry,
        intent_hints=small_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    t_after = datetime.now(timezone.utc)

    generated_at_str = manifest["generated_at"]
    # ISO format with +00:00 timezone suffix
    assert _ISO_UTC_RE.match(generated_at_str), (
        f"generated_at must be ISO-8601 UTC (e.g. "
        f"'2026-08-02T12:34:56.789012+00:00'); got {generated_at_str!r}"
    )
    parsed = datetime.fromisoformat(generated_at_str)
    assert parsed.tzinfo == timezone.utc, (
        f"generated_at must be UTC; got tzinfo={parsed.tzinfo}"
    )
    # Within the call window [t_before, t_after]
    assert t_before - timedelta(seconds=1) <= parsed <= t_after + timedelta(seconds=1), (
        f"generated_at {parsed} must be within [{t_before}, {t_after}] "
        f"(current time) — not a cached old timestamp"
    )


def test_manifest_generated_at_refreshed_on_every_call(
    small_element_registry, small_intent_hints,
):
    """SubTask 4.3 regression: two consecutive _build_manifest calls produce
    DIFFERENT generated_at values (refreshed every pipeline run, never
    cached). The fix prevents the bug where re-running the pipeline left
    the stale 12:02 timestamp in place."""
    kwargs = dict(
        project="test_consistency",
        element_registry=small_element_registry,
        intent_hints=small_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    manifest_a = _build_manifest(**kwargs)
    # Force a measurable time delta (datetime.now has microsecond resolution
    # but two back-to-back calls can collide on some platforms; sleep is the
    # deterministic way to prove refresh).
    import time
    time.sleep(0.01)
    manifest_b = _build_manifest(**kwargs)

    assert manifest_a["generated_at"] != manifest_b["generated_at"], (
        "generated_at must be refreshed on every _build_manifest call — "
        "two consecutive calls produced the same timestamp, indicating "
        "caching (the original bug)."
    )


def test_manifest_generated_at_not_a_hardcoded_old_timestamp(
    small_element_registry, small_intent_hints,
):
    """SubTask 4.3 regression guard: generated_at must NOT equal the known
    stale timestamp from the buggy manifest ('2026-08-02T12:02:59.310357+00:00').
    This is a direct guard against the exact bug reported."""
    manifest = _build_manifest(
        project="testing_coworker",
        element_registry=small_element_registry,
        intent_hints=small_intent_hints,
        snapshot_framework="antd",
        snapshot_path="/fake/snapshot.json",
        template_extensions_dir="/fake/ext",
        template_name="page_template.py.tpl",
    )
    stale_ts = "2026-08-02T12:02:59.310357+00:00"
    assert manifest["generated_at"] != stale_ts, (
        f"generated_at must not be the stale cached timestamp {stale_ts}"
    )


# ── Integration: finalize() writes a consistent manifest ───────────────────

def _patch_build_and_write_snapshot(tmp_path: Path):
    """Patch build_and_write_snapshot in the finalizer module to avoid
    writing the .gen.yaml side effect to the real config/scan_profiles/
    directory during tests (mirrors test_phase2_semantic_layer.py)."""
    target = "semantic_harness._55_semantic_layer.finalizer.build_and_write_snapshot"

    def _mock(element_registry, project, output_path=None):
        result = build_snapshot(element_registry, project)
        result.output_path = str(tmp_path / f"{project}.gen.yaml")
        return result

    return patch(target, side_effect=_mock)


def _write_nav_menu(output_dir: Path, dropdown_children: dict) -> dict:
    """Write nav_menu_inventory.json with the given dropdown_children."""
    inventory = {
        "project": "test_consistency",
        "layout_file": "test_layout.tsx",
        "dropdown_menus": sorted(set(dropdown_children.values())),
        "dropdown_children": dropdown_children,
        "cascade_patterns": [],
        "needs_manual_config": False,
        "discovered_at": "2026-08-02T00:00:00+00:00",
    }
    (output_dir / "nav_menu_inventory.json").write_text(
        json.dumps(inventory, indent=2), encoding="utf-8",
    )
    return inventory


def test_finalize_writes_manifest_with_all_three_consistency_properties(
    tmp_path, small_element_registry,
):
    """Integration: finalize() writes semantic_layer_manifest.json whose
    total_pages / intent_hints_count / generated_at all come from live
    sources (element_registry, intent_hints.json, current time).

    This is the end-to-end guard for SubTasks 4.1 + 4.2 + 4.3 combined —
    the unit tests above isolate each property; this test verifies they
    hold together through the public finalize() entry point.

    Note: intent_hints covers ALL 3 element_registry pages so the gap
    check (sourced from element_registry per the name-mismatch fix)
    passes; the small_intent_hints fixture is NOT used here because it
    omits Settings (intentionally, for the unit tests above) which would
    trigger the BLOCKING gap check under the new element_registry-sourced
    validation.
    """
    # nav_menu has ONLY "Home" (a strict subset of element_registry's 3
    # pages). The manifest must still contain all 3 element_registry pages
    # — this is the exact regression scenario from the bug report (nav_menu
    # had 13 doc pages, element_registry had 19 real app pages).
    nav_menu = _write_nav_menu(tmp_path, {"Home": "Main"})
    # Create template file so validation passes for all pages (project-level)
    tpl_path = tmp_path / "page_template.py.tpl"
    tpl_path.write_text("# dummy\n", encoding="utf-8")

    # intent_hints covers ALL 3 element_registry pages so the gap check
    # (now sourced from element_registry per the name-mismatch fix) passes.
    # Counts are distinct (3 / 2 / 1) to verify intent_hints_count is real.
    intent_hints = {
        "Home": [
            {"action": "click", "target": {"label": "Save"}},
            {"action": "click", "target": {"label": "Cancel"}},
            {"action": "verify", "target": {"label": "Title"}},
        ],
        "Dashboard": [
            {"action": "click", "target": {"label": "Refresh"}},
            {"action": "verify", "target": {"label": "Status"}},
        ],
        "Settings": [
            {"action": "fill", "target": {"label": "Name"}},
        ],
    }

    semantic_layers = {
        "output_dir": tmp_path,
        "nav_menu_inventory": nav_menu,
        "intent_hints": intent_hints,
        "element_registry": small_element_registry,
        "handler_logic": [],
        "template_path": str(tpl_path),
        "context": "page",
    }

    t_before = datetime.now(timezone.utc)
    with _patch_build_and_write_snapshot(tmp_path):
        finalize("test_consistency", semantic_layers)
    t_after = datetime.now(timezone.utc)

    manifest_path = tmp_path / "semantic_layer_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # SubTask 4.1: total_pages from element_registry (3), NOT nav_menu (1)
    assert manifest["total_pages"] == 3, (
        f"manifest total_pages must be 3 (element_registry distinct pages), "
        f"not 1 (nav_menu page count); got {manifest['total_pages']}"
    )
    page_names = {p["page"] for p in manifest["pages"]}
    assert page_names == {"Home", "Settings", "Dashboard"}

    # SubTask 4.2: intent_hints_count matches intent_hints.json
    counts = {p["page"]: p["intent_hints_count"] for p in manifest["pages"]}
    assert counts == {"Home": 3, "Dashboard": 2, "Settings": 1}

    # SubTask 4.3: generated_at is current time
    parsed = datetime.fromisoformat(manifest["generated_at"])
    assert parsed.tzinfo == timezone.utc
    assert t_before - timedelta(seconds=1) <= parsed <= t_after + timedelta(seconds=1)


def test_finalize_manifest_pages_independent_of_nav_menu_pages(tmp_path):
    """Regression guard: the manifest page list is INDEPENDENT of
    nav_menu_inventory. Even when nav_menu has zero pages (empty
    dropdown_children), the manifest still reflects element_registry pages.

    This catches the original bug where the manifest was tied to
    nav_menu_inventory and would be empty/stale when nav_menu discovery
    failed (needs_manual_config=True) but element_registry had real pages.
    """
    element_registry = [
        {"element_id": "e1", "page": "Home", "element_type": "button", "label": "Save"},
        {"element_id": "e2", "page": "Settings", "element_type": "button", "label": "OK"},
    ]
    intent_hints = {
        "Home": [{"action": "click", "target": {"label": "Save"}}],
        "Settings": [{"action": "click", "target": {"label": "OK"}}],
    }
    # Empty nav_menu — would normally cause validation to fall back to
    # intent_hints keys, but the manifest should use element_registry regardless.
    nav_menu = _write_nav_menu(tmp_path, {})

    tpl_path = tmp_path / "page_template.py.tpl"
    tpl_path.write_text("# dummy\n", encoding="utf-8")

    semantic_layers = {
        "output_dir": tmp_path,
        "nav_menu_inventory": nav_menu,
        "intent_hints": intent_hints,
        "element_registry": element_registry,
        "handler_logic": [],
        "template_path": str(tpl_path),
        "context": "page",
    }

    with _patch_build_and_write_snapshot(tmp_path):
        finalize("test_consistency", semantic_layers)

    manifest = json.loads(
        (tmp_path / "semantic_layer_manifest.json").read_text(encoding="utf-8")
    )
    # Manifest has 2 pages from element_registry, even though nav_menu was empty.
    assert manifest["total_pages"] == 2
    assert {p["page"] for p in manifest["pages"]} == {"Home", "Settings"}
