"""Initialize manifest_baseline.json from the current helper_manifest.json.

Run this ONCE after acknowledging the current 42 duplicates + 0 dead code as
accepted tech debt. After this, Check 14 will alert when NEW duplicates or
dead code appear.

Usage:
    python scripts/semantic_harness/_99_audit/_init_manifest_baseline.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Also add scripts/ so `from semantic_harness._99_audit...` works
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

try:
    from semantic_harness._99_audit.manifest_duplicate_linter import (
        establish_baseline,
        audit_manifest_duplicates,
    )
except ImportError:
    from manifest_duplicate_linter import (
        establish_baseline,
        audit_manifest_duplicates,
    )

print("Establishing baseline from current helper_manifest.json...")
baseline_path = establish_baseline()
print(f"Baseline written to: {baseline_path}")

print()
print("Verifying — running audit against new baseline:")
audit = audit_manifest_duplicates()
print(f"  Duplicates: {audit.duplicates_count} (baseline tech debt)")
print(f"  Dead code: {audit.dead_code_count} (baseline tech debt)")
print(f"  NEW duplicates: {audit.new_duplicates_count}")
print(f"  NEW dead code: {audit.new_dead_code_count}")
print(f"  Passed: {audit.passed}")
if audit.passed:
    print()
    print("  ✅ Baseline established — future runs will alert on new duplicates.")
else:
    print()
    print("  ⚠️  Audit still reports new items — investigate before proceeding.")
