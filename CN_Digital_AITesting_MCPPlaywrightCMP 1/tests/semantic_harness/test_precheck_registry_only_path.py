"""Registry-only precheck path + freshness/auth gates (spec Task 3.1-3.4).

Covers (repair-cases-only-pipeline-drop-gates, Task 3):

  A. Task 3.2 freshness routing signal — ontology_freshness_report.json
     carrying registry_stale=true degrades the WHOLE stage to not_run
     WITHOUT probing (canonical NOT_RUN_REASONS enum, single source).
  B. Task 3.3 login smoke — an auth failure degrades the WHOLE stage to
     not_run(auth_unavailable) with exactly ONE environment-level repair
     entry and ZERO per-case failed verdicts.
  C. Task 3.4 attribution layering — nav-family failures (menu-path /
     nav-target) and step-1 failures attribute to the nav family
     (probe mismatch); step>1 element failures keep root_cause=element.
  D. Task 3.1 registry-only resolution — a registry miss degrades to
     not_run (artifact_missing / registry_drift) and NEVER probes with
     guessed labels; covered identities probe normally.
  E. Task 3.2 drift gate — registry-vs-census drift > 20% degrades the
     affected cases to not_run(registry_drift); the rest probe.
  F. Replay — the existing flow_tms precheck_results.json (258 failed)
     reclassified through the new logic: nav-family 214 (menu_path 200 +
     nav_target 14), element 30, wait_timeout 13, verify_config 1.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/semantic_harness/test_precheck_registry_only_path.py -v
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[2]
for p in (PROJECT_ROOT, PROJECT_ROOT / "scripts", PROJECT_ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from semantic_harness._80_precheck.runtime_executability_precheck import (  # noqa: E402
    PRECHECK_DEPTH,
    REASON_ARTIFACT_MISSING,
    REASON_AUTH_UNAVAILABLE,
    REASON_REGISTRY_DRIFT,
    ROOT_CAUSE_ELEMENT,
    ROOT_CAUSE_ENVIRONMENT,
    ROOT_CAUSE_NAV,
    ROOT_CAUSE_NAV_TARGET,
    ROOT_CAUSE_SEMANTIC,
    RuntimeExecutabilityPrecheck,
    build_login_smoke_repair_entry,
    classify_attribution,
    classify_failure_category,
    load_trusted_sources,
    resolve_identity_against_sources,
    _extract_step_identity,
)

# Frozen copy of the historical flow_tms precheck artifact (258 failed).
# The live notes/flow_tms/harness/precheck_results.json is rewritten by every
# pipeline run — the replay must consume an immutable fixture, not runtime
# state, so the exact-count assertions stay stable across runs.
FLOW_TMS_RESULTS = (
    Path(__file__).parent / "fixtures" / "flow_tms_precheck_replay_258.json"
)


# ── Fixtures ────────────────────────────────────────────────────────────────


class _FakePage:
    """Minimal Playwright Page mock (goto/url/evaluate contract only)."""

    def __init__(self) -> None:
        self.url = "http://test.local/home"

    async def goto(self, url: str, *, wait_until: str = "load",
                   timeout: int = 30_000) -> None:
        pass

    async def evaluate(self, _script: str):
        return 0


class _FakeContext:
    async def new_page(self) -> _FakePage:
        return _FakePage()

    async def close(self) -> None:
        pass


class _FakeBrowser:
    def is_connected(self) -> bool:
        return True

    async def new_context(self, *args: Any, **kwargs: Any) -> _FakeContext:
        return _FakeContext()

    async def close(self) -> None:
        pass


class _FakePlaywright:
    async def stop(self) -> None:
        pass


def _case(
    name: str,
    *,
    steps: Optional[List[Dict[str, Any]]] = None,
    page_name: str = "DealPage",
) -> Dict[str, Any]:
    if steps is None:
        steps = [{"action": "Click 'Add'", "intent_hint": {"action": "click"}}]
    return {
        "case_name": name,
        "scenario_id": "S1",
        "page_name": page_name,
        "start_url": "/home",
        "steps": steps,
    }


def _step(label: str, action: str = "click") -> Dict[str, Any]:
    """A step whose schema-declared identity is a semantic_locator label —
    the same field the execution layer reads (intent_hint.schema.json)."""
    return {
        "action": f"{action} '{label}'",
        "intent_hint": {
            "action": action,
            "target": {"semantic_locator": {"label": label}},
        },
    }


def _menu_path_step(menu_path: str) -> Dict[str, Any]:
    return {
        "action": f"Navigate to {menu_path}",
        "intent_hint": {
            "action": "navigate",
            "target": {"semantic_locator": {"menu_path": menu_path}},
        },
    }


class _PrecheckSandbox(unittest.TestCase):
    """Base: a temp harness output_dir + fully hooked precheck instance.

    ``login_mode`` selects the login-smoke hook behavior:
      "ok"    → hook returns {"cookies": []} (authenticated session reached)
      "fail"  → hook returns None (no session)
      "raise" → hook raises (probe error)
    """

    login_mode = "ok"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out_dir = Path(self._tmp.name)
        # Neutralize ambient credentials so the smoke outcome is driven only
        # by the injected hook (deterministic regardless of the CI env).
        patcher = mock.patch.dict(
            os.environ,
            {
                "HARNESS_LOGIN_USER": "",
                "HARNESS_LOGIN_PASSWORD": "",
                "HARNESS_LOGIN_PASS": "",
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    # -- hook factories -----------------------------------------------------

    def _make_precheck(
        self,
        *,
        login_mode: Optional[str] = None,
        execute_step: Optional[Any] = None,
    ) -> RuntimeExecutabilityPrecheck:
        mode = login_mode or self.login_mode

        async def _launch():
            return _FakeBrowser(), _FakePlaywright()

        async def _login_ok(browser):
            return {"cookies": []}

        async def _login_fail(browser):
            return None

        async def _login_raise(browser):
            raise RuntimeError("login form never rendered")

        hooks = {"ok": _login_ok, "fail": _login_fail, "raise": _login_raise}

        async def _execute_ok(page, sample_code, timeout_sec=60):
            return True, "", None

        async def _capture(page):
            return {"url": "/home", "modal_count": 0, "dom_hash": "x"}

        def _build(step, step_variables=None):
            return "async def __exec__():\n    pass\n"

        return RuntimeExecutabilityPrecheck(
            project="unit_test",
            output_dir=self.out_dir,
            depth=PRECHECK_DEPTH,
            launch_browser=_launch,
            build_step_sample_code=_build,
            execute_step=execute_step or _execute_ok,
            capture_side_effect=_capture,
            login=hooks[mode],
        )

    def _read_payload(self) -> Dict[str, Any]:
        return json.loads(
            (self.out_dir / "precheck_results.json").read_text(encoding="utf-8")
        )

    def _write_artifact(self, filename: str, payload: Any) -> None:
        (self.out_dir / filename).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8",
        )

    def _run(self, coro):
        return asyncio.run(coro)


# ── A. Task 3.2: freshness routing signal gates WITHOUT probing ────────────


class TestFreshnessRoutingGate(_PrecheckSandbox):

    def test_registry_stale_report_degrades_whole_stage_without_probing(self):
        self._write_artifact("ontology_freshness_report.json", {
            "registry_stale": True,
            "not_run_reason": "registry_drift",
            "verdict": "advisory_registry_stale",
            "detail": "drift 42.9% exceeds 10% audit gate",
        })
        probed: List[str] = []
        pre = self._make_precheck()

        async def _seq(cases):
            probed.extend(c.get("case_name") for c in cases)
            return []

        pre._run_sequential = _seq
        rows = self._run(pre.run([_case("C1"), _case("C2")]))

        self.assertEqual(
            probed, [], "a registry_stale routing signal must prevent probing")
        self.assertEqual(len(rows), 2)
        for r in rows:
            self.assertEqual(r["precheck_result"], "not_run")
            self.assertEqual(r["not_run_reason"], "registry_drift")
        payload = self._read_payload()
        self.assertTrue(payload["not_run"])
        self.assertEqual(payload["not_run_reason"], "registry_drift")
        self.assertEqual(payload["summary"]["not_run"], 2)
        self.assertEqual(payload["summary"]["failed"], 0)

    def test_registry_stale_report_with_foreign_reason_is_preserved(self):
        # The advisory audit may route artifact_missing / census_stale too —
        # precheck must carry the report's canonical reason through.
        self._write_artifact("ontology_freshness_report.json", {
            "registry_stale": True,
            "not_run_reason": "artifact_missing",
            "verdict": "advisory_not_run",
        })
        pre = self._make_precheck()
        rows = self._run(pre.run([_case("C1")]))
        self.assertEqual(rows[0]["not_run_reason"], "artifact_missing")

    def test_no_report_stage_probes_normally(self):
        pre = self._make_precheck()

        async def _seq(cases):
            return [pre._make_passed_result(c, []) for c in cases]

        pre._run_sequential = _seq
        rows = self._run(pre.run([_case("C1")]))
        self.assertEqual(rows[0]["precheck_result"], "passed")
        payload = self._read_payload()
        self.assertFalse(payload["not_run"])
        self.assertIsNone(payload["not_run_reason"])

    def _run(self, coro):
        return asyncio.run(coro)


# ── B. Task 3.3: login smoke failure → whole-stage not_run(auth_unavailable) ─


class TestLoginSmokeGate(_PrecheckSandbox):

    def test_login_failure_whole_stage_not_run_with_one_env_entry(self):
        pre = self._make_precheck(login_mode="fail")
        cases = [_case("C1"), _case("C2"), _case("C3")]
        rows = self._run(pre.run(cases))

        # ZERO per-case failed — the stage is not_run, not failed.
        self.assertEqual(len(rows), 3)
        for r in rows:
            self.assertEqual(r["precheck_result"], "not_run")
            self.assertEqual(r["not_run_reason"], REASON_AUTH_UNAVAILABLE)
            self.assertNotEqual(r["precheck_result"], "failed")

        payload = self._read_payload()
        self.assertTrue(payload["not_run"])
        self.assertEqual(payload["not_run_reason"], REASON_AUTH_UNAVAILABLE)
        self.assertEqual(payload["summary"]["failed"], 0)
        self.assertEqual(payload["summary"]["not_run"], 3)
        self.assertEqual(payload["login_smoke"]["status"], "auth_unavailable")

        # Exactly ONE environment-level repair entry, exact spec shape.
        entries = payload["repair_entries"]
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertIsNone(e["case_id"])
        self.assertIsNone(e["step_no"])
        self.assertEqual(e["root_cause"], "auth_unavailable")
        self.assertEqual(e["stage"], "precheck")
        self.assertTrue(e["environment_level"])
        self.assertEqual(e["evidence"]["probe"], "login_smoke")
        self.assertEqual(e["evidence"]["expected"], "authenticated session")
        self.assertIn("timestamp", e["evidence"])
        self.assertIn("SUT login credentials", e["suggested_fix"])
        self.assertIn("platform realm != SUT realm", e["suggested_fix"])
        self.assertEqual(e["fixable"], "requires_source_driven")

    def test_login_probe_exception_also_gates_whole_stage(self):
        pre = self._make_precheck(login_mode="raise")
        rows = self._run(pre.run([_case("C1")]))
        self.assertEqual(rows[0]["precheck_result"], "not_run")
        self.assertEqual(rows[0]["not_run_reason"], REASON_AUTH_UNAVAILABLE)
        entries = self._read_payload()["repair_entries"]
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]["environment_level"])

    def test_passed_smoke_attaches_no_stage_not_run(self):
        pre = self._make_precheck(login_mode="ok")

        async def _seq(cases):
            return [pre._make_passed_result(c, []) for c in cases]

        pre._run_sequential = _seq
        rows = self._run(pre.run([_case("C1")]))
        self.assertEqual(rows[0]["precheck_result"], "passed")
        payload = self._read_payload()
        self.assertFalse(payload["not_run"])
        self.assertEqual(payload["repair_entries"], [])
        self.assertEqual(payload["login_smoke"]["status"], "passed")

    def test_repair_entry_builder_exact_shape(self):
        entry = build_login_smoke_repair_entry(
            target="http://flow-tms/login", actual="credentials rejected",
            project="flow_tms",
        )
        self.assertEqual(entry, {
            "case_id": None,
            "step_no": None,
            "root_cause": "auth_unavailable",
            "stage": "precheck",
            "environment_level": True,
            "evidence": {
                "probe": "login_smoke",
                "target": "http://flow-tms/login",
                "expected": "authenticated session",
                "actual": "credentials rejected",
                "timestamp": entry["evidence"]["timestamp"],
            },
            "suggested_fix": (
                "Provide flow_tms SUT login credentials (dual-entry "
                "breakpoint #11 OPS GAP: platform realm != SUT realm)"
            ),
            "fixable": "requires_source_driven",
        })

    def _run(self, coro):
        return asyncio.run(coro)


# ── C. Task 3.4: layered attribution ───────────────────────────────────────


class TestAttributionLayering(unittest.TestCase):
    """Nav-family + step-1 failures → nav family; step>1 element → element."""

    def test_step1_element_failure_degrades_to_nav(self):
        r = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 1,
            "step_failed_status: Input for 'Customer Name' not found", [],
        )
        self.assertEqual(r["failure_category"], "element")
        self.assertEqual(r["root_cause"], ROOT_CAUSE_NAV)

    def test_step_gt_1_element_failure_keeps_element(self):
        # THE required contract (c): step>1 element failures keep
        # root_cause=element and repair separately from the nav family.
        r = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 2,
            "step_failed_status: Input for 'Customer Name' not found", [],
        )
        self.assertEqual(r["failure_category"], "element")
        self.assertEqual(r["root_cause"], ROOT_CAUSE_ELEMENT)

    def test_menu_path_failure_is_nav_even_at_later_steps(self):
        r = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 2,
            "Menu item 'Term Base' not found in path '系统管理->Term Base'", [],
        )
        self.assertEqual(r["failure_category"], "menu_path")
        self.assertEqual(r["root_cause"], ROOT_CAUSE_NAV)

    def test_nav_target_failure_is_nav_target(self):
        r = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 1,
            "Navigation target 'Deals' not found", [],
        )
        self.assertEqual(r["failure_category"], "nav_target")
        self.assertEqual(r["root_cause"], ROOT_CAUSE_NAV_TARGET)

    def test_wait_timeout_step1_is_nav_later_steps_semantic(self):
        r1 = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 1, "Wait failed: 'Save' should be visible", [])
        self.assertEqual(r1["failure_category"], "wait_timeout")
        self.assertEqual(r1["root_cause"], ROOT_CAUSE_NAV)
        r3 = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 3, "Wait failed: 'Save' should be visible", [])
        self.assertEqual(r3["root_cause"], ROOT_CAUSE_SEMANTIC)

    def test_environment_still_wins_for_retry_machinery(self):
        r = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 2,
            "step_execution_error: page.goto failed: TimeoutError: "
            "Timeout 30000ms exceeded.", [],
        )
        self.assertEqual(r["root_cause"], ROOT_CAUSE_ENVIRONMENT)


class TestElementAttributionEndToEnd(_PrecheckSandbox):
    """Registry hit at both steps + the probe fails at step 2 with a real
    element verdict → root_cause must stay element (contract c)."""

    def test_step2_element_failure_end_to_end_keeps_element(self):
        self._write_artifact("element_registry.json", [
            {"page": "DealPage", "label": "Add"},
            {"page": "DealPage", "label": "Customer Name"},
        ])
        calls = {"n": 0}

        async def _execute(page, sample_code, timeout_sec=60):
            calls["n"] += 1
            if calls["n"] == 2:
                return (False,
                        "Input for 'Customer Name' not found",
                        "step_failed_status")
            return True, "", None

        pre = self._make_precheck(execute_step=_execute)
        rows = self._run(pre.run([_case("C1", steps=[
            _step("Add"),
            _step("Customer Name", action="fill"),
        ])]))
        r = rows[0]
        self.assertEqual(r["precheck_result"], "failed")
        self.assertEqual(r["precheck_failed_step"], 2)
        self.assertEqual(r["failure_category"], "element")
        self.assertEqual(r["root_cause"], ROOT_CAUSE_ELEMENT)


# ── D. Task 3.1: registry-only resolution ──────────────────────────────────


class TestRegistryOnlyResolution(unittest.TestCase):

    def test_no_sources_menu_path_missing_yields_artifact_missing(self):
        with tempfile.TemporaryDirectory() as td:
            trusted = load_trusted_sources(Path(td))
        identity = {"menu_path": "系统管理->Term Base", "label": "",
                    "text": "", "title": ""}
        self.assertEqual(
            resolve_identity_against_sources(identity, trusted),
            REASON_ARTIFACT_MISSING,
        )

    def test_nav_unusable_only_menu_path_yields_artifact_missing(self):
        # flow_tms shape: nav sediment present but needs_manual_config=true
        # (empty menu_items) — present-but-unusable counts as missing, and a
        # guessed-label probe is NEVER attempted.
        with tempfile.TemporaryDirectory() as td:
            trusted = load_trusted_sources(Path(td))
        self.assertFalse(trusted["nav_usable"])

        trusted_partial = dict(trusted)
        trusted_partial.update({
            "nav_present": True, "nav_usable": False, "nav_labels": set(),
        })
        identity = {"menu_path": "系统管理->Term Base", "label": "",
                    "text": "", "title": ""}
        self.assertEqual(
            resolve_identity_against_sources(identity, trusted_partial),
            REASON_ARTIFACT_MISSING,
        )

    def test_unknown_menu_path_leaf_yields_registry_drift(self):
        trusted = {
            "nav_present": True, "nav_usable": True,
            "nav_labels": {"Deal Pipeline"},
            "registry_present": True, "registry_labels": {"Customer Name"},
            "census_present": False, "census_labels": set(),
        }
        identity = {"menu_path": "业务->Ghost Menu", "label": "",
                    "text": "", "title": ""}
        self.assertEqual(
            resolve_identity_against_sources(identity, trusted),
            REASON_REGISTRY_DRIFT,
        )
        covered = {"menu_path": "业务->Deal Pipeline", "label": "",
                   "text": "", "title": ""}
        self.assertIsNone(resolve_identity_against_sources(covered, trusted))

    def test_unknown_label_with_registry_yields_registry_drift(self):
        trusted = {
            "nav_present": False, "nav_usable": False, "nav_labels": set(),
            "registry_present": True, "registry_labels": {"Customer Name"},
            "census_present": False, "census_labels": set(),
        }
        self.assertEqual(
            resolve_identity_against_sources(
                {"menu_path": "", "label": "Ghost Field",
                 "text": "", "title": ""}, trusted),
            REASON_REGISTRY_DRIFT,
        )
        self.assertIsNone(resolve_identity_against_sources(
            {"menu_path": "", "label": "Customer Name",
             "text": "", "title": ""}, trusted))

    def test_label_with_no_registry_and_no_census_yields_artifact_missing(self):
        trusted = {
            "nav_present": True, "nav_usable": True,
            "nav_labels": {"Deal Pipeline"},
            "registry_present": False, "registry_labels": set(),
            "census_present": False, "census_labels": set(),
        }
        self.assertEqual(
            resolve_identity_against_sources(
                {"menu_path": "", "label": "Customer Name",
                 "text": "", "title": ""}, trusted),
            REASON_ARTIFACT_MISSING,
        )

    def test_make_not_run_result_validates_canonical_enum(self):
        with self.assertRaises(ValueError):
            RuntimeExecutabilityPrecheck._make_not_run_result(
                _case("C1"), "bogus_reason", "detail")
        r = RuntimeExecutabilityPrecheck._make_not_run_result(
            _case("C1"), REASON_REGISTRY_DRIFT, "detail")
        self.assertEqual(r["precheck_result"], "not_run")
        self.assertEqual(r["not_run_reason"], "registry_drift")
        self.assertIsNone(r["precheck_failed_step"])
        self.assertEqual(r["side_effects"], [])

    # ── P-MenuContainerLabel (2026-09-23) ────────────────────────────────

    def test_menu_context_identity_is_value_not_container_label(self):
        """menu steps declare the CONTAINER in label ('页面导航栏'/'导航栏'/
        'navigation bar' — 693/800 menu steps) and the MENU ITEM in value.
        The gate identity must be the item name, mirroring the executor's
        own read (_semantic menu_path/_value)."""
        step = {"intent_hint": {"context": "menu", "action": "navigate",
                                "target_type": "menu_item",
                                "label": "页面导航栏", "value": "Term Base"}}
        identity = _extract_step_identity(step)
        self.assertEqual(identity, {"menu_path": "Term Base"})

    def test_menu_context_value_empty_falls_back_to_label(self):
        """A menu step whose label IS the item name (no value) resolves via
        the same priority the executor reads (menu_path → value → label)."""
        step = {"intent_hint": {"context": "menu", "action": "navigate",
                                "target_type": "menu_item",
                                "label": "Term Base", "value": ""}}
        identity = _extract_step_identity(step)
        self.assertEqual(identity, {"menu_path": "Term Base"})

    def test_page_context_identity_unaffected(self):
        """Non-menu steps keep the full identity mapping (label is the real
        element identity there)."""
        step = {"intent_hint": {"context": "page", "action": "click",
                                "target_type": "button",
                                "label": "Save", "value": ""}}
        identity = _extract_step_identity(step)
        self.assertEqual(identity["label"], "Save")
        self.assertFalse(identity.get("menu_path"))

    def test_menu_path_alias_matches_census_page_name(self):
        """'Term Base' (declared) vs 'Term Bases' (census page) — the alias
        map recorded in census_coverage_expansion_20260923.md §4."""
        trusted = {
            "nav_present": True, "nav_usable": True,
            "nav_labels": {"Term Bases"},
            "registry_present": False, "registry_labels": set(),
            "census_present": False, "census_labels": set(),
        }
        self.assertIsNone(resolve_identity_against_sources(
            {"menu_path": "Assets->Term Base", "label": "",
             "text": "", "title": ""}, trusted))

    def test_menu_path_case_insensitive_match(self):
        trusted = {
            "nav_present": True, "nav_usable": True,
            "nav_labels": {"Term Bases"},
            "registry_present": False, "registry_labels": set(),
            "census_present": False, "census_labels": set(),
        }
        self.assertIsNone(resolve_identity_against_sources(
            {"menu_path": "term bases", "label": "",
             "text": "", "title": ""}, trusted))

    def test_menu_path_alias_target_absent_still_drifts(self):
        """The alias map translates, it never invents coverage."""
        trusted = {
            "nav_present": True, "nav_usable": True,
            "nav_labels": {"Deal Pipeline"},
            "registry_present": False, "registry_labels": set(),
            "census_present": False, "census_labels": set(),
        }
        self.assertEqual(
            resolve_identity_against_sources(
                {"menu_path": "Assets->Term Base", "label": "",
                 "text": "", "title": ""}, trusted),
            REASON_REGISTRY_DRIFT,
        )

    def test_discovered_nav_pages_enter_census_labels(self):
        """Census discovered_nav_menu pages are runtime-confirmed menu
        destinations — they must back menu_path resolution when the nav
        artifact is unusable (flow_tms shape)."""
        with tempfile.TemporaryDirectory() as td:
            census = {
                "test_points": [],
                "discovered_nav_menu": {"pages": ["Term Bases", "Dashboard"],
                                        "href_map": {}},
            }
            (Path(td) / "runtime_dom_inventory.json").write_text(
                json.dumps(census), encoding="utf-8")
            trusted = load_trusted_sources(Path(td))
        self.assertTrue(trusted["census_present"])
        self.assertIn("Term Bases", trusted["census_labels"])
        self.assertIsNone(resolve_identity_against_sources(
            {"menu_path": "Assets->Term Base", "label": "",
             "text": "", "title": ""}, trusted))

    # ── P-FreeTextDataLookup (2026-09-23) ────────────────────────────────

    def test_text_click_is_data_lookup_not_gated(self):
        """click on target_type='text' is a data lookup ('TB-1777450610' is
        a record the case itself creates) — no identity, no gate."""
        step = {"intent_hint": {"context": "page", "action": "click",
                                "target_type": "text",
                                "label": "TB-1777450610"}}
        self.assertIsNone(_extract_step_identity(step))

    def test_text_fill_stays_gated(self):
        """fill with target_type='text' keeps its identity — the text is an
        input-field identity, not free data."""
        step = {"intent_hint": {"context": "page", "action": "fill",
                                "target_type": "text",
                                "label": "Search by Project Name / Creator",
                                "value": "AgentTestA"}}
        identity = _extract_step_identity(step)
        self.assertEqual(identity["label"], "Search by Project Name / Creator")


class TestRegistryMissGatesWithoutProbe(_PrecheckSandbox):
    """Integration: a registry miss returns not_run and never probes."""

    def test_registry_miss_degrades_to_not_run_not_guessed_probe(self):
        self._write_artifact("element_registry.json", [
            {"page": "DealPage", "label": "Add"},
        ])
        executed: List[str] = []

        async def _execute(page, sample_code, timeout_sec=60):
            executed.append(sample_code)
            return True, "", None

        pre = self._make_precheck(execute_step=_execute)
        rows = self._run(pre.run([
            _case("C1", steps=[_step("Add")]),                 # covered
            _case("C2", steps=[_step("Ghost Field")]),         # registry miss
        ]))

        by_name = {r["case_name"]: r for r in rows}
        self.assertEqual(by_name["C1"]["precheck_result"], "passed")
        self.assertEqual(by_name["C2"]["precheck_result"], "not_run")
        self.assertEqual(
            by_name["C2"]["not_run_reason"], REASON_REGISTRY_DRIFT)
        self.assertIn("registry miss", by_name["C2"]["precheck_failed_reason"])
        # The miss NEVER probed: only C1's covered step executed sample code.
        self.assertEqual(len(executed), 1)

    def _run(self, coro):
        return asyncio.run(coro)


# ── E. Task 3.2: drift gate (>20%) ─────────────────────────────────────────


class TestDriftGate(_PrecheckSandbox):

    def _write_registry_and_census(self) -> None:
        labels = ["Alpha", "Bravo", "Charlie", "Delta", "Echo"]
        self._write_artifact("element_registry.json", [
            {"page": "P", "label": lb, "element_type": "button"}
            for lb in labels
        ])
        # Census confirms ONLY Alpha → drift = 4/5 = 80% > 20% gate.
        self._write_artifact("runtime_dom_inventory.json", {
            "login_succeeded": True,
            "probe_time": "2026-09-21T00:00:00Z",
            "pages": {
                "P": {
                    "elements": {
                        "a": {"visible": True, "count": 3, "label": "Alpha"},
                    },
                },
            },
        })

    def test_drift_over_threshold_degrades_affected_cases_only(self):
        self._write_registry_and_census()
        probed: List[str] = []
        pre = self._make_precheck()

        async def _seq(cases):
            probed.extend(c.get("case_name") for c in cases)
            return [pre._make_passed_result(c, []) for c in cases]

        pre._run_sequential = _seq
        rows = self._run(pre.run([
            _case("C1", steps=[_step("Alpha")]),    # census-confirmed → probe
            _case("C2", steps=[_step("Echo")]),     # drifted → not_run
        ]))

        self.assertEqual(probed, ["C1"])
        by_name = {r["case_name"]: r for r in rows}
        self.assertEqual(by_name["C1"]["precheck_result"], "passed")
        self.assertEqual(by_name["C2"]["precheck_result"], "not_run")
        self.assertEqual(
            by_name["C2"]["not_run_reason"], REASON_REGISTRY_DRIFT)

    def test_drift_under_threshold_probes_everything(self):
        self._write_artifact("element_registry.json", [
            {"page": "P", "label": "Alpha"},
        ])
        self._write_artifact("runtime_dom_inventory.json", {
            "login_succeeded": True,
            "probe_time": "2026-09-21T00:00:00Z",
            "pages": {
                "P": {
                    "elements": {
                        "a": {"visible": True, "count": 3, "label": "Alpha"},
                    },
                },
            },
        })
        probed: List[str] = []
        pre = self._make_precheck()

        async def _seq(cases):
            probed.extend(c.get("case_name") for c in cases)
            return [pre._make_passed_result(c, []) for c in cases]

        pre._run_sequential = _seq
        rows = self._run(pre.run([_case("C1", steps=[_step("Alpha")])]))
        self.assertEqual(probed, ["C1"])
        self.assertEqual(rows[0]["precheck_result"], "passed")

    def _run(self, coro):
        return asyncio.run(coro)


# ── F. Replay: flow_tms 258 failed through the new classification ──────────


@unittest.skipIf(
    not FLOW_TMS_RESULTS.is_file(),
    f"replay fixture not present: {FLOW_TMS_RESULTS}",
)
class TestFlowTmsReplay(unittest.TestCase):
    """Replay the frozen historical flow_tms precheck fixture (258 failed)
    through the new classification. Expected split (spec Evidence #2):
    nav-family 214 = menu_path 200 + nav_target 14; element 30;
    wait_timeout 13; verify_config 1; other 0."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.doc = json.loads(FLOW_TMS_RESULTS.read_text(encoding="utf-8"))
        cls.categories: Dict[str, int] = {}
        cls.root_causes: Dict[str, int] = {}
        for r in cls.doc.get("results", []):
            if r.get("precheck_result") != "failed":
                continue
            reason = r.get("precheck_failed_reason") or ""
            step = r.get("precheck_failed_step")
            cat = classify_failure_category(reason)
            cls.categories[cat] = cls.categories.get(cat, 0) + 1
            rc = classify_attribution(reason, step)
            cls.root_causes[rc] = cls.root_causes.get(rc, 0) + 1

    def test_nav_family_214(self):
        nav_family = (
            self.categories.get("menu_path", 0)
            + self.categories.get("nav_target", 0)
        )
        self.assertEqual(self.categories.get("menu_path"), 200)
        self.assertEqual(self.categories.get("nav_target"), 14)
        self.assertEqual(nav_family, 214)

    def test_element_wait_verify_split(self):
        self.assertEqual(self.categories.get("element"), 30)
        self.assertEqual(self.categories.get("wait_timeout"), 13)
        self.assertEqual(self.categories.get("verify_config"), 1)
        self.assertEqual(self.categories.get("other", 0), 0)
        self.assertEqual(sum(self.categories.values()), 258)

    def test_attribution_layering_on_real_data(self):
        # nav family absorbs menu_path(200) + nav_target(14) + step-1
        # element(23) + step-1 wait(13); step>1 elements stay element.
        self.assertEqual(self.root_causes.get(ROOT_CAUSE_NAV), 236)
        self.assertEqual(self.root_causes.get(ROOT_CAUSE_NAV_TARGET), 14)
        self.assertEqual(self.root_causes.get(ROOT_CAUSE_ELEMENT), 7)
        self.assertEqual(self.root_causes.get(ROOT_CAUSE_SEMANTIC), 1)
        self.assertNotIn(ROOT_CAUSE_ENVIRONMENT, self.root_causes)


# ── G. P-LoginLandingStartUrl (2026-09-23) ──────────────────────────────────


class TestLoginLandingStartUrl(_PrecheckSandbox):
    """Cases WITHOUT an explicit start_url must execute on the login landing
    page (the runtime's post-login_to_site session state), not the hard-coded
    /home shell. flow_tms probe evidence: /home carries zero menu elements, so
    menu-path navigation is impossible there while the landing page has the
    full sidebar."""

    LANDING = "https://sut.example/tms/projects"

    class _LandingPage(_FakePage):
        def __init__(self) -> None:
            super().__init__()
            self.url = TestLoginLandingStartUrl.LANDING
            self.gotos: List[str] = []

        async def goto(self, url: str, *, wait_until: str = "load",
                       timeout: int = 30_000) -> None:
            self.gotos.append(url)

    class _LandingContext(_FakeContext):
        async def new_page(self) -> "TestLoginLandingStartUrl._LandingPage":
            return TestLoginLandingStartUrl._LandingPage()

    class _LandingBrowser(_FakeBrowser):
        async def new_context(self, *args: Any, **kwargs: Any):
            return TestLoginLandingStartUrl._LandingContext()

    def _make_landing_precheck(self) -> RuntimeExecutabilityPrecheck:
        pre = self._make_precheck()

        async def _launch():
            return self._LandingBrowser(), _FakePlaywright()

        pre.launch_browser = _launch
        pre._db_login_ok = lambda: True  # type: ignore[method-assign]

        async def _fake_login_page(page, project):
            return True

        self._patcher = mock.patch(
            "semantic_harness._12_runtime_probe.harness_login.login_page",
            _fake_login_page,
        )
        self._patcher.start()
        self.addCleanup(self._patcher.stop)
        return pre

    def _gotos_for(self, case: Dict[str, Any]) -> List[str]:
        """Drive _precheck_one_case and return the goto URLs it issued."""
        # Cover the default step identity so the registry gate lets the case
        # reach the page-creation stage.
        self._write_artifact("element_registry.json", [
            {"page": "DealPage", "label": "Add"},
        ])
        pre = self._make_landing_precheck()

        async def _drive():
            holder: Dict[str, Any] = {}

            class _HookContext(self._LandingContext):
                async def new_page(self):
                    page = await super().new_page()
                    holder["page"] = page
                    return page

            class _HookBrowser(self._LandingBrowser):
                async def new_context(self, *args: Any, **kwargs: Any):
                    return _HookContext()

            outcome: Dict[str, Any] = {}
            try:
                outcome["result"] = await pre._precheck_one_case(
                    _HookBrowser(), case)
            except Exception as e:  # noqa: BLE001 — test diagnostics
                outcome["error"] = f"{type(e).__name__}: {e}"
            return holder.get("page"), outcome

        page, outcome = asyncio.run(_drive())
        assert page is not None, (
            f"page never created; outcome={outcome!r}"
        )
        return page.gotos

    def test_missing_start_url_goes_to_login_landing(self):
        c = _case("C1")
        c.pop("start_url")  # the fixture defaults to "/home"; exercise the
        # no-start_url branch that must land on the login landing page.
        gotos = self._gotos_for(c)
        self.assertEqual(gotos, [self.LANDING])
        self.assertNotIn("/home", gotos)

    def test_explicit_start_url_still_honored(self):
        c = _case("C1")
        c["start_url"] = "/explicit"
        gotos = self._gotos_for(c)
        self.assertEqual(gotos, ["/explicit"])


class TestLoadTrustedSourcesDeepEnumCensus(unittest.TestCase):
    """Phase 1 ADR (2026-09-23): the identity gate must consume the census
    deep-enumeration captures (visible runtime_elements) and the discovered
    dropdown menu triggers ('Users'), which previously left the pool's
    dominant first-identity misses unresolved."""

    @staticmethod
    def _write_census(harness_dir: Path, pages: Dict[str, Any],
                      dropdown_menus: Optional[List[str]] = None) -> None:
        census: Dict[str, Any] = {
            "project": "flow_tms",
            "login_succeeded": True,
            "pages": pages,
            "discovered_nav_menu": {
                "pages": ["Dashboard"],
                "href_map": {},
                "dropdown_children": {},
                "dropdown_menus": dropdown_menus or [],
            },
        }
        (harness_dir / "runtime_dom_inventory.json").write_text(
            json.dumps(census), encoding="utf-8")

    def test_visible_runtime_elements_become_census_labels(self):
        with tempfile.TemporaryDirectory() as td:
            hd = Path(td)
            self._write_census(hd, {
                "Term Bases": {
                    "url": "http://x/term-bases",
                    "runtime_elements": [
                        {"label": "Search Project / Source File",
                         "kind": "input", "visible": True, "source": "deep_enum"},
                        {"label": "Source Status", "kind": "table_column",
                         "visible": True, "source": "deep_enum"},
                        # invisible capture is NOT live evidence
                        {"label": "Hidden Control", "kind": "button",
                         "visible": False, "source": "deep_enum"},
                    ],
                },
            })
            trusted = load_trusted_sources(hd)
        self.assertIn("Search Project / Source File", trusted["census_labels"])
        self.assertIn("Source Status", trusted["census_labels"])
        self.assertNotIn("Hidden Control", trusted["census_labels"])
        identity = {"menu_path": "", "label": "Source Status", "text": "", "title": ""}
        self.assertIsNone(resolve_identity_against_sources(identity, trusted))

    def test_dropdown_menu_triggers_become_census_labels(self):
        with tempfile.TemporaryDirectory() as td:
            hd = Path(td)
            self._write_census(hd, {}, dropdown_menus=["Users", "Assets"])
            trusted = load_trusted_sources(hd)
        self.assertIn("Users", trusted["census_labels"])
        identity = {"menu_path": "导航栏->Users", "label": "", "text": "", "title": ""}
        self.assertIsNone(resolve_identity_against_sources(identity, trusted))

    def test_census_without_runtime_elements_keeps_old_semantics(self):
        with tempfile.TemporaryDirectory() as td:
            hd = Path(td)
            self._write_census(hd, {"Dashboard": {"url": "http://x/", "elements": {}}})
            trusted = load_trusted_sources(hd)
        self.assertNotIn("Source Status", trusted["census_labels"])
        identity = {"menu_path": "", "label": "Source Status", "text": "", "title": ""}
        self.assertEqual(
            resolve_identity_against_sources(identity, trusted),
            REASON_REGISTRY_DRIFT,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
