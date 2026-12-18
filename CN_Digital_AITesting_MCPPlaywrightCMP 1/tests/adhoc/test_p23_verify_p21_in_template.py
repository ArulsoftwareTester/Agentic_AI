"""P23-VerifyP21InTemplate: Check P21 marker is in verify_runtime.py.tpl
and verify the slicer keeps P21 when assert_type='visible'.

Loads verify_executor.py directly (bypassing mcp_server __init__) and
builds a script for toast/visible intent.
"""
import ast
import io
import json
import pathlib
import tokenize
import unittest

_repo_root = pathlib.Path(__file__).resolve().parents[2]
_tpl_path = _repo_root / "src" / "mcp_server" / "verify_engine" / "templates" / "verify_runtime.py.tpl"
_shared_path = _repo_root / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"


def _read_tpl():
    return _tpl_path.read_text(encoding="utf-8")


def _read_shared():
    return _shared_path.read_text(encoding="utf-8")


class TestP23VerifyP21InTemplate(unittest.TestCase):
    """Verify P21 fix is in the template and survives slicing."""

    def setUp(self):
        self.tpl = _read_tpl()
        self.shared = _read_shared()
        self.full = self.shared + "\n" + self.tpl

    def test_p21_marker_in_template(self):
        """P21 marker exists in verify_runtime.py.tpl."""
        self.assertIn("P21-ToastDisappearsBetweenP6AndFinalCheck", self.tpl,
                      "P21 marker not in template!")

    def test_p21_condition_in_template(self):
        """P21 toast condition check exists in template."""
        self.assertIn('_target_type in ("toast", "notification")', self.tpl,
                      "P21 toast target_type check not in template!")

    def test_p21_soft_pass_return(self):
        """P21 soft-pass returns status=passed."""
        # Find the P21 section
        p21_idx = self.tpl.find("P21-ToastDisappearsBetweenP6AndFinalCheck")
        self.assertGreaterEqual(p21_idx, 0, "P21 marker not found")
        # Look 2000 chars ahead for the soft-pass return
        p21_section = self.tpl[p21_idx:p21_idx + 2000]
        self.assertIn('"status": "passed"', p21_section,
                      "P21 soft-pass return not found in P21 section")
        self.assertIn("p21_recheck", p21_section,
                      "P21 p21_recheck field not in soft-pass return")

    def test_p21_in_visible_branch(self):
        """P21 is inside the visible branch (between 'elif visible' and
        'elif placeholder')."""
        visible_idx = self.tpl.find('elif _assert_type == "visible":')
        placeholder_idx = self.tpl.find('elif _assert_type == "placeholder":')
        p21_idx = self.tpl.find("P21-ToastDisappearsBetweenP6AndFinalCheck")

        self.assertGreater(visible_idx, 0, "visible branch not found")
        self.assertGreater(placeholder_idx, 0, "placeholder branch not found")
        self.assertGreater(p21_idx, 0, "P21 marker not found")

        self.assertGreater(p21_idx, visible_idx,
                           "P21 must be AFTER visible branch start")
        self.assertLess(p21_idx, placeholder_idx,
                        "P21 must be BEFORE placeholder branch (still in visible branch)")

    def test_p21_survives_slicing(self):
        """When slicer keeps 'visible' branch, P21 must be in output."""
        # Load verify_executor directly (bypass __init__ chain)
        import sys
        sys.path.insert(0, str(_repo_root / "src"))

        # Mock src package to avoid playwright_tools import
        import types
        if "src" not in sys.modules:
            src_mod = types.ModuleType("src")
            src_mod.__path__ = [str(_repo_root / "src")]
            sys.modules["src"] = src_mod
        if "src.mcp_server" not in sys.modules:
            ms_mod = types.ModuleType("src.mcp_server")
            ms_mod.__path__ = [str(_repo_root / "src" / "mcp_server")]
            sys.modules["src.mcp_server"] = ms_mod
        if "src.log" not in sys.modules:
            log_mod = types.ModuleType("src.log")
            log_mod.logger = type("logger", (), {
                "debug": lambda *a, **kw: None,
                "info": lambda *a, **kw: None,
                "warning": lambda *a, **kw: None,
                "error": lambda *a, **kw: None,
            })
            sys.modules["src.log"] = log_mod
        if "src.config" not in sys.modules:
            cfg_mod = types.ModuleType("src.config")
            sys.modules["src.config"] = cfg_mod
        if "src.config.app_config" not in sys.modules:
            ac_mod = types.ModuleType("src.config.app_config")
            ac_mod.AppConfig = type("AppConfig", (), {})
            sys.modules["src.config.app_config"] = ac_mod

        # Now load verify_executor
        import importlib.util
        ve_path = _repo_root / "src" / "mcp_server" / "verify_engine" / "verify_executor.py"
        spec = importlib.util.spec_from_file_location(
            "src.mcp_server.verify_engine.verify_executor", str(ve_path))
        ve_mod = importlib.util.module_from_spec(spec)

        # Mock parent packages
        for pkg in ["src.mcp_server.verify_engine"]:
            if pkg not in sys.modules:
                m = types.ModuleType(pkg)
                m.__path__ = [str(_repo_root / "src" / "mcp_server" / "verify_engine")]
                sys.modules[pkg] = m

        sys.modules["src.mcp_server.verify_engine.verify_executor"] = ve_mod
        spec.loader.exec_module(ve_mod)

        # Build script for toast/visible intent
        intent_json = json.dumps({
            "action": "verify",
            "target": {"type": "toast", "semantic_locator": {"context": "page"}},
            "assertion": {"operator": "visible", "expected": True},
            "expectation": "Verify toast visible",
            "highlight": True
        })

        # First normalize via verify_intent
        vi_path = _repo_root / "src" / "mcp_server" / "verify_engine" / "verify_intent.py"
        vi_spec = importlib.util.spec_from_file_location(
            "src.mcp_server.verify_engine.verify_intent", str(vi_path))
        vi_mod = importlib.util.module_from_spec(vi_spec)
        sys.modules["src.mcp_server.verify_engine.verify_intent"] = vi_mod
        vi_spec.loader.exec_module(vi_mod)

        raw = json.loads(intent_json)
        normalized = vi_mod.normalize_verify_intent(raw, expectation="Verify toast visible")
        norm_json = json.dumps(normalized)

        print(f"\n[DEBUG] Normalized assertion.type: {normalized.get('assertion', {}).get('type', 'MISSING')}")

        script = ve_mod.build_verify_executor_sample_code(norm_json, "{}", "{}")
        print(f"[DEBUG] Script length: {len(script)} chars")

        has_p21 = "P21-ToastDisappearsBetweenP6AndFinalCheck" in script
        print(f"[DEBUG] P21 in sliced script: {has_p21}")

        if not has_p21:
            # Show what assert_type was extracted
            ext = ve_mod._extract_assert_type(norm_json)
            print(f"[DEBUG] Extracted assert_type: '{ext}'")

            # Show first 500 chars of script
            print(f"[DEBUG] Script first 500 chars:\n{script[:500]}")

        self.assertTrue(has_p21,
                        "P21 marker NOT in sliced script! "
                        "Slicer may be stripping the visible branch.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
