"""Contract test for P-Fix-CaseInsensitive IntentHintParser.

Background:
  runGuid=9be3cd3b Step7 verify ['test'727567] in [Service Details] FALSE PASSED
  because IntentHintParser only read camelCase fields (context/action/target_type/
  label/value/...) but TestCaseEntity.TestStepComplete stores PascalCase intent_hint
  (Context/Action/Target_type/Label/Value/...). All fields were read as null,
  causing VerifyIntentBuilder to receive an empty IntentHint → verify ran as
  assertion=text, context=page (not row_filter_match, table) → false pass.

  This test verifies IntentHintParser reads BOTH PascalCase and camelCase.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

# Load the C# source file as text (we can't execute C# from Python, but we
# can verify the source code contains the PascalCase fallback patterns).
_SRC = Path(__file__).resolve().parents[3]  # codenew root
_FILE = _SRC / "cn_digital_aitesting_mcpplaywright" / "YiSha.Business" / "YiSha.Business" / "AIMCPPlaywright" / "Orchestrator" / "OrchestratorModels.cs"


def _read_source() -> str:
    return _FILE.read_text(encoding="utf-8")


def test_intent_hint_parser_reads_pascalcase_context():
    """IntentHintParser must read Context (PascalCase) as fallback for context."""
    src = _read_source()
    # Find the IntentHintParser.Parse method body
    m = src.find("public static IntentHint Parse(string json)")
    assert m >= 0, "IntentHintParser.Parse not found"
    body = src[m:m + 5000]
    assert 'jo["Context"]' in body, (
        "PascalCase fallback 'jo[\"Context\"]' missing — "
        "TestCaseEntity PascalCase intent_hint fields will be read as null"
    )


def test_intent_hint_parser_reads_pascalcase_value():
    """Value field must have PascalCase fallback (critical for verify steps)."""
    src = _read_source()
    m = src.find("public static IntentHint Parse(string json)")
    assert m >= 0
    body = src[m:m + 5000]
    assert 'jo["Value"]' in body, (
        "PascalCase fallback 'jo[\"Value\"]' missing — "
        "verify step Value='{data}' will be read as null → no row_filter_match"
    )


def test_intent_hint_parser_reads_pascalcase_target_type():
    """Target_type must have PascalCase fallback."""
    src = _read_source()
    m = src.find("public static IntentHint Parse(string json)")
    assert m >= 0
    body = src[m:m + 5000]
    assert 'jo["Target_type"]' in body, (
        "PascalCase fallback 'jo[\"Target_type\"]' missing"
    )


def test_intent_hint_parser_reads_pascalcase_container_anchor():
    """Container_anchor must have PascalCase fallback."""
    src = _read_source()
    m = src.find("public static IntentHint Parse(string json)")
    assert m >= 0
    body = src[m:m + 8000]
    assert 'jo["Container_anchor"]' in body, (
        "PascalCase fallback 'jo[\"Container_anchor\"]' missing — "
        "Service Details table won't be located on multi-table pages"
    )


def test_intent_hint_parser_still_reads_camelcase():
    """camelCase must still work (Run From Start mode uses camelCase after LLM)."""
    src = _read_source()
    m = src.find("public static IntentHint Parse(string json)")
    assert m >= 0
    body = src[m:m + 5000]
    # Both forms must be present (camelCase first, PascalCase as fallback)
    assert 'jo["context"]' in body, "camelCase 'context' missing"
    assert 'jo["action"]' in body, "camelCase 'action' missing"
    assert 'jo["value"]' in body, "camelCase 'value' missing"


def test_intent_hint_parser_uses_null_coalescing():
    """The parser must use ?? (null-coalescing) to try camelCase first,
    then PascalCase — NOT just one or the other."""
    src = _read_source()
    m = src.find("public static IntentHint Parse(string json)")
    assert m >= 0
    body = src[m:m + 5000]
    # Look for the pattern: jo["camelCase"] ?? jo["PascalCase"]
    import re
    pattern = r'jo\["context"\]\s*\?\?\s*jo\["Context"\]'
    assert re.search(pattern, body), (
        "Null-coalescing pattern 'jo[\"context\"] ?? jo[\"Context\"]' missing — "
        "must try camelCase first, fall back to PascalCase"
    )
