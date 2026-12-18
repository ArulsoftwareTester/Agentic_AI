"""Audit hallucinated verify labels in Domain generators vs test_point-based cases.

P-Fix-UnreachableNav (2026-08-06): Also audits for generic
'Navigate to {page} page' fallback steps (unreachable nav targets).
Per 初心: test cases must match actual UI — no URL navigation, no
placeholder nav steps.
"""
import sys
from pathlib import Path

# Add scripts/ to path
_ROOT = Path(__file__).resolve().parent
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator.case_matrix_generators import (
    generate_all_cases, DOMAIN_GENERATORS,
)
from semantic_harness._60_generator.case_generator_v2 import (
    _generate_cases_from_test_points,
)

# Domain cases
domain_cases = generate_all_cases('testing_coworker', expand_variants=False)
print(f"=== Domain generators: {len(DOMAIN_GENERATORS)} active ===")
for gen in DOMAIN_GENERATORS:
    print(f"  - {gen.__name__} (domain_id={gen.domain_id})")

print(f"\n=== Domain cases (no variants): {len(domain_cases)} ===")

# Audit hallucination: verify labels not in test_points
_HALLUCINATION_PHRASES = (
    "page is fully loaded",
    "no error messages",
    "page URL matches",
    "page title is displayed",
    "in the correct state",
    "interaction completed successfully",
    "Refreshed data",
    "Deleted row",
    "Deleted suite",
    "Deleted term",
    "Deleted intent",
    "Updated name",
    "UpdatedName",
    "UpdatedSuite",
    "UpdatedTerm",
    "Updated intent",
    "Search results",
    "Test Case Detail",
    "Added test case",
    "Run progress",
    "Run aborted",
    "Retry started",
    "Run report",
    "Parallel execution",
    "Configuration saved",
    "Intent form",
    "Bound TestCase",
    "Extracted intents",
    "Auto-filled fields",
    "Exported insights",
    "Tab content",
    "Drill-down view",
    "Drill Down Detail",
)

hallucinated = []
unreachable_nav = []
url_nav = []
for c in domain_cases:
    for s in c.get("steps", []):
        action = s.get("action", "")
        if "Verify" in action and any(p.lower() in action.lower() for p in _HALLUCINATION_PHRASES):
            hallucinated.append((c.get("case_id", "?"), action))
        # P-Fix-UnreachableNav: detect generic 'Navigate to {page} page'
        # fallback steps (no UI nav menu entry for target page).
        action_stripped = action.strip()
        if action_stripped.startswith("Navigate to ") and action_stripped.endswith(" page"):
            unreachable_nav.append((c.get("case_id", "?"), action_stripped))
        # Detect forbidden URL navigation steps.
        if action_stripped.lower().startswith("access page url"):
            url_nav.append((c.get("case_id", "?"), action_stripped))

print(f"\n=== Hallucinated verify steps in Domain cases: {len(hallucinated)} ===")
for cid, action in hallucinated[:30]:
    print(f"  [{cid}] {action}")
if len(hallucinated) > 30:
    print(f"  ... and {len(hallucinated) - 30} more")

print(f"\n=== Unreachable-nav fallback steps: {len(unreachable_nav)} ===")
for cid, action in unreachable_nav[:30]:
    print(f"  [{cid}] {action}")
if len(unreachable_nav) > 30:
    print(f"  ... and {len(unreachable_nav) - 30} more")

print(f"\n=== Forbidden URL-nav steps: {len(url_nav)} ===")
for cid, action in url_nav[:30]:
    print(f"  [{cid}] {action}")

print(f"\nSummary: {len(hallucinated)} hallucinated / "
      f"{len(unreachable_nav)} unreachable-nav / "
      f"{len(url_nav)} url-nav out of {len(domain_cases)} Domain cases")
