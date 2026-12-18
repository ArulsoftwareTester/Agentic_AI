"""Unit tests for the role-permission recovery orchestrator (spec Task 4).

Covers the pure logic of ``semantic_harness._90_pipeline.role_recovery`` and
the disposal/poll wiring with every external effect mocked — NO real API, DB
or project source:

  - payload decoding: plain text, base64 JSON envelopes, base64 plain denial
    text, \\uXXXX-escaped CJK signatures
  - explicit wall verdicts (spec checklist): denial → wall_held (PASS,
    expected=false semantics), business success → wall_broken alarm, other
    errors → ordinary failure
  - denied-role extraction + triage input derivation + privileged clone
    building (deterministic name/tag, steps preserved)
  - RoleApiClient HTTP contract: request body shapes, closed-set status
    validation, Tag-envelope response mapping
  - dry-run safety: NO marker/clone/enqueue side effects, planned report
  - real-run dual track: wall marked (+ causing-role backfill), privileged
    clone imported + marked (RoleId=required_role) + enqueued (high only),
    poll verdicts → privileged Detail='confirmed' / wall_broken Detail alarm
  - environment_id validation for non-dry runs

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_90_pipeline/test_role_recovery.py -q
    python -m semantic_harness._90_pipeline.test_role_recovery
"""
from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._12_runtime_probe.role_api_client import RoleApiClient
from semantic_harness._90_pipeline import case_importer
from semantic_harness._90_pipeline.role_recovery import (
    classify_wall_outcome,
    decode_payload,
    derive_triage_input,
    build_privileged_clone_case,
    extract_denied_role,
    run_role_recovery,
)

RR = "semantic_harness._90_pipeline.role_recovery"


# ── Helpers ─────────────────────────────────────────────────────────────────

def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _b64_json(payload: dict) -> str:
    return _b64(json.dumps(payload))


def _denial_case(case_id: int, name: str = "⚙️Configuration - Add Option") -> dict:
    """One detection-shaped case (DealForce Dictionary-403 contract)."""
    steps = {
        "steps": [
            {"step_no": 1, "action": "Click header menu '⚙️Configuration'",
             "intent_hint": {"action": "click",
                             "target": {"type": "menu",
                                        "label": "⚙️Configuration"}}},
            {"step_no": 2,
             "action": "Fill 'AutoTest-{timestamp}' into 'New client option'",
             "intent_hint": {"action": "fill", "target_type": "input",
                             "label": "New client option"}},
        ],
    }
    return {
        "case_id": case_id,
        "case_name": name,
        "module": "⚙️Configuration",
        "start_url": "https://x/apps/dealforce-test/?view=dictionary",
        "tag": "",
        "role_id": "",
        "role_handle_status": "",
        "role_handle_detail": "",
        "steps_json": json.dumps(steps, ensure_ascii=False),
        "denials": [{
            "run_id": 1,
            "actual": ("PUT /api/v1/config → request failed with status "
                       "code 403: role 'PM' may not 'write' on 'config'"),
        }],
    }


def _triage(confidence: str = "high", required_role: str = "Admin",
            role_domain=None) -> mock.Mock:
    domain = role_domain if role_domain is not None else \
        ["Admin", "PM", "SuperAdmin"]
    return mock.Mock(
        required_role=required_role,
        confidence=confidence,
        evidence=[{"file": "policy.csv", "line": 17, "kind": "policy_row",
                   "text": "p, owner, config, write"}],
        reason="explicit source guard + permission-matrix row",
        role_domain=domain,
        matched_source_role="owner",
        cache_hit=False,
        domain_ok=True,
    )


# ── Pure logic ───────────────────────────────────────────────────────────────

class TestDecodePayload(unittest.TestCase):

    def test_plain_text_unchanged(self):
        self.assertEqual(
            decode_payload("Login failed: MCP login tool reported failure"),
            "Login failed: MCP login tool reported failure",
        )

    def test_base64_json_decoded(self):
        self.assertEqual(
            decode_payload(_b64_json({"status": "passed"})),
            '{"status": "passed"}',
        )

    def test_base64_plain_denial_decoded(self):
        self.assertEqual(decode_payload(_b64("403 Forbidden")), "403 Forbidden")

    def test_escaped_cjk_signature_matched(self):
        # Some serializers emit \uXXXX escapes — 无权限 must still match.
        escaped = json.dumps({"error": "无权限执行该操作"})
        self.assertEqual(
            classify_wall_outcome(_b64(escaped)), "wall_held",
        )


class TestClassifyWallOutcome(unittest.TestCase):

    def test_matrix(self):
        cases = [
            ("Error: request failed with status code 403", "wall_held"),
            ("403 Forbidden: role 'PM' may not 'write'", "wall_held"),
            (b64_pass := _b64_json({"status": "passed"}), "wall_broken"),
            ('{"status": "passed", "verified": {"visible": true}}',
             "wall_broken"),
            ("Login failed: MCP login tool reported failure", "failure"),
            ("", "failure"),
        ]
        for text, want in cases:
            self.assertEqual(classify_wall_outcome(text), want, text[:40])

    def test_denial_beats_success_signal(self):
        # A payload that mentions 403 AND success markers is a denial.
        mixed = '{"status": "passed", "note": "403 seen earlier"}'
        self.assertEqual(classify_wall_outcome(mixed), "wall_held")


class TestExtractDeniedRole(unittest.TestCase):

    def test_extracts_from_dealforce_message(self):
        self.assertEqual(
            extract_denied_role([{"actual": "403 role 'PM' may not 'write'"}]),
            "PM",
        )

    def test_no_role_named(self):
        self.assertEqual(extract_denied_role([{"actual": "403 forbidden"}]), "")
        self.assertEqual(extract_denied_role([]), "")


class TestDeriveTriageInput(unittest.TestCase):

    def test_api_path_from_denial_action_from_steps_target_from_view(self):
        action, api_path, target = derive_triage_input(_denial_case(1))
        self.assertEqual(api_path, "/api/v1/config")
        self.assertEqual(action, "fill")
        self.assertEqual(target, "dictionary")

    def test_fallbacks_when_denial_has_no_url(self):
        case = _denial_case(1)
        case["denials"] = [{"actual": "403 Forbidden"}]
        case["start_url"] = ""
        action, api_path, target = derive_triage_input(case)
        self.assertEqual(api_path, "")
        self.assertEqual(action, "fill")  # first write-class hint verb
        self.assertEqual(target, "⚙️Configuration")  # module fallback


class TestBuildPrivilegedCloneCase(unittest.TestCase):

    def test_clone_shape(self):
        case = _denial_case(1)
        clone = build_privileged_clone_case(case, "dealforce")
        self.assertEqual(
            clone["case_name"], "[Role-Privileged] ⚙️Configuration - Add Option",
        )
        self.assertEqual(clone["tag"], "role-handle")
        self.assertEqual(clone["project"], "dealforce")
        self.assertEqual(clone["module"], case["module"])
        self.assertEqual(clone["start_url"], case["start_url"])
        self.assertEqual(len(clone["steps"]), 2)  # steps preserved verbatim

    def test_no_steps_returns_none(self):
        case = _denial_case(1)
        case["steps_json"] = ""
        self.assertIsNone(build_privileged_clone_case(case, "dealforce"))


# ── RoleApiClient HTTP contract ──────────────────────────────────────────────

class TestRoleApiClientContract(unittest.TestCase):

    def _client(self) -> tuple:
        client = RoleApiClient(api_base="http://unit.test")
        transport = mock.Mock(return_value={
            "Tag": 1,
            "Data": {"Updated": 2, "RoleIdBackfilled": 1, "RoleIdSkipped": 1},
        })
        client._request = transport
        return client, transport

    def test_update_role_handle_status_body_and_response(self):
        client, transport = self._client()
        result = client.update_role_handle_status(
            42, [111, "222"], "role_wall", detail="d", role_id="PM",
        )
        method, path = transport.call_args[0]
        self.assertEqual((method, path), ("POST", "/TestCase/UpdateRoleHandleStatus"))
        self.assertEqual(transport.call_args[1]["json_body"], {
            "ProjectId": 42, "CaseIds": [111, 222], "Status": "role_wall",
            "Detail": "d", "RoleId": "PM",
        })
        self.assertEqual(result, {"updated": 2, "role_id_backfilled": 1,
                                  "role_id_skipped": 1})

    def test_update_without_role_id_omits_field(self):
        client, transport = self._client()
        client.update_role_handle_status(42, [1], "needs_human", detail="d")
        self.assertNotIn(
            "RoleId", transport.call_args[1]["json_body"],
        )

    def test_illegal_status_rejected(self):
        client, transport = self._client()
        with self.assertRaises(ValueError):
            client.update_role_handle_status(42, [1], "totally_bogus")
        transport.assert_not_called()

    def test_empty_case_ids_short_circuit(self):
        client, transport = self._client()
        result = client.update_role_handle_status(42, [], "role_wall")
        transport.assert_not_called()
        self.assertEqual(result["updated"], 0)

    def test_confirm_and_summary_and_enqueue(self):
        client, transport = self._client()
        transport.return_value = {
            "Tag": 1, "Data": {"Updated": 1, "Enqueued": True,
                               "BatchRunId": "B1"},
        }
        result = client.confirm_role_handle(555, 900, suite_id=7)
        self.assertEqual(transport.call_args[1]["json_body"],
                         {"CaseId": 555, "EnvironmentId": 900, "SuiteId": 7})
        self.assertTrue(result["enqueued"])

        transport.return_value = {
            "Tag": 1, "Data": {"Wall": 3, "Privileged": 2, "NeedsHuman": 1,
                               "WallBroken": 0, "LastHandledAt": None},
        }
        summary = client.get_role_handle_summary(42)
        self.assertEqual(transport.call_args[1]["params"], {"projectId": 42})
        self.assertEqual(summary["wall"], 3)

        transport.return_value = {
            "Tag": 1, "Data": {"BatchRunId": "B9", "TotalEnqueued": 1,
                               "TotalFailed": 0},
        }
        result = client.enqueue_cases(42, 900, [555])
        body = transport.call_args[1]["json_body"]
        self.assertEqual(body["TestCaseIds"], ["555"])
        self.assertEqual((body["ProjectId"], body["EnvironmentId"]),
                         ("42", "900"))
        self.assertEqual(result["enqueued"], 1)


# ── Orchestrator: dry-run safety ─────────────────────────────────────────────

class TestDryRunSafety(unittest.TestCase):

    PROJECT = "roletest"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def _run_dry(self):
        cases = [_denial_case(111), _denial_case(112, "Second Denied Case")]
        triages = [_triage("high"), _triage("low", required_role="")]
        with mock.patch(f"{RR}.fetch_denial_cases", return_value=cases), \
            mock.patch(f"{RR}.triage_permission_failure",
                       side_effect=triages), \
            mock.patch(f"{RR}._resolve_project_id", return_value=42), \
            mock.patch(f"{RR}.RoleApiClient") as client_cls, \
            mock.patch(f"{RR}.import_privileged_clones") as import_clones, \
            mock.patch(f"{RR}.ProjectConfig") as config_cls, \
            mock.patch.object(case_importer, "import_cases") as import_cases:
            client = mock.Mock(spec=RoleApiClient)
            client_cls.return_value = client
            config_cls.load.return_value = mock.Mock(output_dir=self.tmp)

            report = run_role_recovery(self.PROJECT, dry_run=True)

            # Side-effect guards: NOTHING may be marked, cloned or enqueued.
            client.update_role_handle_status.assert_not_called()
            client.enqueue_cases.assert_not_called()
            client.confirm_role_handle.assert_not_called()
            import_clones.assert_not_called()
            import_cases.assert_not_called()
        return report

    def test_dry_run_plans_without_side_effects(self):
        report = self._run_dry()
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["totals"]["denied_cases"], 2)
        self.assertEqual(report["totals"]["wall_marked"], 1)
        self.assertEqual(report["totals"]["privileged_created"], 1)
        self.assertEqual(report["totals"]["privileged_enqueued"], 1)
        self.assertEqual(report["totals"]["needs_human"], 1)
        self.assertTrue(report["cases"])
        for row in report["cases"]:
            self.assertEqual(row["action"], "planned")
            self.assertEqual(row["after"], "not_run")
        persisted = json.loads(
            Path(report["report_path"]).read_text(encoding="utf-8"),
        )
        self.assertTrue(all(r["action"] == "planned"
                            for r in persisted["cases"]))

    def test_missing_environment_id_raises_for_real_run(self):
        with self.assertRaises(ValueError):
            run_role_recovery(self.PROJECT, environment_id="", dry_run=False)


# ── Orchestrator: real-run dual track + verdicts ─────────────────────────────

class TestRealRunDualTrack(unittest.TestCase):

    PROJECT = "roletest"
    ENV = "900"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def _run_high(self, wall_actual: str, wall_history: str):
        case = _denial_case(111)
        with mock.patch(f"{RR}.fetch_denial_cases",
                        return_value=[case]) as detect, \
            mock.patch(f"{RR}.triage_permission_failure",
                       return_value=_triage("high")) as triage, \
            mock.patch(f"{RR}._resolve_project_id", return_value=42), \
            mock.patch(f"{RR}.RoleApiClient") as client_cls, \
            mock.patch(f"{RR}.import_privileged_clones",
                       return_value={"[Role-Privileged] ⚙️Configuration - "
                                     "Add Option": 555}), \
            mock.patch(f"{RR}._baseline_history_ids", return_value={}), \
            mock.patch(f"{RR}._poll_run_results",
                       return_value={111: {"result": wall_history,
                                           "status": "finished"},
                                     555: {"result": "passed",
                                           "status": "finished"}}), \
            mock.patch(f"{RR}.fetch_latest_run_results",
                       return_value={111: wall_actual,
                                     555: _b64_json({"status": "passed"})}), \
            mock.patch(f"{RR}.ProjectConfig") as config_cls:
            client = mock.Mock(spec=RoleApiClient)
            client.update_role_handle_status.return_value = {
                "updated": 1, "role_id_backfilled": 1, "role_id_skipped": 0,
            }
            client.get_role_handle_summary.return_value = {"wall": 1}
            client_cls.return_value = client
            config_cls.load.return_value = mock.Mock(output_dir=self.tmp)

            report = run_role_recovery(self.PROJECT, environment_id=self.ENV)
        return report, client, detect, triage

    def test_high_dual_track_with_wall_held_and_confirmed(self):
        report, client, detect, triage = self._run_high(
            wall_actual="status code 403: role 'PM' may not 'write'",
            wall_history="passed",
        )
        # Triage got the derived inputs.
        self.assertEqual(triage.call_args.kwargs.get("api_path"),
                         "/api/v1/config")
        self.assertEqual(triage.call_args.kwargs.get("target"), "dictionary")
        # Wall marked with the CAUSING role backfilled (PM ∈ role domain).
        wall_call = client.update_role_handle_status.call_args_list[0]
        self.assertEqual(wall_call.args, (42, [111], "role_wall"))
        self.assertEqual(wall_call.kwargs.get("role_id"), "PM")
        # Clone marked with the minimal required role + enqueued.
        clone_mark = client.update_role_handle_status.call_args_list[1]
        self.assertEqual(clone_mark.args, (42, [555], "role_privileged"))
        self.assertEqual(clone_mark.kwargs.get("role_id"), "Admin")
        client.enqueue_cases.assert_called_once_with(42, 900, [555])
        # Privileged rerun passed → Detail='confirmed' (3rd status call).
        confirm = client.update_role_handle_status.call_args_list[2]
        self.assertEqual(confirm.args, (42, [555], "role_privileged"))
        self.assertEqual(confirm.kwargs.get("detail"), "confirmed")
        # Totals: wall held (denial signal = PASS, expected=false), no alarm.
        self.assertEqual(report["totals"]["wall_marked"], 1)
        self.assertEqual(report["totals"]["privileged_enqueued"], 1)
        self.assertEqual(report["totals"]["privileged_confirmed"], 1)
        self.assertEqual(report["totals"]["wall_held"], 1)
        self.assertEqual(report["totals"]["wall_broken"], 0)
        wall_row = report["cases"][0]
        self.assertEqual(wall_row["after"], "passed")
        self.assertIn("wall_held", wall_row["detail"])

    def test_business_success_on_wall_is_broken_alarm(self):
        report, client, *_ = self._run_high(
            wall_actual=_b64_json({"status": "passed"}),
            wall_history="passed",
        )
        self.assertEqual(report["totals"]["wall_broken"], 1)
        self.assertEqual(report["totals"]["wall_held"], 0)
        # A 4th status call stamps the wall_broken alarm detail.
        alarm = client.update_role_handle_status.call_args_list[3]
        self.assertEqual(alarm.args, (42, [111], "role_wall"))
        self.assertIn("wall_broken", alarm.kwargs.get("detail", ""))

    def test_other_wall_failure_is_ordinary(self):
        report, client, *_ = self._run_high(
            wall_actual="Login failed: MCP login tool reported failure",
            wall_history="failed",
        )
        self.assertEqual(report["totals"]["wall_held"], 0)
        self.assertEqual(report["totals"]["wall_broken"], 0)
        # No alarm call — only wall mark + clone mark + confirm = 3 calls.
        self.assertEqual(client.update_role_handle_status.call_count, 3)
        self.assertIn("wall rerun verdict=failure", report["cases"][0]["detail"])

    def test_medium_confidence_clone_not_enqueued(self):
        case = _denial_case(111)
        with mock.patch(f"{RR}.fetch_denial_cases", return_value=[case]), \
            mock.patch(f"{RR}.triage_permission_failure",
                       return_value=_triage("medium")), \
            mock.patch(f"{RR}._resolve_project_id", return_value=42), \
            mock.patch(f"{RR}.RoleApiClient") as client_cls, \
            mock.patch(f"{RR}.import_privileged_clones",
                       return_value={"[Role-Privileged] ⚙️Configuration - "
                                     "Add Option": 555}), \
            mock.patch(f"{RR}._baseline_history_ids", return_value={}), \
            mock.patch(f"{RR}._poll_run_results",
                       return_value={111: {"result": "passed",
                                           "status": "finished"}}), \
            mock.patch(f"{RR}.fetch_latest_run_results",
                       return_value={111: "status code 403 Forbidden"}), \
            mock.patch(f"{RR}.ProjectConfig") as config_cls:
            client = mock.Mock(spec=RoleApiClient)
            client.update_role_handle_status.return_value = {
                "updated": 1, "role_id_backfilled": 1, "role_id_skipped": 0,
            }
            client_cls.return_value = client
            config_cls.load.return_value = mock.Mock(output_dir=self.tmp)

            report = run_role_recovery(
                self.PROJECT, environment_id=self.ENV, rerun=False,
            )
        # medium: wall marked + clone imported/marked, but NEVER enqueued.
        client.enqueue_cases.assert_not_called()
        self.assertEqual(report["totals"]["privileged_created"], 1)
        self.assertEqual(report["totals"]["privileged_enqueued"], 0)
        self.assertIn("NOT enqueued", report["cases"][0]["detail"])

    def test_low_confidence_needs_human_without_clone(self):
        case = _denial_case(111)
        with mock.patch(f"{RR}.fetch_denial_cases", return_value=[case]), \
            mock.patch(f"{RR}.triage_permission_failure",
                       return_value=_triage("low", required_role="")), \
            mock.patch(f"{RR}._resolve_project_id", return_value=42), \
            mock.patch(f"{RR}.RoleApiClient") as client_cls, \
            mock.patch(f"{RR}.import_privileged_clones") as import_clones, \
            mock.patch(f"{RR}.ProjectConfig") as config_cls:
            client = mock.Mock(spec=RoleApiClient)
            client_cls.return_value = client
            config_cls.load.return_value = mock.Mock(output_dir=self.tmp)

            report = run_role_recovery(
                self.PROJECT, environment_id=self.ENV, rerun=False,
            )
        # low: needs_human marker only — no clone, no enqueue, no RoleId.
        import_clones.assert_not_called()
        client.enqueue_cases.assert_not_called()
        call = client.update_role_handle_status.call_args_list[0]
        self.assertEqual(call.args, (42, [111], "needs_human"))
        self.assertNotIn("role_id", call.kwargs)
        self.assertEqual(report["totals"]["needs_human"], 1)


if __name__ == "__main__":
    unittest.main()
