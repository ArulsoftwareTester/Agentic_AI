"""Find UI-visible Chinese strings in the frontend (excluding comment lines)."""
import re
import sys

FILES = [
    r"D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightWeb\src\pages\TestSuite\TestSuite.tsx",
    r"D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightWeb\src\pages\Site\Site.tsx",
    r"D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightWeb\src\hooks\useDriftRecovery.ts",
]
CJK = re.compile(r"[\u4e00-\u9fff]")
# a line is a comment if its first non-space token is // or /* or * (block continuation)
for path in FILES:
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
                continue
            if CJK.search(line):
                print(f"{path.split(chr(92))[-1]}:{i}: {stripped[:180]}")
