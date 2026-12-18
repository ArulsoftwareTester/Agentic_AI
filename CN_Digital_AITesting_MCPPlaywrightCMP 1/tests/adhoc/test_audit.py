import sys
from pathlib import Path
# Moved from project root to tests/adhoc/ on 2026-07-20.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.mcp_server.scan_engine import ScanEngine
from src.mcp_server.nl_tools_registry import encode_custom_code
import base64, textwrap

e = ScanEngine('flow')
scan_js_body = e.generate_scan_js()

audit_js = f"""() => {{
const r = {{ page_info: {{ url: window.location.href, title: document.title }}, selectors: {{}} }};
{scan_js_body}
return r;
}}"""

mode = 'full'
sample_code = f"""import time
_audit_js = '''{audit_js}'''.replace("__AUDIT_MODE__", "{mode}")
result = await page.evaluate(_audit_js)
ts = time.strftime("%Y%m%d-%H%M%S")
fname = f"logs/audit-dom-{{ts}}.json"
os.makedirs("logs", exist_ok=True)
with open(fname, "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
return json.dumps({{"status": "passed", "audit_file": fname, "summary": result, "mode": "{mode}"}})
"""

encoded = encode_custom_code(sample_code)
full_code = base64.b64decode(encoded).decode('utf-8')

with open('d:/tmp_full_code.txt', 'w', encoding='utf-8') as f:
    f.write(full_code)

# Extract just the _audit_js value
lines = full_code.split('\n')
in_audit = False
audit_lines = []
for line in lines:
    if "_audit_js = '''" in line:
        in_audit = True
        audit_lines.append(line.split("'''")[1] if "'''" in line.split("_audit_js = '''")[1] else "")
        continue
    if in_audit:
        if "'''" in line:
            audit_lines.append(line.split("'''")[0])
            break
        audit_lines.append(line)

audit_js_actual = '\n'.join(audit_lines)
with open('d:/tmp_audit_js_actual.txt', 'w', encoding='utf-8') as f:
    f.write(audit_js_actual)

print(f'Full code: {len(full_code)} chars')
print(f'Audit JS actual: {len(audit_js_actual)} chars')
print(f'Has triple quote in audit_js: {chr(39)*3 in audit_js}')
