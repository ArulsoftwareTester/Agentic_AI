"""Task 4 (spec adapt-appium-to-harness) — mobile standardize prompt selection,
App-case IntentHint structure contract, and resolver app:// anchor adaptation.

Covers:
  1. Prompt platform selection: app cases load the Mobile variant
     (01-StandardizeTestSteps-Mobile-System.txt), web cases keep the
     canonical prompt byte-identically, missing Mobile variant fails loudly.
  2. Source-driven batch partitioning: mixed web/app case batches are
     standardized per platform group via is_app_case, with
     (case_id, step_no)-aligned hint injection.
  3. Resolver mobile branch (G3): app navigation hints get app:// anchors,
     the Web menu catalog is never consulted, web behavior is untouched.
  4. IntentHint structure contract: mobile hint actions map onto the
     Appium executor's 12-action table, target.value is a
     {"strategy", "value"} dict, and sample hints validate against
     intent_models.py (schema zero-change proof).

Run:
    pytest tests/semantic_harness/test_standardize_mobile_prompt.py -v
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import semantic_harness._65_dryrun.batch_standardizer as bs_module  # noqa: E402
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    reset_rate_limiter,
)
from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    BatchStandardizer,
    _INLINE_STANDARDIZE_PROMPT_FALLBACK,
    _load_raw_standardize_prompt,
    _load_standardize_prompt,
    _normalize_prompt_platform,
    _standardize_prompt_candidates,
    batch_standardize_cases,
)
from semantic_harness._65_dryrun.standardize_cache import (  # noqa: E402
    reset_standardize_cache,
)
from semantic_harness._55_semantic_layer import intent_resolver  # noqa: E402
from semantic_harness._55_semantic_layer.intent_resolver import (  # noqa: E402
    resolve_intent_hint,
)

MOBILE_PROMPT_FILENAME = "01-StandardizeTestSteps-Mobile-System.txt"
MOBILE_PROMPT_PATH = (
    _REPO_ROOT / "config" / "prompts" / MOBILE_PROMPT_FILENAME
)


@pytest.fixture(autouse=True)
def _isolated_standardize_state(monkeypatch):
    """Fresh prompt cache + rate limiter + standardize cache per test."""
    monkeypatch.setattr(bs_module, "_STANDARDIZE_PROMPT_CACHE", {})
    reset_rate_limiter()
    reset_standardize_cache()
    yield
    reset_rate_limiter()
    reset_standardize_cache()


# ─────────────────────────────────────────────────────────────────────────────
# 1. Prompt platform selection
# ─────────────────────────────────────────────────────────────────────────────


class TestPromptPlatformSelection:
    def test_normalize_platform(self):
        assert _normalize_prompt_platform("app") == "mobile"
        assert _normalize_prompt_platform("mobile") == "mobile"
        assert _normalize_prompt_platform("MOBILE") == "mobile"
        assert _normalize_prompt_platform("web") == "web"
        assert _normalize_prompt_platform("") == "web"
        assert _normalize_prompt_platform(None) == "web"
        assert _normalize_prompt_platform("garbage") == "web"

    def test_mobile_variant_ships_in_repo_and_loads(self):
        """The Mobile variant file exists in-repo and loads via 'app'/'mobile'."""
        assert MOBILE_PROMPT_PATH.is_file(), (
            f"Mobile standardize prompt missing: {MOBILE_PROMPT_PATH}"
        )
        prompt = _load_raw_standardize_prompt("app")
        assert "Appium" in prompt
        # Appium locator semantics present (design doc Decision 3 contract).
        assert "accessibility_id" in prompt
        assert "android_uiautomator" in prompt
        assert "ios_predicate" in prompt
        # Knowledge injection placeholder kept intact (raw loader contract).
        assert "{{#context#}}" in prompt
        # "mobile" is an accepted alias for the same file.
        assert _load_raw_standardize_prompt("mobile") == prompt
        # Cached: second call returns the identical object.
        assert _load_raw_standardize_prompt("app") is prompt

    def test_web_default_matches_explicit_web(self):
        """Regression anchor: default call == explicit "web" call."""
        assert _load_raw_standardize_prompt() == (
            _load_raw_standardize_prompt("web")
        )

    def test_web_missing_file_falls_back_to_inline(self):
        """Web behavior preserved byte-for-byte: missing file → inline fallback."""
        monkey_candidates = [Path("Z:/definitely/not/here/prompt.txt")]
        original = bs_module._standardize_prompt_candidates
        monkeypatch_candidates = lambda key: monkey_candidates  # noqa: E731
        bs_module._standardize_prompt_candidates = monkeypatch_candidates
        try:
            assert _load_raw_standardize_prompt("web") == (
                _INLINE_STANDARDIZE_PROMPT_FALLBACK
            )
            assert _load_raw_standardize_prompt() == (
                _INLINE_STANDARDIZE_PROMPT_FALLBACK
            )
        finally:
            bs_module._standardize_prompt_candidates = original

    def test_mobile_missing_file_fails_loudly(self):
        """Design doc Decision 3: missing Mobile variant NEVER falls back to
        the Web prompt — it raises."""
        original = bs_module._standardize_prompt_candidates
        bs_module._standardize_prompt_candidates = (
            lambda key: [Path("Z:/definitely/not/here/prompt.txt")]
        )
        try:
            with pytest.raises(RuntimeError, match=MOBILE_PROMPT_FILENAME):
                _load_raw_standardize_prompt("mobile")
        finally:
            bs_module._standardize_prompt_candidates = original

    def test_mobile_candidates_keep_historical_order_plus_repo_path(self):
        web_candidates = _standardize_prompt_candidates("web")
        mobile_candidates = _standardize_prompt_candidates("mobile")
        # Historical 4-level order preserved for web (same count, same dirs).
        assert len(web_candidates) == 4
        assert all(p.name == "01-StandardizeTestSteps-System.txt"
                   for p in web_candidates)
        # Mobile mirrors the order with the variant filename + the in-repo
        # CMP config/prompts path inserted at position 2.
        assert all(p.name == MOBILE_PROMPT_FILENAME for p in mobile_candidates)
        assert len(mobile_candidates) == 5
        assert mobile_candidates[1] == MOBILE_PROMPT_PATH
        # Same directory sequence as web apart from the inserted repo path.
        assert [p.parent for p in mobile_candidates[:1]] == (
            [p.parent for p in web_candidates[:1]]
        )
        assert [p.parent for p in mobile_candidates[2:]] == (
            [p.parent for p in web_candidates[1:]]
        )

    def test_load_standardize_prompt_platform_passthrough(self):
        """_load_standardize_prompt forwards the platform to the raw loader."""
        mobile_full = _load_standardize_prompt(platform="mobile")
        assert "Appium" in mobile_full
        # project="" → {{#context#}} replaced with empty string.
        assert "{{#context#}}" not in mobile_full
        web_full = _load_standardize_prompt(platform="web")
        assert web_full == _load_standardize_prompt()  # default == web


class FakeLLMClient:
    """Fake LLM client mirroring AzureOpenAIClient's call surface."""

    def __init__(self, responses=None, *, configured=True):
        self._configured = configured
        self._call_log = []
        self.endpoint = "https://fake.test"
        self.deployment = "fake-deployment"
        self.api_key = "fake-key" if configured else ""
        self._responses = [] if responses is None else list(responses)

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self._call_log.append({"prompt": prompt, "context": context})
        if self._responses:
            return self._responses.pop(0)
        return ""

    @property
    def call_log(self):
        return list(self._call_log)


def _hint(label, action="click"):
    return {
        "context": "page",
        "action": action,
        "target_type": "element",
        "label": label,
        "wait_navigation": False,
        "llm_fallback_eligible": False,
    }


class TestBatchStandardizerPlatform:
    def test_mobile_platform_builds_mobile_prompt(self):
        mobile_system = _load_standardize_prompt(platform="app")
        fake = FakeLLMClient(responses=[json.dumps([_hint("Login")])])
        std = BatchStandardizer(
            llm_client=fake, batch_size=5, platform="app",
        )
        std.standardize_steps(
            [{"case_id": 1, "step_no": 1, "action": "Click 'Login' button"}],
        )
        assert fake.call_log, "LLM must have been called"
        # The system prompt used by the LLM call is the Mobile variant.
        assert fake.call_log[0]["prompt"].startswith(mobile_system)

    def test_default_platform_builds_web_prompt(self):
        web_system = _load_standardize_prompt(platform="web")
        fake = FakeLLMClient(responses=[json.dumps([_hint("Save")])])
        std = BatchStandardizer(llm_client=fake, batch_size=5)
        std.standardize_steps(
            [{"case_id": 1, "step_no": 1, "action": "Click 'Save' button"}],
        )
        assert fake.call_log[0]["prompt"].startswith(web_system)
        # And the web system prompt is NOT the mobile variant.
        assert "Appium" not in web_system or "Appium" not in str(
            _load_raw_standardize_prompt("web")
        )

    def test_mobile_cache_never_serves_web_cached_hint(self):
        """Cross-platform cache pollution guard: a web-cached hint under the
        same action text must not be served to a mobile standardizer."""
        web_hint = _hint("WebHint")
        web_cache_hint = dict(web_hint)
        reset_standardize_cache()
        from semantic_harness._65_dryrun.standardize_cache import (
            get_standardize_cache,
        )
        get_standardize_cache().put("Click 'Login' button", web_cache_hint)

        fake = FakeLLMClient(responses=[json.dumps([_hint("AppHint")])])
        std = BatchStandardizer(
            llm_client=fake, batch_size=5, platform="mobile",
        )
        result = std.standardize_steps(
            [{"case_id": 1, "step_no": 1, "action": "Click 'Login' button"}],
        )
        # Cache miss (namespaced) → LLM called and the mobile hint returned.
        assert fake.call_log, "mobile lookup must not hit the web cache entry"
        assert result.intent_hints[(1, 1)]["label"] == "AppHint"


class TestSourceDrivenPartition:
    @pytest.fixture()
    def mixed_cases_json(self, tmp_path):
        cases = [
            {
                "case_name": "web_case",
                "platform": "web",
                "start_url": "https://app.test/suite",
                "steps": [{"step_no": 1, "action": "Click 'Save' button"}],
            },
            {
                "case_name": "app_case",
                "platform": "app",
                "start_url": "app://main",
                "steps": [{"step_no": 1, "action": "Click 'Login' button"}],
            },
            {
                # No platform field — app:// StartUrl fallback must classify
                # it as app (is_app_case two-channel judgment).
                "case_name": "app_case_no_stamp",
                "start_url": "app://orders",
                "steps": [{"step_no": 1, "action": "Click 'Orders' tab"}],
            },
        ]
        path = tmp_path / "generated_cases_v2.json"
        path.write_text(
            json.dumps({"cases": cases}, ensure_ascii=False), encoding="utf-8",
        )
        return path, cases

    def test_mixed_batch_partitions_by_platform(self, mixed_cases_json):
        path, cases = mixed_cases_json
        # Group order: mobile first, then web (groups built app → web).
        fake = FakeLLMClient(responses=[
            json.dumps([_hint("AppHint"), _hint("AppHint2")]),
            json.dumps([_hint("WebHint")]),
        ])
        result = batch_standardize_cases(
            project="proj",
            case_ids=[],
            backend_api_url="",
            cases_json_path=str(path),
            llm_client=fake,
        )

        standardized = result["standardized_cases"]
        assert result["total_steps"] == 3
        assert result["llm_call_count"] == 2  # one batch per platform group

        # Case 2 & 3 are app cases → mobile-prompt hints; case 1 → web hint.
        assert standardized[1]["steps"][0]["intent_hint"]["label"] == "AppHint"
        assert standardized[2]["steps"][0]["intent_hint"]["label"] == "AppHint2"
        assert standardized[0]["steps"][0]["intent_hint"]["label"] == "WebHint"

        # Prompt per group: the Appium variant served the app steps, the
        # canonical prompt served the web step.
        mobile_calls = [c for c in fake.call_log if "Appium" in c["prompt"]]
        web_calls = [c for c in fake.call_log if "Appium" not in c["prompt"]]
        assert len(mobile_calls) == 1 and len(web_calls) == 1
        assert "Click 'Login' button" in mobile_calls[0]["prompt"]
        assert "Click 'Orders' tab" in mobile_calls[0]["prompt"]
        assert "Click 'Save' button" in web_calls[0]["prompt"]
        assert "Click 'Login' button" not in web_calls[0]["prompt"]

    def test_web_only_batch_keeps_single_call(self, tmp_path):
        cases = [{
            "case_name": "web_case",
            "platform": "web",
            "steps": [{"step_no": 1, "action": "Click 'Save' button"}],
        }]
        path = tmp_path / "generated_cases_v2.json"
        path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
        fake = FakeLLMClient(responses=[json.dumps([_hint("WebHint")])])
        result = batch_standardize_cases(
            project="proj",
            case_ids=[],
            backend_api_url="",
            cases_json_path=str(path),
            llm_client=fake,
        )
        assert result["llm_call_count"] == 1
        assert "Appium" not in fake.call_log[0]["prompt"]
        assert (
            result["standardized_cases"][0]["steps"][0]["intent_hint"]["label"]
            == "WebHint"
        )

    def test_forced_platform_app_uses_mobile_prompt_for_all(self, tmp_path):
        cases = [{
            "case_name": "case_x",
            "steps": [{"step_no": 1, "action": "Click 'Save' button"}],
        }]
        path = tmp_path / "generated_cases_v2.json"
        path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
        fake = FakeLLMClient(responses=[json.dumps([_hint("AppHint")])])
        batch_standardize_cases(
            project="proj",
            case_ids=[],
            backend_api_url="",
            cases_json_path=str(path),
            llm_client=fake,
            platform="app",
        )
        assert "Appium" in fake.call_log[0]["prompt"]


# ─────────────────────────────────────────────────────────────────────────────
# 2. Resolver mobile branch (G3) — app:// anchors, Web catalog untouched
# ─────────────────────────────────────────────────────────────────────────────


class TestResolverMobileBranch:
    def test_app_nav_hint_promotes_deep_link_to_resolved_url(self):
        hint = {
            "action": "deep_link",
            "target": {
                "type": "element",
                "value": {"strategy": "accessibility_id", "value": "Orders"},
                "semantic_locator": {"label": "Orders", "url": "app://orders"},
            },
        }
        out = resolve_intent_hint(hint, "proj", platform="app")
        assert out["target"]["resolved_url"] == "app://orders"
        # resolved_menu_path stays empty (mobile nav semantics annotation).
        assert "resolved_menu_path" not in out["target"]

    def test_app_nav_without_url_gets_home_anchor(self):
        hint = {
            "action": "navigate",
            "target": {"type": "element", "semantic_locator": {}},
        }
        out = resolve_intent_hint(hint, "proj", platform="app")
        assert out["target"]["resolved_url"] == "app://main"

    def test_app_nav_never_consults_web_menu_catalog(self):
        """A mobile menu-shaped hint with a Web-known label must NOT get the
        Web route URL — the nav_menu_config lookup is unreachable on the
        mobile branch."""
        hint = {
            "action": "click",
            "target_type": "menu_item",
            "label": "menu",
            "value": "Test Suite",  # testing_coworker web menu → /suite
        }
        out = resolve_intent_hint(hint, "testing_coworker", platform="app")
        assert out.get("resolved_url") == "app://main"
        assert out.get("resolved_url") != "/suite"

    def test_app_non_nav_hint_untouched(self):
        hint = {
            "action": "click",
            "target": {
                "type": "element",
                "value": {"strategy": "id", "value": "com.app:id/save"},
                "semantic_locator": {"label": "Save"},
            },
        }
        out = resolve_intent_hint(hint, "proj", platform="app")
        assert "resolved_url" not in out["target"]
        assert "resolved_menu_path" not in out["target"]

    def test_app_flat_nav_hint_uses_root_url(self):
        hint = {"action": "deep_link", "url": "app://settings/profile"}
        out = resolve_intent_hint(hint, "proj", platform="mobile")
        assert out["resolved_url"] == "app://settings/profile"

    def test_app_resolved_url_is_idempotent(self):
        hint = {
            "action": "navigate",
            "target": {
                "type": "element",
                "semantic_locator": {"url": "app://other"},
                "resolved_url": "app://preexisting",
            },
        }
        out = resolve_intent_hint(hint, "proj", platform="app")
        assert out["target"]["resolved_url"] == "app://preexisting"

    def test_web_menu_hint_behavior_unchanged(self):
        """Regression anchor: platform default keeps the Web resolution path
        (label → nav_menu_config route URL + menu_path)."""
        hint = {
            "action": "click",
            "target": {
                "type": "menu_item",
                "semantic_locator": {"label": "Test Suite"},
            },
        }
        out = resolve_intent_hint(hint, "testing_coworker")
        assert out["target"].get("resolved_url") == "/suite"
        assert out["target"].get("resolved_menu_path") == "Test Suite"

    def test_web_explicit_platform_matches_default(self):
        hint = {
            "action": "click",
            "target": {
                "type": "menu_item",
                "semantic_locator": {"label": "Test Suite"},
            },
        }
        out_default = resolve_intent_hint(hint, "testing_coworker")
        out_explicit = resolve_intent_hint(
            json.loads(json.dumps(hint)), "testing_coworker", platform="web",
        )
        assert out_default == out_explicit


# ─────────────────────────────────────────────────────────────────────────────
# 3. Mobile IntentHint structure contract (schema zero-change proof)
# ─────────────────────────────────────────────────────────────────────────────

# Harness action → Appium executor action (design doc §0 mapping table).
_HARNESS_TO_APPIUM = {
    "click": "tap",
    "submit": "tap",
    "fill": "input",
    "clear": "input",
    "navigate": "deep_link",
    "verify": "find_element",
    "scroll": "scroll",
    "drag": "drag",
    "back": "back",
    "home": "home",
    "press_keycode": "press_keycode",
    "long_press": "long_press",
    "deep_link": "deep_link",
    "scroll_to_element": "scroll_to_element",
}

# appium_executor.execute_intent's 12-action chain (docstring contract).
_APPIUM_12_ACTIONS = {
    "tap", "input", "scroll", "swipe", "find_element", "back", "home",
    "press_keycode", "long_press", "drag", "deep_link", "scroll_to_element",
}

# appium_executor._STRATEGY_TO_USING keys (locator strategy whitelist).
_APPIUM_STRATEGIES = {
    "accessibility_id", "xpath", "class_name", "id", "android_uiautomator",
    "ios_predicate", "name",
}


class TestMobileHintStructureContract:
    def test_harness_mobile_actions_cover_executor_12_actions(self):
        """Every executor action reachable from harness verbs is in the mapping.

        11 of the executor's 12 actions are harness-reachable: the harness
        ActionLiteral has no 'swipe' verb (a swipe is expressed as scroll or
        drag at the standardize stage), so 'swipe' is intentionally absent
        from the mapping and from the Mobile prompt's emit vocabulary."""
        mapped = set(_HARNESS_TO_APPIUM.values())
        assert (_APPIUM_12_ACTIONS - {"swipe"}).issubset(mapped), (
            _APPIUM_12_ACTIONS - {"swipe"} - mapped
        )
        # And the Mobile prompt deliberately never asks the LLM to emit
        # 'swipe' as an action (it is not a harness verb).
        assert "swipe" not in _HARNESS_TO_APPIUM.values()

    def test_sample_app_hint_structure(self):
        """target.value is the {"strategy","value"} locator dict; text lives
        in semantic_locator.text (design doc §4 — Target.value is Any)."""
        hint = {
            "action": "click",
            "target_type": "element",
            "label": "Login",
            "target": {
                "type": "element",
                "value": {"strategy": "accessibility_id", "value": "Login"},
                "semantic_locator": {"label": "Login"},
            },
            "llm_fallback_eligible": False,
        }
        target = hint["target"]
        assert target["type"] == "element"
        locator = target["value"]
        assert isinstance(locator, dict)
        assert set(locator) == {"strategy", "value"}
        assert locator["strategy"] in _APPIUM_STRATEGIES
        # uiautomator2 hard constraint: strategy names lowercase.
        assert "android_uiautomator" in _APPIUM_STRATEGIES
        assert locator["strategy"] == locator["strategy"].lower()

    def test_sample_app_hints_validate_against_intent_models(self):
        """Schema zero-change proof: sample mobile hints pass
        intent_models.validate_intent_hint (no pydantic/Literal edits)."""
        spec = importlib.util.spec_from_file_location(
            "intent_models_under_test",
            _REPO_ROOT / "src" / "mcp_server" / "intent_models.py",
        )
        im = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(im)

        samples = [
            {   # tap step (click → tap at execution layer)
                "action": "click",
                "target": {
                    "type": "element",
                    "value": {"strategy": "accessibility_id",
                              "value": "Login"},
                    "semantic_locator": {"label": "Login"},
                },
            },
            {   # input step: text in semantic_locator.text
                "action": "fill",
                "target": {
                    "type": "element",
                    "value": {"strategy": "android_uiautomator",
                              "value": "new UiSelector().text(\"Username\")"},
                    "semantic_locator": {"label": "Username",
                                         "text": "user01"},
                },
            },
            {   # deep link step: url in semantic_locator.url
                "action": "deep_link",
                "target": {
                    "type": "element",
                    "value": {"strategy": "ios_predicate",
                              "value": 'label == "Orders"'},
                    "semantic_locator": {"label": "Orders",
                                         "url": "app://orders"},
                },
            },
            {   # direct-pass mobile verbs
                "action": "back",
            },
            {"action": "long_press", "target": {"type": "element"}},
            {"action": "scroll_to_element", "target": {"type": "element"}},
        ]
        for sample in samples:
            validated = im.validate_intent_hint(sample)
            # Locator dict survives normalization untouched (Any passthrough).
            if sample.get("target") and "value" in sample["target"]:
                assert validated.target.value == sample["target"]["value"]
                assert validated.target.value["strategy"] in _APPIUM_STRATEGIES

    def test_mobile_prompt_actions_subset_of_executor_mapping(self):
        """Every action named in the Mobile prompt's vocabulary table maps
        into the executor's 12-action table."""
        content = MOBILE_PROMPT_PATH.read_text(encoding="utf-8")
        for harness_action, appium_action in _HARNESS_TO_APPIUM.items():
            assert harness_action in content, (
                f"Mobile prompt must document harness action '{harness_action}'"
            )
        for executor_action in _APPIUM_12_ACTIONS:
            assert executor_action in content, (
                f"Mobile prompt must reference executor action "
                f"'{executor_action}'"
            )
