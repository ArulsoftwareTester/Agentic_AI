"""Unit tests for the P17 sortability evidence gate (P-Fix-P17EvidenceGate).

Covers the 2026-09-02 DealForce batch failure: every table_column test
point mapped to P17 (Bidirectional Sort) unconditionally, producing 16
phantom sort cases on tables with no sort UI ("Icon 'sort icon'
(lucide-arrow-up-down) not found in row 'first'").

Tests:
  1. No evidence anywhere -> not sortable (P17 must be skipped).
  2. test_point with sortable=True -> sortable.
  3. test_point button labeled "Sort by Name" -> sortable.
  4. element_registry button "Sort Ascending" -> sortable.
  5. element_registry table_column sortable=True -> sortable.
  6. Evidence scoped to ANOTHER page -> not sortable for this page.
  7. Non-sort labels (e.g. column "Sorter Field" as table_column type)
     do NOT count — only button/icon types carry sort semantics.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._60_generator.test_p17_evidence_gate
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._60_generator.case_generator_v2 import (
    _PAGE_SORT_EVIDENCE_CACHE,
    _page_has_sort_evidence,
)


def _reset_cache() -> None:
    _PAGE_SORT_EVIDENCE_CACHE.clear()


def test_no_evidence_not_sortable() -> None:
    _reset_cache()
    tps = [{"page": "RolesView", "type": "table_column", "label": "ROLE"}]
    assert _page_has_sort_evidence("RolesView", tps, []) is False


def test_test_point_sortable_flag() -> None:
    _reset_cache()
    tps = [{"page": "Home", "type": "table_column", "label": "Stage", "sortable": True}]
    assert _page_has_sort_evidence("Home", tps, []) is True


def test_test_point_sort_button_label() -> None:
    _reset_cache()
    tps = [{"page": "Home", "type": "button", "label": "Sort by Name"}]
    assert _page_has_sort_evidence("Home", tps, []) is True


def test_registry_sort_button() -> None:
    _reset_cache()
    reg = [{"page": "Home", "element_type": "button", "label": "Sort Ascending"}]
    assert _page_has_sort_evidence("Home", [], reg) is True


def test_registry_sortable_column() -> None:
    _reset_cache()
    reg = [{"page": "Home", "element_type": "table_column", "label": "Stage", "sortable": True}]
    assert _page_has_sort_evidence("Home", [], reg) is True


def test_evidence_scoped_to_other_page() -> None:
    _reset_cache()
    tps = [{"page": "Home", "type": "button", "label": "Sort by Name"}]
    assert _page_has_sort_evidence("RolesView", tps, []) is False


def test_column_label_with_sort_word_does_not_count() -> None:
    """A table_column NAMED "Sorter Field" is a data column, not a sort control."""
    _reset_cache()
    tps = [{"page": "Home", "type": "table_column", "label": "Sorter Field"}]
    reg = [{"page": "Home", "element_type": "table_column", "label": "Sorter Field"}]
    assert _page_has_sort_evidence("Home", tps, reg) is False


def test_cache_returns_same_result() -> None:
    _reset_cache()
    tps = [{"page": "Home", "type": "button", "label": "Sort"}]
    assert _page_has_sort_evidence("Home", tps, []) is True
    # Cached call without any evidence sources must still return True.
    assert _page_has_sort_evidence("Home", [], []) is True


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
