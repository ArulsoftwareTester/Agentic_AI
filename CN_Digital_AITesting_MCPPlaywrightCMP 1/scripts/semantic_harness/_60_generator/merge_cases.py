"""Merge + dedupe cases from generated_cases_v2 + case_matrix_generators.

Outputs cases_master.json with unique cases, normalized to a common schema.

Per Phase 4 SUM-1 + SUM-2 + SUM-3 fix:
  - SUM-1: unify field name ``page`` (case_generator_v2) and ``page_name``
    (case_matrix_generators) → always emit ``page_name`` (canonical route name).
  - SUM-2: unify page naming convention → route names (PascalCase) via
    ``page_name_registry.normalize_page_name``. Menu labels like "Test Suite"
    are normalized to "TestSuite" so both generators converge on one identifier.
  - SUM-3: replace loose ``case_name``-based dedup with semantic dedup:
    ``(normalized_page, scenario_category, primary_action_target, variant)``.
    Two cases with same page + same primary target + same scenario category
    + same variant are duplicates. Variants (-neg / -bnd / - Negative / -
    Boundary) are preserved as distinct cases.

Wave 2 Task 5 (spec arch-debt-paydown-from-phase4-audit):
  - Removed defensive ``or raw.get("page")`` fallback in ``normalize_case``.
    Producers must emit ``page_name``; missing field raises ``ValueError``.
  - Removed legacy ``page`` field from the output schema. Downstream
    consumers read ``page_name`` only.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple


# P-Fix-ProjectScopedPaths (2026-09-02): was a hardcoded
# ``Path("notes/testing_coworker/harness")`` module constant — the tool could
# only merge the platform project. Paths are now derived in main() from the
# ``--project`` CLI arg (notes/<project>/harness), consistent with the
# harness project-isolation discipline (code shared, data per project).

# Import the canonical normalizer from the _00_config registry.
sys.path.insert(0, "scripts")
from semantic_harness._00_config.page_name_registry import normalize_page_name  # noqa: E402


# ── Variant detection (preserve -neg / -bnd as distinct cases) ──────────────

_VARIANTS = (
    "-neg", "-bnd", "-opt", "-pos",
    " - negative", " - boundary", " - positive", " - optional skip",
)


def split_variant(case_name: str) -> Tuple[str, str]:
    """Return (base_name, variant_suffix). Variant suffix is '' for positive.

    Variant suffix is normalized to a short token (``""``, ``"neg"``,
    ``"bnd"``, ``"opt"``) so different surface forms (" - Negative" vs
    "-neg") collapse to the same dedup bucket.
    """
    lower = case_name.lower()
    for suffix in _VARIANTS:
        if lower.endswith(suffix):
            base = case_name[: -len(suffix)].rstrip(" -")
            # Normalize variant to short token
            if "neg" in suffix:
                return base, "neg"
            if "bnd" in suffix:
                return base, "bnd"
            if "opt" in suffix:
                return base, "opt"
            if "pos" in suffix:
                return base, "pos"
            return base, suffix.strip(" -")
    return case_name, ""


# ── Scenario category extraction (SUM-3 semantic dedup dimension 2) ─────────

# Map generated_cases_v2 scenario_id (P1, P2, ...) → scenario category.
# Used when the case has a ``scenario_id`` field (generated_cases_v2 source).
#
# Each P-id maps to a DISTINCT category so two scenarios that happen to share
# the same element suffix (e.g. P10 + P19 both have "Test Case ID" cases on
# Library) do NOT collapse together in dedupe_key. Categories are deliberately
# scenario-specific (FormSubmitVerify vs ErrorState) rather than generic
# (Verify) to preserve case diversity.
_SCENARIO_ID_TO_CATEGORY: Dict[str, str] = {
    "P1": "Create",
    "P2": "Edit",
    "P3": "Delete",
    "P4": "Search",
    "P8": "ChainedNavigation",
    "P9": "Verify",
    "P10": "FormSubmitVerify",
    "P11": "TabSwitch",
    "P12": "Pagination",
    "P13": "Export",
    "P15": "Validate",
    "P17": "Sort",
    "P19": "ErrorState",
    "P23": "Import",
    "P25": "StatusFilter",
    "P27": "PerFieldSearch",
    "P29": "BulkAction",
    "P50": "CrossObjectCreate",
    "P51": "CrossObjectCascade",
    "P52": "CrossObjectNavigate",
}

# Keyword → scenario category (used when deriving from case_name/description
# for case_matrix_generators cases that don't carry a P-style scenario_id).
# Order matters: longer/more-specific keywords first so "Export" wins over
# "View" when the description is "Export and View".
_KEYWORD_TO_CATEGORY: List[Tuple[str, str]] = [
    ("crossobject", "CrossObject"),
    ("e2e", "E2E"),
    ("end-to-end", "E2E"),
    ("bulk select", "BulkAction"),
    ("bulk action", "BulkAction"),
    ("pagination", "Pagination"),
    ("chained navigation", "ChainedNavigation"),
    ("status filter", "StatusFilter"),
    ("form submit", "FormSubmitVerify"),
    ("error state", "ErrorState"),
    ("tab switch", "TabSwitch"),
    ("switch tab", "TabSwitch"),
    ("export", "Export"),
    ("download", "Export"),
    ("import", "Import"),
    ("create", "Create"),
    ("add", "Create"),
    ("edit", "Edit"),
    ("update", "Edit"),
    ("delete", "Delete"),
    ("remove", "Delete"),
    ("search", "Search"),
    ("filter", "Search"),
    ("sort", "Sort"),
    ("bind", "Bind"),
    ("substitute", "Substitute"),
    ("resolve", "Resolve"),
    ("refresh", "Refresh"),
    ("reorder", "Reorder"),
    ("view", "View"),
    ("detail", "View"),
    ("run", "Run"),
    ("abort", "Abort"),
    ("retry", "Retry"),
    ("configure", "Configure"),
    ("trigger", "Exception"),
    ("recovery", "Exception"),
    ("exception", "Exception"),
    ("handle", "Exception"),
    ("drill", "DrillDown"),
    ("trend", "Trend"),
    ("cycle", "CycleDetection"),
    ("parallel", "ParallelRun"),
]


def extract_scenario_category(case: Dict[str, Any]) -> str:
    """Extract a normalized scenario category from a case dict.

    Resolution order:
      1. ``scenario_id`` field (generated_cases_v2) → mapped via
         :data:`_SCENARIO_ID_TO_CATEGORY`.
      2. ``template_type`` field when it carries a P-id (rare).
      3. Keyword match against ``description`` + ``case_name`` (case_matrix
         generators).

    Args:
        case: Case dict (already normalized via :func:`normalize_case`).

    Returns:
        Category string (e.g. "Create", "Edit", "Search", "E2E"). Returns
        ``"Other"`` when no signal is found.
    """
    sid = str(case.get("scenario_id", "") or "").strip().upper()
    if sid in _SCENARIO_ID_TO_CATEGORY:
        return _SCENARIO_ID_TO_CATEGORY[sid]
    # Some case_matrix_generators cases carry P-ids in template_type or
    # description (DomainN P50/P51/P52). Catch those.
    if sid.startswith("P") and sid in _SCENARIO_ID_TO_CATEGORY:
        return _SCENARIO_ID_TO_CATEGORY[sid]

    text = (
        str(case.get("description", "") or "")
        + " "
        + str(case.get("case_name", "") or "")
    ).lower()
    if not text.strip():
        return "Other"

    # P50/P51/P52 embedded in description (case_matrix_generators DomainN)
    if "p50" in text:
        return "CrossObjectCreate"
    if "p51" in text:
        return "CrossObjectCascade"
    if "p52" in text:
        return "CrossObjectNavigate"

    for keyword, category in _KEYWORD_TO_CATEGORY:
        if keyword in text:
            return category
    return "Other"


# ── Primary action target extraction (SUM-3 semantic dedup dimension 3) ─────

# Navigation step prefixes — skipped when extracting the primary action target
# so we find the first MEANINGFUL action (Fill / Click / Verify on a real
# element, not the nav-menu click).
_NAV_ACTION_PREFIXES = (
    "click header menu",
    "hover",
    "access page url",
    "navigate to",
)

# Use [^']* (zero-or-more) instead of [^']+ (one-or-more) so that empty
# quotes '' match as an empty string instead of swallowing the text up to
# the next quote. This fixes the P19 "Fill '' into ... 'Label'" bug where
# the regex matched " into the input field with label or placeholder " as
# the target.
_QUOTED_LABEL_RE = re.compile(r"'([^']*)'")


def _extract_target_from_steps(case: Dict[str, Any]) -> str:
    """Extract target from the first non-nav step's quoted label (fallback)."""
    steps = case.get("steps") or []
    for step in steps[:4]:  # Check first 4 steps (nav + first action)
        if not isinstance(step, dict):
            continue
        action = str(step.get("action", "") or "").strip()
        if not action:
            continue
        # Skip navigation steps
        if action.lower().startswith(_NAV_ACTION_PREFIXES):
            continue
        labels = _QUOTED_LABEL_RE.findall(action)
        if not labels:
            continue
        # Filter out empty strings (from '' empty-value quotes) and
        # {timestamp} values (not meaningful for dedup).
        meaningful = [
            lbl for lbl in labels
            if lbl.strip() and "{" not in lbl and "timestamp" not in lbl.lower()
        ]
        if meaningful:
            # Prefer the last meaningful label (for Fill steps, the label
            # is the field name; for Click steps, it's the button name).
            return meaningful[-1].lower().strip()
        # Fallback: last non-empty label
        non_empty = [lbl for lbl in labels if lbl.strip()]
        if non_empty:
            return non_empty[-1].lower().strip()
    return ""


def extract_primary_target(case: Dict[str, Any]) -> str:
    """Extract the primary action target label for semantic dedup.

    Resolution order:
      1. **Case-matrix description** (case_matrix_generators format
         ``"[Domain] Page - Description"``): the description IS the unique
         semantic identifier for these cases. Using it as the target
         prevents over-dedup of DomainN CrossObjectFlow cases that share
         the same button label (e.g. "New") but test different child
         entities (McpTestSuite, Prd, TestSuite, etc.).
      2. **Case-name element suffix** (generated_cases_v2 format
         ``"Page - Scenario (Pxx) - Element"``): the part after the last
         ``" - "`` is the most specific identifier (e.g. "Test Case ID",
         "Test Case Name"). This distinguishes element-level cases that
         share the same page + scenario but test different fields.
      3. **First non-nav step's quoted label** (last-resort fallback):
         extracts the label from the first Fill / Click / Verify step.

    The label is lowercased so "Test Case ID" and "test case id" collapse
    to the same dedup bucket.

    Args:
        case: Case dict (already normalized).

    Returns:
        Lowercased target label, or empty string when no signal is found.
    """
    case_name = case.get("case_name", "") or ""

    # Strip variant suffix from case_name before extracting the element
    # suffix, so "Create TestCase - Negative" → base "Create TestCase"
    # (the variant is handled separately in dedupe_key).
    base_name, _ = split_variant(case_name)

    # Step 1: case_matrix_generators format "[Domain] Page - Description".
    # The description is the unique semantic identifier — use it directly
    # so DomainN CrossObjectFlow cases (P50/P51/P52) testing different
    # child entities don't collapse together on a shared button label.
    if base_name.startswith("["):
        # Format: "[Domain] Page - Description"
        # Split on first " - " to separate "[Domain] Page" from "Description"
        # (the description itself may contain " - " in CrossObjectFlow names
        # like "P50: Create Library -> Create McpTestSuite -> Verify relation",
        # so we only split once).
        parts = base_name.split(" - ", 1)
        if len(parts) == 2:
            desc = parts[1].strip()
            if desc:
                return desc.lower().strip()
        # Fallback to the description field if case_name split failed
        description = case.get("description", "") or ""
        if description.strip():
            return description.lower().strip()

    # Step 2: generated_cases_v2 element suffix.
    # Format: "Page - Scenario (Pxx) - Element" → 3+ parts → suffix = parts[-1]
    parts = base_name.split(" - ")
    if len(parts) >= 3:
        suffix = parts[-1].strip()
        if suffix:
            return suffix.lower().strip()

    # Step 3: fallback — extract from first non-nav step's quoted label.
    return _extract_target_from_steps(case)


# ── Case normalization ──────────────────────────────────────────────────────


def normalize_case(raw: Dict[str, Any], source: str) -> Dict[str, Any]:
    """Normalize a case dict from either source to a common schema.

    Per Wave 2 Task 5 (spec arch-debt-paydown-from-phase4-audit):
      - Emit ``page_name`` (canonical route name) ONLY — the legacy ``page``
        field is REMOVED. Producers must emit ``page_name``; consumers must
        read ``page_name``. Missing ``page_name`` raises ``ValueError`` (no
        silent fallback to ``page`` or ``"?"``).

    Per SUM-2: page name is normalized via ``page_name_registry.normalize_page_name``
    so "Test Suite" (menu label) and "TestSuite" (route name) converge to
    "TestSuite".
    """
    raw_page = raw.get("page_name") or ""
    if not raw_page:
        # Wave 2 Task 5: no defensive fallback to legacy ``page`` field.
        # Producers must emit ``page_name``; raise so missing fields are
        # visible instead of silently masked with "?".
        case_id_hint = raw.get("case_id", raw.get("case_name", "?"))
        raise ValueError(
            f"Case missing required 'page_name' field: {case_id_hint} "
            f"(source={source}). Producers must emit page_name; the legacy "
            f"'page' fallback was removed per spec arch-debt-paydown Wave 2 Task 5."
        )
    page_name = normalize_page_name(raw_page)
    case_name = raw.get("case_name") or raw.get("name") or ""
    scenario_id = raw.get("scenario_id") or raw.get("template_type") or ""
    steps = raw.get("steps") or []
    case_id = raw.get("case_id") or f"{source}-{abs(hash(case_name + page_name)) % 10**8}"

    return {
        "case_id": case_id,
        "case_name": case_name,
        "page_name": page_name,
        "source": source,
        "scenario_id": scenario_id,
        "template_type": raw.get("template_type", ""),
        "description": raw.get("description", ""),
        "steps": steps,
    }


# ── Semantic dedup key (SUM-3) ──────────────────────────────────────────────


def dedupe_key(case: Dict[str, Any]) -> str:
    """Build a semantic dedup key for a case.

    Key = ``(normalized_page, scenario_category, primary_action_target, variant)``.

    Two cases with the same key are considered duplicates (same page, same
    primary action target, same scenario category, same variant). When
    duplicates are found, :func:`main` keeps the one with more steps.

    Variants (-neg / -bnd / -opt / -pos) are part of the key so negative and
    boundary variants of the same base case are preserved as distinct entries.

    Edge cases:
      - Empty primary_action_target (no quoted label in any non-nav step):
        uses ``"_none_"`` so cases without a target still dedupe against each
        other by (page, category, variant).
      - Cases whose category is "Other" (no scenario signal): they still
        dedupe by (page, target, variant) — only same-target "Other" cases on
        the same page collapse.
    """
    page = case.get("page_name", "")
    category = extract_scenario_category(case)
    target = extract_primary_target(case) or "_none_"
    _, variant = split_variant(case.get("case_name", ""))
    return f"{page}::{category}::{target}::{variant}"


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        prog="merge_cases",
        description="Merge + dedupe cases from generated_cases_v2 + case_matrix_generators.",
    )
    parser.add_argument(
        "--project",
        default="testing_coworker",
        help="Project name. Artifact paths resolve to notes/<project>/harness "
             "(default: testing_coworker).",
    )
    args = parser.parse_args()

    notes_dir = Path(f"notes/{args.project}/harness")

    # Load generated_cases_v2 (D1)
    gc_path = notes_dir / "generated_cases_v2.json"
    with gc_path.open(encoding="utf-8") as f:
        gc_data = json.load(f)
    gc_cases = gc_data.get("cases", gc_data) if isinstance(gc_data, dict) else gc_data

    # Load case_matrix_generators (D2+D3)
    from semantic_harness._60_generator.case_matrix_generators import generate_all_cases
    cm_cases = generate_all_cases(args.project, expand_variants=True)

    print(f"Source 1 (generated_cases_v2): {len(gc_cases)} cases")
    print(f"Source 2 (case_matrix_generators): {len(cm_cases)} cases")

    # Normalize
    norm_gc = [normalize_case(c, "generated_cases_v2") for c in gc_cases]
    norm_cm = [normalize_case(c, "case_matrix_generators") for c in cm_cases]

    # Merge + semantic dedupe (SUM-3)
    seen: Dict[str, Dict[str, Any]] = {}
    duplicates = 0
    duplicate_keys: List[str] = []
    for case in norm_gc + norm_cm:
        key = dedupe_key(case)
        if key in seen:
            duplicates += 1
            duplicate_keys.append(key)
            # Keep the one with more steps; tie-break by source order
            # (generated_cases_v2 first, then case_matrix_generators).
            if len(case.get("steps", [])) > len(seen[key].get("steps", [])):
                seen[key] = case
            continue
        seen[key] = case

    merged = list(seen.values())
    print(f"After semantic dedupe: {len(merged)} cases ({duplicates} duplicates removed)")
    if duplicate_keys:
        print(f"Duplicate keys (sample, max 10):")
        for k in duplicate_keys[:10]:
            print(f"  - {k}")

    # Page distribution (now uses normalized page_name)
    pages = Counter(c["page_name"] for c in merged)
    print("\nPage distribution (normalized to route names):")
    for page, count in pages.most_common():
        print(f"  {page}: {count}")

    # Source distribution
    sources = Counter(c["source"] for c in merged)
    print("\nSource distribution:")
    for src, count in sources.most_common():
        print(f"  {src}: {count}")

    # Scenario category distribution (new in SUM-3 — helps spot categories
    # that are over/under-represented across the two sources).
    categories = Counter(extract_scenario_category(c) for c in merged)
    print("\nScenario category distribution:")
    for cat, count in categories.most_common():
        print(f"  {cat}: {count}")

    # Write master file
    out = {
        "total_cases": len(merged),
        "duplicates_removed": duplicates,
        "sources": {
            "generated_cases_v2": len(norm_gc),
            "case_matrix_generators": len(norm_cm),
        },
        "page_distribution": dict(pages.most_common()),
        "scenario_category_distribution": dict(categories.most_common()),
        "cases": merged,
    }
    out_path = notes_dir / "cases_master.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
