"""Topic 18: Audit click step labels against test_points.json — do clicked
buttons/links/tabs actually exist on the target page?"""
import sys
import re
import logging
import json
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

logging.basicConfig(level=logging.ERROR)

from semantic_harness._60_generator.case_generator_v2 import generate_cases
from semantic_harness._60_generator.case_matrix_generators import generate_all_cases

# Load test_points.json to get real page labels
tp_path = _PROJECT_ROOT / "notes" / "testing_coworker" / "harness" / "test_points.json"
with open(tp_path, "r", encoding="utf-8") as f:
    test_points = json.load(f)

# Build page -> set of labels mapping
page_labels = {}
for tp in test_points.get("test_points", []):
    page = tp.get("page", "")
    label = tp.get("label", "")
    if page and label:
        if page not in page_labels:
            page_labels[page] = set()
        page_labels[page].add(label.lower())

# Also add nav menu labels (always available)
NAV_LABELS = {"home", "test case library", "test suite", "environment & account",
              "capability insights", "account"}

v2 = generate_cases("testing_coworker")
domain = generate_all_cases("testing_coworker", expand_variants=False)
all_cases = v2 + domain

# For each click step, check if the clicked label exists on the page
# that the case navigates to
mismatches = []
for case in all_cases:
    cn = case.get("case_name", "?")
    steps = case.get("steps", [])
    # Determine target page from first navigate step
    target_page = ""
    for step in steps:
        action = step.get("action", "")
        if "header menu" in action.lower() or "navigate" in action.lower():
            labels = re.findall(r"'([^']+)'", action)
            if labels:
                target_page = labels[-1]  # last quoted = menu label
            break

    # Map menu label to page name
    page_map = {
        "Home": "Home", "Test Case Library": "Library",
        "Test Suite": "Site", "Environment & Account": "Account",
        "Capability Insights": "CapabilityInsights",
    }
    page_name = page_map.get(target_page, target_page)
    available = page_labels.get(page_name, set()) | NAV_LABELS

    # Check click steps
    for step in steps:
        action = step.get("action", "")
        if "Click" not in action:
            continue
        # Skip navigation clicks
        if "header menu" in action.lower():
            continue
        # Extract clicked label
        click_labels = re.findall(r"'([^']+)'", action)
        if not click_labels:
            continue
        clicked = click_labels[0].lower()
        # Skip generic labels
        if clicked in ("ok", "cancel", "save", "submit", "close", "confirm",
                       "first row", "search", "reset"):
            continue
        # Check if clicked label exists on the page
        if clicked not in available:
            # Check partial match
            partial = any(clicked in lbl or lbl in clicked for lbl in available)
            if not partial:
                mismatches.append((cn, step.get("step_no"), action, page_name))

print(f"Click label not on page: {len(mismatches)}")
for cn, sno, act, pg in mismatches[:20]:
    print(f"\n  {cn} (page={pg}) step {sno}: {act}")
