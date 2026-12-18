"""Stale case-content detector — census-grounded, read-only (spec: activate-fixes-regen-stale-cases-bf9481e4 / G2).

Root cause it operationalizes (batch bf9481e4, 2026-09-08): harness fixes are
WRITE-TIME (they change what the generator emits), so re-running OLD cases
never exercises them — fabricated values are baked into each case's
TestCaseDetail step text. This detector closes the loop:

    case TestCaseDetail (step text)  vs  the SAME censuses the generator reads
        - table columns        (element_registry + live_ui_overrides)
        - form fields          (element_registry + live_ui_overrides)
        - dialog confirm flows (dialogs_census.<project>.json)
        - constrained options  (options_census.<project>.json)

A value outside its census ⇒ the case content is STALE (the current generator
would not emit it) ⇒ re-running it is pointless; it must be REGENERATED.

Detection rules (each targets one fabrication source, tuned to avoid false
positives — a rule fires only when a census PROVES the value wrong):

  R1 column_not_in_table_census   verify-the-row's-field / cell column not in
                                  the page's table_column census
                                  (evidence: 'New client option' ∉ {Value, Actions})
  R2 dialog_button_fabricated     confirmation-dialog click label ≠ census
                                  confirm button ('' ⇒ NO dialog exists — any
                                  label is fabricated; evidence: click 'OK')
  R3 fill_value_not_in_option_census
                                  fill into a CONSTRAINED control with a value
                                  outside options_census (evidence: census
                                  values only)
  R4 fill_label_cross_page        fill label is a form field on a DIFFERENT
                                  page but not this one (page-field binding)
  R5 fill_label_identity_drift    fill label fails EXACT census match but
                                  matches after symbol stripping — the
                                  executor resolves exact and will not find it
                                  (evidence: 'TCV (restricted L2)' vs
                                  'TCV (restricted · L2)')

Everything else (button labels, toast texts, menu labels…) is NOT flagged —
no census proves those wrong and flagging them would force unnecessary
regeneration of healthy cases.

Output: ``stale_cases.json`` — per-case verdicts + reasons + the union
``target_pages`` for targeted regeneration (generate_cases(target_pages=…)).
DB access is strictly read-only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[3]          # CMP repo root
_SCRIPTS_ROOT = _REPO_ROOT / "scripts"
if str(_SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_ROOT))

from semantic_harness._00_config.dialogs_census import delete_confirm_button
from semantic_harness._00_config.live_ui_overrides import apply_element_overrides
from semantic_harness._00_config.nav_menu_config import load_route_to_menu
from semantic_harness._00_config.options_census import load_option_census
from semantic_harness._50_scenarios.scenario_router import (
    WRITE_SCENARIO_SIDS,
    is_read_only_page,
)
from semantic_harness._60_generator.test_case_quality_fixes import (
    _strip_symbols_for_match,
)

# Scenario id from the canonical case name: "⚙️Configuration - Update Entity
# (P2) - Edit #2" → "P2" (R6 input; empty when the name carries no id).
_RE_SCENARIO_ID = re.compile(r"\((P\d+)\)")

# ── Step-text patterns (grounded in real TestCaseDetail lines) ──────────────

_RE_NAV = re.compile(r"^Click header menu '(.+?)'")
_RE_FILL = re.compile(
    r"^Fill '(.*)' into the input field with label or placeholder '(.+?)'"
)
_RE_CONFIRM_CLICK = re.compile(r"^Click '(.+?)' button in the confirmation dialog")
# "Verify the row's 'COL' field equals 'V'" (+ refresh variant)
_RE_ROW_FIELD = re.compile(r"the row's '(.+?)' field")
# "Verify ... 'COL' column ..." (cell/filtered verify shapes)
_RE_COLUMN = re.compile(r"\bcolumn '(.+?)'")
_RE_FILTERED = re.compile(
    r"Verify table rows are filtered by '(.+?)' containing '(.+?)'"
)


_RE_STEP_NO = re.compile(r"^\s*\d+\.")


def _step_lines(detail: str):
    """Yield step lines with the leading 'N.' numbering stripped."""
    for raw in (detail or "").splitlines():
        line = _RE_STEP_NO.sub("", raw.strip()).strip()
        if line:
            yield line


def _strip_ellipsis(label: str) -> str:
    """Drop the trailing single-char ellipsis ('…') used by input placeholders."""
    return label[:-1].rstrip() if label.endswith("…") else label


class ProjectCensuses:
    """The generator-side censuses, resolved per project (read-only)."""

    def __init__(self, project: str) -> None:
        self.project = project
        self.registry_path = _REPO_ROOT / "notes" / project / "harness" / "element_registry.json"
        self.table_columns: Dict[str, Set[str]] = defaultdict(set)
        self.fields: Dict[str, Set[str]] = defaultdict(set)      # form_field + search_input
        self.exact_field_keys: Dict[str, Set[str]] = defaultdict(set)  # stripped keys → exact labels live in fields
        self.menu_to_page: Dict[str, str] = {}
        self._load()

    # ── loading ──────────────────────────────────────────────────────────

    def _load(self) -> None:
        # 1. Nav menu label → component page name (generator's own mapping).
        route_to_menu = load_route_to_menu(self.project) or {}
        self.menu_to_page = {v: k for k, v in route_to_menu.items() if v and k}

        # 2. Element census: registry file + live_ui_overrides (the generator's
        #    exact merge order — same source of truth, no re-implementation).
        elements: List[Any] = []
        if self.registry_path.exists():
            try:
                elements = json.loads(
                    self.registry_path.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError) as exc:
                print(f"[stale-detector] WARN cannot read {self.registry_path}: {exc}")
        try:
            elements = apply_element_overrides(elements, self.project)
        except Exception as exc:  # noqa: BLE001 — census must not crash the audit
            print(f"[stale-detector] WARN apply_element_overrides failed: {exc}")

        for e in elements:
            page = (e.get("page") if isinstance(e, dict) else getattr(e, "page", "")) or ""
            etype = (
                e.get("element_type") if isinstance(e, dict)
                else getattr(e, "element_type", "")
            ) or ""
            label = (
                e.get("label") if isinstance(e, dict) else getattr(e, "label", "")
            ) or ""
            if not page or not label:
                continue
            if etype == "table_column":
                self.table_columns[page].add(label)
            elif etype in ("form_field", "search_input"):
                self.fields[page].add(label)

        # Pre-compute stripped keys for exact-vs-drift matching.
        for page, labels in self.fields.items():
            self.exact_field_keys[page] = {_strip_symbols_for_match(x) for x in labels}

    # ── resolution ───────────────────────────────────────────────────────

    def resolve_page(self, nav_label: str) -> str:
        """Nav menu label from step 1 → component page name ('' if unknown)."""
        return self.menu_to_page.get(nav_label, "")


def _resolve_case_page(detail: str, censuses: ProjectCensuses) -> str:
    """Page of a case = the page its step-1 'Click header menu' opens."""
    for line in _step_lines(detail):
        m = _RE_NAV.search(line)
        if m:
            return censuses.resolve_page(m.group(1))
    return ""


def _fill_value_is_template(value: str) -> bool:
    """'{timestamp}' template values — only wrong for CONSTRAINED controls."""
    return "{timestamp}" in value


def check_case(
    detail: str,
    censuses: ProjectCensuses,
    scenario_id: str = "",
) -> Tuple[str, List[Dict[str, str]]]:
    """Census-check one case's TestCaseDetail.

    Returns (page, reasons[]). reasons is empty ⇒ content is census-clean.
    ``scenario_id`` (parsed from the canonical case name, e.g. "P2") enables
    R6 — write-scenario-on-read-only-page detection.
    """
    page = _resolve_case_page(detail, censuses)
    reasons: List[Dict[str, str]] = []
    if not page:
        # No nav anchor (platform-prefixed or legacy case) — cannot ground the
        # census context; never flag on an unresolvable page.
        return "", reasons

    # R6 — WRITE scenario on a READ-ONLY page (S5h-Fix-ReadOnlyPages root
    # cause, batch rerun 2026-09-09): the test account's writes 403 there
    # (probe _probe_dict_write_20260905.py) so every post-write verify fails
    # ('Cell text mismatch', expected 'updated_*', actual 'Amazon'; success
    # toasts never appear). The generator gate now prevents NEW doomed cases;
    # R6 flags the EXISTING ones for regeneration.
    if scenario_id and scenario_id in WRITE_SCENARIO_SIDS and is_read_only_page(page):
        reasons.append({
            "rule": "write_scenario_on_read_only_page",
            "detail": (
                f"scenario {scenario_id} attempts a data write on {page}, "
                f"which is in live_ui_overrides read_only_pages (403 RBAC) "
                f"— the post-write verify can never pass; regenerate as a "
                f"read-only scenario"
            ),
        })

    tcols = censuses.table_columns.get(page) or set()
    page_fields = censuses.fields.get(page) or set()
    page_field_keys = censuses.exact_field_keys.get(page) or set()
    all_field_pages: Dict[str, Set[str]] = defaultdict(set)
    for pg, labels in censuses.fields.items():
        for lab in labels:
            all_field_pages[_strip_symbols_for_match(lab)].add(pg)

    option_census = load_option_census(censuses.project) or {}
    page_options = option_census.get(page) or {}

    for line in _step_lines(detail):

        # R2 — confirmation-dialog button must be census-recorded ('' ⇒ none).
        m = _RE_CONFIRM_CLICK.match(line)
        if m:
            census_btn = delete_confirm_button(page, censuses.project)
            if census_btn is not None and m.group(1) != census_btn:
                reasons.append({
                    "rule": "dialog_button_fabricated",
                    "detail": (
                        f"click '{m.group(1)}' in confirmation dialog but "
                        f"dialogs_census[{page}].confirm_button={census_btn!r}"
                    ),
                    "step": line[:160],
                })
            continue

        # R3 — constrained-control fill values must be census options.
        m = _RE_FILL.match(line)
        if m:
            value, label = m.group(1), m.group(2)
            label_clean = _strip_ellipsis(label)
            if label_clean in page_options:
                allowed = set(page_options[label_clean])
                if value not in allowed:
                    reasons.append({
                        "rule": "fill_value_not_in_option_census",
                        "detail": (
                            f"fill value '{value}' for constrained control "
                            f"'{label_clean}' not in options_census[{page}]"
                        ),
                        "step": line[:160],
                    })
                continue
            # R4/R5 — free-text fills still need a real field on THIS page.
            page_fields_clean = {_strip_ellipsis(x) for x in page_fields}
            label_key = _strip_symbols_for_match(label_clean)
            if label_clean in page_fields_clean:
                continue  # exact census field (ellipsis tolerated) — clean
            if label_key and label_key in page_field_keys:
                # Exact miss but stripped hit — identity drift (R5).
                exact = next(
                    (x for x in page_fields
                     if _strip_symbols_for_match(_strip_ellipsis(x)) == label_key),
                    "",
                )
                reasons.append({
                    "rule": "fill_label_identity_drift",
                    "detail": (
                        f"fill label '{label}' has no exact field on "
                        f"{page}; closest census field is '{exact}' "
                        f"(executor resolves exact and will not find it)"
                    ),
                    "step": line[:160],
                })
            elif label_key and all_field_pages.get(label_key):
                owners = sorted(all_field_pages[label_key] - {page})
                if owners:
                    reasons.append({
                        "rule": "fill_label_cross_page",
                        "detail": (
                            f"fill label '{label}' is a form field on "
                            f"{owners} but not on {page} (page-field binding)"
                        ),
                        "step": line[:160],
                    })
            continue

        # R1 — verify columns must come from the table-column census.
        col = ""
        m = _RE_ROW_FIELD.search(line)
        if m:
            col = m.group(1)
        else:
            m = _RE_FILTERED.search(line)
            if m:
                col = m.group(1)
            else:
                m = _RE_COLUMN.search(line)
                if m and "verify" in line.lower():
                    col = m.group(1)
        if col and tcols and col not in tcols:
            reasons.append({
                "rule": "column_not_in_table_census",
                "detail": (
                    f"verify column '{col}' not in table_columns[{page}] "
                    f"= {sorted(tcols)}"
                ),
                "step": line[:160],
            })

    return page, reasons


# ── DB scope (read-only) ─────────────────────────────────────────────────────

def fetch_cases(
    conn_str: str, suite_id: str = "", batch_guid: str = ""
) -> List[Dict[str, Any]]:
    """Fetch (Id, TestName, TestCaseDetail, BaseModifyTime) for the scope."""
    from semantic_harness._90_pipeline.case_importer import _get_connection

    conn = _get_connection(conn_str)
    cur = conn.cursor()
    if batch_guid:
        cur.execute(
            "SELECT DISTINCT rh.TestCaseId, rh.TestName "
            "FROM TestCaseRunHistoryEntity rh "
            "WHERE rh.RunBatchGuid = %s",
            (batch_guid,),
        )
    elif suite_id:
        cur.execute(
            "SELECT DISTINCT TestCaseId, MAX(TestName) "
            "FROM TestCaseRunHistoryEntity WHERE SuiteId = %s "
            "GROUP BY TestCaseId",
            (suite_id,),
        )
    else:
        raise SystemExit("ERROR: --suite or --batch required")
    ids = [(str(r[0]), r[1]) for r in cur.fetchall()]

    cases: List[Dict[str, Any]] = []
    for cid, name in ids:
        cur.execute(
            "SELECT TestCaseDetail, BaseModifyTime FROM TestCaseEntity "
            "WHERE Id = %s",
            (cid,),
        )
        row = cur.fetchone()
        cases.append({
            "id": cid,
            "name": name or "",
            "detail": row[0] if row else "",
            "base_modify_time": str(row[1]) if row and row[1] else "",
        })
    conn.close()
    return cases


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", default="dealforce")
    ap.add_argument("--suite", default="", help="SuiteId scope")
    ap.add_argument("--batch", default="", help="RunBatchGuid scope")
    ap.add_argument("--out", default="", help="Output JSON path (default notes/<project>/harness/stale_cases.json)")
    ap.add_argument("--limit", type=int, default=0, help="Debug: check only first N cases")
    args = ap.parse_args()

    # R6 depends on is_read_only_page() → live_ui_overrides read_only_pages,
    # which resolves via the AMBIENT current project (nav_menu_config
    # CURRENT_PROJECT, default 'testing_coworker'). Without this call the
    # detector flags nothing read-only for the target project (root cause:
    # 59 doomed DictionaryPage/TeamsView write cases were not flagged,
    # 2026-09-09 batch d41e06c4).
    from semantic_harness._00_config.nav_menu_config import configure_for_project

    configure_for_project(args.project)

    from semantic_harness._90_pipeline.case_importer import DEFAULT_CONN_STR

    censuses = ProjectCensuses(args.project)
    cases = fetch_cases(DEFAULT_CONN_STR, suite_id=args.suite, batch_guid=args.batch)
    if args.limit:
        cases = cases[: args.limit]

    results = []
    target_pages: Set[str] = set()
    for c in cases:
        m_sid = _RE_SCENARIO_ID.search(c["name"] or "")
        page, reasons = check_case(
            c["detail"], censuses, scenario_id=m_sid.group(1) if m_sid else "",
        )
        stale = bool(reasons)
        entry = {
            "case_id": c["id"],
            "case_name": c["name"],
            "page": page,
            "base_modify_time": c["base_modify_time"],
            "stale": stale,
            "reasons": reasons,
        }
        if stale:
            entry["target_pages"] = [page] if page else []
            if page:
                target_pages.add(page)
        results.append(entry)

    report = {
        "detector": "stale_content_detector",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": args.project,
        "scope": {"suite_id": args.suite, "batch_guid": args.batch},
        "census_sources": {
            "element_registry": str(censuses.registry_path),
            "live_ui_overrides": "applied via apply_element_overrides",
            "dialogs_census": f"dialogs_census.{args.project}.json",
            "options_census": f"options_census.{args.project}.json",
        },
        "summary": {
            "total": len(results),
            "stale": sum(1 for r in results if r["stale"]),
            "clean": sum(1 for r in results if not r["stale"]),
        },
        "target_pages": sorted(target_pages),
        "cases": results,
    }

    out = Path(args.out) if args.out else (
        _REPO_ROOT / "notes" / args.project / "harness" / "stale_cases.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    s = report["summary"]
    print(
        f"[stale-detector] {s['total']} cases: {s['stale']} stale, "
        f"{s['clean']} clean → {out}"
    )
    print(f"[stale-detector] target_pages: {sorted(target_pages)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
