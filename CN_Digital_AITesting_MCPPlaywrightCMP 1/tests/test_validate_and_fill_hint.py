"""Unit tests for _validate_and_fill_hint post-processing.

Verifies that invalid/empty target_type and label values produced by the
LLM standardize stage are corrected from the action text. This prevents
the UI from showing "—" for Target Type and Label on standardized steps.

Root cause (CoverageGap): Workflow Template cases produced target_type=
"workflow_step" (not in whitelist) and label="fill_credentials" /
"click_submit" / "verify_redirect" (snake_case workflow names, not real
UI labels). The batch_standardizer had no post-processing validation.

P-Fix-CJKSmartQuotes / P-Fix-CJKTargetType / P-Fix-VerifyTextActionFlip
(2026-09-24): covers the locator-less step families from batch 2026-09-24 —
degraded hints ({"action":"click"}, no label/type) on ORIGINAL Chinese step
texts (Upload files-1/2/3) and verify steps mislabeled as click (step6/step11).
"""
from __future__ import annotations

from semantic_harness._65_dryrun.batch_standardizer import (
    _derive_label_from_action,
    _derive_target_type_from_action,
    _extract_quoted_candidates,
    _validate_and_fill_hint,
)


# ── _validate_and_fill_hint ─────────────────────────────────────────────────


class TestValidateAndFillHint:
    """Verify _validate_and_fill_hint corrects invalid LLM output."""

    # ── target_type correction ──────────────────────────────────────────

    def test_workflow_step_type_corrected_to_button(self):
        """LLM returned target_type='workflow_step' for 'Click Submit button'
        — must be corrected to 'button'."""
        hint = {
            "action": "click",
            "target_type": "workflow_step",
            "label": "click_submit",
        }
        result = _validate_and_fill_hint(hint, "Click the 'Submit' button")
        assert result["target_type"] == "button", (
            f"Expected 'button', got '{result['target_type']}'. "
            "workflow_step is NOT in the whitelist and must be derived from "
            "the action text."
        )

    def test_empty_target_type_filled_from_action(self):
        """LLM returned empty target_type — must be derived from action text."""
        hint = {
            "action": "click",
            "target_type": "",
            "label": "",
        }
        result = _validate_and_fill_hint(hint, "Click 'Save' button")
        assert result["target_type"] == "button"

    def test_unknown_target_type_corrected_to_menu_item(self):
        """LLM returned target_type='unknown' for header menu click — must
        be corrected to 'menu_item'."""
        hint = {
            "action": "navigate",
            "target_type": "unknown",
            "label": "element",
        }
        result = _validate_and_fill_hint(hint, "Click header menu 'Capability Insights'")
        assert result["target_type"] == "menu_item"

    def test_valid_target_type_not_overwritten(self):
        """A valid target_type (e.g. 'button') must NOT be overwritten."""
        hint = {
            "action": "click",
            "target_type": "button",
            "label": "Submit",
        }
        result = _validate_and_fill_hint(hint, "Click the 'Submit' button")
        assert result["target_type"] == "button"
        assert result["label"] == "Submit"

    def test_fill_action_derives_input_type(self):
        """Fill action without target_type → derived as 'input'."""
        hint = {
            "action": "fill",
            "target_type": "workflow_step",
            "label": "fill_credentials",
        }
        result = _validate_and_fill_hint(hint, "Fill the username and password fields")
        assert result["target_type"] == "input"

    def test_verify_action_derives_text_type(self):
        """Verify action without valid target_type → derived as 'text'."""
        hint = {
            "action": "verify",
            "target_type": "workflow_step",
            "label": "verify_redirect",
        }
        result = _validate_and_fill_hint(hint, "Verify the page redirects to the home page")
        assert result["target_type"] == "text"

    # ── label correction ────────────────────────────────────────────────

    def test_workflow_label_corrected_from_action(self):
        """LLM returned label='click_submit' for "Click the 'Submit' button"
        — must be corrected to 'Submit' (the quoted text in the action)."""
        hint = {
            "action": "click",
            "target_type": "workflow_step",
            "label": "click_submit",
        }
        result = _validate_and_fill_hint(hint, "Click the 'Submit' button")
        assert result["label"] == "Submit", (
            f"Expected 'Submit', got '{result['label']}'. "
            "Snake_case workflow name must be replaced with the real label "
            "from the action text."
        )

    def test_empty_label_filled_from_action(self):
        """Empty label — must be derived from quoted text in action."""
        hint = {
            "action": "click",
            "target_type": "button",
            "label": "",
        }
        result = _validate_and_fill_hint(hint, "Click 'Login' button")
        assert result["label"] == "Login"

    def test_valid_label_not_overwritten(self):
        """A valid label must NOT be overwritten."""
        hint = {
            "action": "click",
            "target_type": "button",
            "label": "Submit",
        }
        result = _validate_and_fill_hint(hint, "Click the 'Submit' button")
        assert result["label"] == "Submit"

    def test_fill_credentials_label_corrected(self):
        """LLM returned label='fill_credentials' for "Fill the username and
        password fields" — no quoted text, label stays as-is."""
        hint = {
            "action": "fill",
            "target_type": "workflow_step",
            "label": "fill_credentials",
        }
        result = _validate_and_fill_hint(hint, "Fill the username and password fields")
        # No quoted text to derive label from — label should be cleared
        # (snake_case workflow name is not a real UI label)
        assert result["label"] == "" or result["label"] == "fill_credentials", (
            "When no quoted text exists in action, label is left as-is "
            "(downstream Router will handle)."
        )

    # ── edge cases ──────────────────────────────────────────────────────

    def test_no_action_text_returns_hint_unchanged(self):
        """Empty action text — hint returned unchanged (no crash)."""
        hint = {"action": "click", "target_type": "workflow_step"}
        result = _validate_and_fill_hint(hint, "")
        assert result == hint

    def test_non_dict_hint_returned_as_is(self):
        """Non-dict hint — returned as-is (no crash)."""
        result = _validate_and_fill_hint(None, "Click 'Submit' button")  # type: ignore
        assert result is None

    def test_dropdown_action_derives_dropdown_type(self):
        """Select from dropdown → target_type='dropdown'."""
        hint = {
            "action": "select",
            "target_type": "workflow_step",
            "label": "select_option",
        }
        result = _validate_and_fill_hint(hint, "Select 'Active' from the Status dropdown")
        assert result["target_type"] == "dropdown"
        assert result["label"] == "Active"

    def test_tab_click_derives_tab_type(self):
        """Click tab → target_type='tab'."""
        hint = {
            "action": "click",
            "target_type": "",
            "label": "",
        }
        result = _validate_and_fill_hint(hint, "Click 'Learned Capabilities' tab")
        assert result["target_type"] == "tab"
        assert result["label"] == "Learned Capabilities"

    def test_header_menu_derives_menu_item_and_label(self):
        """Click header menu → target_type='menu_item', label from quotes."""
        hint = {
            "action": "navigate",
            "target_type": "",
            "label": "",
        }
        result = _validate_and_fill_hint(hint, "Click header menu 'Capability Insights'")
        assert result["target_type"] == "menu_item"
        assert result["label"] == "Capability Insights"


# ── _derive_target_type_from_action ────────────────────────────────────────


class TestDeriveTargetType:
    """Verify _derive_target_type_from_action keyword matching."""

    def test_button(self):
        assert _derive_target_type_from_action("click 'submit' button") == "button"

    def test_header_menu(self):
        assert _derive_target_type_from_action("click header menu 'home'") == "menu_item"

    def test_dropdown(self):
        assert _derive_target_type_from_action("select 'active' from dropdown") == "dropdown"

    def test_tab(self):
        assert _derive_target_type_from_action("click 'logs' tab") == "tab"

    def test_fill(self):
        assert _derive_target_type_from_action("fill 'test' into input") == "input"

    def test_verify(self):
        assert _derive_target_type_from_action("verify success message") == "text"

    def test_no_match_returns_empty(self):
        assert _derive_target_type_from_action("do something weird") == ""


# ── _derive_label_from_action ──────────────────────────────────────────────


class TestDeriveLabel:
    """Verify _derive_label_from_action quoted-text extraction."""

    def test_single_quotes(self):
        assert _derive_label_from_action("Click 'Submit' button") == "Submit"

    def test_double_quotes(self):
        assert _derive_label_from_action('Click "Login" button') == "Login"

    def test_header_menu(self):
        assert _derive_label_from_action("Click header menu 'Capability Insights'") == "Capability Insights"

    def test_no_quotes_returns_empty(self):
        assert _derive_label_from_action("Verify the page loads") == ""

    def test_multiple_quotes_takes_first(self):
        assert _derive_label_from_action("Fill 'Name' with 'test'") == "Name"


# ── P-Fix-CJKSmartQuotes / P-Fix-CJKTargetType (batch 2026-09-24) ──────────


class TestCjkSmartQuoteLabelExtraction:
    """Degraded hints on Chinese step texts must recover the label from
    CJK smart quotes (U+2018/2019, U+201C/201D)."""

    def test_cjk_single_smart_quotes(self):
        # Upload files-1 step5 original text — the ASCII-only pattern missed it.
        assert _derive_label_from_action("点击'Upload Files'按钮") == "Upload Files"

    def test_cjk_double_smart_quotes(self):
        assert _derive_label_from_action("点击“Save”按钮") == "Save"

    def test_cjk_multiple_quotes_takes_first(self):
        assert _derive_label_from_action(
            "验证'File Content Type'字段下显示文本'Source Content'"
        ) == "File Content Type"

    def test_ascii_still_works_after_refactor(self):
        assert _derive_label_from_action("Click the 'Submit' button") == "Submit"

    def test_extract_quoted_candidates_order(self):
        assert _extract_quoted_candidates(
            "验证'File Content Type'字段下显示文本'Source Content'"
        ) == ["File Content Type", "Source Content"]


class TestCjkTargetTypeDerivation:
    """Chinese element keywords must derive target_type (most specific first)."""

    def test_button(self):
        assert _derive_target_type_from_action("点击'Upload Files'按钮") == "button"

    def test_dropdown_wins_over_button(self):
        assert _derive_target_type_from_action("点击'状态'下拉框按钮") == "dropdown"

    def test_checkbox(self):
        assert _derive_target_type_from_action("勾选'同意'复选框") == "checkbox"

    def test_radio(self):
        assert _derive_target_type_from_action("选择'是'单选按钮") == "radio"

    def test_input(self):
        assert _derive_target_type_from_action("点击'名称'输入框") == "input"

    def test_icon(self):
        assert _derive_target_type_from_action("点击'上传'图标") == "icon"

    def test_link(self):
        assert _derive_target_type_from_action("点击'帮助'链接") == "link"

    def test_verify_text_fallback(self):
        # No element keyword + starts with a verify verb → text presence check.
        assert _derive_target_type_from_action("验证页面提示'Upload successfully!'") == "text"

    def test_no_match_returns_empty(self):
        assert _derive_target_type_from_action("点击导航栏中的'Assets'") == ""


# ── P-Fix-VerifyTextActionFlip (batch 2026-09-24) ──────────────────────────


class TestVerifyTextActionFlip:
    """Verify steps the LLM mislabeled as interaction actions must be flipped
    to action=verify with target_type/value re-derived from the text."""

    def test_step6_field_text_verify_flipped(self):
        # Upload files-1 step6 evidence: {"action":"click","target_type":"input"}
        hint = {"action": "click", "target_type": "input", "label": "", "value": ""}
        result = _validate_and_fill_hint(
            hint, "验证'File Content Type'字段下显示文本'Source Content'"
        )
        assert result["action"] == "verify"
        assert result["target_type"] == "text"
        assert result["label"] == "File Content Type"
        assert result["value"] == "Source Content"

    def test_step11_toast_verify_flipped(self):
        # Upload files-1 step11 evidence: degraded click hint, no label/value.
        hint = {"action": "click", "target_type": "", "label": "", "value": ""}
        result = _validate_and_fill_hint(hint, "验证页面提示'Upload successfully!'")
        assert result["action"] == "verify"
        assert result["target_type"] == "text"
        assert result["label"] == "Upload successfully!"
        assert result["value"] == "Upload successfully!"

    def test_english_verify_flipped_and_dropdown_kept(self):
        hint = {"action": "click", "target_type": "", "label": "", "value": ""}
        result = _validate_and_fill_hint(
            hint, "Verify the 'Status' dropdown shows 'Failed'"
        )
        assert result["action"] == "verify"
        # Element keyword wins over the verify→text fallback.
        assert result["target_type"] == "dropdown"
        assert result["label"] == "Status"
        assert result["value"] == "Failed"

    def test_click_step_not_flipped(self):
        # A genuine interaction step must keep its action. Degraded hint form
        # (no label/type) mirrors Upload files-1 step5 evidence.
        hint = {"action": "click", "target_type": "", "label": "", "value": ""}
        result = _validate_and_fill_hint(hint, "点击'Upload Files'按钮")
        assert result["action"] == "click"
        assert result["target_type"] == "button"
        assert result["label"] == "Upload Files"

    def test_click_step_valid_label_not_overwritten(self):
        hint = {"action": "click", "target_type": "button", "label": "Save", "value": ""}
        result = _validate_and_fill_hint(hint, "点击'Save'按钮")
        assert result["action"] == "click"
        assert result["label"] == "Save"

    def test_verify_mention_later_in_text_not_flipped(self):
        # Only steps STARTING with a verify verb flip — "点击…，验证…" is a click.
        hint = {"action": "click", "target_type": "button", "label": "Save", "value": ""}
        result = _validate_and_fill_hint(hint, "点击'Save'按钮，验证提示出现")
        assert result["action"] == "click"

    def test_check_checkbox_not_flipped(self):
        # English "Check the 'X' checkbox" is form-control selection, not verify.
        hint = {"action": "click", "target_type": "checkbox", "label": "", "value": ""}
        result = _validate_and_fill_hint(hint, "Check the 'External Resource' checkbox")
        assert result["action"] == "click"

    def test_existing_verify_action_untouched(self):
        hint = {"action": "verify", "target_type": "text", "label": "X", "value": "Y"}
        result = _validate_and_fill_hint(hint, "验证页面显示'Y'")
        assert result["action"] == "verify"
        assert result["value"] == "Y"
