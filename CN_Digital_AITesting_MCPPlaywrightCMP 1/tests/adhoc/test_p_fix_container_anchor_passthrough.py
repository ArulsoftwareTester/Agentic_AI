"""Contract test for P-Fix-ContainerAnchorPassthrough.

Background:
  runGuid=16360203 Step7 verify ['test'131323] in [Service Details] failed
  because normalize_verify_intent dropped container_anchor from the
  IntentHint. The intent_hint had:
    {"context":"table","action":"verify","target_type":"row",
     "value":"'test'131323","expected":true,
     "container_anchor":{"heading":"Service Details","container_type":"container"}}

  But normalize_verify_intent only read target.semantic_locator (which was
  empty in the flattened form), so container_anchor was lost. The returned
  intent had no container_anchor in target.semantic_locator, causing
  _locate_table in verify_runtime.py.tpl to fall back to the first table
  on the page (Adjustors, 11 rows) instead of the Service Details table.

  This test verifies normalize_verify_intent forwards container_anchor from
  all three possible locations:
    1. raw top-level (flattened IntentHint form)
    2. raw.target.container_anchor (nested target form)
    3. raw.target.semantic_locator.container_anchor (fully nested form)
"""

from __future__ import annotations

import sys
from pathlib import Path

# Import via the src package (verify_intent.py uses `from ...log import logger`
# relative imports, so spec_from_file_location direct loading fails). This
# mirrors the sys.path + `from src.mcp_server...` pattern used by the other
# adhoc tests.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.verify_engine.verify_intent import normalize_verify_intent  # noqa: E402


def test_container_anchor_from_top_level():
    """Flattened IntentHint: container_anchor at top level."""
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'131323",
        "expected": True,
        "container_anchor": {"heading": "Service Details", "container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'131323] in [Service Details]")
    sem = result["target"]["semantic_locator"]
    assert "container_anchor" in sem, "container_anchor dropped from top-level form"
    assert sem["container_anchor"]["heading"] == "Service Details"
    assert sem["container_anchor"]["container_type"] == "container"


def test_container_anchor_from_target():
    """Nested target form: container_anchor inside target."""
    raw = {
        "target": {
            "type": "row",
            "value": "'test'131323",
            "container_anchor": {"heading": "Service Details"},
        },
        "context": "table",
    }
    result = normalize_verify_intent(raw, "Verify ['test'131323] in [Service Details]")
    sem = result["target"]["semantic_locator"]
    assert "container_anchor" in sem, "container_anchor dropped from target form"
    assert sem["container_anchor"]["heading"] == "Service Details"


def test_container_anchor_from_semantic_locator():
    """Fully nested form: container_anchor inside target.semantic_locator."""
    raw = {
        "target": {
            "type": "row",
            "semantic_locator": {
                "context": "table",
                "container_anchor": {"heading": "Service Details"},
            },
            "value": "'test'131323",
        },
    }
    result = normalize_verify_intent(raw, "Verify ['test'131323] in [Service Details]")
    sem = result["target"]["semantic_locator"]
    assert "container_anchor" in sem, "container_anchor dropped from semantic_locator form"
    assert sem["container_anchor"]["heading"] == "Service Details"


def test_no_container_anchor_when_absent():
    """When no container_anchor is provided, semantic_locator should not
    have an empty container_anchor key (avoids downstream None checks)."""
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "test",
        "expected": True,
    }
    result = normalize_verify_intent(raw, "Verify [test]")
    sem = result["target"]["semantic_locator"]
    assert "container_anchor" not in sem, (
        "container_anchor should be absent when not provided (not empty dict)"
    )


def test_container_anchor_preserved_through_value_row_filter():
    """P-ValueRowFilter path must not drop container_anchor.

    When assertion is rewritten from text → row_filter_match (because
    value is present and context is table), container_anchor must survive.
    This is the exact scenario from runGuid=16360203 Step7.
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'131323",
        "expected": True,
        "container_anchor": {"heading": "Service Details"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'131323] in [Service Details]")
    # Verify assertion was rewritten to row_filter_match
    assert result["assertion"]["type"] == "row_filter_match"
    # Verify container_anchor survived
    sem = result["target"]["semantic_locator"]
    assert sem.get("container_anchor", {}).get("heading") == "Service Details", (
        "container_anchor dropped during P-ValueRowFilter rewrite — "
        "_locate_table will pick wrong table on multi-table pages"
    )


def test_container_anchor_pascalcase_subfields_normalized():
    """P-Fix-AnchorCase: PascalCase sub-fields (Heading/Container_type) must
    be normalized to camelCase (heading/container_type).

    C# IntentHintParser forwards container_anchor as-is from TestCaseEntity
    (Run Standard mode), so sub-fields are PascalCase. verify_runtime.py.tpl
    reads .get("heading") (camelCase) — without normalization, heading would
    be empty and _locate_table would fall back to the first table on the page.

    Evidence: runGuid=68853db4 Step7 — container_anchor={"Heading":"Service
    Details","Container_type":"container"} was forwarded but
    _container_heading was empty because .get("heading") missed "Heading".
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'744505",
        "expected": True,
        "container_anchor": {"Heading": "Service Details", "Container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'744505] in [Service Details]")
    sem = result["target"]["semantic_locator"]
    ca = sem.get("container_anchor", {})
    assert ca.get("heading") == "Service Details", (
        f"PascalCase 'Heading' not normalized to 'heading' — "
        f"_locate_table will not find the Service Details table. "
        f"Got: {ca}"
    )
    assert ca.get("container_type") == "container", (
        f"PascalCase 'Container_type' not normalized to 'container_type'. "
        f"Got: {ca}"
    )


# ── P-Fix-AnchorStrNull (R6) ─────────────────────────────────────────────
# C# IntentHintParser serializes a JSON-null container_anchor to the literal
# TEXT "null" (JValue(null).ToString(Formatting.None) → "null"), and
# VerifyIntentBuilder's JObject.Parse("null") throws → the catch-path stores
# the raw string → the intent carries container_anchor="null" (a bare
# string). verify_runtime.py.tpl then does _container_anchor.get("heading")
# on the string → AttributeError: 'str' object has no attribute 'get'.
# Evidence: runGuid=d70243e3 Step5 ([TMS] Search style guide-4, batch
# 8b1c117c case 1023355131489427461) — DebugInfoEntity Id=1023496913497890818
# MCP Tool Args show semantic_locator.container_anchor="null".


def test_container_anchor_string_null_dropped():
    """The literal string "null" (C# JValue.ToString artifact) must be
    dropped, not forwarded into semantic_locator."""
    # Exact MCP Tool Args from DebugInfoEntity Id=1023496913497890818
    raw = {
        "action": "verify",
        "expectation": "verify 'Created' cell",
        "highlight": True,
        "expected": True,
        "target": {
            "type": "cell",
            "expected": True,
            "semantic_locator": {
                "context": "table",
                "column": "Created",
                "row": "1-100",
                "container_anchor": "null",
                "label": "Created",
            },
        },
        "step_action": "verify 'Created' cell",
    }
    result = normalize_verify_intent(raw, "verify 'Created' cell")
    sem = result["target"]["semantic_locator"]
    assert sem.get("container_anchor") in (None, "", {}), (
        f"String 'null' container_anchor forwarded to runtime — "
        f"_container_anchor.get('heading') will raise AttributeError. "
        f"Got: {sem.get('container_anchor')!r}"
    )


def test_container_anchor_arbitrary_string_dropped():
    """Any bare-string container_anchor is an invalid shape (recorder/EAD
    always emit the object form) → dropped, never forwarded."""
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "cell",
        "column": "Created",
        "row": "1-100",
        "expected": True,
        "container_anchor": "Service Details",
    }
    result = normalize_verify_intent(raw, "verify Created cell")
    sem = result["target"]["semantic_locator"]
    assert not isinstance(sem.get("container_anchor"), str), (
        f"Bare-string container_anchor forwarded: {sem.get('container_anchor')!r}"
    )


def test_container_anchor_object_form_unaffected():
    """The object form must still pass through after the string guard."""
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "cell",
        "column": "Created",
        "row": "1-100",
        "expected": True,
        "container_anchor": {"heading": "Service Details", "container_type": "container"},
    }
    result = normalize_verify_intent(raw, "verify Created cell")
    sem = result["target"]["semantic_locator"]
    ca = sem.get("container_anchor")
    assert isinstance(ca, dict) and ca.get("heading") == "Service Details"


def test_verify_runtime_template_header_safe_for_string_anchor():
    """Behavior test: the verify_runtime.py.tpl header block that consumes
    container_anchor must not raise when _sem carries the string "null".

    Executes the exact header statement slice (from
    `_container_anchor = _sem.get(...)` through `_container_first_column`)
    against a hostile _sem, and asserts the anchor degrades to {}.
    """
    tpl_path = Path(__file__).resolve().parents[2] / "src" / "mcp_server" / "verify_engine" / "templates" / "verify_runtime.py.tpl"
    lines = tpl_path.read_text(encoding="utf-8").splitlines()
    seg, started = [], False
    for ln in lines:
        s = ln.strip()
        if s.startswith("_container_anchor = _sem.get"):
            started = True
        if started:
            seg.append(ln)
            if s.startswith("_container_first_column"):
                break
    assert seg, "container_anchor header block not found in verify_runtime.py.tpl"
    code = "\n".join(seg)

    ns = {"_sem": {"container_anchor": "null"}}
    exec(compile(code, "<anchor_header>", "exec"), ns)  # noqa: S102
    assert ns["_container_anchor"] == {}, f"anchor not coerced to {{}}: {ns['_container_anchor']!r}"
    assert ns["_container_heading"] == ""
    assert ns["_container_first_column"] == ""

    # object form still resolves fields
    ns2 = {"_sem": {"container_anchor": {"heading": "Service Details", "container_type": "container"}}}
    exec(compile(code, "<anchor_header>", "exec"), ns2)  # noqa: S102
    assert ns2["_container_heading"] == "Service Details"
    assert ns2["_container_type"] == "container"
