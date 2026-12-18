"""Inspect test_points.json: list REAL labels available per page."""
import json
from pathlib import Path

tp_path = Path("notes/testing_coworker/harness/test_points.json")
with tp_path.open(encoding="utf-8") as f:
    data = json.load(f)

print(f"Total test_points: {data.get('total_test_points', 0)}")
print()

# Group by page
by_page = {}
for tp in data.get("test_points", []):
    page = tp.get("page", "?")
    by_page.setdefault(page, []).append(tp)

# Nav menu items (appear on every page as global nav)
NAV_LABELS = {"Home", "Test Case Library", "Test Suite", "Environment & Account",
              "Docs", "CLI", "TODO", "Capability Insights", "OneForma",
              "Testing Coworker"}

for page in sorted(by_page.keys()):
    tps = by_page[page]
    print(f"=== Page: {page} ({len(tps)} test_points) ===")
    # Group by type
    by_type = {}
    for tp in tps:
        t = tp.get("type", "?")
        by_type.setdefault(t, []).append(tp)
    for t in sorted(by_type.keys()):
        labels = [tp.get("label", "?") for tp in by_type[t]]
        # Mark nav items
        content_labels = [l for l in labels if l not in NAV_LABELS]
        nav_labels = [l for l in labels if l in NAV_LABELS]
        if content_labels:
            print(f"  [{t}] content: {content_labels[:8]}")
        if nav_labels:
            print(f"  [{t}] nav: {nav_labels[:4]}")
    print()
