"""Debug script: show what's in the stripped verify sample_code."""
import os
import re
import sys
import importlib.util
from pathlib import Path

os.environ.pop("INLINE_HELPERS", None)
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))


def _load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    verify_executor_path = (
        REPO / "src" / "mcp_server" / "verify_engine" / "verify_executor.py"
    )
    verify_executor = _load_module("verify_executor_debug", verify_executor_path)

    print(f"_RAW_TEMPLATE_CONTENT size: {len(verify_executor._RAW_TEMPLATE_CONTENT)} bytes")
    print(f"_TEMPLATE_CONTENT size: {len(verify_executor._TEMPLATE_CONTENT)} bytes")
    print(f"Phase A' reduction: "
          f"{(1 - len(verify_executor._TEMPLATE_CONTENT) / len(verify_executor._RAW_TEMPLATE_CONTENT)) * 100:.1f}%")

    intent_json = (
        '{"action":"verify","project":"testing_coworker","target":'
        '{"type":"button","semantic_locator":{"context":"page","label":"Save"}},'
        '"assertion":{"type":"visible","operator":"visible","expected":true}}'
    )

    # Test 1: just slicing (no stripping)
    assert_type = verify_executor._extract_assert_type(intent_json)
    print(f"\nassert_type: {assert_type!r}")
    sliced = verify_executor._slice_verify_dispatch(
        verify_executor._TEMPLATE_CONTENT, assert_type
    )
    print(f"After slicing only: {len(sliced)} bytes ({len(sliced)/1024:.1f} KB)")

    # Test 2: just stripping (no slicing)
    stripped_full = verify_executor._strip_verify_helpers(verify_executor._TEMPLATE_CONTENT)
    print(f"After stripping only (no slicing): {len(stripped_full)} bytes ({len(stripped_full)/1024:.1f} KB)")

    # Test 3: stripping AFTER slicing
    stripped_sliced = verify_executor._strip_verify_helpers(sliced)
    print(f"After slicing + stripping: {len(stripped_sliced)} bytes ({len(stripped_sliced)/1024:.1f} KB)")

    # Print line count breakdown
    sliced_lines = sliced.split('\n')
    stripped_sliced_lines = stripped_sliced.split('\n')
    print(f"sliced line count: {len(sliced_lines)}")
    print(f"stripped+sliced line count: {len(stripped_sliced_lines)}")

    # Look for what's in the stripped output (top 50 lines, then bottom 30)
    print(f"\n--- First 30 lines of stripped+sliced ---")
    for i, line in enumerate(stripped_sliced_lines[:30]):
        print(f"{i+1:4d}: {line[:120]}")

    print(f"\n--- Last 30 lines of stripped+sliced ---")
    total = len(stripped_sliced_lines)
    for i, line in enumerate(stripped_sliced_lines[-30:]):
        print(f"{total-30+i+1:4d}: {line[:120]}")

    # Check the largest lines in the stripped output
    print(f"\n--- Top 10 longest lines in stripped+sliced ---")
    lines_with_len = [(i, line, len(line)) for i, line in enumerate(stripped_sliced_lines)]
    lines_with_len.sort(key=lambda x: x[2], reverse=True)
    for i, line, sz in lines_with_len[:10]:
        print(f"  line {i+1} ({sz} chars): {line[:200]}")

    # Check if there are still comments in the stripped output
    comment_lines = [i for i, line in enumerate(stripped_sliced_lines) if line.strip().startswith('#')]
    print(f"\ncomment lines in stripped+sliced: {len(comment_lines)}")
    if comment_lines:
        print("first 5 comment lines:")
        for i in comment_lines[:5]:
            print(f"  line {i+1}: {stripped_sliced_lines[i][:120]}")

    # Check for blank lines
    blank_lines = sum(1 for line in stripped_sliced_lines if not line.strip())
    print(f"blank lines: {blank_lines}")


if __name__ == "__main__":
    main()
