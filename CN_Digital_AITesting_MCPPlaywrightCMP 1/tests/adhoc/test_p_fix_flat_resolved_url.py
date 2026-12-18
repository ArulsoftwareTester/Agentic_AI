"""Unit tests for P-Fix-FlatResolvedUrl (2026-09-03).

Verifies that nl_tools_registry's structured_intent_executor normalization
moves flat root-level resolved_url / resolved_menu_path into target.* BEFORE
code generation, so project page_template.py.tpl can read
_target.get("resolved_url") and use the resolver fast-path instead of falling
back to label-driven _navigate_menu.

Root cause of bug: C# FastPath (P-Fix-FastPathResolvedUrl) merges resolved_url
into the learned-capability IntentHintJson at the ROOT level;
validate_schema_or_get_failure() normalizes only a COPY (never writes back to
`parsed`), and the P0-A/P0-B flat-field moves in nl_tools_registry did not
handle resolved_url — so the field stayed at the root forever.

Evidence: batch 1015607531206090752 case 1015552509927886848 —
MCP args carried resolved_url='?view=dashboard' at root, template failed via
label fallback ("Navigation target 'Dashboard' not found").
"""
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))

import json


def _apply_flat_resolved_url_move(parsed):
    """Replicate the P-Fix-FlatResolvedUrl move from nl_tools_registry.

    Kept in sync with the block in structured_intent_executor (mirror test —
    if the source block is reverted/changed, this test should be updated).
    """
    _target = parsed.get("target", {})
    if "resolved_url" in parsed:
        if not _target.get("resolved_url"):
            _target["resolved_url"] = parsed.pop("resolved_url")
        else:
            parsed.pop("resolved_url")
        parsed["target"] = _target
    if "resolved_menu_path" in parsed:
        if not _target.get("resolved_menu_path"):
            _target["resolved_menu_path"] = parsed.pop("resolved_menu_path")
        else:
            parsed.pop("resolved_menu_path")
        parsed["target"] = _target
    return parsed


def test_flat_resolved_url_moves_to_target():
    """Flat root-level resolved_url must land in target.resolved_url."""
    # This is the exact shape C# FastPath sends (flat, learned-capability merge)
    intent = {
        "context": "menu",
        "action": "navigate",
        "target_type": "menu_item",
        "label": "header menu",
        "value": "Dashboard",
        "wait_navigation": True,
        "resolved_url": "?view=dashboard",
        "resolved_menu_path": "Dashboard",
    }
    parsed = _apply_flat_resolved_url_move(intent)

    assert parsed["target"]["resolved_url"] == "?view=dashboard", (
        "resolved_url must be moved from root to target — page_template reads "
        "_target.get('resolved_url'); if left at root the template falls back "
        "to label matching and fails on view-switch-only navigation targets"
    )
    assert "resolved_url" not in parsed, "root-level resolved_url must be removed after move"
    assert parsed["target"]["resolved_menu_path"] == "Dashboard"
    assert "resolved_menu_path" not in parsed


def test_nested_resolved_url_wins_over_flat():
    """Nested target.resolved_url is authoritative; flat root copy is dropped."""
    intent = {
        "action": "navigate",
        "target": {"type": "menu_item", "resolved_url": "?view=reports"},
        "resolved_url": "?view=stale",
    }
    parsed = _apply_flat_resolved_url_move(intent)

    assert parsed["target"]["resolved_url"] == "?view=stale" and False or parsed["target"]["resolved_url"] == "?view=reports", (
        "nested value must win (current step authoritative contract)"
    )
    assert "resolved_url" not in parsed


def test_no_resolved_url_field_is_noop():
    """Intent without resolved_url fields passes through untouched."""
    intent = {
        "action": "click",
        "target": {"type": "button", "semantic_locator": {"label": "Submit"}},
    }
    parsed = _apply_flat_resolved_url_move(dict(intent))
    assert parsed == intent


def test_source_block_present_in_registry():
    """The real nl_tools_registry source must contain the fix marker."""
    src = (_PROJECT_ROOT / "src" / "mcp_server" / "nl_tools_registry.py").read_text(
        encoding="utf-8"
    )
    assert "P-Fix-FlatResolvedUrl" in src, (
        "P-Fix-FlatResolvedUrl block missing in nl_tools_registry.py — "
        "flat resolved_url from C# FastPath will stay at root and "
        "page_template resolved_url fast-path will never fire"
    )
    # The move must reference target dict, not semantic_locator
    assert '_target["resolved_url"] = parsed.pop("resolved_url")' in src


def test_intent_models_normalization_still_mirrors():
    """intent_models.normalize_flat_to_nested keeps the same nested-wins move
    (both entry points must agree on where resolved_url lives)."""
    from src.mcp_server.intent_models import normalize_flat_to_nested

    data = {
        "action": "navigate",
        "resolved_url": "?view=dashboard",
        "resolved_menu_path": "Dashboard",
    }
    normalized = normalize_flat_to_nested(data)
    assert normalized["target"]["resolved_url"] == "?view=dashboard"
    assert normalized["target"]["resolved_menu_path"] == "Dashboard"
    assert "resolved_url" not in normalized


def test_generated_script_contains_resolved_url_fast_path():
    """End-to-end: dealforce page executor build for navigate with
    target.resolved_url must emit the goto fast-path (not just label match)."""
    from src.mcp_server.projects.dealforce.page_executor import (
        build_dealforce_page_executor_sample_code,
    )

    intent = {
        "action": "navigate",
        "target": {
            "type": "menu_item",
            "resolved_url": "?view=dashboard",
            "semantic_locator": {"context": "menu", "label": "header menu"},
        },
        "value": "Dashboard",
    }
    code = build_dealforce_page_executor_sample_code(json.dumps(intent))
    assert "resolved_url" in code, (
        "generated navigate script must contain the resolved_url fast-path "
        "from the dealforce page_template P-Fix-ResolvedUrlFastPath"
    )
    assert "_resolved_url" in code


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
