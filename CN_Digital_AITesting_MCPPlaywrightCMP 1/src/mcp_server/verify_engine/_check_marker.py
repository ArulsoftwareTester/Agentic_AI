"""Check if P-Fix-PageBodyValue marker is in _TEMPLATE_CONTENT."""
import sys
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))


def _load_module(name, file_path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    ve = _load_module(
        "ve_check",
        REPO / "src" / "mcp_server" / "verify_engine" / "verify_executor.py",
    )
    raw = ve._RAW_TEMPLATE_CONTENT
    stripped = ve._TEMPLATE_CONTENT
    print(f"_RAW_TEMPLATE_CONTENT size: {len(raw)}")
    print(f"_TEMPLATE_CONTENT size: {len(stripped)}")
    print(f"'P-Fix-PageBodyValue' in RAW: {'P-Fix-PageBodyValue' in raw}")
    print(f"'P-Fix-PageBodyValue' in STRIPPED: {'P-Fix-PageBodyValue' in stripped}")
    # Count occurrences
    print(f"RAW count: {raw.count('P-Fix-PageBodyValue')}")
    print(f"STRIPPED count: {stripped.count('P-Fix-PageBodyValue')}")

    # Check sliced
    sliced = ve._slice_verify_dispatch(stripped, "visible")
    print(f"\nSliced (visible) size: {len(sliced)}")
    print(f"'P-Fix-PageBodyValue' in SLICED: {'P-Fix-PageBodyValue' in sliced}")
    print(f"SLICED count: {sliced.count('P-Fix-PageBodyValue')}")
    # Check for visible-branch-specific markers (should be present)
    for marker in ["PageBodyValue", "page_loads_keywords", "body_text", "_want_visible", "enter branch"]:
        print(f"  '{marker}' in SLICED: {marker in sliced}")
    # Check if the else fallback is present (should be)
    print(f"  'Unsupported assertion type' in SLICED: {'Unsupported assertion type' in sliced}")
    idx = stripped.find("P-Fix-PageBodyValue")
    if idx >= 0:
        start = max(0, idx - 50)
        end = min(len(stripped), idx + 100)
        print(f"\nFirst occurrence context: ...{stripped[start:end]!r}...")


if __name__ == "__main__":
    main()
