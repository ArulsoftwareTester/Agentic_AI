"""Decode the base64 sample_code from MCP log and check for P5-Fix markers."""
import base64
import re
from pathlib import Path

log_path = Path("D:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/logs/mcp-2026-06-29.log")
content = log_path.read_text(encoding="utf-8", errors="ignore")

# Find all base64-looking long strings (sample_code uploads)
# Pattern: a long base64 string on a log line
lines = content.splitlines()

# Find lines containing "structured_intent_executor" or long base64
b64_candidates = []
for i, line in enumerate(lines):
    # Look for base64 strings longer than 500 chars
    matches = re.findall(r'[A-Za-z0-9+/=]{500,}', line)
    for m in matches:
        b64_candidates.append((i+1, m))

print(f"Found {len(b64_candidates)} base64 candidates")

for idx, (lineno, b64) in enumerate(b64_candidates[-3:]):  # last 3
    print(f"\n=== Candidate {idx+1} (line {lineno}, len={len(b64)}) ===")
    try:
        # Add padding
        padding = 4 - len(b64) % 4
        if padding != 4:
            b64 += "=" * padding
        decoded = base64.b64decode(b64).decode('utf-8', errors='ignore')
        print(f"Decoded length: {len(decoded)}")
        print(f"Contains P5-Fix-Button: {'P5-Fix-Button' in decoded}")
        print(f"Contains P5-Fix-BladeWait: {'P5-Fix-BladeWait' in decoded}")
        print(f"Contains fxs-blade-open: {'fxs-blade-open' in decoded}")
        print(f"Contains P5-Fix-menu_item: {'P5-Fix-menu_item' in decoded}")
        print(f"Contains P5-Fix=>: {'P5-Fix=>' in decoded}")
        print(f"Contains _intune_navigate_sidebar: {'_intune_navigate_sidebar' in decoded}")
        print(f"Contains _intune_expand_sidebar: {'_intune_expand_sidebar' in decoded}")
        print(f"Contains _intune_click_button: {'_intune_click_button' in decoded}")
        # Print the navigate_sidebar section if exists
        if '_intune_navigate_sidebar' in decoded:
            start = decoded.find('async def _intune_navigate_sidebar')
            if start >= 0:
                snippet = decoded[start:start+2000]
                print(f"\n--- _intune_navigate_sidebar snippet ---")
                print(snippet[:1500])
    except Exception as e:
        print(f"Decode failed: {e}")
