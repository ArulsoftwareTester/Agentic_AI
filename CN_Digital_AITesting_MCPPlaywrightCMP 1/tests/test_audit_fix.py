"""Quick test for audit_dom encoding fix."""
import sys
import base64
sys.path.insert(0, '.')
sys.path.insert(0, 'src')

from src.mcp_server.nl_tools_registry import encode_custom_code

# Simulate audit_dom sample_code
audit_js = "() => { return {}; }"
sample_code = f"""import time
result = await page.evaluate('''{audit_js}''')
ts = time.strftime("%Y%m%d-%H%M%S")
fname = f"logs/audit-dom-{{ts}}.json"
os.makedirs("logs", exist_ok=True)
with open(fname, "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
return json.dumps({{"status": "passed", "audit_file": fname, "summary": result}})"""

print("=== Original sample_code ===")
for i, line in enumerate(sample_code.split('\n'), 1):
    print(f"{i:3}: {line}")

encoded = encode_custom_code(sample_code)
full_code = base64.b64decode(encoded).decode('utf-8')

print("\n=== Full code after encode_custom_code ===")
for i, line in enumerate(full_code.split('\n'), 1):
    print(f"{i:3}: {line}")

print("\n=== Compile check ===")
import ast
try:
    ast.parse(full_code)
    print("OK: compiles successfully")
except SyntaxError as e:
    print(f"FAIL: {e}")
