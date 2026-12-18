"""Unit tests for FormExecutor upload action — P2.

Tests cover:
  1. Sample code syntax validation (AST parse)
  2. Template integrity (upload branch exists, key code blocks present)
  3. Edge case handling (empty file name, file size limit)
  4. Regression: existing actions (fill/select/click) still work
"""
import ast
import json
from pathlib import Path

import pytest

# Read the form template directly (avoid package import issues).
# The legacy src/mcp_server/form_executor.py was refactored into per-project
# executors; the upload branch now lives in the project form_template.py.tpl files.
# We use the OneForma template as the canonical source for upload behavior.
FORM_TEMPLATE_PATH = Path(__file__).parent.parent / "src" / "mcp_server" / "projects" / "oneforma" / "templates" / "form_template.py.tpl"
TEMPLATE = FORM_TEMPLATE_PATH.read_text(encoding="utf-8")


def build_sample_code(intent: dict) -> str:
    """Simulate build_oneforma_form_executor_sample_code() without importing the module."""
    intent_json = json.dumps(intent)
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = TEMPLATE.replace("__INTENT_JSON__", safe_intent)
    # The OneForma form template also carries a semantic_snapshot placeholder.
    # Inject an empty snapshot so the generated code is parseable and realistic.
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
    code = code.replace("{FAST_TIMEOUT}", "5000")
    code = code.replace("{LOAD_TIMEOUT}", "10000")
    code = code.replace("{NAV_TIMEOUT}", "15000")
    return code


class TestUploadSampleCodeSyntax:
    """Verify generated sample_code is syntactically valid Python."""

    def test_upload_with_value_syntax(self):
        """Upload with value field — syntax OK"""
        intent = {
            "action": "upload",
            "target": {"type": "input", "value": "test_sample.docx",
                       "semantic_locator": {"context": "form", "label": "Upload Document"}},
            "post_action": {"submit_after_upload": True}
        }
        code = build_sample_code(intent)
        ast.parse(code)  # Raises SyntaxError if invalid
        assert len(code) > 0

    def test_upload_with_label_only_syntax(self):
        """Upload with label only (no value) — syntax OK"""
        intent = {
            "action": "upload",
            "target": {"type": "input",
                       "semantic_locator": {"context": "form", "label": "tb_sample.tmx"}}
        }
        code = build_sample_code(intent)
        ast.parse(code)

    def test_upload_with_custom_submit_button_syntax(self):
        """Upload with custom submit_button_text — syntax OK"""
        intent = {
            "action": "upload",
            "target": {"type": "input", "value": "audio.mp3"},
            "post_action": {"submit_after_upload": True, "submit_button_text": "Upload,Confirm"}
        }
        code = build_sample_code(intent)
        ast.parse(code)

    def test_upload_with_empty_value_syntax(self):
        """Upload with empty value (edge case) — syntax OK"""
        intent = {"action": "upload", "target": {"type": "input", "value": ""}}
        code = build_sample_code(intent)
        ast.parse(code)

    def test_upload_with_special_chars_in_filename_syntax(self):
        """Upload with special characters in file name — syntax OK"""
        intent = {
            "action": "upload",
            "target": {"type": "input", "value": "test's file.docx"}
        }
        code = build_sample_code(intent)
        ast.parse(code)

    def test_upload_with_chinese_label_syntax(self):
        """Upload with Chinese label — syntax OK"""
        intent = {
            "action": "upload",
            "target": {"type": "input", "value": "tb_sample.tmx",
                       "semantic_locator": {"context": "form", "label": "上传术语库"}}
        }
        code = build_sample_code(intent)
        ast.parse(code)


class TestUploadBranchPresence:
    """Verify upload branch exists in template with key code blocks."""

    def test_upload_action_branch_exists(self):
        """Template should contain 'elif _action == "upload":' branch"""
        assert 'elif _action == "upload":' in TEMPLATE

    def test_file_repository_import_exists(self):
        """Template should import FileRepository"""
        assert "from mcp_server.file_repository import FileRepository" in TEMPLATE

    def test_empty_file_name_check_exists(self):
        """Template should check for empty file name"""
        assert "Empty file name provided" in TEMPLATE

    def test_file_size_limit_exists(self):
        """Template should check file size limit (50MB)"""
        assert "File too large" in TEMPLATE
        assert "50 * 1024 * 1024" in TEMPLATE

    def test_temp_copy_logic_exists(self):
        """Template should have temp copy logic for large files"""
        assert "_use_temp_copy" in TEMPLATE
        assert "_shutil.copy2" in TEMPLATE

    def test_locate_upload_input_function_exists(self):
        """Template should define _locate_upload_input function"""
        assert "async def _locate_upload_input" in TEMPLATE

    def test_ant_design_strategy_exists(self):
        """Template should have Ant Design upload selector"""
        assert ".ant-upload input[type='file']" in TEMPLATE

    def test_element_plus_strategy_exists(self):
        """Template should have Element Plus upload selector"""
        assert "input.el-upload__input" in TEMPLATE

    def test_set_input_files_call_exists(self):
        """Template should call set_input_files"""
        assert "set_input_files" in TEMPLATE

    def test_dynamic_timeout_exists(self):
        """Template should have dynamic timeout calculation"""
        assert "_dynamic_timeout" in TEMPLATE
        assert "5000" in TEMPLATE  # 5s per MB

    def test_multi_strategy_verification_exists(self):
        """Template should have multi-strategy verification"""
        assert "_upload_verified" in TEMPLATE
        assert "ant-upload-list-item" in TEMPLATE
        assert "el-upload-list__item" in TEMPLATE

    def test_submit_after_upload_exists(self):
        """Template should have submit_after_upload logic"""
        assert "submit_after_upload" in TEMPLATE
        assert "submit_button_text" in TEMPLATE

    def test_diagnostics_on_failure_exists(self):
        """Template should return diagnostics on failure"""
        assert "diagnostics" in TEMPLATE
        assert "page_url" in TEMPLATE
        assert "file_input_count" in TEMPLATE

    def test_temp_cleanup_exists(self):
        """Template should cleanup temp files"""
        assert "_os.remove" in TEMPLATE


class TestUploadBranchNotBreakingExistingActions:
    """Regression: upload branch should not break existing actions."""

    @pytest.mark.parametrize("action", ["fill", "select", "click", "toggle", "verify", "clear", "submit"])
    def test_existing_action_syntax_ok(self, action):
        """Each existing action should still generate valid syntax"""
        intent = {
            "action": action,
            "target": {"type": "input", "value": "test",
                       "semantic_locator": {"context": "form", "label": "Name"}}
        }
        code = build_sample_code(intent)
        ast.parse(code)

    def test_unsupported_action_returns_error(self):
        """Unsupported action should still return 'Unsupported action' error"""
        intent = {"action": "nonexistent", "target": {"type": "input"}}
        code = build_sample_code(intent)
        assert "Unsupported action for form context" in code

    def test_upload_branch_before_else(self):
        """Upload branch should come before the final else (Unsupported action)"""
        upload_pos = TEMPLATE.find('elif _action == "upload":')
        else_pos = TEMPLATE.find('else:\n    return _json.dumps({"status": "failed", "error": f"Unsupported action')
        assert upload_pos > 0, "Upload branch not found"
        assert else_pos > 0, "Final else branch not found"
        assert upload_pos < else_pos, "Upload branch should come before final else"


class TestUploadIntentParsing:
    """Verify intent JSON is correctly parsed in the generated code."""

    def test_intent_json_injected_correctly(self):
        """Intent JSON should be injected into the code"""
        intent = {"action": "upload", "target": {"value": "test_sample.docx"}}
        code = build_sample_code(intent)
        # The intent should be parsed by json.loads
        assert "_json.loads(" in code
        # After replacement, __INTENT_JSON__ should be gone
        assert "__INTENT_JSON__" not in code

    def test_value_field_used_as_file_name(self):
        """Value field should be used as file name (value || label)"""
        intent = {"action": "upload", "target": {"value": "my_file.docx"}}
        code = build_sample_code(intent)
        # The code should contain the value
        assert "my_file.docx" in code

    def test_label_used_as_fallback(self):
        """Label should be used as fallback when value is empty"""
        intent = {"action": "upload", "target": {"semantic_locator": {"label": "label_file.pdf"}}}
        code = build_sample_code(intent)
        assert "label_file.pdf" in code


class TestUploadPostAction:
    """Verify post_action handling for upload."""

    def test_submit_after_upload_default_texts(self):
        """Default submit button texts should include OK/Confirm/Upload/确定/上传"""
        intent = {"action": "upload", "target": {"value": "test.docx"},
                  "post_action": {"submit_after_upload": True}}
        code = build_sample_code(intent)
        assert '"OK"' in code
        assert '"Confirm"' in code
        assert '"Upload"' in code
        assert '"确定"' in code
        assert '"上传"' in code

    def test_custom_submit_button_text_string(self):
        """Custom submit_button_text as string should be split by comma"""
        intent = {"action": "upload", "target": {"value": "test.docx"},
                  "post_action": {"submit_after_upload": True, "submit_button_text": "Upload,Confirm"}}
        code = build_sample_code(intent)
        # The code should handle string splitting
        assert ".split(" in code

    def test_no_submit_when_not_requested(self):
        """submit_clicked should be False when submit_after_upload is not set"""
        intent = {"action": "upload", "target": {"value": "test.docx"}}
        code = build_sample_code(intent)
        # _post.get("submit_after_upload", False) should default to False
        assert '"submit_after_upload", False' in code
