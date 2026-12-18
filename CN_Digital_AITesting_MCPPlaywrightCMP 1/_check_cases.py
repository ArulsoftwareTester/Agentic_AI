"""Find CQ H4 sync in all cases."""
import json

data = json.load(open('notes/testing_coworker/harness/generated_cases_v2.json', encoding='utf-8'))
cases = data.get('cases', []) if isinstance(data, dict) else data
print(f'generated_cases_v2.json: {len(cases)} cases')

# Search for "sync" or "secret" in case_name
sync_cases = [c for c in cases if isinstance(c, dict) and ('sync' in c.get('case_name', '').lower() or 'secret' in c.get('case_name', '').lower())]
print(f'\nSync/secret cases: {len(sync_cases)}')
for c in sync_cases[:5]:
    print(f'  case_id={c.get("case_id", "?")} case_name={c.get("case_name", "?")}')

# Search for "H4" in case_id
h4_cases = [c for c in cases if isinstance(c, dict) and 'H4' in str(c.get('case_id', ''))]
print(f'\nH4 cases: {len(h4_cases)}')
for c in h4_cases[:5]:
    print(f'  case_id={c.get("case_id", "?")} case_name={c.get("case_name", "?")}')

# Show all CQ case_ids
cq_cases = [c for c in cases if isinstance(c, dict) and str(c.get('case_id', '')).startswith('CQ-')]
print(f'\nAll CQ case_ids: {len(cq_cases)}')
for c in cq_cases:
    print(f'  {c.get("case_id", "?")}: {c.get("case_name", "?")[:80]}')
