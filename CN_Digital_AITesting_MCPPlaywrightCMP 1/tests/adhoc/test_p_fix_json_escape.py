"""Contract tests for P-Fix-JsonEscape (Task 6.1 H-family, R6).

Background:
  H-family cases (file upload steps) fail with "Invalid intent JSON: Invalid
  \\escape". Root cause: the LLM/C# producer embeds a Windows path in the
  intent JSON ("value":"D:\\EDGE\\AI\\...") where \\E / \\A / \\U are NOT valid
  JSON escape sequences, so json.loads throws before anything else runs.

  Fix (nl_tools_registry.py, structured_intent_executor entry):
      intent = re.sub(r'\\\\(?!["\\\\/bfnrtu])', r'\\\\\\\\', intent)
  i.e. any backslash NOT followed by a valid escape char is doubled so the
  path survives json.loads as literal backslashes.

  Evidence: batch 8b1c117c H-family 15 cases (file upload), e.g.
  value "D:\\EDGE\\AI\\attachments\\demo.xlsx".

Test strategy:
  structured_intent_executor is a closure registered via @mcp.tool() inside
  register_nl_tools — a FakeMCP captures it so the coroutine can be called
  directly. With STRICT_SCHEMA=1, an intent with an invalid action stops at
  the schema gate (SCHEMA_VIOLATION) BEFORE any browser work. So:
    - "Invalid intent JSON" returned  → JSON gate FAILED to parse (old bug)
    - SCHEMA_VIOLATION returned       → JSON parsed fine (escape fix works)
  The escape fixer itself is a module-level function
  (nl_tools_registry._fix_invalid_json_escapes) — asserted on directly for
  legal-escape preservation (\\n \\t \\" \\\\ \\uXXXX) and illegal-escape
  doubling.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.nl_tools_registry import _fix_invalid_json_escapes  # noqa: E402


class _FakeMCP:
    """Captures @mcp.tool() decorated closures instead of registering them."""

    def __init__(self):
        self.tools = {}

    def tool(self):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn
        return deco


@pytest.fixture(scope="module")
def executor():
    import src.mcp_server.nl_tools_registry as ntr
    fake = _FakeMCP()
    ntr.register_nl_tools(fake, project="flow")
    fn = fake.tools.get("structured_intent_executor")
    assert fn is not None, "structured_intent_executor not captured from register_nl_tools"
    return fn


def _call(fn, intent: str):
    return asyncio.run(fn(intent))


# ── End-to-end: Windows-path intent must NOT die at the JSON gate ────────

@pytest.mark.parametrize("win_path", [
    "D:\\EDGE\\AI\\attachments\\demo.xlsx",
    "C:\\Users\\test\\Downloads\\report final.docx",
])
def test_windows_path_intent_reaches_schema_gate(executor, monkeypatch, win_path):
    """The literal single-backslash Windows path in the RAW intent text must
    parse. With STRICT_SCHEMA=1 and an invalid action, execution must stop at
    SCHEMA_VIOLATION — NOT at "Invalid intent JSON" (the old symptom)."""
    monkeypatch.setenv("STRICT_SCHEMA", "1")
    raw = json.dumps({
        "action": "fly",  # invalid action → guaranteed schema violation
        "target": {"type": "input", "semantic_locator": {"label": "Attachment"}},
        "value": win_path,
    })
    # json.dumps escapes backslashes properly — re-inject RAW single backslash
    # text to simulate the LLM producer emitting invalid escapes:
    raw = raw.replace("\\\\", "\\")
    result = _call(executor, raw)
    err = str(result.get("error", ""))
    assert "Invalid intent JSON" not in err, (
        f"Windows path still fails the JSON gate (P-Fix-JsonEscape missing?): {err}"
    )
    assert result.get("_root_cause") == "SCHEMA_VIOLATION", (
        f"Expected schema-gate early return, got: {result}"
    )


def test_valid_json_intent_still_parses(executor, monkeypatch):
    """Sanity: a fully valid intent also passes the gate (no false positive
    from the escape rewrite)."""
    monkeypatch.setenv("STRICT_SCHEMA", "1")
    raw = json.dumps({
        "action": "fly",
        "target": {"type": "input", "semantic_locator": {"label": "Attachment"}},
        "value": "plain value",
    })
    result = _call(executor, raw)
    assert result.get("_root_cause") == "SCHEMA_VIOLATION"


# ── Regex behavior: legal escapes preserved (module-level function) ─────

@pytest.mark.parametrize("json_text_segment", [
    "line1\\nline2",        # \n  (legal)
    "col1\\tcol2",          # \t  (legal)
    'say \\"hi\\"',         # \"  (legal)
    "back\\\\slash",        # \\  (legal — already doubled)
    "\\u4e2d\\u6587",       # \uXXXX (legal)
    "\\/slash",             # \/  (legal)
])
def test_legal_escapes_untouched(json_text_segment):
    """The fixer must NOT double backslashes that start a legal escape.
    Regression guard for the v1 defect: the second backslash of a legal
    "\\" pair followed by a plain char was re-doubled, corrupting
    correctly-escaped paths."""
    rewritten = _fix_invalid_json_escapes(json_text_segment)
    assert rewritten == json_text_segment, (
        f"Legal escape corrupted: {json_text_segment!r} -> {rewritten!r}"
    )
    # and the JSON text must still parse to the same decoded value
    raw = '"%s"' % json_text_segment
    assert json.loads(_fix_invalid_json_escapes(raw)) == json.loads(raw)


def test_illegal_escapes_doubled():
    """Backslashes NOT followed by a legal escape char get doubled, so the
    decoded value preserves the literal backslash (Windows path)."""
    raw = '"D:\\EDGE\\AI\\x.xlsx"'  # raw text contains \E \A \x — illegal escapes
    rewritten = _fix_invalid_json_escapes(raw)
    assert json.loads(rewritten) == "D:\\EDGE\\AI\\x.xlsx", (
        f"Decoded value lost the literal backslash: {json.loads(rewritten)!r}"
    )


def test_already_valid_windows_path_double_backslash_stays_single_decoded():
    """A PROPERLY escaped path (\\\\ doubled in JSON text) must decode to a
    single backslash — the v1 rewrite doubled the doubling and re-broke the
    JSON; v2 must leave it untouched."""
    raw = '"C:\\\\Users\\\\test"'  # JSON text: C:\\Users\\test → decodes C:\Users\test
    rewritten = _fix_invalid_json_escapes(raw)
    assert json.loads(rewritten) == "C:\\Users\\test"


def test_mixed_escaped_and_raw_path_repaired():
    """Half-escaped path (D:\\EDGE\\AI with trailing raw \\AI) → both forms
    decode to the same single-backslash path."""
    raw = '"D:\\\\EDGE\\AI"'  # \\ legal, \A illegal
    assert json.loads(_fix_invalid_json_escapes(raw)) == "D:\\EDGE\\AI"


def test_no_backslash_fastpath():
    """Intent without any backslash must pass through byte-identical."""
    raw = '{"action":"click","label":"Search"}'
    assert _fix_invalid_json_escapes(raw) == raw
