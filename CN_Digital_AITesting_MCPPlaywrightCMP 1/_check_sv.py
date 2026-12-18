"""Check remaining failed checks."""
import json

r = json.load(open('notes/testing_coworker/harness/supervision_report.json', encoding='utf-8'))

print('=== Supervision Report Summary ===')
print(f'total_passed: {r["total_passed"]}')
print(f'total_failed: {r["total_failed"]}')
print(f'blocked: {r["blocked"]}')
print(f'summary: {r["summary"]}')

failed_checks = [c for c in r['checks'] if not c['passed']]
print(f'\n=== Failed checks: {len(failed_checks)} ===')
for c in failed_checks:
    print(f'\nCheck {c["check_id"]}: {c["check_name"]}')
    print(f'  severity: {c["severity"]}')
    print(f'  message: {c["message"][:500]}')
    print(f'  failed_cases count: {len(c["failed_cases"])}')
    for fc in c['failed_cases'][:5]:
        print(f'    - {fc[:250]}')
