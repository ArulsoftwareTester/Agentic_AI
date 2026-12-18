"""Fix generated_cases_v2.json: keep only cases whose page matches a nav menu label.

Root cause: harness used route_inventory.json (PascalCase route names) as page
list, but the platform's nav menu uses different labels. The executor searches
for menu items by visible label text, so "Click header menu 'McpTestSuite'"
fails with "Menu item 'McpTestSuite' not found".

This script:
  1. DELETES cases whose page has no nav menu entry (49 cases)
  2. Ensures Step 1 action uses the actual menu label
  3. Keeps only cases where page matches one of the 18 nav menu labels

Nav menu labels (from Layout.tsx navMenuItems):
  Home, Test Case Library, Test Suite, Terminology, Environment & Account,
  Documentation, MCP Guide, Evolution, Context Capture, New Project Online,
  Troubleshoot SOP, 工作原理, Coach Once, 技术分享, Tips, CLI, TODO,
  Capability Insights
  (Helper Manifest is a Docs sub-item but the route key is 'helper-manifest'
  with no corresponding case page in the harness output, so it's omitted here.)
"""
import json
import re
import sys
from pathlib import Path

# Actual nav menu labels from Layout.tsx navMenuItems (18 unique pages)
ACTUAL_MENUS = {
    "Home",
    "Test Case Library",
    "Test Suite",
    "Terminology",
    "Environment & Account",
    "Documentation",
    "MCP Guide",
    "Evolution",
    "Context Capture",
    "New Project Online",
    "Troubleshoot SOP",
    "工作原理",
    "Coach Once",
    "技术分享",
    "Tips",
    "CLI",
    "TODO",
    "Capability Insights",
}


def fix_step1_action(action: str, menu_label: str) -> str:
    """Ensure Step 1 action references the actual menu label."""
    action = re.sub(
        r"Click header menu '[^']+'",
        f"Click header menu '{menu_label}'",
        action,
    )
    action = re.sub(
        r"Click '[^']+' menu item",
        f"Click '{menu_label}' menu item",
        action,
    )
    action = re.sub(
        r"Navigate to [^\s]+ page",
        f"Click header menu '{menu_label}'",
        action,
    )
    return action


def main():
    cmp_root = Path(__file__).resolve().parents[3]
    cases_path = cmp_root / "notes" / "testing_coworker" / "harness" / "generated_cases_v2.json"
    if not cases_path.exists():
        print(f"ERROR: {cases_path} not found")
        sys.exit(1)

    data = json.loads(cases_path.read_text(encoding="utf-8"))
    original_cases = data.get("cases", [])
    print(f"Loaded {len(original_cases)} cases from {cases_path}")

    kept = []
    deleted_pages = {}
    for case in original_cases:
        page = case.get("page", "")
        if page in ACTUAL_MENUS:
            # Ensure Step 1 uses the actual menu label
            steps = case.get("steps", [])
            if steps:
                steps[0]["action"] = fix_step1_action(steps[0].get("action", ""), page)
            kept.append(case)
        else:
            deleted_pages[page] = deleted_pages.get(page, 0) + 1

    print(f"Kept {len(kept)} cases (pages with nav menu)")
    print(f"Deleted {len(original_cases) - len(kept)} cases (pages without nav menu):")
    for p, cnt in sorted(deleted_pages.items()):
        print(f"  {p}: {cnt}")

    data["cases"] = kept
    data["case_count"] = len(kept)

    cases_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nWrote {len(kept)} fixed cases to {cases_path}")

    print("\n=== Sample Step 1 actions (kept cases) ===")
    for case in kept[:5]:
        name = case.get("case_name", "")
        page = case.get("page", "")
        step1 = case.get("steps", [{}])[0].get("action", "") if case.get("steps") else ""
        print(f"  {name} (page={page}): {step1}")


if __name__ == "__main__":
    main()
