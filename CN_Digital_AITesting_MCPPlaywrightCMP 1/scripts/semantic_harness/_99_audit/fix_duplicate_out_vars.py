"""One-off remediation: rename duplicate Out-variable UserVarNames in a suite.

Background (P-Fix-ContractTypeDirection, 2026-09-03): suite-wide
ValidateSuiteOutVariableUniquenessAsync (TestCaseVariableBLL) rejects
CreateTestCaseRunBatch when two Out (ContractType=2) variables share a
UserVarName within one suite. Data imported on 2026-09-03 00:33 (BEFORE the
importer-side ``assign_suite_unique_var_names`` fix landed in
case_importer.py) still contains duplicate groups, so every batch run of
that suite fails immediately with "Duplicate Out variables in Suite: ..."
(evidence: 2026-09-03 05:36 / 05:47 batch attempts — request logged, then
silently rejected, no BatchGuid).

This script renames the duplicate rows IN PLACE in TestCaseVariableEntity
only. TestStepComplete step JSON is NOT touched: those authoring fields
already diverge from the variable table for legacy rows (step.parameter
'P1_Client quote' vs UserVarName 'client_quote'), C# BuildStepVariableMapping
skips invalid names, and none of these cases reference another variable by
``{name}`` in its fill values (only builtin ``{timestamp}``) — the variable
table is the execution contract, so renaming there is safe.

Usage:
  python fix_duplicate_out_vars.py --suite-id 1013451009919295488          # dry-run
  python fix_duplicate_out_vars.py --suite-id 1013451009919295488 --apply  # execute

Without --suite-id, ALL suites with duplicates are processed (dry-run lists
them).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Set




# ── Naming helpers (mirror case_importer._sanitize_var_name / _case_variant_token) ──

def sanitize_var_name(text: str) -> str:
    """Sanitize a label into a valid variable name (letters, digits, underscores).

    Must satisfy TestCaseVariableManager.IsValidVariableName: starts with a
    letter or '_', only letters/digits/'_', length <= 64.
    """
    name = re.sub(r"[^a-zA-Z0-9_]", "_", str(text or ""))
    name = re.sub(r"_+", "_", name).strip("_").lower()
    return name or "var"


def case_variant_token(case_name: str) -> str:
    """Extract a short disambiguation token from the case name.

    Case names follow "{Page} - {Scenario} ({Sid}) - {Variant}"
    (e.g. "Quote Analyzer - Create Entity (P1) - Client quote" → "client_quote").
    """
    parts = [p.strip() for p in str(case_name or "").split(" - ")]
    token = parts[-1] if len(parts) > 1 else ""
    return sanitize_var_name(token)[:24]


def plan_renames(rows: List[Dict], all_names: Set[str]) -> List[Dict]:
    """Plan unique renames for duplicate Out-variable rows.

    Args:
        rows: dicts with keys var_id, suite_id, name, test_case_id, step_no,
            case_name — all Out (ContractType=2) rows of the affected suites.
        all_names: lowercase UserVarNames already present in the affected
            suites (ANY contract type) — new names must avoid all of them.

    Returns:
        Rename plans (var_id, old, new). The FIRST row of each duplicate
        group (lowest TestCaseId, then step_no) keeps its original name.
    """
    taken: Set[str] = {n.lower() for n in all_names}
    groups: Dict[tuple, List[Dict]] = {}
    for r in rows:
        groups.setdefault((r["suite_id"], r["name"].lower()), []).append(r)

    plans: List[Dict] = []
    for (_suite, _lname), members in sorted(groups.items()):
        if len(members) <= 1:
            continue
        members.sort(key=lambda r: (r["test_case_id"], r["step_no"] or 0, r["var_id"]))
        prev_case_id = None
        for idx, row in enumerate(members):
            if idx == 0:
                prev_case_id = row["test_case_id"]
                continue  # first claimant keeps the base name
            base = sanitize_var_name(row["name"])
            variant = case_variant_token(row.get("case_name", ""))
            step_no = int(row.get("step_no") or 0)
            if row["test_case_id"] == prev_case_id:
                # Same-case duplicate (e.g. client_quote at step 3 AND step 7 of
                # case 1015342857738915840): step_no suffix is the clearest
                # disambiguator — variant token would repeat the case's own name.
                candidate = f"{base}_{step_no}"[:64]
            else:
                candidate = f"{base}_{variant}"[:64] if variant and variant != "var" else base[:64]
                if candidate in taken:
                    candidate = f"{base}_{variant}_{step_no}"[:64] if variant and variant != "var" else f"{base}_{step_no}"[:64]
            counter = 2
            while candidate in taken:
                candidate = f"{base}_{counter}"[:64]
                counter += 1
            taken.add(candidate.lower())
            prev_case_id = row["test_case_id"]
            plans.append({
                "var_id": row["var_id"],
                "suite_id": row["suite_id"],
                "test_case_id": row["test_case_id"],
                "case_name": row.get("case_name", ""),
                "step_no": step_no,
                "old": row["name"],
                "new": candidate,
            })
    return plans


# ── DB access ─────────────────────────────────────────────────────────────

def _connect():
    # Reuse the pipeline's connection loader (appsettings.json → pymssql kwargs).
    # Lazy import: keeps this module importable in unit tests without the
    # _90_pipeline package on sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_90_pipeline"))
    import pymssql
    from check_specific_cases import _load_conn_str, _parse_conn_str

    kwargs = _parse_conn_str(_load_conn_str())
    return pymssql.connect(**kwargs)


def fetch_duplicates(cur, suite_id: int | None):
    """Return (out_rows, all_names) for suites that have duplicate Out vars."""
    where = "v.BaseIsDelete = 0 AND v.ContractType = 2"
    params: list = []
    if suite_id:
        where += " AND v.SuiteId = %s"
        params.append(suite_id)
    cur.execute(
        f"""
        SELECT v.Id, v.SuiteId, v.UserVarName, v.TestCaseId, ISNULL(v.step_no, 0),
               CAST(c.TestName AS VARCHAR(200))
        FROM TestCaseVariableEntity v
        LEFT JOIN TestCaseEntity c ON c.Id = v.TestCaseId
        WHERE {where}
        ORDER BY v.SuiteId, LOWER(v.UserVarName), v.TestCaseId, v.step_no
        """,
        tuple(params) or None,
    )
    out_rows = [
        {
            "var_id": r[0], "suite_id": r[1], "name": r[2] or "",
            "test_case_id": r[3], "step_no": r[4], "case_name": r[5] or "",
        }
        for r in cur.fetchall()
    ]

    # Duplicate names per suite
    names_per_suite: Dict[int, Dict[str, int]] = {}
    for r in out_rows:
        cnt = names_per_suite.setdefault(r["suite_id"], {})
        key = r["name"].lower()
        cnt[key] = cnt.get(key, 0) + 1
    dup_suites = {s for s, cnt in names_per_suite.items() if any(v > 1 for v in cnt.values())}

    # All names used in affected suites (any contract type) — new names must not collide
    all_names: Set[str] = set()
    if dup_suites:
        ids = ",".join(str(s) for s in sorted(dup_suites))
        cur.execute(
            f"""
            SELECT DISTINCT LOWER(UserVarName) FROM TestCaseVariableEntity
            WHERE SuiteId IN ({ids}) AND BaseIsDelete = 0
              AND UserVarName IS NOT NULL AND UserVarName != ''
            """
        )
        all_names = {r[0] for r in cur.fetchall() if r[0]}

    dup_rows = [r for r in out_rows if r["suite_id"] in dup_suites]
    return dup_rows, all_names, dup_suites


def main() -> None:
    parser = argparse.ArgumentParser(description="Rename duplicate Out variables")
    parser.add_argument("--suite-id", type=int, default=None)
    parser.add_argument("--apply", action="store_true", help="execute renames (default: dry-run)")
    args = parser.parse_args()

    conn = _connect()
    cur = conn.cursor()
    rows, all_names, dup_suites = fetch_duplicates(cur, args.suite_id)
    if not dup_suites:
        print("No duplicate Out variables found — nothing to do.")
        return

    plans = plan_renames(rows, all_names)
    print(f"Suites with duplicates: {sorted(dup_suites)}")
    print(f"Rows to rename: {len(plans)} (dry-run)" if not args.apply
          else f"Rows to rename: {len(plans)} (APPLY)")
    for p in plans:
        print(f"  var#{p['var_id']} suite={p['suite_id']} case={p['test_case_id']} "
              f"step={p['step_no']} '{p['old']}' -> '{p['new']}'  [{p['case_name'][:50]}]")

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to execute.")
        return

    for p in plans:
        cur.execute(
            "UPDATE TestCaseVariableEntity SET UserVarName = %s WHERE Id = %s",
            (p["new"], p["var_id"]),
        )
    conn.commit()
    print(f"\nApplied {len(plans)} renames. Verifying...")

    rows2, _names, dup2 = fetch_duplicates(cur, args.suite_id)
    if dup2:
        print(f"WARNING: duplicates still present in suites {sorted(dup2)}")
        for p in plan_renames(rows2, {r["name"].lower() for r in rows2}):
            print(f"  remaining: {p}")
    else:
        print("OK: no duplicate Out variables remain.")


if __name__ == "__main__":
    main()
