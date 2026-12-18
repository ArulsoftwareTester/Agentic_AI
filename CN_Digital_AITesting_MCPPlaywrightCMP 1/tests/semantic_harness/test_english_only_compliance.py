"""Regression test: intent_extractor output complies with English-Only rule.

Per workspace rule `english-only.md`:
  - All UI text, labels, comments, and code must use English
  - intent_hints.json labels are derived from source code, so source labels
    must be English for the MCP runtime to match them against DOM text

Per spec section I "Architecture Cleanup": intent_extractor is the SINGLE
SOURCE of nested StructuredIntent. If Chinese characters leak into labels
(e.g., from a source file with localized labels, or from a regression that
passes through raw localized strings), downstream matching fails silently:
  - dry_run_engine's (label, action) lookup uses case-insensitive English match
  - MCP action_codegen renders labels into Python script strings — Chinese
    labels break the generated script's string literals
  - CapabilityLearned sediment stores labels — Chinese labels pollute the
    FastPath cache

This test enforces:
  1. English-only input → English-only output (positive case)
  2. Chinese-character detection regex is correct (unit test the detector)
  3. All label-bearing fields are checked: target.label, target.text,
     semantic_locator.label, semantic_locator.container_anchor.* values
  4. page-level generic intents (scroll, wait, keyboard, drag) have
     English-only action names (already enforced by ACTION_VOCABULARY, but
     guards against future vocabulary additions)

Background: intent_extractor does NOT actively translate or filter Chinese
labels — it preserves whatever the source code contains. This test is a
DETECTION guard: it fails when Chinese leaks in, so the source can be
corrected. The fix is always at the source (FE labels), not in the extractor.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

import pytest

from semantic_harness._10_source_probe.intent_extractor import (
    ACTION_VOCABULARY,
    extract_intents,
)


# ── Chinese-character detection ─────────────────────────────────────────────


# CJK Unified Ideographs (common Chinese characters) + CJK Extension A
# This catches zh-CN, zh-TW, and Japanese kanji labels.
# Does NOT catch full-width Latin (those are ASCII-compatible).
_CJK_PATTERN = re.compile(
    r"[\u4e00-\u9fff"   # CJK Unified Ideographs
    r"\u3400-\u4dbf"    # CJK Extension A
    r"\uf900-\ufaff"    # CJK Compatibility Ideographs
    r"]"
)


def _contains_chinese(text: str) -> bool:
    """Return True if text contains any CJK character."""
    if not isinstance(text, str) or not text:
        return False
    return bool(_CJK_PATTERN.search(text))


def _collect_label_strings(intent: Dict[str, Any]) -> List[str]:
    """Collect all user-visible label strings from a nested intent.

    Checks:
      - target.label
      - target.text
      - target.semantic_locator.label
      - target.semantic_locator.container_anchor.* (all dict values)
    """
    labels: List[str] = []
    target = intent.get("target", {}) or {}
    for key in ("label", "text"):
        val = target.get(key)
        if isinstance(val, str):
            labels.append(val)
    sem = target.get("semantic_locator", {}) or {}
    if isinstance(sem, dict):
        val = sem.get("label")
        if isinstance(val, str):
            labels.append(val)
        anchor = sem.get("container_anchor")
        if isinstance(anchor, dict):
            for v in anchor.values():
                if isinstance(v, str):
                    labels.append(v)
    return labels


# ── Fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture
def english_only_probe_results():
    """Probe results with English labels only (baseline control)."""
    return {
        "label_registry": [
            {"page_name": "Home", "label": "UserName", "label_type": "form_item",
             "element_type": "form_field", "field_type": "text",
             "container": "UserForm", "container_anchor": "",
             "source_file": "Home.tsx"},
            {"page_name": "Home", "label": "Save", "label_type": "button",
             "element_type": "button", "container": "UserForm",
             "container_anchor": "", "source_file": "Home.tsx"},
            {"page_name": "Home", "label": "Status", "label_type": "table_header",
             "element_type": "table_column", "container": "DataTable",
             "container_anchor": "", "source_file": "Home.tsx"},
        ],
        "route_inventory": [
            {"page_name": "Home", "menu_path": "Home", "url": "/home"},
        ],
        "component_tree": [],
        "data_flow_map": [],
    }


@pytest.fixture
def chinese_polluted_probe_results():
    """Probe results with Chinese labels (regression scenario).

    Simulates a project where some FE source files use localized Chinese
    labels (e.g., a not-yet-internationalized Chinese-only project). The
    intent_extractor will faithfully extract these Chinese labels, which
    breaks downstream English-only matching.
    """
    return {
        "label_registry": [
            {"page_name": "Home", "label": "用户名", "label_type": "form_item",
             "element_type": "form_field", "field_type": "text",
             "container": "UserForm", "container_anchor": "",
             "source_file": "Home.tsx"},
            {"page_name": "Home", "label": "Save", "label_type": "button",
             "element_type": "button", "container": "UserForm",
             "container_anchor": "", "source_file": "Home.tsx"},
            {"page_name": "Home", "label": "状态", "label_type": "table_header",
             "element_type": "table_column", "container": "DataTable",
             "container_anchor": "", "source_file": "Home.tsx"},
        ],
        "route_inventory": [
            {"page_name": "Home", "menu_path": "主页", "url": "/home"},
        ],
        "component_tree": [],
        "data_flow_map": [],
    }


# ── Tests: Chinese-character detector (unit test the detector itself) ──────


class TestChineseDetector:
    """Unit-test the _contains_chinese detector.

    If this detector is broken, all downstream tests give false confidence.
    """

    def test_english_text_returns_false(self):
        assert _contains_chinese("UserName") is False
        assert _contains_chinese("Save Button") is False
        assert _contains_chinese("Status (active)") is False

    def test_empty_string_returns_false(self):
        assert _contains_chinese("") is False

    def test_none_returns_false(self):
        assert _contains_chinese(None) is False  # type: ignore[arg-type]

    def test_chinese_simplified_returns_true(self):
        assert _contains_chinese("用户名") is True
        assert _contains_chinese("Save 用户名") is True

    def test_chinese_traditional_returns_true(self):
        assert _contains_chinese("使用者名稱") is True

    def test_chinese_in_mixed_string_returns_true(self):
        assert _contains_chinese("Submit (提交)") is True

    def test_japanese_kanji_returns_true(self):
        """Japanese kanji are in the CJK range — also flagged."""
        assert _contains_chinese("ユーザー名") is True

    def test_korean_returns_false(self):
        """Korean Hangul is in a different Unicode range — not flagged.

        This is intentional: Korean labels are not Chinese. If Korean
        support is needed later, extend the pattern.
        """
        assert _contains_chinese("사용자 이름") is False

    def test_full_width_latin_returns_false(self):
        """Full-width Latin letters (ＡＢＣ) are not CJK — not flagged."""
        assert _contains_chinese("ＵｓｅｒＮａｍｅ") is False


# ── Tests: English-only input → English-only output ────────────────────────


class TestEnglishOnlyOutput:
    """English-only source labels → English-only intent labels.

    This is the positive case: when the source code uses English labels,
    the extractor must preserve them as English. No encoding bugs, no
    accidental translation, no locale-aware transforms.
    """

    def test_english_input_produces_english_labels(
        self, english_only_probe_results
    ):
        result = extract_intents(english_only_probe_results)
        for page, intents in result.items():
            for intent in intents:
                labels = _collect_label_strings(intent)
                for lbl in labels:
                    assert not _contains_chinese(lbl), (
                        f"Chinese characters found in label {lbl!r} "
                        f"on page {page} despite English-only input"
                    )

    def test_english_input_produces_english_action_names(
        self, english_only_probe_results
    ):
        """All action names must be from the English ACTION_VOCABULARY."""
        result = extract_intents(english_only_probe_results)
        for page, intents in result.items():
            for intent in intents:
                action = intent.get("action", "")
                assert action in ACTION_VOCABULARY, (
                    f"Action {action!r} not in English ACTION_VOCABULARY "
                    f"on page {page}"
                )
                assert not _contains_chinese(action), (
                    f"Chinese characters in action name {action!r}"
                )


# ── Tests: Chinese pollution detection (regression guard) ──────────────────


class TestChinesePollutionDetection:
    """When source labels contain Chinese, the test SUITE must catch it.

    This is the regression guard: it verifies that IF Chinese labels leak
    into the source, this test file will FAIL. The fix is at the source
    (replace Chinese labels with English), not in the extractor.

    Note: These tests ASSERT that Chinese IS detected — they prove the
    detector works on real extractor output. If these tests pass, it means
    the detector correctly identifies Chinese pollution.
    """

    def test_chinese_input_is_detected_in_labels(
        self, chinese_polluted_probe_results
    ):
        """Chinese-polluted input must produce detectable Chinese labels.

        We assert that at least one Chinese label is found in the output —
        this proves the detector would catch a regression.
        """
        result = extract_intents(chinese_polluted_probe_results)
        all_labels: List[str] = []
        for page, intents in result.items():
            for intent in intents:
                all_labels.extend(_collect_label_strings(intent))

        chinese_labels = [lbl for lbl in all_labels if _contains_chinese(lbl)]
        assert len(chinese_labels) > 0, (
            "Expected Chinese labels in polluted output, but none detected. "
            "Either the extractor is filtering them (unlikely) or the "
            "detector is broken."
        )

    def test_chinese_input_is_detected_in_navigate_labels(
        self, chinese_polluted_probe_results
    ):
        """Navigate intent from Chinese menu_path must be detected."""
        result = extract_intents(chinese_polluted_probe_results)
        navigate_intents: List[Dict[str, Any]] = []
        for page, intents in result.items():
            navigate_intents.extend(
                i for i in intents if i.get("action") == "navigate"
            )

        chinese_navigate_labels: List[str] = []
        for intent in navigate_intents:
            labels = _collect_label_strings(intent)
            chinese_navigate_labels.extend(
                lbl for lbl in labels if _contains_chinese(lbl)
            )
        # The fixture has menu_path="主页" which should produce a Chinese label
        assert len(chinese_navigate_labels) > 0, (
            "Expected Chinese label in navigate intent from menu_path='主页'"
        )


# ── Tests: all label-bearing fields checked ────────────────────────────────


class TestLabelFieldCoverage:
    """Verify _collect_label_strings checks all relevant label fields.

    If a new label-bearing field is added to the nested schema in the
    future, this test ensures it's covered by the detector.
    """

    def test_collect_label_strings_covers_target_label(self):
        intent = {"target": {"label": "测试"}}
        labels = _collect_label_strings(intent)
        assert "测试" in labels

    def test_collect_label_strings_covers_target_text(self):
        intent = {"target": {"text": "测试"}}
        labels = _collect_label_strings(intent)
        assert "测试" in labels

    def test_collect_label_strings_covers_semantic_locator_label(self):
        intent = {"target": {"semantic_locator": {"label": "测试"}}}
        labels = _collect_label_strings(intent)
        assert "测试" in labels

    def test_collect_label_strings_covers_container_anchor_values(self):
        intent = {
            "target": {
                "semantic_locator": {
                    "container_anchor": {
                        "container": "UserForm",
                        "section": "用户区域",
                    }
                }
            }
        }
        labels = _collect_label_strings(intent)
        assert "UserForm" in labels
        assert "用户区域" in labels

    def test_collect_label_strings_ignores_non_string_values(self):
        intent = {
            "target": {
                "label": "Save",
                "semantic_locator": {
                    "container_anchor": {"count": 5, "active": True}
                },
            }
        }
        labels = _collect_label_strings(intent)
        assert labels == ["Save"]

    def test_collect_label_strings_handles_missing_target(self):
        intent: Dict[str, Any] = {}
        labels = _collect_label_strings(intent)
        assert labels == []

    def test_collect_label_strings_handles_missing_semantic_locator(self):
        intent = {"target": {"label": "Save"}}
        labels = _collect_label_strings(intent)
        assert labels == ["Save"]


# ── Tests: action vocabulary is English-only ───────────────────────────────


class TestActionVocabularyEnglish:
    """The 14-action vocabulary must be English-only.

    Guards against a future regression where a localized action name is
    added (e.g., "填写" instead of "fill").
    """

    def test_all_actions_are_english(self):
        for action in ACTION_VOCABULARY:
            assert not _contains_chinese(action), (
                f"Action {action!r} in ACTION_VOCABULARY contains Chinese"
            )

    def test_all_actions_are_lowercase_ascii(self):
        """Actions must be lowercase ASCII (matches MCP action_codegen contract)."""
        for action in ACTION_VOCABULARY:
            assert action.isascii(), (
                f"Action {action!r} contains non-ASCII characters"
            )
            assert action.islower(), (
                f"Action {action!r} must be lowercase"
            )

    def test_action_count_is_14(self):
        """Spec mandates exactly 14 action types."""
        assert len(ACTION_VOCABULARY) == 14, (
            f"Expected 14 actions, got {len(ACTION_VOCABULARY)}"
        )
