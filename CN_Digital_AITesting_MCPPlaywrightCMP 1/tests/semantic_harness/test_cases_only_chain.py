"""Unit tests for the cases-only chain (Phase E Tasks E3 + E4).

Covers:
  - E3.1: semantic_builder dispatches to the cases_only variant when
    ``config.scenario == "cases_only"``; source-driven path untouched
    (raises on missing probe results — breakpoint #3 regression guard).
  - E3.2: ``_map_library_row_to_case`` maps a sample TestCaseEntity row
    (base64 TestStepComplete) to the internal case dict shape; the
    case_generator cases_only variant writes generated_cases_v2.json
    through the shared ``save_cases`` writer (breakpoint #4).
  - E3.3: semantic_finalize cases_only variant finalizes the cases-only
    bundle (snapshot + manifest) without the source-derived BLOCKING gate.
  - E4: ``case_ontology_inferrer`` — rule-based fallback (no network),
    LLM path with a fake client, run-guid freshness reuse, and the
    nested intent_hints shape built from the inferred ontology.

All tests are offline — no backend API calls, no LLM network calls.
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from semantic_harness._05_ontology import case_ontology_inferrer as coi
from semantic_harness._90_pipeline import run_pipeline
from semantic_harness._90_pipeline.run_pipeline import (
    StageError, StageStamp, _run_validation,
)

PROJECT = "flow_tms_unit"


# ── Helpers ──────────────────────────────────────────────────────────────────

def _stub_config(tmp_path: Path, scenario: str = "cases_only") -> SimpleNamespace:
    """Minimal ProjectConfig stand-in (only the attrs the stage runners use)."""
    return SimpleNamespace(
        project_name=PROJECT,
        project_id=939193856824451072,
        scenario=scenario,
        output_dir=tmp_path / "harness",
        repo_root=tmp_path,
        fe_src_path=tmp_path / "nonexistent_fe",
        be_src_path=tmp_path / "nonexistent_be",
    )


def _stub_args(api_base: str = "") -> argparse.Namespace:
    return argparse.Namespace(api_base=api_base)


def _tsc_row(case_id: str, name: str, module: str) -> dict:
    """A sample TestCaseEntity row (TestCaseModel JSON, PascalCase fields).

    TestStepComplete is the base64 JSON {"steps": [...]} storage format used
    by the backend (same encode as case_importer.build_test_step_complete).
    """
    steps = {
        "steps": [
            {"step_no": 1, "action": "Click 'Login' button",
             "expectation": "Login page opens", "parameter": "",
             "contractType": 0, "originalValue": ""},
            {"step_no": 2, "action": "Fill 'User Name' with 'tester'",
             "expectation": "", "parameter": "tester",
             "contractType": 0, "originalValue": ""},
        ],
        "source": "import_prebuild",
    }
    encoded = base64.b64encode(
        json.dumps(steps, ensure_ascii=False).encode("utf-8")
    ).decode("ascii")
    return {
        "Id": case_id,
        "ProjectId": "939193856824451072",
        "TestName": name,
        "Module": module,
        "TestStepComplete": encoded,
        "TestCaseDetail": "1.Click 'Login' button\n2.Fill 'User Name' with 'tester'",
    }


# ── E3.1: semantic_builder dispatch ─────────────────────────────────────────

class TestSemanticBuilderDispatch:

    def test_cases_only_dispatches_to_variant(self, monkeypatch, tmp_path):
        sentinel = StageStamp(
            stage="semantic_builder", started_at="t", finished_at="t",
            duration_sec=0.0, status="ok",
        )
        calls = []
        monkeypatch.setattr(
            run_pipeline, "_run_semantic_builder_cases_only",
            lambda config, args: calls.append(config) or sentinel,
        )
        config = _stub_config(tmp_path, scenario="cases_only")
        result = run_pipeline._run_semantic_builder(config, _stub_args())
        assert result is sentinel
        assert calls and calls[0] is config

    def test_source_driven_path_untouched(self, monkeypatch, tmp_path):
        """Without cases_only, semantic_builder raises on missing probe
        results — proving the source-driven path was entered (not the
        variant) and its logic is unchanged."""
        def _forbidden(config, args):
            raise AssertionError("cases_only variant must not be dispatched")
        monkeypatch.setattr(
            run_pipeline, "_run_semantic_builder_cases_only", _forbidden,
        )
        config = _stub_config(tmp_path, scenario="source_driven")
        with pytest.raises(StageError, match="Probe results not found"):
            run_pipeline._run_semantic_builder(config, _stub_args())

    def test_cases_only_variant_builds_intent_hints(self, monkeypatch, tmp_path):
        """End-to-end (offline): cases_only variant runs the ontology
        inference then writes the nested intent_hints bundle."""
        ontology = {
            "source": coi.SOURCE_TAG,
            "extraction_path": "rule_based",
            "entities": [{"name": "Login", "pages": ["LoginPage"]}],
            "core_flows": [
                {"name": "Click Login", "pages": ["LoginPage"],
                 "priority": "P3", "entity": "Login", "action": "click"},
            ],
            "cross_object_flows": [],
        }
        monkeypatch.setattr(
            coi, "run_case_ontology_inference",
            lambda config, args=None: ontology,
        )
        config = _stub_config(tmp_path, scenario="cases_only")
        config.output_dir.mkdir(parents=True)
        stamp = run_pipeline._run_semantic_builder_cases_only(config, _stub_args())
        assert stamp.status == "ok"
        intent_path = config.output_dir / "semantic_layer_bundle" / "intent_hints.json"
        assert intent_path.exists()
        hints = json.loads(intent_path.read_text(encoding="utf-8"))
        # Nested shape: page → list of StructuredIntent dicts
        assert isinstance(hints, dict) and "LoginPage" in hints
        entry = next(e for e in hints["LoginPage"] if e["action"] == "click")
        assert entry["target"]["label"] == "Click Login"
        assert entry["target"]["semantic_locator"]["label"] == "Click Login"
        assert entry["source"] == coi.SOURCE_TAG


# ── E3.3: semantic_finalize cases_only ──────────────────────────────────────

class TestSemanticFinalizeCasesOnly:

    def test_cases_only_finalize_writes_snapshot_and_manifest(
        self, monkeypatch, tmp_path,
    ):
        config = _stub_config(tmp_path, scenario="cases_only")
        bundle = config.output_dir / "semantic_layer_bundle"
        bundle.mkdir(parents=True)
        (bundle / "intent_hints.json").write_text(
            json.dumps({"LoginPage": [{
                "id": "x", "page": "LoginPage", "action": "click",
                "target": {"type": "button", "text": "Login", "label": "Login",
                           "semantic_locator": {"context": "page", "label": "Login"}},
            }]}),
            encoding="utf-8",
        )
        # Keep the unit test offline + out of the real repo config dir.
        monkeypatch.setattr(
            run_pipeline, "_run_rule_check_post_finalize",
            lambda config, hints, registry: [],
        )
        from semantic_harness._65_dryrun import snapshot_builder
        fake_result = SimpleNamespace(
            framework=SimpleNamespace(label="unknown"),
            snapshot={"selectors": {}},
            output_path="",
        )
        monkeypatch.setattr(
            snapshot_builder, "build_and_write_snapshot",
            lambda registry, project: fake_result,
        )
        stamp = run_pipeline._run_semantic_finalize(config, _stub_args())
        assert stamp.status == "ok"
        manifest = json.loads(
            (config.output_dir / "semantic_layer_manifest.json").read_text(encoding="utf-8")
        )
        assert manifest["source"] == coi.SOURCE_TAG
        assert manifest["total_pages"] == 1
        assert manifest["pages"][0]["page"] == "LoginPage"
        assert (config.output_dir / "snapshot.json").exists()

    def test_source_driven_finalize_still_blocking(self, tmp_path):
        """Source-driven finalize keeps its BLOCKING completeness gate
        (intent_hints present but no template → SemanticLayerIncomplete)."""
        config = _stub_config(tmp_path, scenario="source_driven")
        bundle = config.output_dir / "semantic_layer_bundle"
        bundle.mkdir(parents=True)
        (bundle / "intent_hints.json").write_text(
            json.dumps({"SomePage": [{"id": "x", "page": "SomePage",
                                      "action": "click",
                                      "target": {"label": "X"}}]}),
            encoding="utf-8",
        )
        with pytest.raises(StageError, match="Semantic layer incomplete"):
            run_pipeline._run_semantic_finalize(config, _stub_args())


# ── E3.2: case_generator cases_only ─────────────────────────────────────────

class TestCaseGeneratorCasesOnly:

    def test_map_library_row_to_case(self, tmp_path):
        row = _tsc_row("1001", "Login Flow", "LoginPage")
        case = run_pipeline._map_library_row_to_case(row, PROJECT)
        # Internal case dict shape (GeneratedCase.to_dict + save_cases conventions)
        assert case["case_id"] == ""
        assert case["case_name"] == "Login Flow"
        assert case["case_type"] == ""
        assert case["page_name"] == "LoginPage"
        assert case["template_type"] == "page"
        assert case["description"] == "Login Flow"
        assert len(case["steps"]) == 2
        s1 = case["steps"][0]
        assert s1["step_no"] == 1
        assert s1["action"] == "Click 'Login' button"
        assert s1["expectation"] == "Login page opens"
        assert s1["contractType"] == 0
        assert "intent_hint" not in s1  # injected later by save_cases safety net

    def test_map_row_falls_back_to_test_case_detail(self):
        row = {
            "Id": "2002",
            "TestName": "Detail Only",
            "Module": "",
            "TestStepComplete": "",  # no TSC → parse TestCaseDetail lines
            "TestCaseDetail": "1.Verify 'Dashboard' is visible\n",
        }
        case = run_pipeline._map_library_row_to_case(row, PROJECT)
        assert case is not None
        assert case["steps"][0]["action"] == "Verify 'Dashboard' is visible"
        assert case["page_name"] == "Library"  # Module empty → default page

    def test_map_row_without_steps_returns_none(self):
        assert run_pipeline._map_library_row_to_case(
            {"Id": "3", "TestName": "Empty"}, PROJECT,
        ) is None

    def test_cases_only_dispatches_to_variant(self, monkeypatch, tmp_path):
        sentinel = StageStamp(
            stage="case_generator", started_at="t", finished_at="t",
            duration_sec=0.0, status="ok",
        )
        calls = []
        monkeypatch.setattr(
            run_pipeline, "_run_case_generator_cases_only",
            lambda config, args: calls.append(config) or sentinel,
        )
        config = _stub_config(tmp_path, scenario="cases_only")
        result = run_pipeline._run_case_generator(config, _stub_args())
        assert result is sentinel
        assert calls and calls[0] is config

    def test_source_driven_path_untouched(self, monkeypatch, tmp_path):
        """Without cases_only, case_generator runs the source-driven
        generation path (marker error from generate_cases), never the
        DB-Library variant."""
        def _forbidden(config, args):
            raise AssertionError("cases_only variant must not be dispatched")
        monkeypatch.setattr(
            run_pipeline, "_run_case_generator_cases_only", _forbidden,
        )
        from semantic_harness._60_generator import case_generator_v2 as cg

        def _marker(*a, **k):
            raise RuntimeError("SOURCE_PATH_MARKER")
        monkeypatch.setattr(cg, "generate_cases", _marker)
        config = _stub_config(tmp_path, scenario="source_driven")
        with pytest.raises(RuntimeError, match="SOURCE_PATH_MARKER"):
            run_pipeline._run_case_generator(config, _stub_args())

    def test_cases_only_variant_writes_generated_cases(self, monkeypatch, tmp_path):
        """Offline end-to-end: Library rows → generated_cases_v2.json with
        the same envelope as the source-driven writer (save_cases)."""
        rows = [_tsc_row("1001", "Login Flow", "LoginPage")]
        monkeypatch.setattr(
            coi, "load_library_cases",
            lambda api_base="", project_name="": rows,
        )
        monkeypatch.delenv("HARNESS_PROJECT_ID", raising=False)
        config = _stub_config(tmp_path, scenario="cases_only")
        stamp = run_pipeline._run_case_generator_cases_only(config, _stub_args())
        assert stamp.status == "ok"
        cases_path = config.output_dir / "generated_cases_v2.json"
        assert cases_path.exists()
        doc = json.loads(cases_path.read_text(encoding="utf-8"))
        assert doc["case_count"] == 1
        assert len(doc["cases"]) == 1
        c = doc["cases"][0]
        assert c["case_name"] == "Login Flow"
        assert c["project"] == PROJECT  # injected by save_cases
        assert c["steps"][0]["action"] == "Click 'Login' button"
        # intent_hint safety net injected a hint per step (save_cases pass)
        assert c["steps"][0]["intent_hint"]["action"] == "click"

    def test_cases_only_raises_when_no_cases(self, monkeypatch, tmp_path):
        monkeypatch.setattr(
            coi, "load_library_cases",
            lambda api_base="", project_name="": [],
        )
        config = _stub_config(tmp_path, scenario="cases_only")
        with pytest.raises(StageError, match="No Library cases loaded"):
            run_pipeline._run_case_generator_cases_only(config, _stub_args())


# ── E4: case_ontology_inferrer ──────────────────────────────────────────────

class TestCaseOntologyInferrer:

    def _rows(self):
        return [
            _tsc_row("1001", "Login Flow", "LoginPage"),
            {
                "Id": "1002", "TestName": "Assign User",
                "Module": "AccountPage",
                "TestStepComplete": "",
                "TestCaseDetail": (
                    "1.Create 'User' in navigator\n"
                    "2.Assign 'User' to 'Account'\n"
                    "3.Click 'Account' header menu\n"
                ),
            },
        ]

    def test_rule_based_ontology_valid_no_network(self):
        """Rule-based fallback path (no LLM, no network) produces a valid
        ontology dict with the canonical schema vocabulary keys."""
        ontology = coi.infer_ontology_from_cases(self._rows(), llm_client=None)
        assert ontology["extraction_path"] == "rule_based"
        assert isinstance(ontology["entities"], list) and ontology["entities"]
        names = {e["name"] for e in ontology["entities"]}
        assert "Login" in names and "Account" in names
        # core_flows: verb+object
        flow_names = {f["name"] for f in ontology["core_flows"]}
        assert any(f.lower().startswith("create ") for f in flow_names)
        for flow in ontology["core_flows"]:
            assert flow["priority"] == "P3"
            assert flow["entity"]
        # cross_object_flows: multi-entity co-occurrence (User + Account)
        pairs = {(c["parent_entity"], c["child_entity"])
                 for c in ontology["cross_object_flows"]}
        assert ("Account", "User") in pairs

    def test_llm_path_with_fake_client(self):
        llm_payload = json.dumps({
            "entities": [{"name": "Multiplier", "pages": ["ConfigPage"]}],
            "core_flows": [{"name": "Edit Multiplier", "pages": ["ConfigPage"],
                            "entity": "Multiplier", "action": "fill"}],
            "cross_object_flows": [],
        })

        class FakeLLM:
            def is_configured(self):
                return True

            def __call__(self, prompt, context=""):
                return llm_payload

        ontology = coi.infer_ontology_from_cases(self._rows(), llm_client=FakeLLM())
        assert ontology["extraction_path"] == "llm"
        assert ontology["entities"][0]["name"] == "Multiplier"

    def test_llm_failure_degrades_to_rule_based(self):
        class BrokenLLM:
            def is_configured(self):
                return True

            def __call__(self, prompt, context=""):
                return "not json at all {{"

        ontology = coi.infer_ontology_from_cases(self._rows(), llm_client=BrokenLLM())
        assert ontology["extraction_path"] == "rule_based"
        assert ontology["entities"]

    def test_run_inference_writes_file_with_source_and_run_guid(
        self, monkeypatch, tmp_path,
    ):
        monkeypatch.setenv("HARNESS_RUN_GUID", "run-abc-123")
        monkeypatch.delenv("HARNESS_PROJECT_ID", raising=False)

        class NotConfiguredLLM:
            def is_configured(self):
                return False

        monkeypatch.setattr(
            "semantic_harness._00_common.llm_client.AzureOpenAIClient",
            NotConfiguredLLM,
        )
        config = _stub_config(tmp_path, scenario="cases_only")
        ontology = coi.run_case_ontology_inference(config, _stub_args())
        assert ontology["source"] == coi.SOURCE_TAG
        assert ontology["run_guid"] == "run-abc-123"
        out_path = config.output_dir / "inferred_ontology.json"
        assert out_path.exists()
        doc = json.loads(out_path.read_text(encoding="utf-8"))
        assert doc["source"] == coi.SOURCE_TAG

    def test_load_fresh_reuses_same_run_guid(self, monkeypatch, tmp_path):
        monkeypatch.setenv("HARNESS_RUN_GUID", "run-abc-123")
        config = _stub_config(tmp_path, scenario="cases_only")
        config.output_dir.mkdir(parents=True)
        (config.output_dir / "inferred_ontology.json").write_text(
            json.dumps({"source": coi.SOURCE_TAG, "run_guid": "run-abc-123",
                        "entities": [{"name": "Fresh"}]}),
            encoding="utf-8",
        )
        doc = coi.load_fresh_inferred_ontology(config.output_dir)
        assert doc is not None
        assert doc["entities"][0]["name"] == "Fresh"

    def test_load_fresh_regenerates_on_different_run_guid(self, monkeypatch, tmp_path):
        monkeypatch.setenv("HARNESS_RUN_GUID", "run-xyz-789")
        config = _stub_config(tmp_path, scenario="cases_only")
        config.output_dir.mkdir(parents=True)
        (config.output_dir / "inferred_ontology.json").write_text(
            json.dumps({"source": coi.SOURCE_TAG, "run_guid": "run-old-000"}),
            encoding="utf-8",
        )
        assert coi.load_fresh_inferred_ontology(config.output_dir) is None

    def test_build_intent_hints_nested_shape(self):
        ontology = {
            "entities": [{"name": "Login", "pages": ["LoginPage"]}],
            "core_flows": [
                {"name": "Fill User Name", "pages": ["LoginPage"],
                 "priority": "P3", "entity": "User Name", "action": "fill"},
                {"name": "Click Login", "pages": ["LoginPage"],
                 "priority": "P3", "entity": "Login", "action": "click"},
            ],
            "cross_object_flows": [],
        }
        hints = coi.build_intent_hints_from_ontology(ontology)
        # Nested per-page dict: page → list of intent entries
        assert set(hints.keys()) == {"LoginPage"}
        actions = [e["action"] for e in hints["LoginPage"]]
        # Ordering mirrors intent_extractor.extract_intents' actual sort
        # (pure ACTION_VOCABULARY index — intent_extractor.py:786-791):
        # click(0) < fill(1) < navigate(3).
        assert actions == ["click", "fill", "navigate"]
        for entry in hints["LoginPage"]:
            assert entry["page"] == "LoginPage"
            assert entry["id"]
            assert entry["target"]["label"]
            assert entry["target"]["semantic_locator"]["label"]
            # selector/DNA fields stay omitted in cases-only mode
            assert "selector" not in entry["target"]
            assert "dna_id" not in entry
            assert entry["source"] == coi.SOURCE_TAG


# ── Backend auth realm split (Phase E fix, 2026-09-21) ──────────────────────

class TestBackendAuthRealmSplit:
    """_get_backend_auth_headers: platform creds preferred for /User/Login.

    HARNESS_PLATFORM_LOGIN_USER/PASSWORD (YiSha platform realm, injected by
    HarnessBLL) must take precedence over the legacy shared
    HARNESS_LOGIN_USER/PASSWORD (SUT app login, e.g. Flow TMS account).
    """

    API_BASE = "http://unit-test-backend"

    @pytest.fixture(autouse=True)
    def _reset_token_cache(self):
        from semantic_harness._65_dryrun import batch_standardizer as bs
        bs._API_TOKEN_CACHE.clear()
        yield
        bs._API_TOKEN_CACHE.clear()

    @staticmethod
    def _fake_login(monkeypatch, captured):
        from unittest.mock import MagicMock

        from semantic_harness._65_dryrun import batch_standardizer as bs

        def fake_post(url, *args, **kwargs):
            captured.append((url, kwargs.get("params") or {}))
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {
                "Tag": 1, "Data": {"ApiToken": "tok-unit-123"},
            }
            return resp

        monkeypatch.setattr(bs.requests, "post", fake_post)

    def test_platform_creds_preferred(self, monkeypatch):
        monkeypatch.setenv("HARNESS_PLATFORM_LOGIN_USER", "admin")
        monkeypatch.setenv("HARNESS_PLATFORM_LOGIN_PASSWORD", "123456")
        monkeypatch.setenv("HARNESS_LOGIN_USER", "tong.chen@centific.com")
        monkeypatch.setenv("HARNESS_LOGIN_PASSWORD", "@WSX3edc")
        captured: list = []
        self._fake_login(monkeypatch, captured)

        from semantic_harness._65_dryrun.batch_standardizer import (
            _get_backend_auth_headers,
        )

        headers = _get_backend_auth_headers(self.API_BASE)
        assert headers == {"Authorization": "Bearer tok-unit-123"}
        assert captured[0][1]["userName"] == "admin"
        assert captured[0][1]["password"] == "123456"

    def test_fallback_to_legacy_shared_creds(self, monkeypatch):
        monkeypatch.delenv("HARNESS_PLATFORM_LOGIN_USER", raising=False)
        monkeypatch.delenv("HARNESS_PLATFORM_LOGIN_PASSWORD", raising=False)
        monkeypatch.setenv("HARNESS_LOGIN_USER", "legacy-user")
        monkeypatch.setenv("HARNESS_LOGIN_PASSWORD", "legacy-pass")
        captured: list = []
        self._fake_login(monkeypatch, captured)

        from semantic_harness._65_dryrun.batch_standardizer import (
            _get_backend_auth_headers,
        )

        headers = _get_backend_auth_headers(self.API_BASE)
        assert headers == {"Authorization": "Bearer tok-unit-123"}
        assert captured[0][1]["userName"] == "legacy-user"

    def test_no_creds_returns_empty_headers(self, monkeypatch):
        for var in (
            "HARNESS_PLATFORM_LOGIN_USER", "HARNESS_PLATFORM_LOGIN_PASSWORD",
            "HARNESS_LOGIN_USER", "HARNESS_LOGIN_PASSWORD", "HARNESS_LOGIN_PASS",
        ):
            monkeypatch.delenv(var, raising=False)

        from semantic_harness._65_dryrun.batch_standardizer import (
            _get_backend_auth_headers,
        )

        assert _get_backend_auth_headers(self.API_BASE) == {}

    def test_token_cached_per_api_base(self, monkeypatch):
        monkeypatch.setenv("HARNESS_PLATFORM_LOGIN_USER", "admin")
        monkeypatch.setenv("HARNESS_PLATFORM_LOGIN_PASSWORD", "123456")
        captured: list = []
        self._fake_login(monkeypatch, captured)

        from semantic_harness._65_dryrun.batch_standardizer import (
            _get_backend_auth_headers,
        )

        _get_backend_auth_headers(self.API_BASE)
        _get_backend_auth_headers(self.API_BASE)
        # Only ONE login POST — second call hits the token cache.
        assert len(captured) == 1


# ── E5.3 fix: validation gate cases_only downgrade ──────────────────────────

class TestValidationCasesOnlyDowngrade:
    """Cases-only semantic audit must not BLOCK on systematic noise.

    Root cause of run 02b17bbc9050 (314/318 BLOCKING): checks 1/7/11 extract
    the action verb from the RAW step text (human-authored Chinese in
    cases-only mode) and check 13 requires the routing coverage matrix —
    both impossible against cases-only data. With a non-empty
    intent_hint.action (a real execution contract), these checks downgrade
    to warnings; steps WITHOUT an intent_hint action still block.
    """

    CASE = {
        "case_name": "Open AI Agent Localization",
        "page_name": "AI Agent Localization",
        "template_type": "page",
        "steps": [
            {
                "step_no": 1,
                "action": "点击导航栏中的 ‘AI Agent Localization’",
                "expectation": "",
                "intent_hint": {
                    "context": "menu", "action": "navigate",
                    "target_type": "menu_item", "label": "导航栏",
                    "value": "AI Agent Localization",
                },
            },
        ],
    }

    INTENT_HINTS = {
        "AI Agent Localization": [
            {
                "action": "navigate", "label": "导航栏",
                "target": {"type": "menu_item", "value": "AI Agent Localization"},
            },
        ],
    }

    @pytest.fixture(autouse=True)
    def _routing_skipped(self):
        """Simulate the pipeline's cases_only routing bypass."""
        from semantic_harness._99_audit import case_semantic_auditor as csa
        csa._set_routing_matrix({}, skipped=True)
        yield
        csa._set_routing_matrix({}, skipped=False)

    def _audit(self, cases_only: bool):
        from semantic_harness._99_audit.case_semantic_auditor import audit_case

        return audit_case(
            dict(self.CASE), dict(self.INTENT_HINTS), [],  # empty route_inventory
            cases_only=cases_only,
        )

    def test_cases_only_verb_checks_downgraded(self):
        audit = self._audit(cases_only=True)
        step = audit.step_audits[0]
        for code in ("1_verb_matches_intent", "7_step_matches_template",
                     "11_action_text_unambiguous", "13_routing_coverage"):
            assert step.checks[code] is True, f"{code} should be downgraded to pass"
        warnings_text = " | ".join(step.warnings)
        assert "[CASES_ONLY WARNING]" in warnings_text
        # No blocking failures — the case passes the gate.
        assert audit.passed, audit.failures

    def test_source_driven_still_blocks(self):
        """Without cases_only the same Chinese step still fails check 1/7/11 —
        the source-driven path is untouched."""
        audit = self._audit(cases_only=False)
        step = audit.step_audits[0]
        assert step.checks["1_verb_matches_intent"] is False
        assert step.checks["7_step_matches_template"] is False
        assert step.checks["11_action_text_unambiguous"] is False
        assert not audit.passed

    def test_missing_intent_hint_action_still_blocks(self):
        """No intent_hint.action → no executable contract → real failure."""
        case = dict(self.CASE)
        case["steps"] = [dict(self.CASE["steps"][0], intent_hint={"context": "menu"})]
        from semantic_harness._99_audit.case_semantic_auditor import audit_case

        audit = audit_case(case, dict(self.INTENT_HINTS), [], cases_only=True)
        step = audit.step_audits[0]
        assert step.checks["1_verb_matches_intent"] is False
        assert not audit.passed


# ── E5.3 fix #2 (breakpoint #8): validation skips semantic-layer gates ──────

class TestValidationCasesOnlySkipsSemanticGates:
    """Cases-only validation must not require the source-derived semantic layer.

    Breakpoint #8 (rerun_validation_full.log): after the audit-gate downgrade
    fixed 318/318, Stage 6b convergence_audit raised
    ``StageError: element_registry.json not found`` — cases-only builds never
    produce element_registry.json (no FE source to scan). convergence_audit +
    dry_run_engine both need the semantic layer, so in cases_only mode they
    are SKIPPED with a funnel pass-through; the BLOCKING case_semantic_audit
    gate still runs.
    """

    @pytest.fixture(autouse=True)
    def _reset_routing_matrix(self):
        """Isolate the auditor's module-level state mutated by _run_validation.

        run_pipeline._run_validation populates the auditor's
        _RUNTIME_LABELS_CACHE and sets _CENSUS_SKIPPED (cases-only has no
        census). Without restore, the WARNING-downgrade leaks into later
        test files — test_dry_run_label_fix Check 2/10 blocking guards
        (alphabetically after this file) silently flip blocking failures
        to warnings.
        """
        from semantic_harness._99_audit import case_semantic_auditor as csa
        csa._set_routing_matrix({}, skipped=False)
        yield
        csa._set_routing_matrix({}, skipped=False)
        csa._set_census_skipped(False)
        csa._RUNTIME_LABELS_CACHE.clear()

    @staticmethod
    def _write_inputs(output_dir: Path, cases: list) -> None:
        """Write the inputs _run_validation reads — WITHOUT element_registry.json."""
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "generated_cases_v2.json").write_text(
            json.dumps({"cases": cases}, ensure_ascii=False), encoding="utf-8"
        )
        bundle = output_dir / "semantic_layer_bundle"
        bundle.mkdir(parents=True, exist_ok=True)
        (bundle / "intent_hints.json").write_text("{}", encoding="utf-8")
        (output_dir / "static_probe_results.json").write_text(
            json.dumps({"frontend": {"route_inventory": []}}), encoding="utf-8"
        )

    @staticmethod
    def _audit_mock(name: str) -> SimpleNamespace:
        return SimpleNamespace(
            case_name=name, passed=True,
            step_audits=[SimpleNamespace(step_no=1, passed=True, failures=[])],
        )

    @staticmethod
    def _config(tmp_path: Path, scenario: str) -> SimpleNamespace:
        return SimpleNamespace(
            project_name=PROJECT, project_id=1, scenario=scenario,
            output_dir=tmp_path,
        )

    @staticmethod
    def _args() -> argparse.Namespace:
        return argparse.Namespace(api_base="", dry_run=False)

    def test_cases_only_skips_convergence_and_dry_run(self, tmp_path, caplog):
        """cases_only + NO element_registry.json → stage OK, gates skipped."""
        cases = [{
            "case_name": "case-co", "page_name": "Home",
            "steps": [{
                "step_no": 1, "action": "点击导航栏中的 ‘Home’",
                "intent_hint": {"context": "menu", "action": "navigate"},
            }],
        }]
        self._write_inputs(tmp_path, cases)
        with patch(
            "semantic_harness._99_audit.case_semantic_auditor.audit_cases",
            return_value=[self._audit_mock("case-co")],
        ), patch(
            "semantic_harness._99_audit.case_semantic_auditor.save_audit_report",
        ), patch(
            "semantic_harness._70_audit.convergence_audit.audit_cases",
        ) as mock_conv, patch(
            "semantic_harness._65_dryrun.dry_run_engine.dry_run_cases",
        ) as mock_dry, patch(
            "semantic_harness._65_dryrun.dry_run_engine.save_dry_run_report",
        ):
            with caplog.at_level(logging.INFO):
                stamp = _run_validation(self._config(tmp_path, "cases_only"),
                                        self._args())

        assert stamp.status == "ok"
        mock_conv.assert_not_called()
        mock_dry.assert_not_called()
        assert "convergence_audit SKIPPED" in caplog.text
        assert "dry_run_engine SKIPPED" in caplog.text
        assert not (tmp_path / "dry_run_report.json").exists()

    def test_cases_only_skips_quality_gate(self, tmp_path, caplog):
        """Breakpoint #9: the structural quality gate (English verb prefixes +
        source route_inventory) must NOT run against human-authored DB cases —
        it rejected 314/314 and starved precheck in rerun_validation_bp8.log."""
        cases = [{
            "case_name": "case-co", "page_name": "Home",
            "steps": [{
                "step_no": i, "action": f"点击导航栏中的 ‘Home’-{i}",
                "intent_hint": {"context": "menu", "action": "navigate"},
            } for i in range(1, 5)],
        }]
        self._write_inputs(tmp_path, cases)
        with patch(
            "semantic_harness._99_audit.case_semantic_auditor.audit_cases",
            return_value=[self._audit_mock("case-co")],
        ), patch(
            "semantic_harness._99_audit.case_semantic_auditor.save_audit_report",
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._validate_cases_quality",
        ) as mock_qg:
            with caplog.at_level(logging.INFO):
                stamp = _run_validation(self._config(tmp_path, "cases_only"),
                                        self._args())

        assert stamp.status == "ok"
        mock_qg.assert_not_called()
        assert "case_quality_gate SKIPPED" in caplog.text
        assert not (tmp_path / "rejected_cases.json").exists()

    def test_source_driven_still_requires_element_registry(self, tmp_path):
        """Regression guard: source-driven without element_registry.json still
        raises StageError — the gate must stay for the source path."""
        cases = [{"case_name": "case-sd", "page_name": "Home", "steps": []}]
        self._write_inputs(tmp_path, cases)
        with patch(
            "semantic_harness._99_audit.case_semantic_auditor.audit_cases",
            return_value=[self._audit_mock("case-sd")],
        ), patch(
            "semantic_harness._99_audit.case_semantic_auditor.save_audit_report",
        ), patch(
            "semantic_harness._99_audit.routing_coverage_auditor.audit_routing_coverage",
            return_value={"gaps": [], "matrix": {}},
        ):
            with pytest.raises(StageError, match="element_registry.json not found"):
                _run_validation(self._config(tmp_path, "source_driven"),
                                self._args())
