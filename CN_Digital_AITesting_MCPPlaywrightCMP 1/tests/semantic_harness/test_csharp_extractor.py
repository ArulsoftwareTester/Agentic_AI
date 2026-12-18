"""Unit tests for csharp_extractor.py (Phase A2 — spec §2.1, DeepSeek blocker).

Tests cover:
  - C# nested if-else extraction (regex would miss these — tree-sitter can)
  - Complex boolean condition extraction (`a && (b || c)`)
  - C# pattern matching (`is { Status: Active }`)
  - tree-sitter unavailable → fallback to regex + WARNING logged
"""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from semantic_harness._30_ast_rules import csharp_extractor
from semantic_harness._30_ast_rules.csharp_extractor import (
    _classify_rule,
    _find_controller_actions_regex,
    _regex_fallback_extract,
    extract_csharp_directory,
    extract_csharp_rules,
)


# ── Test fixtures ────────────────────────────────────────────────────────────

SIMPLE_CONTROLLER = """\
using Microsoft.AspNetCore.Mvc;

namespace MyApi.Controllers {
    [ApiController]
    public class UserController : ControllerBase {
        [HttpPost]
        public IActionResult Create(UserDto dto) {
            if (dto == null) return BadRequest("Null dto");
            if (string.IsNullOrEmpty(dto.Name)) return BadRequest("Name required");
            if (dto.Age < 18) return Forbid();
            _repo.Add(dto);
            return Ok(dto);
        }

        [HttpGet]
        public IActionResult GetById(int id) {
            if (id <= 0) return BadRequest("Invalid id");
            var user = _repo.Get(id);
            if (user == null) return NotFound();
            return Ok(user);
        }
    }
}
"""

NESTED_IF_CONTROLLER = """\
using Microsoft.AspNetCore.Mvc;

namespace MyApi.Controllers {
    [ApiController]
    public class OrderController : ControllerBase {
        [HttpPost]
        public IActionResult Create(OrderDto dto) {
            if (dto == null) return BadRequest();
            if (dto.Items == null || dto.Items.Count == 0) {
                return BadRequest("Empty order");
            }
            // Nested if — regex CANNOT extract this
            if (dto.Status == "draft") {
                if (dto.UserId == 0) {
                    return BadRequest("Draft needs UserId");
                }
                if (dto.UserId < 0) {
                    return BadRequest("Negative UserId");
                }
            }
            _repo.Create(dto);
            return Ok(dto);
        }
    }
}
"""

COMPLEX_BOOLEAN_CONTROLLER = """\
using Microsoft.AspNetCore.Mvc;

namespace MyApi.Controllers {
    [ApiController]
    public class AccessController : ControllerBase {
        [HttpGet]
        public IActionResult Check(int userId, string resource) {
            // Complex boolean — regex CANNOT parse this correctly
            if (userId > 0 && (resource == "admin" || resource == "system") && !User.IsInRole("Viewer")) {
                return Ok();
            }
            if (userId == 0 || string.IsNullOrEmpty(resource)) {
                return BadRequest();
            }
            return Forbid();
        }
    }
}
"""

PATTERN_MATCHING_CONTROLLER = """\
using Microsoft.AspNetCore.Mvc;

namespace MyApi.Controllers {
    [ApiController]
    public class StatusController : ControllerBase {
        [HttpGet]
        public IActionResult Get(object obj) {
            // C# pattern matching — regex CANNOT extract this
            if (obj is string s && s.Length > 0) {
                return Ok(s);
            }
            if (obj is int n && n > 100) {
                return Ok(n);
            }
            return BadRequest();
        }
    }
}
"""

SWITCH_CONTROLLER = """\
using Microsoft.AspNetCore.Mvc;

namespace MyApi.Controllers {
    [ApiController]
    public class StateController : ControllerBase {
        [HttpPost]
        public IActionResult Transition(string action) {
            switch (action) {
                case "start":
                    return Ok("Started");
                case "stop":
                    return Ok("Stopped");
                case "pause":
                    return Ok("Paused");
                default:
                    return BadRequest("Unknown action");
            }
        }
    }
}
"""

NO_CONTROLLER_FILE = """\
using System;

namespace MyApi.Services {
    public class UserService {
        public User Get(int id) { return new User(); }
    }
}
"""


# ── Helper ───────────────────────────────────────────────────────────────────

def _write_cs(tmp_path: Path, name: str, content: str) -> Path:
    """Write a .cs file and return its path."""
    p = tmp_path / "Controllers" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


# ── Classifier tests ───────────────────────────────────────────────────────

class TestClassifyRule:
    def test_permission_check_is_critical_api_guard(self):
        hints = _classify_rule("User.IsInRole(\"admin\")", "return Forbid()")
        assert hints["type_hint"] == "api_guard"
        assert hints["severity_hint"] == "critical"

    def test_null_check_is_validation_major(self):
        hints = _classify_rule("dto == null", "return BadRequest()")
        assert hints["type_hint"] == "validation"
        assert hints["severity_hint"] == "major"

    def test_repo_call_is_business_logic(self):
        hints = _classify_rule("default", "_repo.Add(dto)")
        assert hints["type_hint"] == "business_logic"

    def test_fallback_is_data_display_minor(self):
        hints = _classify_rule("unknown condition", "doSomething()")
        assert hints["type_hint"] == "data_display"
        assert hints["severity_hint"] == "minor"


# ── Controller action detection ────────────────────────────────────────────

class TestControllerActionDetection:
    def test_finds_httppost_action(self):
        actions = _find_controller_actions_regex(SIMPLE_CONTROLLER)
        names = [a["name"] for a in actions]
        assert "Create" in names
        assert "GetById" in names

    def test_no_actions_in_service_file(self):
        actions = _find_controller_actions_regex(NO_CONTROLLER_FILE)
        assert actions == []


# ── tree-sitter extraction tests ───────────────────────────────────────────

@pytest.mark.skipif(not csharp_extractor._TREE_SITTER_AVAILABLE,
                    reason="tree-sitter-c-sharp not installed")
class TestTreeSitterExtraction:
    def test_simple_controller_extracts_3_guards(self, tmp_path: Path):
        cs_file = _write_cs(tmp_path, "UserController.cs", SIMPLE_CONTROLLER)
        result = extract_csharp_rules(cs_file, tmp_path)
        assert result is not None
        handlers = result["handlers"]
        assert len(handlers) >= 1
        # Create method should have 3 if-guards
        create_handler = next((h for h in handlers if h["name"] == "Create"), None)
        assert create_handler is not None, "Create handler not found"
        rules = create_handler["rules"]
        # Should have at least 3 rules (3 if guards)
        assert len(rules) >= 3
        conditions = [r["condition"] for r in rules]
        assert any("dto == null" in c for c in conditions)
        assert any("IsNullOrEmpty" in c or "Name" in c for c in conditions)
        assert any("Age" in c and "18" in c for c in conditions)

    def test_nested_if_extraction(self, tmp_path: Path):
        """DeepSeek blocker: nested if-else must be extracted (regex cannot)."""
        cs_file = _write_cs(tmp_path, "OrderController.cs", NESTED_IF_CONTROLLER)
        result = extract_csharp_rules(cs_file, tmp_path)
        handlers = result["handlers"]
        create_handler = next((h for h in handlers if h["name"] == "Create"), None)
        assert create_handler is not None
        rules = create_handler["rules"]
        conditions = [r["condition"] for r in rules]
        # The nested ifs inside `if (dto.Status == "draft")` MUST be extracted
        assert any("UserId == 0" in c for c in conditions), \
            "Nested if not extracted (regex would miss this)"
        assert any("UserId < 0" in c for c in conditions), \
            "Second nested if not extracted"

    def test_complex_boolean_extraction(self, tmp_path: Path):
        """DeepSeek blocker: complex boolean `a && (b || c)` must be preserved."""
        cs_file = _write_cs(tmp_path, "AccessController.cs", COMPLEX_BOOLEAN_CONTROLLER)
        result = extract_csharp_rules(cs_file, tmp_path)
        handlers = result["handlers"]
        check_handler = next((h for h in handlers if h["name"] == "Check"), None)
        assert check_handler is not None
        rules = check_handler["rules"]
        conditions = [r["condition"] for r in rules]
        # Complex boolean must be preserved as a single condition string
        complex_rule = next((c for c in conditions if "&&" in c and "||" in c), None)
        assert complex_rule is not None, \
            "Complex boolean condition not extracted (regex would miss this)"
        # Should contain both && and || in the same condition
        assert "&&" in complex_rule
        assert "||" in complex_rule

    def test_pattern_matching_extraction(self, tmp_path: Path):
        """DeepSeek blocker: C# pattern matching `is` must be captured."""
        cs_file = _write_cs(tmp_path, "StatusController.cs", PATTERN_MATCHING_CONTROLLER)
        result = extract_csharp_rules(cs_file, tmp_path)
        handlers = result["handlers"]
        get_handler = next((h for h in handlers if h["name"] == "Get"), None)
        assert get_handler is not None
        rules = get_handler["rules"]
        conditions = [r["condition"] for r in rules]
        # Pattern matching `is string s` must be captured
        assert any("is string" in c or "is int" in c for c in conditions), \
            "C# pattern matching not extracted (regex would miss this)"

    def test_switch_extraction(self, tmp_path: Path):
        cs_file = _write_cs(tmp_path, "StateController.cs", SWITCH_CONTROLLER)
        result = extract_csharp_rules(cs_file, tmp_path)
        handlers = result["handlers"]
        transition_handler = next((h for h in handlers if h["name"] == "Transition"), None)
        assert transition_handler is not None
        rules = transition_handler["rules"]
        # 4 cases (start/stop/pause/default)
        assert len(rules) == 4
        conditions = [r["condition"] for r in rules]
        assert any("start" in c for c in conditions)
        assert any("default" in c for c in conditions)

    def test_non_controller_file_returns_empty(self, tmp_path: Path):
        cs_file = _write_cs(tmp_path, "UserService.cs", NO_CONTROLLER_FILE)
        result = extract_csharp_rules(cs_file, tmp_path)
        assert result is not None
        assert result["handlers"] == []

    def test_directory_extraction(self, tmp_path: Path):
        _write_cs(tmp_path, "UserController.cs", SIMPLE_CONTROLLER)
        _write_cs(tmp_path, "OrderController.cs", NESTED_IF_CONTROLLER)
        result = extract_csharp_directory(tmp_path / "Controllers")
        assert "files" in result
        assert result["tree_sitter_available"] is True
        # Both controllers should have handlers
        files_with_handlers = [f for f in result["files"] if f["handlers"]]
        assert len(files_with_handlers) >= 2


# ── Regex fallback tests (spec §2.1) ──────────────────────────────────────

class TestRegexFallback:
    """DeepSeek blocker: when tree-sitter unavailable, fallback to regex + WARNING."""

    def test_regex_fallback_extracts_trivial_guards(self, tmp_path: Path):
        """Regex fallback should extract `if (!x) return Forbid();` style guards."""
        result = _regex_fallback_extract(
            SIMPLE_CONTROLLER,
            "UserController.cs",
            [{"name": "Create", "start_line": 6}],
        )
        assert result["path"] == "UserController.cs"
        # Regex should find the `if (dto.Age < 18) return Forbid();` guard
        # (the only one matching the trivial pattern)
        rules = []
        for h in result["handlers"]:
            rules.extend(h["rules"])
        assert any("Forbid" in r["action"] for r in rules), \
            "Regex fallback should extract Forbid() guards"

    def test_regex_fallback_skips_complex_conditions(self, tmp_path: Path):
        """Regex fallback should NOT try to extract complex/nested conditions."""
        result = _regex_fallback_extract(
            NESTED_IF_CONTROLLER,
            "OrderController.cs",
            [{"name": "Create", "start_line": 6}],
        )
        rules = []
        for h in result["handlers"]:
            rules.extend(h["rules"])
        # Regex should NOT find nested ifs (they don't match the trivial pattern)
        nested_conditions = [r["condition"] for r in rules if "UserId" in r["condition"]]
        assert nested_conditions == [], \
            "Regex fallback should skip nested ifs, not produce false positives"

    def test_tree_sitter_unavailable_logs_warning(self, tmp_path: Path, caplog):
        """When tree-sitter is unavailable, a WARNING must be logged."""
        cs_file = _write_cs(tmp_path, "UserController.cs", SIMPLE_CONTROLLER)
        with patch.object(csharp_extractor, "_TREE_SITTER_AVAILABLE", False):
            with patch.object(csharp_extractor, "_CSHARP_PARSER", None):
                with caplog.at_level(logging.WARNING):
                    extract_csharp_rules(cs_file, tmp_path)
        # Verify a WARNING was logged about fallback
        warning_messages = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert any("tree-sitter-c-sharp unavailable" in m or "fallback" in m.lower()
                   for m in warning_messages), \
            "Expected WARNING log about regex fallback"
