import sys
from pathlib import Path
# Moved from project root to tests/adhoc/ on 2026-07-20.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.mcp_server.scan_engine import ScanEngine

e = ScanEngine('flow')
scan_js_body = e.generate_scan_js()

audit_js = f"""() => {{
const r = {{ page_info: {{ url: window.location.href, title: document.title }}, selectors: {{}} }};
{scan_js_body}
return r;
}}"""

with open('d:/tmp_audit_js_direct.txt', 'w', encoding='utf-8') as f:
    f.write(audit_js)

print(f'Audit JS: {len(audit_js)} chars')
print(f'First line: {audit_js.split(chr(10))[0]}')
print(f'Last line: {audit_js.split(chr(10))[-1]}')
