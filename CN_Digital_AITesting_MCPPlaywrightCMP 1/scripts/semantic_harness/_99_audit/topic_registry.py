"""Code-only catalog of P-Fix-Topic fixes (spec pfix-topic-status-audit-and-restore).

Lists every P-Fix-Topic fix with: topic_id, name, severity, status (active/disabled),
source_file, line_range, fix_summary, verification_test (or None).

This is the CODE-ONLY registry — no DB, no backend. The full audit-LAYER plan
(checks, reports, API) is deferred to the harness-topic-registry-and-quality-audit spec.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class TopicEntry:
    topic_id: str
    name: str
    severity: str  # "error" | "warn" | "info"
    status: str  # "active" | "disabled"
    source_file: str  # relative to CMP repo root
    line_range: str  # e.g., "L838-L860"
    fix_summary: str
    verification_test: Optional[str] = None  # test function name or None
    disabled_rationale: Optional[str] = None  # only when status="disabled"


TOPICS: list[TopicEntry] = [
    # ------------------------------------------------------------------
    # case_matrix_generators.py — all 22 annotations across 11 topics,
    # all ACTIVE (verified 2026-08-24 audit).
    # ------------------------------------------------------------------
    TopicEntry(
        topic_id="TopicL",
        name="Batch Run select_row precondition",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L838",
        fix_summary=(
            "Insert _build_select_row_step before Batch Run toolbar click "
            "(button disabled until row selected). Docstring at L838; "
            "real fix call-site at L2757 (L2742 annotation)."
        ),
        verification_test="test_l1_batch_run_has_select_row",
    ),
    TopicEntry(
        topic_id="Topic3",
        name='"Click" verb replaces "Select"',
        severity="warn",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L851, L1714, L1802, L2300, L2582",
        fix_summary=(
            "Replace the 'Select' verb with 'Click' in action_text so it "
            "matches page_intents. Applied across select_row builder (L851/L977/L981), "
            "a5_view detail (L1714), b4_associate (L1802), H4 removal (L2300), "
            "and DomainK reduction (L2582)."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic4",
        name="Remove 7 unreachable Domains (C/D/E/F/G/I/J)",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L3954",
        fix_summary=(
            "DOMAIN_GENERATORS list reduced to [A, B, H, K, L, N, CQ] — "
            "Domains C/D/E/F/G/I/J excluded from generation so no "
            "unreachable-page cases are produced."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic5",
        name="'first row' quoted for Check 11",
        severity="warn",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L857",
        fix_summary=(
            "row_label wrapped in single quotes in select_row action_text "
            "(L977/L981: Click '{row_label}') to satisfy audit Check 11."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic6",
        name="DomainL L1-L8 rewritten to reachable pages",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L2714",
        fix_summary=(
            "DomainL reduced to sub_domains ['L1','L2'] targeting only "
            "Library/Site/CapabilityInsights (reachable pages). "
            "Unreachable L3-L8 removed."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic7",
        name="E2E P51 Delete precondition select_row",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L3526",
        fix_summary=(
            "_build_p51 inserts _build_select_row_step (L3534) before the "
            "Delete click (L3535). Precondition return-None guards at "
            "L3515-L3520 run before the fix and do not disable it."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic9",
        name="'New' -> real button labels",
        severity="warn",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L1268, L1654, L3631",
        fix_summary=(
            "_page_create_button_label scans test_points.json and returns "
            "real labels ('New Library'/'New Test Suite'/'Create'); "
            "used at L1656 (_a1) and L3633 (_legacy_generate). "
            "Fallback 'New' only when no button found."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic10",
        name="modal field labels from FE source",
        severity="warn",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L1306, L1330, L1648, L1667, L2779, L3437",
        fix_summary=(
            "_MODAL_NAME_FIELD_LABELS dict (L1320) maps page->real modal "
            "field label (Library->'Library', Site->'Test Suite Name', "
            "Account->'Account Name'). _page_form_name_field_label (L1326) "
            "returns the label; used across a1/a2/l2/p50 builders."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic11",
        name="shared helpers moved to base class",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L1206",
        fix_summary=(
            "_load_test_points (L1224) and _page_form_name_field_label (L1326) "
            "defined in base DomainGenerator; subclasses call via self.* — "
            "resolves prior AttributeError."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic11-CacheCollision",
        name="_test_points_list_cache rename",
        severity="warn",
        status="active",
        source_file="scripts/semantic_harness/_60_generator/case_matrix_generators.py",
        line_range="L1212",
        fix_summary=(
            "Cache attr declared as _test_points_list_cache (L1222), "
            "distinct from the existing _test_points_cache dict — no collision."
        ),
        verification_test=None,
    ),
    # ------------------------------------------------------------------
    # scenario_router.inject_required_state_steps — 4 branches.
    # ------------------------------------------------------------------
    TopicEntry(
        topic_id="Topic8-P1",
        name="Fill precondition (inject Add button before Fill)",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_50_scenarios/scenario_router.py",
        line_range="L1310-L1327",
        fix_summary=(
            "P1: insert Click '{add_button}' button before the first Fill "
            "step via _action_starts_with(s, 'Fill') — opens the form/modal "
            "(missing causes Save-button-not-found at execution)."
        ),
        verification_test=None,
    ),
    TopicEntry(
        topic_id="Topic8-P2",
        name="Inline Edit (P2 toolbar Edit handled by Domain B2)",
        severity="warn",
        status="disabled",
        source_file="scripts/semantic_harness/_50_scenarios/scenario_router.py",
        line_range="L1329-L1345",
        fix_summary=(
            "P2: short-circuits with return _renumber_steps(steps) — no "
            "select-row injection. The P2 generator emits inline Edit "
            "(Click '{edit_label}' button on the first row'); toolbar-Edit "
            "is handled separately by Domain B2 (case_matrix_generators.py "
            "L1769-L1783 via _build_select_row_step)."
        ),
        verification_test="test_p2_disabled_with_evidence",
        disabled_rationale=(
            "P2 scenario generator (scenario_templates.py:1367) emits inline "
            "Edit — Click '{edit_label}' button on the first row' — row "
            "context is embedded in the action itself, NOT a toolbar Edit. "
            "Toolbar-Edit-needs-select-row is handled SEPARATELY by Domain B2 "
            "(case_matrix_generators.py:1769-1783 via _build_select_row_step). "
            "Injecting select-row here would be redundant AND would insert a "
            "step that the inline-Edit action already implies."
        ),
    ),
    TopicEntry(
        topic_id="Topic8-P3",
        name="Delete precondition with exact-prefix match (RESTORED)",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_50_scenarios/scenario_router.py",
        line_range="L1347-L1381",
        fix_summary=(
            "P3 RESTORED (2026-08-24): insert Click 'first row' in the "
            "'{first_column}' column before Click 'Delete' button via "
            "_action_starts_with(s, \"Click 'Delete'\") exact-prefix match. "
            "Short-circuits on empty table_columns (return []) or when "
            "select-row already present (idempotent)."
        ),
        verification_test="test_p3_injects_select_row_before_delete",
    ),
    TopicEntry(
        topic_id="Topic8-P16",
        name="Cancel precondition (inject Add button before Cancel)",
        severity="error",
        status="active",
        source_file="scripts/semantic_harness/_50_scenarios/scenario_router.py",
        line_range="L1383-L1395",
        fix_summary=(
            "P16: insert Click '{add_button}' button before the Cancel "
            "step via _action_contains(s, 'cancel') — Cancel only makes sense "
            "when a form/modal is open."
        ),
        verification_test="test_p16_injects_add_before_cancel",
    ),
]


def list_topics() -> list[TopicEntry]:
    return TOPICS


def print_markdown_table() -> None:
    """Print TOPICS as a markdown table (for --list CLI)."""
    headers = [
        "topic_id",
        "name",
        "severity",
        "status",
        "source_file",
        "line_range",
        "fix_summary",
        "verification_test",
    ]
    sep = "| " + " | ".join(headers) + " |"
    sep_line = "| " + " | ".join("---" for _ in headers) + " |"
    print(sep)
    print(sep_line)
    for t in TOPICS:
        vt = t.verification_test if t.verification_test else "-"
        row = (
            f"| {t.topic_id} "
            f"| {t.name} "
            f"| {t.severity} "
            f"| {t.status} "
            f"| {t.source_file} "
            f"| {t.line_range} "
            f"| {t.fix_summary} "
            f"| {vt} |"
        )
        print(row)
    # Append disabled rationale notes for disabled entries.
    disabled = [t for t in TOPICS if t.status == "disabled"]
    if disabled:
        print()
        print("### Disabled rationales")
        for t in disabled:
            print(f"- **{t.topic_id}**: {t.disabled_rationale}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="P-Fix-Topic registry")
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all topics as markdown table",
    )
    args = parser.parse_args()
    if args.list:
        print_markdown_table()
