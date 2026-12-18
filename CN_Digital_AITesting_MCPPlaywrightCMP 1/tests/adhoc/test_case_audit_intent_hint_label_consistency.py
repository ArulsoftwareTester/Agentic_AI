"""Source-contract tests for IntentHintLoader.ValidateLabelConsistency.

Spec source: case-generation-pipeline-end-to-end-audit Rule 4 (Task 7).
  - Rule 4: IntentHintLoader — Label Consistency Validator (NEW)

Convention (SOP B7/B9/B10/B11): these tests do NOT run C# code. They read the
IntentHintLoader.cs source file and assert that the ValidateLabelConsistency
method and its call site are present with the required contracts (regex
extraction, log prefixes, non-blocking behavior, nested label handling).
"""
from pathlib import Path

SOURCE_PATH = Path(
    r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright\YiSha.Business"
    r"\YiSha.Business\AIMCPPlaywright\Orchestrator\IntentHintLoader.cs"
)
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")


def test_validate_label_consistency_method_exists():
    """Rule 4: a public static ValidateLabelConsistency method must exist."""
    assert "public static string ValidateLabelConsistency" in SOURCE


def test_method_signature_correct():
    """Rule 4: method signature must take (actionText, intentHintJson)."""
    assert "ValidateLabelConsistency(string actionText, string intentHintJson)" in SOURCE


def test_method_extracts_single_quoted_text():
    """Rule 4: must extract single-quoted text via regex '([^']+)'."""
    assert "'([^']+)'" in SOURCE


def test_method_extracts_double_quoted_text():
    """Rule 4: must fall back to double-quoted text via regex (C# escaped form \"([^\"]+)\")."""
    assert r'\"([^\"]+)\"' in SOURCE


def test_method_logs_IntentHint_Drift_prefix():
    """Rule 4: log lines must use the [IntentHint-Drift] prefix contract."""
    assert "[IntentHint-Drift]" in SOURCE


def test_method_is_non_blocking_on_no_quoted_text():
    """Rule 4: when action has no quoted text, must Info-log and return JSON unchanged."""
    assert "skipping label validation" in SOURCE


def test_method_handles_json_parse_failure():
    """Rule 4: JSON parse failure must be caught with a Warn log mentioning 'returning original'."""
    assert "returning original" in SOURCE or "JSON parse failed" in SOURCE


def test_method_handles_general_exception():
    """Rule 4: an outer try/catch must log 'validator error' (regression-safe)."""
    assert "validator error" in SOURCE


def test_method_rewrites_label_on_mismatch():
    """Rule 4: on label mismatch, must rewrite the label field to the quoted text."""
    assert 'jo["label"] = quoted' in SOURCE or '["label"] = quoted' in SOURCE


def test_method_handles_nested_label_path():
    """Rule 4: must handle both flat label and nested target.semantic_locator.label paths."""
    assert "semantic_locator" in SOURCE
    assert "target" in SOURCE


def test_method_called_from_ApplyDbIntentHintsAsync():
    """Rule 4: ValidateLabelConsistency must be invoked after MergeDnaFieldsFromExisting in ApplyDbIntentHintsAsync."""
    assert "ValidateLabelConsistency(step.Action" in SOURCE
    idx_merge = SOURCE.find("MergeDnaFieldsFromExisting")
    idx_call = SOURCE.find("ValidateLabelConsistency(step.Action", idx_merge)
    assert idx_merge != -1
    assert idx_call > idx_merge


def test_method_uses_newtonsoft_or_system_text_json():
    """Rule 4: must use a JSON parser — Newtonsoft.Json.Linq.JObject or System.Text.Json."""
    assert "Newtonsoft.Json.Linq" in SOURCE or "System.Text.Json" in SOURCE
