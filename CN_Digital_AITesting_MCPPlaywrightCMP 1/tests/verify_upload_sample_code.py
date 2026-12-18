"""Verify generated sample_code syntax for upload action."""
import ast
import json
import re
import sys
from pathlib import Path

# Read form_executor.py source directly
source = Path("src/mcp_server/form_executor.py").read_text(encoding="utf-8")

# Extract _SAMPLE_CODE_TEMPLATE
m = re.search(r"_SAMPLE_CODE_TEMPLATE = '''(.*?)'''\n", source, re.DOTALL)
if not m:
    print("ERROR: Cannot find _SAMPLE_CODE_TEMPLATE")
    sys.exit(1)
template = m.group(1)

# Simulate build_form_executor_sample_code
test_intents = [
    # Upload with value
    {"action": "upload", "target": {"type": "input", "value": "test_sample.docx",
      "semantic_locator": {"context": "form", "label": "Upload Document"}},
     "post_action": {"submit_after_upload": True}},
    # Upload with label only
    {"action": "upload", "target": {"type": "input",
      "semantic_locator": {"context": "form", "label": "tb_sample.tmx"}}},
    # Upload with custom submit button text
    {"action": "upload", "target": {"type": "input", "value": "audio.mp3"},
     "post_action": {"submit_after_upload": True, "submit_button_text": "Upload,Confirm"}},
    # Upload with empty value (edge case)
    {"action": "upload", "target": {"type": "input", "value": ""}},
    # Fill action (regression test)
    {"action": "fill", "target": {"type": "input", "value": "test",
      "semantic_locator": {"context": "form", "label": "Name"}}},
]

for i, intent in enumerate(test_intents, 1):
    intent_json = json.dumps(intent)
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = template.replace("__INTENT_JSON__", safe_intent)
    code = code.replace("{FAST_TIMEOUT}", "5000")
    code = code.replace("{LOAD_TIMEOUT}", "10000")
    code = code.replace("{NAV_TIMEOUT}", "15000")
    try:
        ast.parse(code)
        print(f"Test {i}: SYNTAX OK (action={intent['action']}, len={len(code)})")
    except SyntaxError as e:
        print(f"Test {i}: SYNTAX ERROR — {e}")
        # Show context around error
        lines = code.split("\n")
        start = max(0, e.lineno - 3)
        end = min(len(lines), e.lineno + 2)
        for ln in range(start, end):
            marker = ">>>" if ln == e.lineno - 1 else "   "
            print(f"  {marker} {ln+1}: {lines[ln]}")
        sys.exit(1)

print("\nAll sample_code syntax checks PASSED")
