"""R2-a v2: readonly date input fill-first, no noop-pass masking.

Probe evidence (``_teams_add_and_rfp_date_probe_result.json``, 2026-09-08):
Locator.fill() on the readonly 'RFP Deadline *' input SUCCEEDS and the value
sticks. R2-a v1 unconditionally skipped readonly inputs with
``status=passed, noop=True`` — that masking left form validation failing
(submit DISABLED, batch bf9481e4, 9 cases) and was the exact anti-pattern
the 终验 banned: report a step passed when nothing was filled.

Source-assertion style (same pattern as
test_p_fix_disabled_fail_fast_in_templates): the .tpl files are static
Python templates with ``{PLACEHOLDER}`` tokens, so we assert on the
template source rather than executing it.

Run::

    python -m pytest tests/adhoc/test_r2a_v2_readonly_fill_first.py -v --tb=short
"""
import pathlib
import unittest

_repo_root = pathlib.Path(__file__).resolve().parents[2]
_form_tpl_path = (
    _repo_root / "src" / "mcp_server" / "projects" / "dealforce"
    / "templates" / "form_template.py.tpl"
)


def _read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


class TestR2aV2ReadonlyFillFirst(unittest.TestCase):
    """form_template.py.tpl readonly-date branch: fill → calendar → FAIL."""

    def setUp(self):
        self.tpl = _read(_form_tpl_path)
        marker = self.tpl.find("_is_readonly =")
        self.assertGreaterEqual(marker, 0, "readonly branch marker not found")
        # Branch body ends at the unconditional fill below it.
        self.branch = self.tpl[marker:self.tpl.find("await _inp.fill(_fill_value)", marker)]

    def test_fill_attempted_first(self):
        """Direct Locator.fill is attempted INSIDE the readonly branch."""
        self.assertIn("await _inp.fill(", self.branch,
                      "readonly branch must attempt direct fill first")
        dp_idx = self.branch.find("_locate_date_picker")
        fill_idx = self.branch.find("await _inp.fill(")
        self.assertGreaterEqual(dp_idx, 0, "calendar fallback missing")
        self.assertLess(fill_idx, dp_idx,
                        "direct fill must be attempted BEFORE the calendar fallback")

    def test_noop_pass_masking_removed(self):
        """v1's unconditional passed/noop skip is gone."""
        self.assertNotIn('"skipped": "readonly_date_input"', self.branch)
        self.assertNotIn('"noop": True', self.branch,
                         "readonly branch must not report noop-passed")

    def test_unfillable_fails_fast(self):
        """When fill AND calendar both fail, the step FAILS (not passes)."""
        self.assertIn('"status": "failed"', self.branch,
                      "readonly branch must fail fast when unfillable")
        self.assertIn("cannot be filled", self.branch,
                      "failure message must be actionable")


if __name__ == "__main__":
    unittest.main()
