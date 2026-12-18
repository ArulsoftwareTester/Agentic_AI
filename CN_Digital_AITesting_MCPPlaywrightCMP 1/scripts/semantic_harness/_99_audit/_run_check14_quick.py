"""Quick verification script for Check 14 (manifest_duplicate_linter).

Runs the auditor against the current helper_manifest.json and prints
key metrics. Used for manual verification after baseline changes.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

try:
    from semantic_harness._99_audit.manifest_duplicate_linter import (
        audit_manifest_duplicates,
    )
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from manifest_duplicate_linter import (
        audit_manifest_duplicates,
    )

result = audit_manifest_duplicates()
print(f"Manifest path: {result.manifest_path}")
print(f"Baseline path: {result.baseline_path}")
print(f"Baseline established: {result.baseline_established}")
print()
print(f"Duplicates: {result.duplicates_count} (baseline tech debt)")
print(f"Dead code: {result.dead_code_count} (baseline tech debt)")
print(f"NEW duplicates: {result.new_duplicates_count}")
print(f"NEW dead code: {result.new_dead_code_count}")
print(f"Passed: {result.passed}")
print()

if result.new_duplicates_count > 0:
    print(f"=== NEW duplicate helpers ({result.new_duplicates_count}) ===")
    for w in result.warnings:
        if w.get("category") == "NEW_DUPLICATE":
            print(f"  - {w.get('helper_name', '')} in {w.get('defined_in', [])}")
    print()

if result.new_dead_code_count > 0:
    print(f"=== NEW dead code ({result.new_dead_code_count}) ===")
    for w in result.warnings:
        if w.get("category") == "NEW_DEAD_CODE":
            print(f"  - {w.get('helper_name', '')}")
    print()

print(f"Total warnings: {len(result.warnings)}")
by_cat: dict = {}
for w in result.warnings:
    cat = w.get("category", "unknown")
    by_cat[cat] = by_cat.get(cat, 0) + 1
print(f"By category: {json.dumps(by_cat, indent=2)}")
