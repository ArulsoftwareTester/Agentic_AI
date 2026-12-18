"""P2-B: scan-time label lint unit tests.

Spec: close-quality-loop-hint-gate-and-ontology-freshness (Task 4, P2-B).

Garbage element labels (template fragments like ``': s.icon}'``,
empty/whitespace/symbol-only labels, control characters) must NEVER enter
element_registry.json. Rejected labels are recorded in an audit file
``scan_lint_rejects.json`` written next to element_registry.json.

Test coverage:
    1. lint_element_label rules: template_fragment / empty_label /
       symbol_only_label / control_characters / acceptable labels pass.
    2. filter_label_registry pure helper: garbage dropped, normal entries
       pass through unchanged (backward compat), input list not mutated,
       object-shaped entries (LabelEntry in-memory path) handled.
    3. ScanLintCollector: record_reject accumulation + save() JSON content
       (schema: {"rejects": [{page, label, reason, timestamp}],
       "total_rejected": N}).
    4. Registry write path: build_element_registry excludes garbage labels
       and records rejects; save_element_registry flushes
       scan_lint_rejects.json next to element_registry.json (both via the
       explicit collector argument and via the module stash used by
       run_pipeline's build → save call chain); stash is cleared after
       flush.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_scan_label_lint.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._00_common.label_lint import (  # noqa: E402
    SCAN_LINT_REJECTS_FILENAME,
    ScanLintCollector,
    filter_label_registry,
    lint_element_label,
)
from semantic_harness._15_semantic_model import (  # noqa: E402
    element_registry_builder as erb,
)
from semantic_harness._15_semantic_model.element_registry_builder import (  # noqa: E402
    build_element_registry,
    save_element_registry,
)


@pytest.fixture(autouse=True)
def _reset_lint_stash():
    """Isolate the module-level lint-collector stash between tests."""
    erb._LAST_LINT_COLLECTOR = None
    yield
    erb._LAST_LINT_COLLECTOR = None


def make_label_entry(label: str, page: str = "CasePage", **extra) -> dict:
    """Minimal label_registry entry consumed by build_element_registry."""
    entry = {
        "page_name": page,
        "label": label,
        "element_type": "button",
        "container": "",
        "validators": [],
        "source_file": "/abs/Case.tsx",
    }
    entry.update(extra)
    return entry


# ── 1. lint_element_label rules ────────────────────────────────────────────

class TestLintElementLabel:
    @pytest.mark.parametrize("label,expected_reason", [
        # Template fragments (historical garbage from static probe)
        (": s.icon}", "template_fragment"),
        ("${value}", "template_fragment"),
        ("{#if cond}", "template_fragment"),
        ("{ item.name }", "template_fragment"),
        # Empty / whitespace-only
        ("", "empty_label"),
        ("   ", "empty_label"),
        ("\t\n", "empty_label"),
        (None, "empty_label"),
        # Symbol-only (no letters/digits/CJK anywhere)
        ("✕", "symbol_only_label"),
        ("—", "symbol_only_label"),
        ("*", "symbol_only_label"),
        ("➤", "symbol_only_label"),
        ("✕ ✕", "symbol_only_label"),
        # Control characters (\x00-\x1f except \t)
        ("\x00Click", "control_characters"),
        ("\x00", "control_characters"),
        ("\x1fEnd", "control_characters"),
        ("Click\x0bMe", "control_characters"),
    ])
    def test_rejected(self, label, expected_reason):
        assert lint_element_label(label) == expected_reason

    @pytest.mark.parametrize("label", [
        "Search title, account, CRM ID…",   # ellipsis + letters
        "＋ New Case",                        # fullwidth plus + letters
        "+ New Deal",                         # ASCII symbol + letters
        "Next →",                             # arrow + letters
        "Estimated ACV ($)",                  # parentheses + letters
        "Upload 📤 all_data.json",             # emoji + letters
        "用例名称",                            # CJK-only label
        "Win score 3",                        # letters + digit
        "A\tB",                               # tab is allowed (not control)
    ])
    def test_accepted(self, label):
        assert lint_element_label(label) is None


# ── 2. filter_label_registry pure helper ───────────────────────────────────

class TestFilterLabelRegistry:
    def test_garbage_dropped_and_valid_kept(self):
        entries = [
            make_label_entry(": s.icon}"),
            make_label_entry("Create Case"),
            make_label_entry(""),
            make_label_entry("✕"),
            make_label_entry("Search title, account, CRM ID…"),
            make_label_entry("\x00Broken"),
        ]
        collector = ScanLintCollector()
        kept = filter_label_registry(entries, collector)

        assert [e["label"] for e in kept] == [
            "Create Case", "Search title, account, CRM ID…",
        ]
        assert collector.total_rejected == 4
        reasons = [r["reason"] for r in collector.rejects]
        assert reasons == [
            "template_fragment", "empty_label",
            "symbol_only_label", "control_characters",
        ]

    def test_normal_labels_pass_through_unchanged(self):
        """Backward-compat sanity: normal entries survive intact."""
        entries = [
            make_label_entry("Create Case", page="CasePage"),
            make_label_entry("＋ New Case", page="DealPage"),
        ]
        collector = ScanLintCollector()
        kept = filter_label_registry(entries, collector)

        assert kept == entries          # same objects, same order
        assert collector.total_rejected == 0

    def test_input_list_not_mutated(self):
        entries = [make_label_entry(": s.icon}"), make_label_entry("OK")]
        snapshot = [dict(e) for e in entries]
        filter_label_registry(entries, ScanLintCollector())
        assert entries == snapshot

    def test_object_shape_entries(self):
        """In-memory LabelEntry objects (attribute access) are handled."""
        garbage = SimpleNamespace(page_name="P1", label=": s.icon}")
        valid = SimpleNamespace(page_name="P2", label="Save")
        collector = ScanLintCollector()
        kept = filter_label_registry([garbage, valid], collector)

        assert kept == [valid]
        assert collector.rejects[0]["page"] == "P1"
        assert collector.rejects[0]["label"] == ": s.icon}"

    def test_reject_page_uses_page_name_key(self):
        collector = ScanLintCollector()
        filter_label_registry(
            [make_label_entry("✕", page="DashboardPage")], collector,
        )
        assert collector.rejects[0]["page"] == "DashboardPage"


# ── 3. ScanLintCollector audit file ────────────────────────────────────────

class TestScanLintCollector:
    def test_record_and_save_content(self, tmp_path: Path):
        collector = ScanLintCollector()
        collector.record_reject("CasePage", ": s.icon}", "template_fragment")
        collector.record_reject("DashPage", "✕", "symbol_only_label")

        out_path = collector.save(tmp_path)
        assert out_path == tmp_path / SCAN_LINT_REJECTS_FILENAME
        assert out_path.exists()

        data = json.loads(out_path.read_text(encoding="utf-8"))
        assert data["total_rejected"] == 2
        assert len(data["rejects"]) == 2

        first = data["rejects"][0]
        assert first["page"] == "CasePage"
        assert first["label"] == ": s.icon}"
        assert first["reason"] == "template_fragment"
        # timestamp is a parseable ISO-8601 string
        datetime.fromisoformat(first["timestamp"])

        second = data["rejects"][1]
        assert second["page"] == "DashPage"
        assert second["label"] == "✕"
        assert second["reason"] == "symbol_only_label"

    def test_save_empty_collector(self, tmp_path: Path):
        """Zero-reject collectors still write a (empty) audit file."""
        collector = ScanLintCollector()
        out_path = collector.save(tmp_path)
        data = json.loads(out_path.read_text(encoding="utf-8"))
        assert data == {"rejects": [], "total_rejected": 0}

    def test_save_creates_missing_dir(self, tmp_path: Path):
        collector = ScanLintCollector()
        collector.record_reject("P", "", "empty_label")
        out_path = collector.save(tmp_path / "nested" / "dir")
        assert out_path.exists()


# ── 4. Registry write path (build_element_registry / save_element_registry)

GARBAGE_LABELS = [": s.icon}", "", "   ", "✕", "${value}", "\x00Click", "—"]
VALID_LABELS = [
    "Search title, account, CRM ID…",
    "＋ New Case",
    "Create Case",
    "用例名称",
]


class TestRegistryWritePath:
    def test_garbage_labels_never_enter_registry(self):
        """Spec scenario: ': s.icon}' etc. are excluded from the registry."""
        label_registry = (
            [make_label_entry(l) for l in GARBAGE_LABELS]
            + [make_label_entry(l) for l in VALID_LABELS]
        )
        collector = ScanLintCollector()
        registry = build_element_registry(
            label_registry=label_registry,
            api_contracts=[],
            handler_logic=[],
            lint_collector=collector,
        )

        labels = [e.label for e in registry]
        assert sorted(labels) == sorted(VALID_LABELS)
        for garbage in GARBAGE_LABELS:
            assert garbage not in labels

        assert collector.total_rejected == len(GARBAGE_LABELS)
        assert all(r["reason"] for r in collector.rejects)

    def test_valid_entries_fields_unchanged(self):
        """Backward-compat sanity: normal labels build normally."""
        label_registry = [
            make_label_entry(
                "UserName", page="AccountPage", element_type="form_field",
                field_type="text", field_name="userName",
            ),
            make_label_entry("Save", page="AccountPage", element_type="button"),
        ]
        registry = build_element_registry(
            label_registry=label_registry,
            api_contracts=[],
            handler_logic=[],
        )
        assert [e.label for e in registry] == ["UserName", "Save"]
        assert [e.page for e in registry] == ["AccountPage", "AccountPage"]
        assert registry[0].field_type == "text"
        assert registry[0].field_name == "userName"

    def test_save_flushes_audit_next_to_registry_explicit_collector(
        self, tmp_path: Path,
    ):
        """Explicit-collector path: scan_lint_rejects.json lands in the same
        output dir as element_registry.json."""
        label_registry = (
            [make_label_entry(": s.icon}"), make_label_entry("✕")]
            + [make_label_entry(l) for l in VALID_LABELS]
        )
        collector = ScanLintCollector()
        registry = build_element_registry(
            label_registry=label_registry,
            api_contracts=[],
            handler_logic=[],
            lint_collector=collector,
        )
        element_path = tmp_path / "element_registry.json"
        save_element_registry(registry, element_path)

        assert element_path.exists()
        audit_path = tmp_path / SCAN_LINT_REJECTS_FILENAME
        assert audit_path.exists()

        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["total_rejected"] == 2
        assert [r["label"] for r in audit["rejects"]] == [": s.icon}", "✕"]
        assert [r["reason"] for r in audit["rejects"]] == [
            "template_fragment", "symbol_only_label",
        ]

        # registry file itself carries only the valid labels
        elements = json.loads(element_path.read_text(encoding="utf-8"))
        assert sorted(e["label"] for e in elements) == sorted(VALID_LABELS)

    def test_save_flushes_audit_via_module_stash(self, tmp_path: Path):
        """run_pipeline-style call chain: build(...) then save(...) with no
        collector argument — the stashed collector is flushed automatically."""
        label_registry = [
            make_label_entry(": s.icon}"),
            make_label_entry("Create Case"),
        ]
        registry = build_element_registry(
            label_registry=label_registry,
            api_contracts=[],
            handler_logic=[],
        )
        assert len(registry) == 1

        element_path = tmp_path / "element_registry.json"
        save_element_registry(registry, element_path)

        audit_path = tmp_path / SCAN_LINT_REJECTS_FILENAME
        assert audit_path.exists()
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["total_rejected"] == 1
        assert audit["rejects"][0]["label"] == ": s.icon}"
        assert audit["rejects"][0]["reason"] == "template_fragment"

    def test_stash_cleared_after_flush(self, tmp_path: Path):
        """A second save without a new build must not re-write stale rejects."""
        build_element_registry(
            label_registry=[make_label_entry(": s.icon}")],
            api_contracts=[],
            handler_logic=[],
        )
        first_dir = tmp_path / "run1"
        save_element_registry([], first_dir / "element_registry.json")
        assert (first_dir / SCAN_LINT_REJECTS_FILENAME).exists()

        # Stash is cleared — a later save writes no stale audit file.
        second_dir = tmp_path / "run2"
        save_element_registry([], second_dir / "element_registry.json")
        assert (second_dir / "element_registry.json").exists()
        assert not (second_dir / SCAN_LINT_REJECTS_FILENAME).exists()

    def test_save_without_prior_build_writes_no_audit(self, tmp_path: Path):
        """Direct save with hand-built entries and no collector/ stash writes
        only element_registry.json."""
        element_path = tmp_path / "element_registry.json"
        save_element_registry([], element_path)
        assert element_path.exists()
        assert not (tmp_path / SCAN_LINT_REJECTS_FILENAME).exists()
