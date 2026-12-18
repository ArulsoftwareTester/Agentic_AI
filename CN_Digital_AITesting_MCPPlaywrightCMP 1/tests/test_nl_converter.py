"""Unit tests for NLConverter (Interactive Case Recorder Phase 2 — Task 6).

Covers the spec-required scenarios:
    - 3 种事件 (click / input / change) conversion via rule engine
    - LLM 失败 fallback (timeout / exception / unparseable output → rule engine)
    - Label priority resolution (aria_label > label_for > placeholder > parent_text > text)
    - Output schema: {step_no, action, expectation, parameter} (no source field — v3.0)
    - Batch conversion preserves order and assigns step_no sequentially
    - Empty input handling
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.playwright_server.recorder.nl_converter import (
    NLConverter,
    _build_llm_messages,
    _parse_llm_response,
    _resolve_label,
    _rule_convert,
    _rule_convert_single,
    _truncate,
    convert_features,
)


# ─── Test fixtures ─────────────────────────────────────────────────────────


def _click_features(**overrides) -> dict:
    """Build click-event features (defaults to a button click)."""
    base = {
        "event": "click",
        "tag": "button",
        "type": "",
        "class": "btn-primary",
        "text": "Submit",
        "aria_label": "",
        "role": "",
        "placeholder": "",
        "id": "",
        "name": "",
        "value": "",
        "label_for": "",
        "label_aria_labelledby": "",
        # P-Fix-LabelFallback: new label sources
        "title_attr": "",
        "data_tooltip": "",
        "icon_label": "",
        "parent_text": "",
    }
    base.update(overrides)
    return base


def _input_features(**overrides) -> dict:
    """Build input-event features."""
    base = {
        "event": "input",
        "tag": "input",
        "type": "text",
        "class": "",
        "text": "",
        "aria_label": "",
        "role": "",
        "placeholder": "Enter username",
        "id": "username",
        "name": "username",
        "value": "testuser",
        "label_for": "Username",
        "label_aria_labelledby": "",
        # P-Fix-LabelFallback: new label sources
        "title_attr": "",
        "data_tooltip": "",
        "icon_label": "",
        "parent_text": "",
    }
    base.update(overrides)
    return base


def _change_features(**overrides) -> dict:
    """Build change-event features."""
    base = {
        "event": "change",
        "tag": "select",
        "type": "",
        "class": "",
        "text": "",
        "aria_label": "",
        "role": "",
        "placeholder": "",
        "id": "country",
        "name": "country",
        "value": "US",
        "label_for": "Country",
        "label_aria_labelledby": "",
        # P-Fix-LabelFallback: new label sources
        "title_attr": "",
        "data_tooltip": "",
        "icon_label": "",
        "parent_text": "",
    }
    base.update(overrides)
    return base


# ─── Tests: _resolve_label priority chain ──────────────────────────────────


class TestResolveLabel:
    """Label priority: aria_label > label_for > label_aria_labelledby > placeholder > parent_text > text."""

    def test_aria_label_wins_over_all(self):
        """aria_label takes priority over all other sources."""
        f = _click_features(aria_label="Aria", label_for="For", placeholder="PH", text="Text")
        assert _resolve_label(f) == "Aria"

    def test_label_for_wins_over_placeholder(self):
        """label_for > placeholder."""
        f = _click_features(aria_label="", label_for="ForLabel", placeholder="PH", text="Text")
        assert _resolve_label(f) == "ForLabel"

    def test_label_aria_labelledby_wins_over_placeholder(self):
        """label_aria_labelledby > placeholder."""
        f = _click_features(
            aria_label="",
            label_for="",
            label_aria_labelledby="LabelledBy",
            placeholder="PH",
            text="Text",
        )
        assert _resolve_label(f) == "LabelledBy"

    def test_placeholder_wins_over_parent_text(self):
        """placeholder > parent_text."""
        f = _click_features(
            aria_label="",
            label_for="",
            label_aria_labelledby="",
            placeholder="Placeholder",
            parent_text="Parent",
            text="Text",
        )
        assert _resolve_label(f) == "Placeholder"

    def test_parent_text_wins_over_text(self):
        """parent_text > text."""
        f = _click_features(
            aria_label="",
            label_for="",
            label_aria_labelledby="",
            placeholder="",
            parent_text="Parent Text",
            text="Element Text",
        )
        assert _resolve_label(f) == "Parent Text"

    def test_text_used_when_nothing_else(self):
        """text is the last resort before tag fallback."""
        f = _click_features(text="Click Me")
        # All other label fields empty
        assert _resolve_label(f) == "Click Me"

    def test_falls_back_to_tag_when_all_empty(self):
        """All label fields empty → falls back to tag name."""
        f = _click_features(text="")
        # All label sources empty → tag ("button")
        assert _resolve_label(f) == "button"

    def test_whitespace_only_label_skipped(self):
        """Whitespace-only label values are skipped (not returned)."""
        f = _click_features(aria_label="   ", label_for="Real Label")
        assert _resolve_label(f) == "Real Label"

    def test_label_is_stripped(self):
        """Returned label is stripped of leading/trailing whitespace."""
        f = _click_features(aria_label="  Spaced  ")
        assert _resolve_label(f) == "Spaced"


# ─── Tests: _truncate helper ────────────────────────────────────────────────


class TestTruncate:
    """_truncate: shorten strings with ellipsis."""

    def test_short_string_unchanged(self):
        assert _truncate("hello", 120) == "hello"

    def test_long_string_truncated(self):
        s = "x" * 200
        result = _truncate(s, max_len=50)
        assert len(result) == 51  # 50 chars + ellipsis
        assert result.endswith("…")
        assert result[:50] == "x" * 50

    def test_empty_string_returns_empty(self):
        assert _truncate("", 120) == ""

    def test_none_returns_empty(self):
        assert _truncate(None, 120) == ""

    def test_strips_whitespace(self):
        assert _truncate("  hello  ", 120) == "hello"


# ─── Tests: rule engine (3 events) ─────────────────────────────────────────


class TestRuleConvertSingle:
    """_rule_convert_single: deterministic conversion for each event type."""

    def test_click_button_uses_label(self):
        """click on non-link → "Click '{label}' button"."""
        f = _click_features(aria_label="Submit")
        result = _rule_convert_single(f)
        assert result["action"] == "Click 'Submit' button"
        assert result["parameter"] == ""
        assert result["expectation"] == ""
        assert result["step_no"] == 0  # Assigned by caller (_rule_convert)

    def test_click_link_uses_text(self):
        """Spec: click on <a> → "Click '{text}' link"."""
        f = _click_features(tag="a", text="Home Page", aria_label="Some Aria")
        result = _rule_convert_single(f)
        # Link uses text, not label
        assert result["action"] == "Click 'Home Page' link"

    def test_click_link_falls_back_to_label_when_text_empty(self):
        """click on <a> with empty text → uses resolved label."""
        f = _click_features(tag="a", text="", aria_label="Home Aria")
        result = _rule_convert_single(f)
        assert result["action"] == "Click 'Home Aria' link"

    def test_input_event_uses_label_and_value(self):
        """Spec: input → "Fill '{label}' input with '{value}'"."""
        f = _input_features(label_for="Username", value="testuser")
        result = _rule_convert_single(f)
        assert result["action"] == "Fill 'Username' input with 'testuser'"
        assert result["parameter"] == "testuser"

    def test_change_event_uses_value_and_label(self):
        """Spec: change → "Select '{value}' from '{label}' dropdown"."""
        f = _change_features(label_for="Country", value="US")
        result = _rule_convert_single(f)
        assert result["action"] == "Select 'US' from 'Country' dropdown"
        assert result["parameter"] == "US"

    def test_unknown_event_falls_back_to_click(self):
        """Unknown event type → generic "Click '{label}'"."""
        f = _click_features(event="dblclick", aria_label="Item")
        result = _rule_convert_single(f)
        assert result["action"] == "Click 'Item'"

    def test_no_source_field_in_output(self):
        """Spec v3.0: output schema must NOT contain a 'source' field."""
        f = _click_features()
        result = _rule_convert_single(f)
        assert "source" not in result
        # Verify exact key set
        assert set(result.keys()) == {"step_no", "action", "expectation", "parameter"}


class TestRuleConvertBatch:
    """_rule_convert: batch conversion with sequential step_no."""

    def test_batch_assigns_sequential_step_numbers(self):
        features_list = [
            _click_features(aria_label="A"),
            _input_features(label_for="B", value="v"),
            _change_features(label_for="C", value="x"),
        ]
        result = _rule_convert(features_list)
        assert len(result) == 3
        assert [s["step_no"] for s in result] == [1, 2, 3]

    def test_batch_preserves_order(self):
        features_list = [
            _click_features(aria_label="First"),
            _click_features(aria_label="Second"),
            _click_features(aria_label="Third"),
        ]
        result = _rule_convert(features_list)
        assert "First" in result[0]["action"]
        assert "Second" in result[1]["action"]
        assert "Third" in result[2]["action"]

    def test_empty_batch_returns_empty_list(self):
        assert _rule_convert([]) == []

    def test_all_three_events_in_one_batch(self):
        """Spec: 3 events (click/input/change) all convert correctly in one batch."""
        features_list = [
            _click_features(tag="a", text="Home"),
            _input_features(label_for="Username", value="admin"),
            _change_features(label_for="Country", value="US"),
        ]
        result = _rule_convert(features_list)
        assert result[0]["action"] == "Click 'Home' link"
        assert result[1]["action"] == "Fill 'Username' input with 'admin'"
        assert result[2]["action"] == "Select 'US' from 'Country' dropdown"


# ─── Tests: LLM message construction & response parsing ────────────────────


class TestBuildLlmMessages:
    """_build_llm_messages: constructs the chat completion payload."""

    def test_messages_have_system_and_user_roles(self):
        messages = _build_llm_messages([_click_features()])
        assert len(messages) == 2
        assert messages[0]["role"] == "system"
        assert messages[1]["role"] == "user"

    def test_system_prompt_contains_label_priority(self):
        messages = _build_llm_messages([_click_features()])
        # Verify priority chain mentioned in prompt
        assert "aria_label" in messages[0]["content"]
        assert "label_for" in messages[0]["content"]
        assert "placeholder" in messages[0]["content"]

    def test_user_message_contains_count_and_features(self):
        features = [_click_features(), _input_features(value="x")]
        messages = _build_llm_messages(features)
        assert "2" in messages[1]["content"]  # count
        assert "click" in messages[1]["content"]
        assert "input" in messages[1]["content"]

    def test_user_message_strips_unnecessary_fields(self):
        """Slim features should drop noisy fields like parent_class, href (unless href matters)."""
        features = [_click_features(parent_class="should-not-appear")]
        messages = _build_llm_messages(features)
        # parent_class is not in the slim schema
        assert "parent_class" not in messages[1]["content"]


class TestParseLlmResponse:
    """_parse_llm_response: parses LLM output into TestStepItem[]."""

    def test_valid_json_returns_steps(self):
        raw = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click 'Submit' button", "expectation": "", "parameter": ""},
                {"step_no": 2, "action": "Fill 'User' input with 'admin'", "expectation": "", "parameter": "admin"},
            ]
        })
        result = _parse_llm_response(raw, expected_count=2)
        assert result is not None
        assert len(result) == 2
        assert result[0]["action"] == "Click 'Submit' button"
        assert result[1]["parameter"] == "admin"

    def test_markdown_fenced_json_parsed(self):
        """LLM often wraps JSON in ```json ... ``` fences — must be stripped."""
        raw = "```json\n{\"steps\": [{\"step_no\": 1, \"action\": \"Click 'X'\", \"expectation\": \"\", \"parameter\": \"\"}]}\n```"
        result = _parse_llm_response(raw, expected_count=1)
        assert result is not None
        assert len(result) == 1

    def test_json_embedded_in_text_parsed(self):
        """LLM may prefix/suffix the JSON with prose — extract by brace matching."""
        raw = "Here are the steps:\n{\"steps\": [{\"step_no\": 1, \"action\": \"Click 'Y'\", \"expectation\": \"\", \"parameter\": \"\"}]}\nDone."
        result = _parse_llm_response(raw, expected_count=1)
        assert result is not None
        assert len(result) == 1

    def test_empty_string_returns_none(self):
        assert _parse_llm_response("", 1) is None
        assert _parse_llm_response(None, 1) is None

    def test_invalid_json_returns_none(self):
        assert _parse_llm_response("not json at all", 1) is None

    def test_missing_steps_key_returns_none(self):
        raw = json.dumps({"actions": []})
        assert _parse_llm_response(raw, 0) is None

    def test_steps_not_a_list_returns_none(self):
        raw = json.dumps({"steps": "not a list"})
        assert _parse_llm_response(raw, 0) is None

    def test_step_missing_action_returns_none(self):
        """Each step must have a non-empty 'action' string."""
        raw = json.dumps({"steps": [{"step_no": 1, "expectation": ""}]})  # no action
        assert _parse_llm_response(raw, 1) is None

    def test_empty_steps_list_returns_none(self):
        """Empty steps array → None (caller falls back to rule engine)."""
        raw = json.dumps({"steps": []})
        assert _parse_llm_response(raw, 0) is None

    def test_step_no_reassigned_sequentially(self):
        """Even if LLM returns wrong step_no, parser reassigns 1..N."""
        raw = json.dumps({
            "steps": [
                {"step_no": 99, "action": "A", "expectation": "", "parameter": ""},
                {"step_no": 5, "action": "B", "expectation": "", "parameter": ""},
            ]
        })
        result = _parse_llm_response(raw, 2)
        assert result[0]["step_no"] == 1
        assert result[1]["step_no"] == 2

    def test_no_source_field_in_parsed_steps(self):
        """Spec v3.0: parsed steps must NOT contain 'source'."""
        raw = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click", "expectation": "", "parameter": "", "source": "recorder"},
            ]
        })
        result = _parse_llm_response(raw, 1)
        assert result is not None
        assert "source" not in result[0]
        assert set(result[0].keys()) == {"step_no", "action", "expectation", "parameter"}


# ─── Tests: NLConverter.convert (LLM with rule fallback) ──────────────────


class TestNLConverterConvert:
    """convert(): LLM-first with rule-engine fallback."""

    @pytest.mark.asyncio
    async def test_empty_input_returns_empty(self):
        converter = NLConverter()
        result = await converter.convert([])
        assert result == []

    @pytest.mark.asyncio
    async def test_no_api_key_uses_rule_engine(self):
        """Spec: LLM failure fallback — when no API key, rule engine is used."""
        converter = NLConverter(api_key="")
        features = [_click_features(aria_label="Submit")]
        result = await converter.convert(features)
        assert len(result) == 1
        # Rule engine output
        assert result[0]["action"] == "Click 'Submit' button"
        assert result[0]["step_no"] == 1

    @pytest.mark.asyncio
    async def test_llm_success_used(self):
        """When LLM returns valid output, it's used (not the rule engine)."""
        converter = NLConverter(api_key="fake-key")
        llm_output = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click 'Submit' button", "expectation": "", "parameter": ""},
            ]
        })

        with patch.object(converter, "_call_openai_sync", return_value=llm_output):
            result = await converter.convert([_click_features()])

        assert len(result) == 1
        assert result[0]["action"] == "Click 'Submit' button"

    @pytest.mark.asyncio
    async def test_llm_unparseable_output_falls_back(self):
        """Spec: LLM 失败 fallback — invalid JSON → rule engine."""
        converter = NLConverter(api_key="fake-key")

        with patch.object(converter, "_call_openai_sync", return_value="not json"):
            result = await converter.convert([_click_features(aria_label="Submit")])

        assert len(result) == 1
        # Rule engine output (not LLM)
        assert result[0]["action"] == "Click 'Submit' button"

    @pytest.mark.asyncio
    async def test_llm_exception_falls_back(self):
        """Spec: LLM 失败 fallback — exception → rule engine."""
        converter = NLConverter(api_key="fake-key")

        with patch.object(
            converter,
            "_call_openai_sync",
            side_effect=RuntimeError("network error"),
        ):
            result = await converter.convert([_input_features(label_for="User", value="v")])

        assert len(result) == 1
        assert result[0]["action"] == "Fill 'User' input with 'v'"

    @pytest.mark.asyncio
    async def test_llm_timeout_falls_back(self):
        """Spec: LLM 失败 fallback — timeout → rule engine."""
        converter = NLConverter(api_key="fake-key")
        converter.LLM_TIMEOUT_SECONDS = 0.01  # Force quick timeout

        async def slow_llm_call(messages):
            await asyncio.sleep(5)  # Much longer than timeout
            return '{"steps": []}'

        with patch.object(converter, "_call_llm", side_effect=slow_llm_call):
            result = await converter.convert([_change_features(label_for="C", value="X")])

        assert len(result) == 1
        assert result[0]["action"] == "Select 'X' from 'C' dropdown"

    @pytest.mark.asyncio
    async def test_llm_returns_none_falls_back(self):
        """When _parse_llm_response returns None, rule engine kicks in."""
        converter = NLConverter(api_key="fake-key")

        # Return empty steps → parser returns None
        with patch.object(
            converter,
            "_call_openai_sync",
            return_value='{"steps": []}',
        ):
            result = await converter.convert([_click_features(aria_label="X")])

        assert len(result) == 1
        assert result[0]["action"] == "Click 'X' button"

    @pytest.mark.asyncio
    async def test_fallback_preserves_all_three_events(self):
        """Spec: 3 events all convert correctly via fallback path."""
        converter = NLConverter(api_key="")  # Force rule engine
        features = [
            _click_features(tag="a", text="Home"),
            _input_features(label_for="User", value="admin"),
            _change_features(label_for="Country", value="US"),
        ]
        result = await converter.convert(features)
        assert len(result) == 3
        assert result[0]["action"] == "Click 'Home' link"
        assert result[1]["action"] == "Fill 'User' input with 'admin'"
        assert result[2]["action"] == "Select 'US' from 'Country' dropdown"
        assert [s["step_no"] for s in result] == [1, 2, 3]

    @pytest.mark.asyncio
    async def test_no_source_field_in_llm_path(self):
        """Spec v3.0: LLM-converted steps must not contain 'source'."""
        converter = NLConverter(api_key="fake-key")
        llm_output = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click", "expectation": "", "parameter": ""},
            ]
        })
        with patch.object(converter, "_call_openai_sync", return_value=llm_output):
            result = await converter.convert([_click_features()])
        assert all("source" not in s for s in result)

    @pytest.mark.asyncio
    async def test_no_source_field_in_fallback_path(self):
        """Spec v3.0: rule-engine steps must not contain 'source'."""
        converter = NLConverter(api_key="")
        result = await converter.convert([_click_features()])
        assert all("source" not in s for s in result)


# ─── Tests: P-Fix-OrderPreservation — LLM count mismatch rejection ────────


class TestLLMCountMismatchRejection:
    """P-Fix-OrderPreservation: when LLM returns a different number of steps
    than input features (reorder/merge/split/drop), the convert() method
    MUST reject the LLM output and fall back to the deterministic rule engine
    so that intent_hints are attached by correct index (1:1 mapping)."""

    @pytest.mark.asyncio
    async def test_llm_fewer_steps_than_features_falls_back(self):
        """LLM merged two clicks into one → reject, use rule engine (2 steps)."""
        converter = NLConverter(api_key="fake-key")
        # LLM returned only 1 step for 2 input features (merged)
        llm_output = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click 'Submit' button twice", "expectation": "", "parameter": ""},
            ]
        })
        features = [
            _click_features(aria_label="Submit"),
            _click_features(aria_label="Cancel"),
        ]
        with patch.object(converter, "_call_openai_sync", return_value=llm_output):
            result = await converter.convert(features)
        # Rule engine produces 2 steps (1:1 mapping)
        assert len(result) == 2
        assert result[0]["action"] == "Click 'Submit' button"
        assert result[1]["action"] == "Click 'Cancel' button"

    @pytest.mark.asyncio
    async def test_llm_more_steps_than_features_falls_back(self):
        """LLM split one feature into two → reject, use rule engine (1 step)."""
        converter = NLConverter(api_key="fake-key")
        llm_output = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click 'Submit' part 1", "expectation": "", "parameter": ""},
                {"step_no": 2, "action": "Click 'Submit' part 2", "expectation": "", "parameter": ""},
            ]
        })
        features = [_click_features(aria_label="Submit")]
        with patch.object(converter, "_call_openai_sync", return_value=llm_output):
            result = await converter.convert(features)
        # Rule engine produces 1 step (1:1 mapping)
        assert len(result) == 1
        assert result[0]["action"] == "Click 'Submit' button"

    @pytest.mark.asyncio
    async def test_llm_exact_count_match_is_accepted(self):
        """LLM returns exactly N steps for N features → accepted (happy path)."""
        converter = NLConverter(api_key="fake-key")
        llm_output = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click 'Submit' button", "expectation": "", "parameter": ""},
                {"step_no": 2, "action": "Fill 'User' input with 'admin'", "expectation": "", "parameter": "admin"},
            ]
        })
        features = [
            _click_features(aria_label="Submit"),
            _input_features(label_for="User", value="admin"),
        ]
        with patch.object(converter, "_call_openai_sync", return_value=llm_output):
            result = await converter.convert(features)
        # LLM output accepted
        assert len(result) == 2
        assert result[0]["action"] == "Click 'Submit' button"
        assert result[1]["action"] == "Fill 'User' input with 'admin'"
        # P-Fix-JsonString: intent_hint is serialized as JSON STRING (not dict)
        # so ASP.NET Core can deserialize it into C# string property.
        # Must json.loads() before accessing nested fields.
        hint0 = json.loads(result[0]["intent_hint"])
        hint1 = json.loads(result[1]["intent_hint"])
        assert hint0["action"] == "click"
        assert hint1["action"] == "fill"

    @pytest.mark.asyncio
    async def test_llm_count_match_but_reordered_intent_misaligned_logs_warning(self):
        """Defense-in-depth: even when count matches but LLM reordered steps
        of different verbs (e.g., swapped click/fill), the diagnostic log
        fires a WARNING. The LLM output is still returned (count matches)
        but the log surfaces the misalignment for diagnosis."""
        converter = NLConverter(api_key="fake-key")
        # LLM swapped step 1 and step 2 (Fill first, then Click) but count matches
        llm_output = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Fill 'User' input with 'admin'", "expectation": "", "parameter": "admin"},
                {"step_no": 2, "action": "Click 'Submit' button", "expectation": "", "parameter": ""},
            ]
        })
        # Features are in original order: click first, then input
        features = [
            _click_features(aria_label="Submit"),
            _input_features(label_for="User", value="admin"),
        ]
        with patch.object(converter, "_call_openai_sync", return_value=llm_output):
            with patch("src.playwright_server.recorder.nl_converter.logger") as mock_logger:
                result = await converter.convert(features)
        # LLM output accepted (count matches)
        assert len(result) == 2
        # Diagnostic warning fired for action/event mismatch
        warning_calls = [str(c) for c in mock_logger.warning.call_args_list]
        assert any("action/event mismatch" in w for w in warning_calls), \
            f"Expected action/event mismatch warning, got: {warning_calls}"

    @pytest.mark.asyncio
    async def test_intent_hint_aligned_when_count_matches_and_order_preserved(self):
        """When LLM preserves order and count matches, intent_hint.action
        matches the feature event at each position (correct alignment)."""
        converter = NLConverter(api_key="fake-key")
        llm_output = json.dumps({
            "steps": [
                {"step_no": 1, "action": "Click 'Submit' button", "expectation": "", "parameter": ""},
                {"step_no": 2, "action": "Fill 'User' input with 'admin'", "expectation": "", "parameter": "admin"},
                {"step_no": 3, "action": "Select 'US' from 'Country' dropdown", "expectation": "", "parameter": "US"},
            ]
        })
        features = [
            _click_features(aria_label="Submit"),
            _input_features(label_for="User", value="admin"),
            _change_features(label_for="Country", value="US"),
        ]
        with patch.object(converter, "_call_openai_sync", return_value=llm_output):
            result = await converter.convert(features)
        # Verify 1:1 alignment at each position
        # P-Fix-JsonString: intent_hint and record_intenthint are JSON STRINGS,
        # not dicts. Must json.loads() before accessing nested fields.
        hint0 = json.loads(result[0]["intent_hint"])
        hint1 = json.loads(result[1]["intent_hint"])
        hint2 = json.loads(result[2]["intent_hint"])
        assert hint0["action"] == "click"
        assert hint1["action"] == "fill"
        assert hint2["action"] == "select"
        # record_intenthint preserved (immutable copy, also JSON string)
        rec0 = json.loads(result[0]["record_intenthint"])
        rec1 = json.loads(result[1]["record_intenthint"])
        assert rec0["action"] == "click"
        assert rec1["action"] == "fill"


# ─── Tests: P-Fix-OrderPreservation — LLM system prompt ordering rules ────


class TestLLMSystemPromptOrderingRules:
    """Verify the LLM system prompt enforces strict 1:1 input-output ordering."""

    def test_system_prompt_requires_exact_same_order(self):
        """Prompt must explicitly forbid reordering."""
        messages = _build_llm_messages([_click_features()])
        prompt = messages[0]["content"]
        assert "EXACT same order" in prompt, \
            "Prompt must require steps in EXACT same order as input features"

    def test_system_prompt_forbids_reorder_merge_split_drop(self):
        """Prompt must forbid reorder/merge/split/drop operations."""
        messages = _build_llm_messages([_click_features()])
        prompt = messages[0]["content"]
        assert "NOT reorder, merge, split, or drop" in prompt, \
            "Prompt must forbid reorder/merge/split/drop"

    def test_system_prompt_requires_step_count_equality(self):
        """Prompt must require output step count == input feature count."""
        messages = _build_llm_messages([_click_features()])
        prompt = messages[0]["content"]
        assert "exactly N steps" in prompt or "MUST equal the number of input features" in prompt, \
            "Prompt must enforce output count == input count"

    def test_system_prompt_forbids_grouping_similar_actions(self):
        """Prompt must forbid grouping similar actions (e.g., two clicks → one)."""
        messages = _build_llm_messages([_click_features()])
        prompt = messages[0]["content"]
        assert "NOT group" in prompt or "Do NOT group" in prompt, \
            "Prompt must forbid grouping similar actions"


# ─── Tests: convert_features module-level convenience ──────────────────────


class TestConvertFeaturesModuleFunction:
    """convert_features: shared singleton wrapper."""

    @pytest.mark.asyncio
    async def test_convert_features_returns_coroutine(self):
        """convert_features() returns an awaitable coroutine."""
        coro = convert_features([_click_features()])
        assert hasattr(coro, "__await__")
        result = await coro
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_convert_features_uses_shared_converter(self):
        """Two calls reuse the same _default_converter singleton."""
        import src.playwright_server.recorder.nl_converter as mod

        # Reset singleton to ensure clean state
        mod._default_converter = None

        await convert_features([_click_features()])
        first = mod._default_converter
        assert first is not None

        await convert_features([_click_features()])
        second = mod._default_converter
        assert first is second  # Same instance reused


# ─── Tests: P-Fix-ContainerAnchorLeak + P-Fix-LabelFallback ──────────────
# Regression tests for the heading-leak bug (runGuid=a1025961) and the
# tag-name fallback bug ("Click 'button' button").


class TestContainerAnchorHeadingLeak:
    """P-Fix-ContainerAnchorLeak: parent_text must NOT leak when container_anchor is present.

    Bug: when a button is inside a shadcn Card with h3 title "QA", the JS recorder's
    parent_text captured the whole card text "QA\\n\\nQA duties surcharge...\\nEdit\\nDelete"
    → _resolve_label picked parent_text → label was 200+ chars → button-not-found.

    Fix: when container_anchor is present, _resolve_label skips parent_text and also
    defensively strips the heading text from any other source that may have leaked it.
    """

    def test_parent_text_skipped_when_container_anchor_present(self):
        """parent_text must be skipped when container_anchor is non-null."""
        f = _click_features(
            parent_text="QA\n\nQA duties surcharge...",
            container_anchor={"heading": "QA", "heading_tag": "h3", "card_selector": "div.card:has(h3:has-text(\"QA\"))"},
            text="Edit",
        )
        # parent_text is skipped, falls through to text="Edit"
        assert _resolve_label(f) == "Edit"

    def test_heading_stripped_from_text_when_anchor_present(self):
        """Even if text starts with the heading, the heading is stripped defensively.

        When text is exactly the heading and no other label source is
        available, _resolve_label now falls back to the anchor_heading
        (P-Fix-AnchorFallback) instead of the raw tag name — e.g. a
        no-label button inside a "QA" card returns "QA" rather than "button".
        """
        f = _click_features(
            container_anchor={"heading": "QA"},
            text="QA",  # text is exactly the heading → stripped to "" → fall through
            # No other source available → falls back to anchor_heading
        )
        assert _resolve_label(f) == "QA"  # anchor_heading fallback (not tag)

    def test_heading_stripped_from_icon_label_when_anchor_present(self):
        """icon_label with heading prefix is stripped, then mapped via
        _infer_icon_action (settings → Settings)."""
        f = _click_features(
            container_anchor={"heading": "QA"},
            icon_label="QA settings",  # heading prefix stripped → "settings"
            text="",
        )
        # "QA" stripped → "settings" → _infer_icon_action maps to "Settings"
        assert _resolve_label(f) == "Settings"

    def test_parent_text_used_when_no_container_anchor(self):
        """When no container_anchor, parent_text is used normally (no regression)."""
        f = _click_features(
            parent_text="Card body text",
            text="",
        )
        assert _resolve_label(f) == "Card body text"

    def test_full_card_leak_scenario_rejected(self):
        """Reproduces the exact bug scenario from runGuid=a1025961 Step3.

        Before fix: label = "QA\\n\\nQA duties surcharge applied as a multiplier on
        the line buy rate\\n\\nActive\\n\\nEdit\\n\\nDelete\\n..."
        After fix: label = "Edit" (text from button, parent_text skipped).
        """
        f = _click_features(
            parent_text="QA\n\nQA duties surcharge applied as a multiplier on the line buy rate\n\nActive\n\nEdit\n\nDelete",
            container_anchor={
                "heading": "QA",
                "heading_tag": "h3",
                "card_class": "rounded-lg border bg-card text-card-foreground shadow-sm",
                "card_selector": "div.rounded-lg.border:has(h3:has-text(\"QA\"))",
            },
            text="Edit",
        )
        label = _resolve_label(f)
        assert label == "Edit"
        # Critical regression check: label must NOT contain the heading
        assert "\n" not in label
        assert "surcharge" not in label
        assert len(label) < 30


class TestLabelFallbackExtendedSources:
    """P-Fix-LabelFallback: title_attr / data_tooltip / icon_label prevent tag fallback.

    Bug: icon-only buttons (no aria_label, no label_for, no placeholder, no text)
    fell back to tag name → "Click 'button' button".
    Fix: JS recorder now collects title_attr / data_tooltip / icon_label; Python
    _resolve_label checks them between placeholder and parent_text.
    """

    def test_title_attr_used_when_no_aria_label(self):
        """title_attr is used when aria_label/label_for/placeholder are empty."""
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="Edit Multiplier",
            text="",
        )
        assert _resolve_label(f) == "Edit Multiplier"

    def test_data_tooltip_used_when_no_title_attr(self):
        """data_tooltip is used when title_attr is empty."""
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="",
            data_tooltip="Delete row",
            text="",
        )
        assert _resolve_label(f) == "Delete row"

    def test_icon_label_used_when_no_data_tooltip(self):
        """icon_label (SVG title/aria-label) is used when data_tooltip is empty."""
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="",
            data_tooltip="",
            icon_label="Settings icon",
            text="",
        )
        assert _resolve_label(f) == "Settings icon"

    def test_aria_label_still_wins_over_new_sources(self):
        """Priority: aria_label > title_attr > data_tooltip > icon_label."""
        f = _click_features(
            aria_label="Primary",
            title_attr="Secondary",
            data_tooltip="Tertiary",
            icon_label="Quaternary",
        )
        assert _resolve_label(f) == "Primary"

    def test_label_for_still_wins_over_title_attr(self):
        """Priority: label_for > title_attr."""
        f = _click_features(
            aria_label="",
            label_for="Email",
            title_attr="Your email address",
        )
        assert _resolve_label(f) == "Email"

    def test_placeholder_still_wins_over_title_attr(self):
        """Priority: placeholder > title_attr."""
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="Search...",
            title_attr="Search input",
        )
        assert _resolve_label(f) == "Search..."

    def test_no_more_click_button_button_fallback(self):
        """Icon-only button with title_attr no longer falls back to tag name.

        Before fix: _resolve_label returned "button" (tag fallback)
        After fix: _resolve_label returns "Edit" (from title_attr)
        """
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="Edit",
            text="",
            # container_anchor absent → parent_text would be checked
            parent_text="",
        )
        label = _resolve_label(f)
        assert label == "Edit"  # not "button"
        assert label != "button"

    def test_icon_button_with_svg_aria_label(self):
        """Icon button with SVG aria-label inside → label is the SVG aria-label."""
        f = _click_features(
            aria_label="",  # button itself has no aria-label
            icon_label="Close",  # SVG inside has aria-label="Close"
            text="",
        )
        assert _resolve_label(f) == "Close"


class TestRuleConvertWithNewLabelSources:
    """Verify rule engine produces correct action text with new label sources."""

    def test_click_icon_button_with_title_attr(self):
        """Click on icon-only button with title_attr → "Click 'Edit' button" (not "Click 'button' button")."""
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="Edit",
            text="",
        )
        step = _rule_convert_single(f)
        assert step["action"] == "Click 'Edit' button"
        assert "button' button" not in step["action"]  # no double "button"


# ─── Tests: P-Fix-AnchorFallback + SwitchLabel ────────────────────────────


class TestResolveLabelAnchorFallback:
    """P-Fix-AnchorFallback: when all label sources are empty, use
    container_anchor.heading before falling back to the raw tag name.

    This is the core fix for "Click 'button' button" / "Click 'div' button"
    symptoms on icon-only / no-label controls (shadcn Switch, icon buttons
    inside a card). The card's heading is a meaningful label; the tag is not.
    """

    def test_anchor_heading_used_when_all_labels_empty(self):
        """All label sources empty + container_anchor present → anchor_heading."""
        f = _click_features(
            aria_label="",
            label_for="",
            label_aria_labelledby="",
            placeholder="",
            title_attr="",
            data_tooltip="",
            icon_label="",
            text="",
            parent_text="",
            container_anchor={"heading": "QA duties surcharge"},
        )
        assert _resolve_label(f) == "QA duties surcharge"

    def test_anchor_heading_used_when_text_is_exactly_heading(self):
        """text == heading → stripped to "" → fall through → anchor_heading."""
        f = _click_features(
            text="QA",
            container_anchor={"heading": "QA"},
        )
        assert _resolve_label(f) == "QA"

    def test_no_anchor_falls_back_to_tag(self):
        """No container_anchor + all labels empty → tag fallback (unchanged)."""
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="",
            data_tooltip="",
            icon_label="",
            text="",
            parent_text="",
        )
        assert _resolve_label(f) == "button"

    def test_anchor_with_empty_heading_falls_back_to_tag(self):
        """container_anchor present but heading is empty → tag fallback."""
        f = _click_features(
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="",
            data_tooltip="",
            icon_label="",
            text="",
            parent_text="",
            container_anchor={"heading": ""},  # empty heading
        )
        assert _resolve_label(f) == "button"

    def test_label_source_still_wins_over_anchor_heading(self):
        """A real label source (e.g. title_attr) takes priority over anchor."""
        f = _click_features(
            title_attr="Edit",
            text="",
            container_anchor={"heading": "QA"},
        )
        assert _resolve_label(f) == "Edit"


class TestRuleConvertSwitchAndCheckbox:
    """P-Fix-SwitchLabel: shadcn Switch (role=switch / peer.h-6.w-11) and
    HTML checkbox emit "Toggle '{label}' switch" / "Toggle '{label}' checkbox"
    instead of "Click 'button' button".
    """

    def test_role_switch_emits_toggle_switch(self):
        """button[role=switch] → "Toggle '{label}' switch"."""
        f = _click_features(
            tag="button",
            role="switch",
            aria_label="Auto sync",
        )
        step = _rule_convert_single(f)
        assert step["action"] == "Toggle 'Auto sync' switch"

    def test_shadcn_switch_css_signature_emits_toggle_switch(self):
        """button with peer.h-6.w-11 CSS signature (no role) → toggle switch."""
        f = _click_features(
            tag="button",
            role="",
            aria_label="Enable notifications",
            **{"class": "peer inline-flex h-6 w-11 rounded-full border-2"},
        )
        step = _rule_convert_single(f)
        assert step["action"] == "Toggle 'Enable notifications' switch"

    def test_role_switch_with_anchor_heading_label(self):
        """button[role=switch] with no label + container_anchor → toggle
        emits Plan-B convention syntax: 'Toggle switch in [heading] card'.

        Previously this used the anchor heading as the switch label, but that
        misled LLM routing into looking for `get_by_role("switch", name=heading)`
        which times out (shadcn Switch has no accessible name). The convention
        syntax explicitly signals to the executor that a Chained Locator is
        required (container_anchor → div:has(h3:has-text('heading')) →
        button[role='switch'])."""
        f = _click_features(
            tag="button",
            role="switch",
            aria_label="",
            label_for="",
            placeholder="",
            title_attr="",
            data_tooltip="",
            icon_label="",
            text="",
            parent_text="",
            container_anchor={"heading": "QA duties surcharge"},
        )
        step = _rule_convert_single(f)
        assert step["action"] == "Toggle switch in [QA duties surcharge] container"

    def test_checkbox_emits_toggle_checkbox(self):
        """input[type=checkbox] click → "Toggle '{label}' checkbox"."""
        f = _click_features(
            tag="input",
            type="checkbox",
            aria_label="Accept terms",
        )
        step = _rule_convert_single(f)
        assert step["action"] == "Toggle 'Accept terms' checkbox"

    def test_regular_button_still_emits_click(self):
        """Regression: regular button (no role=switch / not checkbox) still
        emits "Click '{label}' button"."""
        f = _click_features(
            tag="button",
            role="",
            aria_label="Submit",
            # class="btn-primary" is the fixture default
        )
        step = _rule_convert_single(f)
        assert step["action"] == "Click 'Submit' button"

    def test_switch_parameter_is_empty(self):
        """Toggle actions have no parameter (value is the toggle state, not input)."""
        f = _click_features(
            tag="button",
            role="switch",
            aria_label="Auto sync",
            value="on",
        )
        step = _rule_convert_single(f)
        assert step["parameter"] == ""


class TestRuleConvertOptionClickSemantics:
    """P-Fix-OptionClickSemantics: click on [role="option"] / <option> must
    emit "Select '<value>' from '<label>' dropdown", not "Click 'X' button".

    Regression evidence (runGuid=26c7d3f1, 2026-07-24):
      - Radix/shadcn combobox option click fires `click` event (not `change`)
      - The pointerdown pre-snapshot fix correctly captured div[role=option]
      - But NLConverter rule engine fell through to the generic else branch
        → generated "Click 'Data Annotation' button" — semantically wrong
      - Should generate "Select 'Data Annotation' from '...' dropdown"

    This test suite verifies the fix:
      1. role=option click → Select semantics (not Click ... button)
      2. tag=option click → Select semantics
      3. With container_anchor → convention syntax "Select 'X' in [heading] dropdown"
      4. Without container_anchor → "Select 'X' from 'label' dropdown"
      5. value is passed as parameter (for downstream execution)
    """

    def test_role_option_click_emits_select(self):
        """div[role=option] click → "Select '...' from '...' dropdown"."""
        f = _click_features(
            tag="div",
            role="option",
            text="Data Annotation",
            value="Data Annotation",
            aria_label="Service Type",
        )
        step = _rule_convert_single(f)
        assert step["action"].startswith("Select 'Data Annotation'"), (
            f"role=option click must emit Select, got: {step['action']}"
        )
        assert "dropdown" in step["action"], (
            f"role=option click must mention dropdown, got: {step['action']}"
        )

    def test_tag_option_click_emits_select(self):
        """<option> tag click → "Select '...' from '...' dropdown"."""
        f = _click_features(
            tag="option",
            role="",
            text="Active",
            value="active",
            aria_label="Status",
        )
        step = _rule_convert_single(f)
        assert step["action"].startswith("Select 'active'"), (
            f"<option> click must emit Select, got: {step['action']}"
        )

    def test_role_option_with_container_anchor_uses_convention(self):
        """role=option with container_anchor.heading → convention syntax
        "Select 'X' in [heading] dropdown"."""
        f = _click_features(
            tag="div",
            role="option",
            text="Data Annotation",
            value="Data Annotation",
            container_anchor={
                "heading": "Service Details",
                "container_type": "card",
            },
        )
        step = _rule_convert_single(f)
        assert step["action"] == "Select 'Data Annotation' in [Service Details] dropdown", (
            f"role=option with anchor must use convention syntax, got: {step['action']}"
        )

    def test_role_option_without_anchor_uses_label(self):
        """role=option without container_anchor → "Select 'X' from 'label' dropdown"."""
        f = _click_features(
            tag="div",
            role="option",
            text="Data Annotation",
            value="Data Annotation",
            aria_label="Service Type",
        )
        step = _rule_convert_single(f)
        # label resolves from aria_label="Service Type"
        assert "from 'Service Type' dropdown" in step["action"], (
            f"role=option without anchor must use label, got: {step['action']}"
        )

    def test_role_option_passes_value_as_parameter(self):
        """role=option click must pass value as parameter for downstream execution."""
        f = _click_features(
            tag="div",
            role="option",
            text="Data Annotation",
            value="Data Annotation",
            aria_label="Service Type",
        )
        step = _rule_convert_single(f)
        assert step["parameter"] == "Data Annotation", (
            f"role=option click must pass value as parameter, got: {step['parameter']}"
        )

    def test_role_option_does_not_emit_click_button(self):
        """role=option click must NOT emit "Click 'X' button"."""
        f = _click_features(
            tag="div",
            role="option",
            text="Data Annotation",
            value="Data Annotation",
        )
        step = _rule_convert_single(f)
        assert not step["action"].startswith("Click "), (
            f"role=option click must not emit Click, got: {step['action']}"
        )
        assert "button" not in step["action"].lower(), (
            f"role=option click must not mention button, got: {step['action']}"
        )

    def test_role_option_value_fallback_to_label(self):
        """When value is empty, use label as the selected value."""
        f = _click_features(
            tag="div",
            role="option",
            text="",
            value="",
            aria_label="Active Status",
        )
        step = _rule_convert_single(f)
        # value="" → falls back to label="Active Status"
        assert "Select 'Active Status'" in step["action"], (
            f"role=option with empty value must fall back to label, got: {step['action']}"
        )

    def test_non_option_div_click_still_emits_click_button(self):
        """Regression guard: regular div (not role=option) click still emits Click."""
        f = _click_features(
            tag="div",
            role="",
            text="Some Card",
        )
        step = _rule_convert_single(f)
        # Regular div without role=option falls through to else → Click 'X' button
        assert step["action"].startswith("Click "), (
            f"Regular div click should still emit Click, got: {step['action']}"
        )
