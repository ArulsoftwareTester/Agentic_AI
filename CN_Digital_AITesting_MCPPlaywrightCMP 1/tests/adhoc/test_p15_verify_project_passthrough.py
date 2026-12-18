"""Unit tests for P15-VerifyProjectPassthrough.

Verifies that normalize_verify_intent preserves the "project" field from
the raw intent so extract_project_from_script() can find it in the
generated verify script and inject the correct helper_bundle.

Evidence: V9 batch 2026-08-19 — verify scripts consistently logged
"[P2-HelperBundle] no project detected in script" because
normalize_verify_intent rebuilt the dict without the "project" field.
"""
import json
import sys
import types
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
VERIFY_INTENT = REPO / "src" / "mcp_server" / "verify_engine" / "verify_intent.py"


def _load_module():
    """Load verify_intent.py as a module with proper package context."""
    # Build fake package hierarchy for relative imports
    src_pkg = types.ModuleType("src")
    src_pkg.__path__ = [str(REPO / "src")]
    sys.modules.setdefault("src", src_pkg)

    log_mod = types.ModuleType("src.log")
    log_mod.logger = type("L", (), {
        "info": lambda *a, **k: None,
        "debug": lambda *a, **k: None,
        "warning": lambda *a, **k: None,
        "error": lambda *a, **k: None,
    })()
    sys.modules.setdefault("src.log", log_mod)

    mcp_pkg = types.ModuleType("src.mcp_server")
    mcp_pkg.__path__ = [str(REPO / "src" / "mcp_server")]
    sys.modules.setdefault("src.mcp_server", mcp_pkg)

    ve_pkg = types.ModuleType("src.mcp_server.verify_engine")
    ve_pkg.__path__ = [str(REPO / "src" / "mcp_server" / "verify_engine")]
    sys.modules.setdefault("src.mcp_server.verify_engine", ve_pkg)

    spec = importlib.util.spec_from_file_location(
        "src.mcp_server.verify_engine.verify_intent", VERIFY_INTENT
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_p15_project_field_preserved():
    """project field from raw intent is preserved in normalized output."""
    mod = _load_module()
    raw = {
        "action": "verify",
        "project": "testing_coworker",
        "target": {
            "type": "toast",
            "semantic_locator": {"context": "page", "label": "Success"},
        },
        "assertion": {"type": "visible", "operator": "visible"},
    }
    result = mod.normalize_verify_intent(raw)
    assert "project" in result, "project field missing from normalized output"
    assert result["project"] == "testing_coworker"


def test_p15_project_field_absent_when_not_in_raw():
    """When raw has no project, normalized output has no project key."""
    mod = _load_module()
    raw = {
        "action": "verify",
        "target": {
            "type": "text",
            "semantic_locator": {"context": "page", "label": "Hello"},
        },
    }
    result = mod.normalize_verify_intent(raw)
    assert "project" not in result, "project should not appear when raw has none"


def test_p15_project_field_empty_string_not_passthrough():
    """Empty string project is NOT passed through (matches L14-B empty-project fix)."""
    mod = _load_module()
    raw = {
        "action": "verify",
        "project": "",
        "target": {
            "type": "text",
            "semantic_locator": {"context": "page", "label": "Hello"},
        },
    }
    result = mod.normalize_verify_intent(raw)
    assert "project" not in result, "empty project should not be passed through"


def test_p15_project_passthrough_with_different_projects():
    """Project field is preserved for different project names (cross-project)."""
    mod = _load_module()
    for proj in ["testing_coworker", "oneforma", "ups", "centrifuge"]:
        raw = {
            "action": "verify",
            "project": proj,
            "target": {
                "type": "text",
                "semantic_locator": {"context": "page", "label": "X"},
            },
        }
        result = mod.normalize_verify_intent(raw)
        assert result.get("project") == proj, f"project={proj} not preserved"


def test_p15_project_field_in_json_for_extract():
    """The normalized JSON output contains "project" pattern that
    extract_project_from_script regex can find."""
    import re
    mod = _load_module()
    raw = {
        "action": "verify",
        "project": "testing_coworker",
        "target": {
            "type": "toast",
            "semantic_locator": {"context": "page", "label": ""},
        },
        "assertion": {"type": "visible"},
    }
    result = mod.normalize_verify_intent(raw)
    json_str = json.dumps(result, ensure_ascii=False)
    # Simulate extract_project_from_script's regex
    m = re.search(r'"project"\s*:\s*"([a-z_]+)"', json_str)
    assert m is not None, f"project pattern not found in JSON: {json_str[:200]}"
    assert m.group(1) == "testing_coworker"


def test_p15_fix_code_present():
    """P15 fix marker is present in verify_intent.py source."""
    src = VERIFY_INTENT.read_text(encoding="utf-8")
    assert "P15-VerifyProjectPassthrough" in src, "P15 marker not found"
    assert 'raw["project"]' in src or "raw.get(\"project\")" in src, \
        "project passthrough code not found"


if __name__ == "__main__":
    tests = [
        test_p15_project_field_preserved,
        test_p15_project_field_absent_when_not_in_raw,
        test_p15_project_field_empty_string_not_passthrough,
        test_p15_project_passthrough_with_different_projects,
        test_p15_project_field_in_json_for_extract,
        test_p15_fix_code_present,
    ]
    passed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS: {t.__name__}")
            passed += 1
        except Exception as e:
            print(f"  FAIL: {t.__name__}: {e}")
    print(f"\n{passed}/{len(tests)} passed")
    sys.exit(0 if passed == len(tests) else 1)
