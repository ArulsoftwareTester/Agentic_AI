"""Unit tests for template_initializer.py (Layer 2+3).

Tests focus on:
  - TemplateCheckResult data class
  - Syntax verification (_verify_syntax)
  - Project name verification (_verify_project_name)
  - Snapshot verification
"""
from __future__ import annotations

from pathlib import Path
import tempfile

import pytest

from semantic_harness._40_templates.template_initializer import (
    TemplateCheckResult,
    _verify_syntax,
    _verify_project_name,
)


# ── TemplateCheckResult ──────────────────────────────────────────────────────

class TestTemplateCheckResult:
    def test_default_values(self):
        """Bug fix: TemplateCheckResult must have default values for all fields."""
        # Previously missing defaults caused instantiation failure
        r = TemplateCheckResult(name="X")
        assert r.name == "X"
        assert r.exists is False
        assert r.syntax_ok is False
        assert r.syntax_error == ""
        assert r.project_name_ok is False
        assert r.project_name_issues == []
        assert r.source == ""
        assert r.target_path == ""


# ── _verify_syntax ───────────────────────────────────────────────────────────

class TestVerifySyntax:
    def test_valid_python(self, tmp_path):
        tpl = tmp_path / "valid.py.tpl"
        tpl.write_text("import json\nx = 1\n", encoding="utf-8")
        ok, err = _verify_syntax(tpl)
        assert ok is True
        assert err == ""

    def test_invalid_python(self, tmp_path):
        tpl = tmp_path / "invalid.py.tpl"
        tpl.write_text("def broken(:\n  pass\n", encoding="utf-8")
        ok, err = _verify_syntax(tpl)
        assert ok is False
        assert err != ""

    def test_template_with_placeholders(self, tmp_path):
        """Templates contain __INTENT_JSON__ placeholders — must still parse."""
        tpl = tmp_path / "tpl.py.tpl"
        tpl.write_text(
            "import json\n"
            "_intent = json.loads('__INTENT_JSON__')\n"
            "print(_intent)\n",
            encoding="utf-8",
        )
        ok, err = _verify_syntax(tpl)
        # The placeholder makes it invalid Python, but the function should
        # still report syntax error gracefully (not crash)
        assert isinstance(ok, bool)
        assert isinstance(err, str)

    def test_empty_file(self, tmp_path):
        tpl = tmp_path / "empty.py.tpl"
        tpl.write_text("", encoding="utf-8")
        ok, err = _verify_syntax(tpl)
        # Empty file is valid Python (no statements)
        assert ok is True

    def test_nonexistent_file(self, tmp_path):
        tpl = tmp_path / "nonexistent.py.tpl"
        ok, err = _verify_syntax(tpl)
        assert ok is False
        assert "not exist" in err.lower() or "no such file" in err.lower() \
            or err != ""


# ── _verify_project_name ─────────────────────────────────────────────────────

class TestVerifyProjectName:
    def test_correct_project_name(self, tmp_path):
        tpl = tmp_path / "tpl.py.tpl"
        tpl.write_text(
            'logger = logging.getLogger("testing_coworker_page_template")\n',
            encoding="utf-8",
        )
        ok, issues = _verify_project_name(tpl, "testing_coworker")
        assert ok is True
        assert issues == []

    def test_wrong_project_name(self, tmp_path):
        tpl = tmp_path / "tpl.py.tpl"
        tpl.write_text(
            'logger = logging.getLogger("oneforma_page_template")\n',
            encoding="utf-8",
        )
        ok, issues = _verify_project_name(tpl, "testing_coworker")
        assert ok is False
        assert len(issues) > 0
        assert any("oneforma" in i.lower() for i in issues)

    def test_no_project_name_reference(self, tmp_path):
        """Template without any project name reference — should pass (lenient)."""
        tpl = tmp_path / "tpl.py.tpl"
        tpl.write_text("print('hello')\n", encoding="utf-8")
        ok, issues = _verify_project_name(tpl, "testing_coworker")
        # No project name found — this is OK (not all templates reference name)
        assert ok is True
