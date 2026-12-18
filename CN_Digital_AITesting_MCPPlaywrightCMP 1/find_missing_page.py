"""Find _build_verify_step calls missing page= parameter."""
import re
from pathlib import Path

src = Path("scripts/semantic_harness/_60_generator/case_matrix_generators.py").read_text(encoding="utf-8")
lines = src.split("\n")

in_verify = False
verify_start = -1
buf = []
missing = []

for i, line in enumerate(lines, 1):
    if "_build_verify_step(" in line and "def _build_verify_step" not in line:
        # New verify call starts
        if in_verify and buf:
            # Previous verify didn't close cleanly
            text = "\n".join(buf)
            if "page=" not in text:
                missing.append((verify_start, text))
        in_verify = True
        verify_start = i
        buf = [line]
    elif in_verify:
        buf.append(line)
        # Check for end of call: line ends with ), or ),
        stripped = line.strip()
        if stripped.endswith("),") or (stripped.endswith(")") and "page=" in "\n".join(buf)):
            text = "\n".join(buf)
            if "page=" not in text:
                missing.append((verify_start, text))
            in_verify = False
            buf = []
        elif stripped == "]" or stripped == "],":
            in_verify = False
            buf = []

# Handle any remaining
if in_verify and buf:
    text = "\n".join(buf)
    if "page=" not in text:
        missing.append((verify_start, text))

print(f"Missing page= count: {len(missing)}")
for ln, text in missing:
    print(f"--- L{ln} ---")
    print(text)
    print()
