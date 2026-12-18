"""Tests for Task 5 — inter-stage contract validation (stage_contracts.py).

Covers the 6 historical cross-stage bug rules (one failure-injection + one
pass test each), the generic checks, contract_violations.json writing, the
missing-artifact graceful skip, and the run_pipeline.py wiring
(_enforce_stage_contracts abort + --contracts-off flag).

All fixtures are small inline JSON golden artifacts — no network, no LLM,
no browser.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_90_pipeline/test_stage_contracts.py -v

Or standalone::

    python scripts/semantic_harness/_90_pipeline/test_stage_contracts.py
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
# parents: [_90_pipeline, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline import run_pipeline as rp
from semantic_harness._90_pipeline import stage_contracts as sc


# ── Fixture helpers ─────────────────────────────────────────────────────────


def _census(pages: dict) -> dict:
    """Minimal runtime_dom_inventory.json golden shape (verified: pages →
    {page: {elements: {element_id: {label, ...}}}})."""
    return {"login_succeeded": True, "skipped": False, "pages": pages}


def _page(elements: list) -> dict:
    return {"elements": {e["element_id"]: e for e in elements}}


def _cases_payload(cases: list) -> dict:
    """Minimal chained-case golden shape (verified writer payload:
    {"generated_at", "case_count", "cases"})."""
    return {"generated_at": "2026-01-01T00:00:00", "case_count": len(cases),
            "cases": cases}


def _step(step_no: int, action: str, intent_hint: dict = None, **extra) -> dict:
    s = {"step_no": step_no, "action": action}
    if intent_hint is not None:
        s["intent_hint"] = intent_hint
    s.update(extra)
    return s


class _TmpOut:
    """Temporary harness output dir with context helper."""

    def __init__(self) -> None:
        self.path = Path(tempfile.mkdtemp(prefix="contracts_test_"))

    @property
    def context(self) -> dict:
        return {"output_dir": self.path}

    def write(self, rel: str, data) -> Path:
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return p

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


# ── Rule 1: unicode_label_conservation (census → semantic_builder) ──────────


class TestUnicodeLabelConservation(unittest.TestCase):
    """Rule 1: census non-ASCII labels must survive into semantic output."""

    def setUp(self):
        self.tmp = _TmpOut()

    def tearDown(self):
        self.tmp.cleanup()

    def _census_with_emoji(self):
        return _census({
            "设置": _page([
                {"element_id": "nav1", "label": "⚙ 设置"},
                {"element_id": "nav2", "label": "📊 数据看板"},
            ]),
        })

    def test_pass_labels_conserved(self):
        """Census 2 non-ASCII labels → semantic output 2 non-ASCII labels: OK."""
        self.tmp.write("runtime_dom_inventory.json", self._census_with_emoji())
        semantic = {
            "设置": [
                {"target": {"type": "button", "label": "⚙ 设置"}},
                {"target": {"type": "button", "label": "📊 数据看板"}},
            ],
        }
        self.tmp.write("semantic_layer_bundle/intent_hints.json", semantic)
        violations = sc.validate_stage_output(
            "semantic_builder", None, self.tmp.context,
        )
        self.assertEqual(
            [v["rule_id"] for v in violations], [],
            f"conserved labels must pass, got: {violations}",
        )

    def test_fail_labels_dropped(self):
        """Census 2 non-ASCII labels → semantic 0: violation with counts."""
        self.tmp.write("runtime_dom_inventory.json", self._census_with_emoji())
        semantic = {
            "settings": [
                {"target": {"type": "button", "label": "Settings"}},
                {"target": {"type": "button", "label": "Dashboard"}},
            ],
        }
        self.tmp.write("semantic_layer_bundle/intent_hints.json", semantic)
        violations = sc.validate_stage_output(
            "semantic_builder", None, self.tmp.context,
        )
        rule_hits = [v for v in violations if v["rule_id"] == "unicode_label_conservation"]
        self.assertEqual(len(rule_hits), 1, f"expected 1 violation, got: {violations}")
        self.assertIn("census had 2", rule_hits[0]["detail"])
        self.assertIn("semantic output has 0", rule_hits[0]["detail"])

    def test_override_bypasses(self):
        """context['unicode_label_override']=True → drop is conscious, no fail."""
        self.tmp.write("runtime_dom_inventory.json", self._census_with_emoji())
        semantic = {"settings": [{"target": {"label": "Settings"}}]}
        self.tmp.write("semantic_layer_bundle/intent_hints.json", semantic)
        violations = sc.validate_stage_output(
            "semantic_builder", None,
            {**self.tmp.context, "unicode_label_override": True},
        )
        self.assertEqual(
            [v for v in violations if v["rule_id"] == "unicode_label_conservation"],
            [], "conscious override must bypass the rule",
        )

    def test_pass_when_census_absent(self):
        """No census artifact (skipped stage) → rule skips gracefully."""
        semantic = {"settings": [{"target": {"label": "Settings"}}]}
        self.tmp.write("semantic_layer_bundle/intent_hints.json", semantic)
        violations = sc.validate_stage_output(
            "semantic_builder", None, self.tmp.context,
        )
        self.assertEqual(
            [v for v in violations if v["rule_id"] == "unicode_label_conservation"],
            [], "missing census must skip the rule (incremental runs)",
        )


# ── Rule 2: intent_hints_required_fields (import boundary) ──────────────────


class TestIntentHintsRequiredFields(unittest.TestCase):
    """Rule 2: intent_hints written for C# keep action/assertion fields."""

    def test_pass_expected_false_preserved(self):
        """{"operator": ..., "expected": false} is legitimate — must PASS."""
        case = {
            "case_name": "verify_disappears",
            "steps": [_step(1, "verify toast gone", intent_hint={
                "action": "verify",
                "assertion": {"operator": "disappears", "expected": False},
            })],
        }
        violations = sc._check_intent_hints_required_fields(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(violations, [], "falsy expected:false must never fail")

    def test_fail_expected_stripped_from_assertion(self):
        """Assertion keeps operator but 'expected' key was stripped → FAIL."""
        case = {
            "case_name": "c1",
            "steps": [_step(1, "verify", intent_hint={
                "action": "verify",
                "assertion": {"operator": "visible"},  # expected stripped
            })],
        }
        violations = sc._check_intent_hints_required_fields(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertEqual(violations[0]["rule_id"], "intent_hints_required_fields")
        self.assertIn("'expected' key stripped", violations[0]["detail"])

    def test_fail_empty_action(self):
        """intent_hint.action empty → C# IntentHintEntry.Action can't route."""
        case = {
            "case_name": "c1",
            "steps": [_step(1, "click", intent_hint={"action": ""})],
        }
        violations = sc._check_intent_hints_required_fields(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("action", violations[0]["field_or_location"])

    def test_pass_step_expectation_text_only_not_error(self):
        """Step with expectation TEXT (no assertion object) → NOT an error.

        Calibrated 2026-09-07 from the first live full-volume run: the healthy
        pipeline keeps expectation text at step level (runtime infers the
        assertion); 876/876 expectation-bearing steps have no hint trace.
        Only an explicit assertion object being dropped is an error.
        """
        case = {
            "case_name": "c1",
            "steps": [_step(1, "click", intent_hint={"action": "click"},
                            expected="Login page loads")],
        }
        violations = sc._check_intent_hints_required_fields(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(violations, [])

    def test_fail_explicit_step_assertion_dropped(self):
        """Explicit step-level assertion object not surviving into hint → FAIL."""
        case = {
            "case_name": "c1",
            "steps": [_step(1, "click", intent_hint={"action": "click"},
                            assertion={"operator": "visible",
                                       "expected": "Login page"}),
                      ],
        }
        violations = sc._check_intent_hints_required_fields(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertEqual(violations[0]["rule_id"], "intent_hints_required_fields")
        self.assertIn("explicit assertion object", violations[0]["detail"])


class TestHintExpectationTraceWarning(unittest.TestCase):
    """Companion WARNING rule: expectation text kept only at step level."""

    def test_warning_when_text_only_expectation(self):
        """Text-only expectation without hint trace → warning rule fires."""
        case = {
            "case_name": "c1",
            "steps": [_step(1, "click", intent_hint={"action": "click"},
                            expected="Login page loads")],
        }
        violations = sc._check_hint_expectation_trace(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertEqual(violations[0]["rule_id"], "hint_expectation_trace")

    def test_no_warning_when_hint_carries_trace(self):
        case = {
            "case_name": "c1",
            "steps": [_step(1, "click", intent_hint={
                "action": "click", "expected": "Login page loads",
            }, expected="Login page loads")],
        }
        violations = sc._check_hint_expectation_trace(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(violations, [])

    def test_warning_rule_registered_non_blocking(self):
        """hint_expectation_trace registered with warning severity."""
        rules = {r.id: r for r in sc.CONTRACTS["import_postprocess"]}
        self.assertIn("hint_expectation_trace", rules)
        self.assertEqual(rules["hint_expectation_trace"].severity, "warning")
        self.assertEqual(
            rules["intent_hints_required_fields"].severity, "error",
        )


# ── Rule 3: no_placeholder_residue (post-resolver boundary) ─────────────────


class TestNoPlaceholderResidue(unittest.TestCase):
    """Rule 3: no unsubstituted {UPPER_SNAKE} tokens in case step text."""

    def test_pass_clean_steps(self):
        case = {
            "case_name": "c1",
            "steps": [
                _step(1, "Click 'Login'", intent_hint={"action": "click"}),
                _step(2, "Verify page loads", expectation="Login page loads"),
            ],
        }
        violations = sc._check_no_placeholder_residue(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(violations, [])

    def test_fail_placeholder_in_action(self):
        """{FAST_TIMEOUT} left in step text → violation (NameError incident)."""
        case = {
            "case_name": "c1",
            "steps": [_step(1, "Wait {FAST_TIMEOUT} ms")],
        }
        violations = sc._check_no_placeholder_residue(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertEqual(violations[0]["rule_id"], "no_placeholder_residue")
        self.assertEqual(violations[0]["field_or_location"].endswith(".action"), True)
        self.assertIn("{FAST_TIMEOUT}", violations[0]["detail"])

    def test_fail_placeholder_in_nested_target(self):
        """Placeholders inside intent_hint.target are caught too."""
        case = {
            "case_name": "c1",
            "steps": [_step(1, "nav", intent_hint={
                "action": "navigate",
                "target": {"label": "Page {LOAD_TIMEOUT}"},
            })],
        }
        violations = sc._check_no_placeholder_residue(
            _cases_payload([case]), Path("resolved.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertIn(".target.label", violations[0]["field_or_location"])


# ── Rule 4: hint_action_alignment (standardize boundary) ────────────────────


class TestHintActionAlignment(unittest.TestCase):
    """Rule 4: per case, intent-hint count must equal step/action count."""

    def test_pass_aligned(self):
        case = {
            "case_name": "c1",
            "steps": [
                _step(1, "click", intent_hint={"action": "click"}),
                _step(2, "input", intent_hint={"action": "input"}),
                _step(3, "verify", intent_hint={"action": "verify"}),
            ],
        }
        violations = sc._check_hint_action_alignment(
            _cases_payload([case]), Path("std.json"), {},
        )
        self.assertEqual(violations, [])

    def test_fail_misaligned(self):
        """3 steps but only 2 hints → LLM batch position-index incident."""
        case = {
            "case_name": "c1",
            "steps": [
                _step(1, "click", intent_hint={"action": "click"}),
                _step(2, "input"),  # hint lost in batch response
                _step(3, "verify", intent_hint={"action": "verify"}),
            ],
        }
        violations = sc._check_hint_action_alignment(
            _cases_payload([case]), Path("std.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("3 steps/actions but 2 intent hints", violations[0]["detail"])


# ── Rule 5: resolved_url_preserved (standardize boundary) ───────────────────


class TestResolvedUrlPreserved(unittest.TestCase):
    """Rule 5: resolved_url before standardize must be identical after."""

    def setUp(self):
        self.tmp = _TmpOut()

    def tearDown(self):
        self.tmp.cleanup()

    def _before(self, url: str) -> dict:
        return _cases_payload([{
            "case_name": "nav_case",
            "steps": [_step(1, "open suite", intent_hint={
                "action": "navigate",
                "target": {"type": "page", "label": "Suite", "resolved_url": url},
            })],
        }])

    def test_pass_identical(self):
        self.tmp.write("generated_cases_v2.json", self._before("/suite"))
        after = self._before("/suite")
        self.tmp.write("generated_cases_v2_standardized.json", after)
        violations = sc._check_resolved_url_preserved(
            after, self.tmp.path / "generated_cases_v2_standardized.json",
            self.tmp.context,
        )
        self.assertEqual(violations, [])

    def test_fail_overwritten(self):
        self.tmp.write("generated_cases_v2.json", self._before("/suite"))
        after = self._before("/other")
        self.tmp.write("generated_cases_v2_standardized.json", after)
        violations = sc._check_resolved_url_preserved(
            after, self.tmp.path / "generated_cases_v2_standardized.json",
            self.tmp.context,
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertIn("'/suite'", violations[0]["detail"])
        self.assertIn("'/other'", violations[0]["detail"])

    def test_pass_no_before_snapshot(self):
        """No generated_cases_v2.json (fresh run) → nothing to compare: OK."""
        after = self._before("/suite")
        violations = sc._check_resolved_url_preserved(
            after, self.tmp.path / "generated_cases_v2_standardized.json",
            self.tmp.context,
        )
        self.assertEqual(violations, [])


# ── Rule 6: template_fingerprint_present (precheck boundary) ────────────────


class TestTemplateFingerprintPresent(unittest.TestCase):
    """Rule 6: precheck_results.json must carry a non-empty fingerprint."""

    _FP = "abc123def456"

    def _payload(self, fingerprint: str) -> dict:
        return {
            "project": "p",
            "generated_at": "2026-01-01T00:00:00+00:00",
            "depth": 4,
            "verify_template_fingerprint": fingerprint,
            "total": 1,
            "summary": {"passed": 1},
            "results": [{"case_name": "c1", "precheck_result": "passed"}],
        }

    def test_pass_fingerprint_present(self):
        violations = sc._check_template_fingerprint_present(
            self._payload(self._FP), Path("precheck_results.json"), {},
        )
        self.assertEqual(violations, [])

    def test_fail_fingerprint_empty(self):
        """Empty fingerprint (stamping failed) → stale precheck cache risk."""
        violations = sc._check_template_fingerprint_present(
            self._payload(""), Path("precheck_results.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)
        self.assertEqual(violations[0]["rule_id"], "template_fingerprint_present")
        self.assertIn("STALE precheck verdicts", violations[0]["detail"])

    def test_fail_fingerprint_missing(self):
        """Legacy artifact without the key → violation."""
        payload = self._payload(self._FP)
        del payload["verify_template_fingerprint"]
        violations = sc._check_template_fingerprint_present(
            payload, Path("precheck_results.json"), {},
        )
        self.assertEqual(len(violations), 1, violations)


# ── Generic checks ──────────────────────────────────────────────────────────


class TestGenericChecks(unittest.TestCase):
    """Generic per-stage checks: parseable JSON, required fields, labels."""

    def test_fail_unparseable_json(self):
        tmp = _TmpOut()
        try:
            (tmp.path / "generated_cases_v2.json").write_text(
                "{not json", encoding="utf-8"
            )
            violations = sc.validate_stage_output(
                "case_generator", None, tmp.context,
            )
            self.assertEqual(
                [v["rule_id"] for v in violations], ["parseable_json"], violations,
            )
        finally:
            tmp.cleanup()

    def test_fail_missing_cases_field(self):
        tmp = _TmpOut()
        try:
            tmp.write("generated_cases_v2.json", {"wrong": []})
            violations = sc.validate_stage_output(
                "case_generator", None, tmp.context,
            )
            rules = [v["rule_id"] for v in violations]
            self.assertIn("required_fields_present", rules, violations)
        finally:
            tmp.cleanup()

    def test_fail_empty_cases_collection(self):
        tmp = _TmpOut()
        try:
            tmp.write("generated_cases_v2.json", _cases_payload([]))
            violations = sc.validate_stage_output(
                "case_generator", None, tmp.context,
            )
            rules = [v["rule_id"] for v in violations]
            self.assertIn("collection_non_empty", rules, violations)
        finally:
            tmp.cleanup()

    def test_census_skip_exempts_empty_pages(self):
        """A recorded census skip (skipped=true) legitimately has no pages."""
        tmp = _TmpOut()
        try:
            tmp.write("runtime_dom_inventory.json",
                      {"skipped": True, "skip_reason": "login_failed", "pages": {}})
            violations = sc.validate_stage_output(
                "runtime_census", None, tmp.context,
            )
            self.assertEqual(
                [v for v in violations if v["rule_id"] == "collection_non_empty"],
                [], violations,
            )
        finally:
            tmp.cleanup()

    def test_fail_mojibake_label(self):
        tmp = _TmpOut()
        try:
            tmp.write("runtime_dom_inventory.json", _census({
                "p": _page([{"element_id": "e1", "label": "设\ufffd置"}]),
            }))
            violations = sc.validate_stage_output(
                "runtime_census", None, tmp.context,
            )
            rules = [v["rule_id"] for v in violations]
            self.assertIn("label_unicode_safety", rules, violations)
        finally:
            tmp.cleanup()


# ── Public API: artifact resolution + graceful skip + report writing ────────


class TestPublicApi(unittest.TestCase):
    """validate_stage_output / run_boundary_checks / write_contract_violations."""

    def test_missing_artifact_skips_gracefully(self):
        """Incremental run: stage skipped → log + no violations, no crash."""
        tmp = _TmpOut()
        try:
            with self.assertLogs(sc.logger, level="INFO") as cm:
                violations = sc.run_boundary_checks("resolver", None, tmp.context)
            self.assertEqual(violations, [])
            self.assertTrue(
                any("contract check skipped (artifact not produced this run)" in m
                    for m in cm.output),
                f"expected graceful-skip log, got: {cm.output}",
            )
        finally:
            tmp.cleanup()

    def test_import_postprocess_fallback_chain(self):
        """import_postprocess resolves resolved → standardized → generated."""
        tmp = _TmpOut()
        try:
            tmp.write("generated_cases_v2.json", _cases_payload([{
                "case_name": "c1",
                "steps": [_step(1, "click", intent_hint={"action": "click"})],
            }]))
            path = sc.resolve_artifact_path("import_postprocess", tmp.path)
            self.assertIsNotNone(path)
            self.assertEqual(path.name, "generated_cases_v2.json")
            # Full fallback present → resolved file wins.
            tmp.write("generated_cases_v2_resolved.json",
                      _cases_payload([{
                          "case_name": "c1",
                          "steps": [_step(1, "click",
                                          intent_hint={"action": "click"})],
                      }]))
            path = sc.resolve_artifact_path("import_postprocess", tmp.path)
            self.assertEqual(path.name, "generated_cases_v2_resolved.json")
        finally:
            tmp.cleanup()

    def test_write_contract_violations(self):
        violations = [{
            "stage": "resolver",
            "rule_id": "no_placeholder_residue",
            "artifact": "generated_cases_v2_resolved.json",
            "field_or_location": "c1.step[1].action",
            "detail": "unsubstituted placeholder {FAST_TIMEOUT}",
            "upstream_hint": "check case_generator substitution",
            "severity": "error",
        }]
        tmp = _TmpOut()
        try:
            out = sc.write_contract_violations(
                violations, tmp.path / "contract_violations.json"
            )
            self.assertTrue(out.exists())
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(payload["violation_count"], 1)
            self.assertEqual(payload["violations"][0]["rule_id"],
                             "no_placeholder_residue")
            for key in ("stage", "rule_id", "artifact", "field_or_location",
                        "detail", "upstream_hint"):
                self.assertIn(key, payload["violations"][0])
        finally:
            tmp.cleanup()


# ── run_pipeline.py wiring ──────────────────────────────────────────────────


class TestPipelineWiring(unittest.TestCase):
    """_enforce_stage_contracts abort behavior + --contracts-off flag."""

    def setUp(self):
        self.tmp = _TmpOut()

    def tearDown(self):
        self.tmp.cleanup()

    def test_enforce_aborts_on_violation(self):
        """Error-severity violation → StageError + contract_violations.json."""
        self.tmp.write("generated_cases_v2_resolved.json", _cases_payload([{
            "case_name": "c1",
            "steps": [_step(1, "Wait {FAST_TIMEOUT} ms")],
        }]))
        with self.assertLogs(rp.logger, level="ERROR") as cm:
            with self.assertRaises(rp.StageError) as ctx:
                rp._enforce_stage_contracts("resolver", self.tmp.path)
        self.assertIn("aborted BEFORE the next stage", str(ctx.exception))
        out = self.tmp.path / "contract_violations.json"
        self.assertTrue(out.exists(), "contract_violations.json must be written")
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["violation_count"], 1)
        self.assertTrue(
            any("CONTRACT VIOLATION" in m for m in cm.output),
            f"expected actionable [CONTRACT VIOLATION] log, got: {cm.output}",
        )

    def test_enforce_passes_clean_artifact(self):
        self.tmp.write("generated_cases_v2_resolved.json", _cases_payload([{
            "case_name": "c1",
            "steps": [_step(1, "click", intent_hint={"action": "click"})],
        }]))
        rp._enforce_stage_contracts("resolver", self.tmp.path)  # must not raise
        self.assertFalse(
            (self.tmp.path / "contract_violations.json").exists(),
            "clean run must NOT write contract_violations.json",
        )

    def test_enforce_skips_when_artifact_absent(self):
        """Stage skipped (incremental) → no artifact → no abort."""
        rp._enforce_stage_contracts("resolver", self.tmp.path)  # must not raise

    def test_flag_default_on(self):
        """Default: contracts_on=True (fail-fast inter-stage validation ON)."""
        with patch.object(rp, "run_pipeline", return_value=0) as mock_run, \
             patch.object(sys, "argv",
                          ["run_pipeline.py", "--project", "test_project"]), \
             patch.object(rp.sys, "exit"):
            rp.main()
        self.assertIs(mock_run.call_args.kwargs.get("contracts_on"), True)

    def test_flag_off_parses(self):
        """--contracts-off → contracts_on=False."""
        with patch.object(rp, "run_pipeline", return_value=0) as mock_run, \
             patch.object(sys, "argv",
                          ["run_pipeline.py", "--project", "test_project",
                           "--contracts-off"]), \
             patch.object(rp.sys, "exit"):
            rp.main()
        self.assertIs(mock_run.call_args.kwargs.get("contracts_on"), False)

    def test_disabled_logs_loud_warning(self):
        """contracts_on=False → loud WARNING 'inter-stage contracts disabled'."""
        mock_config = MagicMock()
        mock_config.ensure_output_dir.return_value = None
        mock_config.output_dir = Path(tempfile.mkdtemp())
        mock_config.project_name = "test_project"
        with patch.object(rp, "ProjectConfig") as mock_config_cls, \
             patch.object(rp, "PipelineRunReport"), \
             patch.object(rp, "check_startup_permissions"), \
             patch.object(rp, "write_permission_stamp"), \
             patch.object(rp, "_check_upstream_freshness", return_value=[]), \
             patch.object(rp, "_FUNNEL_TRACKER"), \
             patch.object(rp, "_finalize_pipeline_report"):
            mock_config_cls.load.return_value = mock_config
            with self.assertLogs(rp.logger, level="WARNING") as cm:
                exit_code = rp.run_pipeline(
                    project="test_project", dry_run=True, contracts_on=False,
                )
        self.assertEqual(exit_code, 0)
        self.assertTrue(
            any("inter-stage contracts disabled for this run" in m for m in cm.output),
            f"expected loud disabled-contracts WARNING, got: {cm.output}",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
