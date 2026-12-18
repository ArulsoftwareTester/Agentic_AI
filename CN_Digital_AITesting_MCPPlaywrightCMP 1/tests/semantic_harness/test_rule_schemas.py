"""Unit tests for rule_schemas.py (Phase R — spec §6)."""
from __future__ import annotations

import pytest

from semantic_harness._30_ast_rules.rule_schemas import (
    BusinessRule,
    RuleCoverage,
    RuleSeverity,
    RuleType,
)


# ── Test fixtures ────────────────────────────────────────────────────────────

def _valid_rule_dict(**overrides):
    """Return a minimal valid BusinessRule dict, with optional overrides."""
    base = {
        "id": "R-001",
        "source": "ast",
        "source_file": "src/pages/Account.tsx",
        "source_line": 45,
        "condition": "email === ''",
        "action": "setError('Email required')",
        "type": "validation",
        "severity": "critical",
        "dependencies": ["email"],
        "precondition": "form_loaded",
        "postcondition": "error_displayed",
        "coverage": {
            "triggered_by": "fill empty value",
            "verified_by": "check error message",
        },
        "applicable_roles": [],
        "doc_excerpt": "",
        "extraction_method": "structured",
    }
    base.update(overrides)
    return base


# ── RuleType / RuleSeverity enum tests ──────────────────────────────────────

class TestRuleType:
    def test_five_types_defined(self):
        assert {t.value for t in RuleType} == {
            "validation",
            "business_logic",
            "state_transition",
            "api_guard",
            "data_display",
        }

    def test_is_str_subclass(self):
        # Inheriting str means JSON serialization produces the value, not the enum
        assert RuleType.VALIDATION == "validation"
        assert isinstance(RuleType.VALIDATION, str)


class TestRuleSeverity:
    def test_three_severities_defined(self):
        assert {s.value for s in RuleSeverity} == {"critical", "major", "minor"}

    def test_is_str_subclass(self):
        assert RuleSeverity.CRITICAL == "critical"
        assert isinstance(RuleSeverity.CRITICAL, str)


# ── RuleCoverage tests ──────────────────────────────────────────────────────

class TestRuleCoverage:
    def test_default_values(self):
        c = RuleCoverage()
        assert c.triggered_by == ""
        assert c.verified_by == ""

    def test_round_trip(self):
        c = RuleCoverage(triggered_by="fill empty", verified_by="check error")
        d = c.to_dict()
        assert d == {"triggered_by": "fill empty", "verified_by": "check error"}
        c2 = RuleCoverage.from_dict(d)
        assert c2 == c

    def test_from_dict_none(self):
        # Tolerant: None input → empty coverage
        c = RuleCoverage.from_dict(None)
        assert c.triggered_by == ""
        assert c.verified_by == ""


# ── BusinessRule validation tests ───────────────────────────────────────────

class TestBusinessRuleValidation:
    def test_valid_rule_passes(self):
        r = BusinessRule.from_dict(_valid_rule_dict())
        r.validate()  # should not raise

    def test_missing_id_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(id=""))
        with pytest.raises(ValueError, match="missing required"):
            r.validate()

    def test_missing_source_file_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(source_file=""))
        with pytest.raises(ValueError, match="missing required"):
            r.validate()

    def test_missing_condition_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(condition=""))
        with pytest.raises(ValueError, match="missing required"):
            r.validate()

    def test_missing_action_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(action=""))
        with pytest.raises(ValueError, match="missing required"):
            r.validate()

    def test_missing_type_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(type=""))
        with pytest.raises(ValueError, match="missing required"):
            r.validate()

    def test_missing_severity_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(severity=""))
        with pytest.raises(ValueError, match="missing required"):
            r.validate()

    def test_invalid_type_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(type="not_a_real_type"))
        with pytest.raises(ValueError, match="invalid type"):
            r.validate()

    def test_invalid_severity_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(severity="blocker"))
        with pytest.raises(ValueError, match="invalid severity"):
            r.validate()

    def test_invalid_source_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(source="mined"))
        with pytest.raises(ValueError, match="invalid source"):
            r.validate()

    def test_invalid_extraction_method_fails(self):
        r = BusinessRule.from_dict(_valid_rule_dict(extraction_method="manual"))
        with pytest.raises(ValueError, match="invalid extraction_method"):
            r.validate()

    def test_all_five_types_accepted(self):
        for t in ("validation", "business_logic", "state_transition",
                  "api_guard", "data_display"):
            r = BusinessRule.from_dict(_valid_rule_dict(type=t))
            r.validate()  # should not raise

    def test_all_three_severities_accepted(self):
        for s in ("critical", "major", "minor"):
            r = BusinessRule.from_dict(_valid_rule_dict(severity=s))
            r.validate()  # should not raise


# ── BusinessRule serialization tests ────────────────────────────────────────

class TestBusinessRuleSerialization:
    def test_round_trip_preserves_all_fields(self):
        original = _valid_rule_dict(
            dependencies=["email", "user.role"],
            applicable_roles=["admin", "editor"],
            doc_excerpt="Email is required per spec",
            extraction_method="llm",
        )
        r = BusinessRule.from_dict(original)
        out = r.to_dict()
        # Every field from the input is preserved
        for key, value in original.items():
            assert out[key] == value, f"Field {key!r} not preserved: {out[key]!r} != {value!r}"

    def test_round_trip_with_empty_coverage(self):
        d = _valid_rule_dict()
        d["coverage"] = {}
        r = BusinessRule.from_dict(d)
        assert r.coverage.triggered_by == ""
        assert r.coverage.verified_by == ""

    def test_round_trip_with_missing_coverage(self):
        d = _valid_rule_dict()
        del d["coverage"]
        r = BusinessRule.from_dict(d)
        # Tolerant: missing coverage → empty coverage object
        assert r.coverage.triggered_by == ""
        assert r.coverage.verified_by == ""

    def test_round_trip_with_null_dependencies(self):
        d = _valid_rule_dict()
        d["dependencies"] = None
        r = BusinessRule.from_dict(d)
        assert r.dependencies == []

    def test_default_source_is_ast(self):
        d = _valid_rule_dict()
        del d["source"]
        r = BusinessRule.from_dict(d)
        assert r.source == "ast"

    def test_default_extraction_method_is_structured(self):
        d = _valid_rule_dict()
        del d["extraction_method"]
        r = BusinessRule.from_dict(d)
        assert r.extraction_method == "structured"

    def test_source_line_defaults_to_zero(self):
        d = _valid_rule_dict()
        del d["source_line"]
        r = BusinessRule.from_dict(d)
        assert r.source_line == 0

    def test_source_line_none_becomes_zero(self):
        # Tolerant: malformed JSON may have null for source_line
        d = _valid_rule_dict()
        d["source_line"] = None
        r = BusinessRule.from_dict(d)
        assert r.source_line == 0


# ── Spec §6.1 example rule test ─────────────────────────────────────────────

class TestSpecExample:
    def test_spec_section_6_1_example(self):
        """The example rule in spec §6.1 should validate and round-trip."""
        spec_example = {
            "id": "R-001",
            "source_file": "src/pages/Account/Account.tsx",
            "source_line": 45,
            "condition": "email === '' && phone === ''",
            "action": "return { error: 'Email or phone required' }",
            "type": "validation",
            "severity": "critical",
            "dependencies": [],
            "precondition": "form_loaded",
            "postcondition": "error_displayed",
            "coverage": {
                "triggered_by": "fill empty value",
                "verified_by": "check error message",
            },
        }
        r = BusinessRule.from_dict(spec_example)
        r.validate()  # should not raise

        # Round-trip preserves the example
        out = r.to_dict()
        assert out["id"] == "R-001"
        assert out["type"] == "validation"
        assert out["severity"] == "critical"
        assert out["condition"] == "email === '' && phone === ''"
