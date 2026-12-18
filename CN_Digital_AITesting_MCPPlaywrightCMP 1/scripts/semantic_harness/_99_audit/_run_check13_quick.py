"""Quick smoke test for Check 13 template_ast_linter."""
import sys
import json
from pathlib import Path

# Add scripts/ to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from semantic_harness._99_audit.template_ast_linter import audit_all_executors

result = audit_all_executors()
print(f"Executors audited: {result['executors_audited']}")
print(f"Passed: {result['executors_passed']}")
print(f"Failed: {result['executors_failed']}")
print(f"Total errors: {result['total_errors']}")
print(f"Total warnings (incl. info): {result['total_warnings']}")
print(f"By category: {json.dumps(result['by_category'], indent=2)}")
print(f"By project: {json.dumps(result['by_project'], indent=2)}")
print()
print(f"Sample errors (top 10):")
for w in result.get('sample_errors', [])[:10]:
    print(f"  [{w['severity']}] {w['project']}/{w['executor']} [{w['category']}]")
    print(f"    {w['detail'][:200]}")
