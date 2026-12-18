"""Boundary parameter grid for large-scale case generation.

Per spec Phase 3 Option A: parameter expansion. The grid multiplies
(user_task x scenario x boundary_kind x variant_idx) so each case is
provably distinct (different case_id + different expected_steps +
different description).

Extracted from validate_real_2000_scale.py for reuse in the normal
pipeline via `--scale large`.

Total: 4 tasks x 6 scenarios x 7 classes x 12 variants = 2016 boundary
cases (+24 normal = 2040 total distinct cases).
"""
from __future__ import annotations

from typing import Dict, List, Tuple

USER_TASK_TYPES: List[str] = [
    "run-pass",
    "intent",
    "preprocess",
    "form_submit",
]

SCENARIOS: List[str] = [
    "/home",
    "/library",
    "/suite",
    "/account",
    "/capability-insights",
    "/new-project-online",
]

# Map URL scenario → intent_hints page_name key (PascalCase, no spaces).
# Required so boundary cases are NOT dropped by the valid_pages filter in
# run_pipeline Stage 5 (case_matrix_generators) — that filter keeps only
# cases whose page_name appears in intent_hints.json keys.
# Mismatched names (e.g. "Capability Insights" vs "CapabilityInsights")
# caused 3/6 scenarios to be filtered out, losing half the boundary cases.
#
# P5 root-cause fix (2026-08-28): `/suite` maps to "Site", NOT "TestSuite".
# Verified against intent_hints.json: the /suite page is keyed as "Site"
# (per nav_menu_config: page_name="Site" → menu label "Test Suite"). The
# old "TestSuite" mapping pointed at the INTERNAL /testSuite route
# (page_name="TestSuite", no menu entry) — this caused the field_meta
# pre-filter (_get_field_meta) to return None (no "TestSuite" key in
# intent_hints), silently dropping ALL /suite boundary cases AND emitting
# the wrong action text ("Click header menu 'TestSuite'" — no such menu).
SCENARIO_TO_PAGE_NAME: Dict[str, str] = {
    "/home": "Home",
    "/library": "Library",
    "/suite": "Site",  # intent_hints key is "Site" → menu label "Test Suite"
    "/account": "Account",
    "/capability-insights": "CapabilityInsights",
    "/new-project-online": "NewProjectOnline",
}

BOUNDARY_VALUE_CLASSES: List[str] = [
    "empty_input",
    "abnormal_value",
    "insufficient_permission",
    "oversized_input",
    "special_char",
    "boundary_number",
    "illegal_format",
]

BOUNDARY_VARIANTS: Dict[str, List[Tuple[str, str]]] = {
    "empty_input": [
        ("name", "empty string"),
        ("id", "empty string"),
        ("description", "empty string"),
        ("tags", "empty array"),
        ("all_required", "all required fields empty"),
        ("name_only", "name empty, others filled"),
        ("description_only", "description empty"),
        ("numeric_field", "numeric field = 0/empty"),
        ("date_field", "date field empty"),
        ("search", "empty search query"),
        ("tags_only", "tags empty"),
        ("email", "email field empty"),
    ],
    "abnormal_value": [
        ("name", "very long string"),
        ("id", "negative number"),
        ("amount", "string instead of number"),
        ("date", "future date 9999-12-31"),
        ("date", "past date 1900-01-01"),
        ("email", "missing @ symbol"),
        ("url", "ftp:// non-http scheme"),
        ("phone", "letters in phone field"),
        ("name", "control characters"),
        ("amount", "NaN string"),
        ("date", "year 0001"),
        ("email", "unicode local part"),
    ],
    "insufficient_permission": [
        ("role", "viewer tries delete"),
        ("role", "guest tries edit"),
        ("role", "user tries admin action"),
        ("ownership", "non-owner edits resource"),
        ("tenant", "cross-tenant access"),
        ("scope", "missing write scope"),
        ("scope", "missing delete scope"),
        ("scope", "missing admin scope"),
        ("token", "expired token"),
        ("token", "invalid token"),
        ("role", "unauthenticated user"),
        ("acl", "ACL denies write"),
    ],
    "oversized_input": [
        ("name", "1k chars"),
        ("name", "10k chars"),
        ("description", "100k chars"),
        ("description", "1M chars"),
        ("tags", "10k tags"),
        ("name", "65k chars"),
        ("description", "10M chars"),
        ("tags", "100k tags"),
        ("text", "10k lines"),
        ("search", "10k char query"),
        ("query", "10k filter conditions"),
        ("url", "10k char URL"),
    ],
    "special_char": [
        ("name", "unicode chinese"),
        ("name", "emoji rocket"),
        ("name", "SQL injection OR 1=1"),
        ("name", "XSS script tag"),
        ("name", "regex .*+?[]"),
        ("name", "path traversal ../"),
        ("name", "null byte"),
        ("name", "newline injection"),
        ("name", "tab and carriage return"),
        ("name", "double quote"),
        ("name", "backslash"),
        ("name", "HTML entity"),
    ],
    "boundary_number": [
        ("int", "0"),
        ("int", "-1"),
        ("int", "MAX_INT 2147483647"),
        ("int", "MIN_INT -2147483648"),
        ("float", "0.0"),
        ("float", "-0.0"),
        ("float", "NaN"),
        ("float", "Infinity"),
        ("float", "1e308"),
        ("float", "1e-308"),
        ("decimal", "0.0000001"),
        ("decimal", "9999999999.99"),
    ],
    "illegal_format": [
        ("email", "no @ sign"),
        ("email", "double @"),
        ("url", "missing protocol"),
        ("url", "invalid TLD"),
        ("date", "YYYY-DD-MM reversed"),
        ("date", "month 13"),
        ("date", "day 32"),
        ("phone", "too short"),
        ("email", "multiple @"),
        ("url", "space in URL"),
        ("date", "Feb 29 non-leap year"),
        ("phone", "letters mixed in"),
    ],
}

# UI-field allowlist. A field name not in this set is treated as a non-UI
# field and rejected by _validate_boundary_variants() at import time, so
# base64/uuid/json/yaml/nested/array/boolean/foreign_key/object cannot
# sneak back into BOUNDARY_VARIANTS.
ALLOWED_UI_FIELDS: frozenset = frozenset({
    "name", "description", "search", "filter", "email", "url", "date", "phone",
    "id", "tags", "amount", "query", "text", "numeric_field", "date_field",
    "email_field", "role", "ownership", "tenant", "scope", "token", "acl",
    "all_required", "name_only", "description_only", "tags_only",
    "int", "float", "decimal", "string",
})

# Documentation-only blacklist of field names that are NOT UI form fields.
# Kept in sync with the exclusion list in ALLOWED_UI_FIELDS above.
NON_UI_FIELD_NAMES: frozenset = frozenset({
    "base64", "uuid", "json", "yaml", "nested", "array", "boolean",
    "foreign_key", "object",
})


def _validate_boundary_variants() -> None:
    """Validate BOUNDARY_VARIANTS at module load time.

    Raises ValueError if a boundary class does not have exactly 12 variants,
    if any variant's field is not in ALLOWED_UI_FIELDS, or if a class contains
    duplicate (field, value_desc) pairs.
    """
    for bclass, variants in BOUNDARY_VARIANTS.items():
        if len(variants) != 12:
            raise ValueError(
                f"boundary class {bclass!r} must have exactly 12 variants, "
                f"got {len(variants)}"
            )
        seen: set = set()
        for field, value_desc in variants:
            if field not in ALLOWED_UI_FIELDS:
                raise ValueError(
                    f"boundary class {bclass!r} contains non-UI field "
                    f"{field!r} (value_desc={value_desc!r}); "
                    f"NON_UI_FIELD_NAMES={sorted(NON_UI_FIELD_NAMES)}"
                )
            key = (field, value_desc)
            if key in seen:
                raise ValueError(
                    f"boundary class {bclass!r} contains duplicate "
                    f"(field, value_desc) pair: {key}"
                )
            seen.add(key)


_validate_boundary_variants()


def total_boundary_cases() -> int:
    """Calculate total boundary cases: 4 x 6 x 7 x 12 = 2016."""
    return (
        len(USER_TASK_TYPES)
        * len(SCENARIOS)
        * len(BOUNDARY_VALUE_CLASSES)
        * 12  # each class has 12 variants
    )


def generate_boundary_case_list() -> List[Dict[str, str]]:
    """Generate a flat list of boundary case descriptors.

    Each item has: task, scenario, boundary_class, variant_idx, field, value_desc.
    Total items: 4 x 6 x 7 x 12 = 2016.
    """
    cases: List[Dict[str, str]] = []
    for task in USER_TASK_TYPES:
        for scenario in SCENARIOS:
            for bclass in BOUNDARY_VALUE_CLASSES:
                for idx, (field, value_desc) in enumerate(
                    BOUNDARY_VARIANTS[bclass]
                ):
                    cases.append({
                        "task": task,
                        "scenario": scenario,
                        "boundary_class": bclass,
                        "variant_idx": idx,
                        "field": field,
                        "value_desc": value_desc,
                    })
    return cases
