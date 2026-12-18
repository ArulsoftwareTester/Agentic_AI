"""P-Fix-DisabledFailFast: click/submit probe enabled state BEFORE clicking.

A disabled button (required fields empty, preconditions unmet) would
otherwise burn the full click actionability timeout and fail with an
opaque Playwright error. The dealforce form/page templates must:

  1. Probe ``is_enabled()`` / ``is_disabled()`` BEFORE the click call.
  2. Fail fast with an actionable diagnostic mentioning DISABLED.

Source-assertion style test (same pattern as test_p23_verify_p21_in_template):
the .tpl files are static Python templates with ``{PLACEHOLDER}`` tokens, so
we assert on the template source rather than executing it.
"""
import pathlib
import unittest

_repo_root = pathlib.Path(__file__).resolve().parents[2]
_form_tpl_path = (
    _repo_root / "src" / "mcp_server" / "projects" / "dealforce"
    / "templates" / "form_template.py.tpl"
)
_page_tpl_path = (
    _repo_root / "src" / "mcp_server" / "projects" / "dealforce"
    / "templates" / "page_template.py.tpl"
)


def _read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


class TestDisabledFailFastInFormTemplate(unittest.TestCase):
    """form_template.py.tpl: submit + click branches fail fast on DISABLED."""

    def setUp(self):
        self.tpl = _read(_form_tpl_path)

    def test_marker_present(self):
        self.assertIn("P-Fix-DisabledFailFast", self.tpl)

    def test_submit_branch_probes_enabled_before_click(self):
        """submit: is_enabled() probe appears between _locate_button and click."""
        submit_idx = self.tpl.find('elif _action == "submit":')
        self.assertGreaterEqual(submit_idx, 0, "submit branch not found")
        submit_section = self.tpl[submit_idx:submit_idx + 2500]
        probe_idx = submit_section.find("await _btn.is_enabled()")
        disabled_ret = submit_section.find("found but DISABLED")
        click_idx = submit_section.find("await _btn.click()")
        self.assertGreaterEqual(probe_idx, 0, "is_enabled probe missing in submit")
        self.assertGreaterEqual(disabled_ret, 0, "DISABLED fail-fast return missing in submit")
        self.assertGreaterEqual(click_idx, 0, "click call missing in submit")
        self.assertLess(probe_idx, click_idx,
                        "is_enabled probe must run BEFORE the click in submit")
        self.assertLess(disabled_ret, click_idx,
                        "DISABLED return must precede the click in submit")

    def test_click_branch_probes_enabled_before_click(self):
        """click: is_enabled() probe appears between _locate_button and click."""
        click_idx = self.tpl.find('elif _action == "click":')
        self.assertGreaterEqual(click_idx, 0, "click branch not found")
        click_section = self.tpl[click_idx:click_idx + 6000]
        probe_idx = click_section.find("await _btn.is_enabled()")
        disabled_ret = click_section.find("found but DISABLED")
        real_click_idx = click_section.find("await _btn.click()")
        self.assertGreaterEqual(probe_idx, 0, "is_enabled probe missing in click")
        self.assertGreaterEqual(disabled_ret, 0, "DISABLED fail-fast return missing in click")
        self.assertGreaterEqual(real_click_idx, 0, "click call missing in click branch")
        self.assertLess(probe_idx, real_click_idx,
                        "is_enabled probe must run BEFORE the click")
        self.assertLess(disabled_ret, real_click_idx,
                        "DISABLED return must precede the click")

    def test_disabled_error_is_actionable(self):
        """DISABLED diagnostics hint at root causes (preconditions/fill)."""
        self.assertIn("preconditions unmet", self.tpl)
        self.assertIn("required form fields likely empty/invalid", self.tpl)


class TestDisabledFailFastInPageTemplate(unittest.TestCase):
    """page_template.py.tpl: generic button click waits for enabled, then
    reports disabled explicitly instead of burning the timeout."""

    def setUp(self):
        self.tpl = _read(_page_tpl_path)

    def test_generic_click_waits_for_enabled(self):
        """Generic click path checks is_disabled() + wait_for(enabled)."""
        self.assertIn("await _el.is_disabled()", self.tpl)
        self.assertIn('wait_for(state="enabled"', self.tpl)

    def test_generic_click_reports_disabled(self):
        """Disabled button yields an explicit error mentioning disabled."""
        self.assertIn("is disabled and cannot be clicked", self.tpl)


if __name__ == "__main__":
    unittest.main()
