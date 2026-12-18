"""P-Fix-ClickHallucination verification script.

Verifies that DomainK.generate() filters out K6 (Export) because "Export"
does not exist on the CapabilityInsights page in test_points.json.
"""
import sys
from pathlib import Path

# Add scripts/ to path for semantic_harness import
_SCRIPTS = Path(__file__).resolve().parent.parent.parent / "scripts"
sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator.case_matrix_generators import DomainK

dk = DomainK()
cases = dk.generate()

print(f"DomainK generated {len(cases)} cases:")
for c in cases:
    print(f"  - {c['case_id']}: {c['case_name']}")

print()
case_ids = {c["case_id"] for c in cases}
if "K-K6" in case_ids:
    print("FAIL: K-K6 (Export) was NOT filtered out — validation did not trigger")
    sys.exit(1)
else:
    print("PASS: K-K6 (Export) was correctly FILTERED OUT")
    print("      (Export button does not exist on CapabilityInsights page)")

# K1, K7, K8 should still be present (Refresh and Learned Capabilities exist)
for expected in ["K-K1", "K-K7", "K-K8"]:
    if expected not in case_ids:
        print(f"FAIL: {expected} was incorrectly filtered out")
        sys.exit(1)
    else:
        print(f"PASS: {expected} kept (label exists on page)")

print()
print("All checks passed — P-Fix-ClickHallucination working correctly")
