"""Contract test for P-Fix-SingleTokenExists — row_filter_match exists-semantics.

Background:
  runGuid=9cb0a58f Step7 "Verify ['test'608474] in [Service Details]" failed
  with "Filter mismatch: 33 of 34 rows do not match filter criteria" even though
  matched_count=1 (the newly created row was found).

  Root cause: verify_runtime.py.tpl's row_filter_match branch only applied
  exists-semantics (1 match = pass, other rows are pre-existing data) when:
    1. C# backend injected expected_values (CrossStepAutoLink), OR
    2. filter_tokens had > 1 token (P-MultiValueExists)

  Chained-locator pattern "Verify [X] in [Y]" produces filter_tokens=[X] (length 1)
  and NO expected_values (verifyText lacks "appears"/"contains"/"exists" keywords
  that trigger CrossStepAutoLink). So _cross_step_values stayed empty, and the
  fail branch fired: `if _mismatched_rows and not (_cross_step_values and _matched_rows)`.

  Fix: verify_runtime.py.tpl now also applies exists-semantics for single-token
  filter when container_anchor.heading is present (chained-locator signal).

  This test verifies normalize_verify_intent correctly preserves container_anchor
  for chained-locator patterns, and does NOT add it for filtered-results patterns.
  The presence/absence of container_anchor is the signal verify_runtime uses to
  distinguish exists (chained-locator) from all-match (filtered-results).

Cross-project scenarios covered:
  - centrifuge_pricing: "Verify ['test'608474] in [Service Details]" (chained-locator)
  - oneforma: "Verify 'E2E' in [User List]" (chained-locator)
  - flow: "Verify the new record appears in the table" (CrossStepAutoLink, no anchor)
  - all projects: "table filters to show only 'Active' entries" (filtered-results, no anchor)
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

# Load verify_intent.py directly (bypass mcp_server package to avoid circular import)
_SRC = Path(__file__).resolve().parents[2] / "src"
_MOD_PATH = _SRC / "mcp_server" / "verify_engine" / "verify_intent.py"
_spec = importlib.util.spec_from_file_location("_verify_intent_exists", _MOD_PATH)
_mod = importlib.util.module_from_spec(_spec)
sys.modules["_verify_intent_exists"] = _mod
_spec.loader.exec_module(_mod)
normalize_verify_intent = _mod.normalize_verify_intent  # noqa: E402


# ── Chained-locator pattern: container_anchor MUST be present ──
# verify_runtime uses container_anchor.heading to apply exists-semantics for
# single-token filter_tokens. Without it, single-token + mismatched_rows = fail.


def test_chained_locator_single_token_has_container_anchor():
    """P-Fix-SingleTokenExists: 'Verify [X] in [Y]' must preserve container_anchor.

    This is the centrifuge_pricing Service Details scenario. The verify step
    has a single value token ('test'608474) and a container_anchor pointing to
    the "Service Details" section. verify_runtime needs container_anchor.heading
    to apply exists-semantics (1 match = pass).
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'608474",
        "expected": True,
        "container_anchor": {"heading": "Service Details", "container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'608474] in [Service Details]")
    sem = result["target"]["semantic_locator"]
    ca = sem.get("container_anchor", {})
    assert ca.get("heading") == "Service Details", (
        "Chained-locator must have container_anchor.heading — "
        "verify_runtime uses it to apply exists-semantics for single-token filter"
    )
    assert result["assertion"]["type"] == "row_filter_match"


def test_chained_locator_oneforma_user_list():
    """OneForma scenario: 'Verify 'E2E' in [User List]' with container_anchor.

    Same pattern as centrifuge_pricing but different project. The key signal
    is container_anchor.heading="User List" which tells verify_runtime to
    find the User List table and apply exists-semantics.
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "E2E",
        "expected": True,
        "container_anchor": {"heading": "User List", "container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify 'E2E' in [User List]")
    sem = result["target"]["semantic_locator"]
    ca = sem.get("container_anchor", {})
    assert ca.get("heading") == "User List", (
        "container_anchor.heading must be preserved for exists-semantics"
    )
    assert result["assertion"]["type"] == "row_filter_match"


def test_chained_locator_flow_process_list():
    """Flow scenario: 'Verify ['test'123] in [Process List]' with container_anchor."""
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'123",
        "expected": True,
        "container_anchor": {"heading": "Process List", "container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'123] in [Process List]")
    sem = result["target"]["semantic_locator"]
    assert sem.get("container_anchor", {}).get("heading") == "Process List"
    assert result["assertion"]["type"] == "row_filter_match"


def test_chained_locator_ups_rate_card():
    """UPS scenario: 'Verify ['test'456] in [Rate Card]' with container_anchor."""
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'456",
        "expected": True,
        "container_anchor": {"heading": "Rate Card", "container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'456] in [Rate Card]")
    sem = result["target"]["semantic_locator"]
    assert sem.get("container_anchor", {}).get("heading") == "Rate Card"
    assert result["assertion"]["type"] == "row_filter_match"


def test_chained_locator_intune_device_list():
    """Intune scenario: 'Verify ['test'789] in [Device List]' with container_anchor."""
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'789",
        "expected": True,
        "container_anchor": {"heading": "Device List", "container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'789] in [Device List]")
    sem = result["target"]["semantic_locator"]
    assert sem.get("container_anchor", {}).get("heading") == "Device List"
    assert result["assertion"]["type"] == "row_filter_match"


# ── Filtered-results pattern: container_anchor MUST be absent ──
# These are all-rows-must-match scenarios. verify_runtime must NOT apply
# exists-semantics (mismatched rows SHOULD fail). The absence of
# container_anchor is the signal to keep all-match semantics.


def test_filtered_results_no_container_anchor():
    """'Table filters to show entries matching criteria' → no container_anchor.

    This is all-rows-must-match semantics: every visible row must match the
    filter. If any row doesn't match, the verify should FAIL. The absence of
    container_anchor tells verify_runtime to keep all-match logic.
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "Active",
        "expected": True,
    }
    result = normalize_verify_intent(
        raw,
        "table filters to show entries matching 'Active' criteria",
    )
    sem = result["target"]["semantic_locator"]
    assert "container_anchor" not in sem, (
        "Filtered-results must NOT have container_anchor — "
        "verify_runtime uses its absence to keep all-match semantics"
    )
    assert result["assertion"]["type"] == "row_filter_match"


def test_filtered_results_single_token_no_anchor():
    """'Table filters to show only 'Active' entries' → single token, no anchor.

    Critical: single-token filter without container_anchor must NOT get
    exists-semantics. If 5 of 30 rows are 'Inactive', the verify should FAIL
    (all rows must match). container_anchor absence preserves all-match logic.
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "Active",
        "expected": True,
    }
    result = normalize_verify_intent(
        raw,
        "table filters to show only 'Active' entries",
    )
    sem = result["target"]["semantic_locator"]
    assert "container_anchor" not in sem, (
        "Single-token filtered-results without container_anchor must NOT get "
        "exists-semantics — mismatched rows should fail (all-match semantics)"
    )


def test_rows_not_matching_no_container_anchor():
    """'Rows not matching X are not present' → no container_anchor, all-match.

    This is all-rows-must-match: every row must match X. container_anchor
    absence ensures verify_runtime keeps all-match logic.
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "Completed",
        "expected": True,
    }
    result = normalize_verify_intent(
        raw,
        "rows not matching 'Completed' are not present",
    )
    sem = result["target"]["semantic_locator"]
    assert "container_anchor" not in sem
    assert result["assertion"]["type"] == "row_filter_match"


# ── CrossStepAutoLink pattern: expected_values injected, no container_anchor ──
# When C# backend injects expected_values (verifyText has "appears"/"contains"),
# verify_runtime uses expected_values for exists-semantics regardless of
# container_anchor. These tests verify the intent has no container_anchor
# (since CrossStepAutoLink doesn't set one) but has expected_values.


def test_cross_step_autolink_appears_no_anchor():
    """'Verify new combination appears in table' → CrossStepAutoLink, no anchor.

    CrossStepAutoLink injects expected_values from prior steps. verify_runtime
    uses expected_values (not container_anchor) for exists-semantics here.
    The intent may produce row_filter_match OR visible (depending on NL parsing),
    but should not rely on container_anchor for exists-semantics.
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "new combination",
        "expected": True,
    }
    result = normalize_verify_intent(
        raw,
        "Verify the new combination appears in the combinations table",
    )
    sem = result["target"]["semantic_locator"]
    # CrossStepAutoLink doesn't set container_anchor — expected_values is the
    # exists-semantics signal instead.
    assert "container_anchor" not in sem or not sem.get("container_anchor", {}).get("heading"), (
        "CrossStepAutoLink pattern should not rely on container_anchor for exists-semantics"
    )
    # "appears" may produce row_filter_match or visible — both are valid
    # depending on NL parsing. The key assertion is no container_anchor.
    _assertion_type = result["assertion"]["type"]
    assert _assertion_type in ("row_filter_match", "visible", "text"), (
        f"Unexpected assertion type for 'appears' pattern: {_assertion_type}"
    )


# ── exists-semantics decision function (mirrors verify_runtime logic) ──
# This is a contract test for the decision logic in verify_runtime.py.tpl:
#   _apply_exists_semantics = len(_filter_tokens) > 1 or bool(_container_heading)
# We can't import verify_runtime.py.tpl (it's a template), but we test the
# equivalent logic here to document the contract.


def _should_apply_exists_semantics(filter_token_count: int, has_container_heading: bool) -> bool:
    """Mirror of verify_runtime.py.tpl's exists-semantics decision logic.

    Returns True when row_filter_match should use exists-semantics
    (1 match = pass, other rows are pre-existing data).
    Returns False when all rows must match (mismatched = fail).

    IMPORTANT: Mirrors verify_runtime's `if not _cross_step_values and
    len(_filter_tokens) >= 1:` gate — 0 tokens never applies exists-semantics.
    """
    if filter_token_count < 1:
        return False
    return filter_token_count > 1 or has_container_heading


def test_exists_semantics_decision_chained_locator():
    """Single token + container_anchor → exists (chained-locator)."""
    assert _should_apply_exists_semantics(filter_token_count=1, has_container_heading=True) is True


def test_exists_semantics_decision_multi_token():
    """Multiple tokens → exists (P-MultiValueExists, unchanged)."""
    assert _should_apply_exists_semantics(filter_token_count=3, has_container_heading=False) is True
    assert _should_apply_exists_semantics(filter_token_count=2, has_container_heading=False) is True


def test_exists_semantics_decision_single_token_no_anchor():
    """Single token + no container_anchor → all-match (filtered-results, FAIL on mismatch).

    This is the critical guard: prevents false-pass on "table filters to show
    only 'Active' entries" when 5 of 30 rows are 'Inactive'.
    """
    assert _should_apply_exists_semantics(filter_token_count=1, has_container_heading=False) is False


def test_exists_semantics_decision_zero_tokens():
    """Zero tokens → all-match (edge case, should not apply exists)."""
    assert _should_apply_exists_semantics(filter_token_count=0, has_container_heading=False) is False
    assert _should_apply_exists_semantics(filter_token_count=0, has_container_heading=True) is False


def test_exists_semantics_decision_multi_token_with_anchor():
    """Multiple tokens + container_anchor → exists (both signals present)."""
    assert _should_apply_exists_semantics(filter_token_count=3, has_container_heading=True) is True


# ── PascalCase normalization regression guard ──


def test_pascalcase_container_anchor_normalized_for_exists_semantics():
    """PascalCase container_anchor must be normalized so heading is readable.

    If PascalCase 'Heading' is not normalized to 'heading',
    _container_heading would be empty → exists-semantics would NOT apply
    even though container_anchor was provided. This test guards the
    normalization chain: PascalCase → camelCase → heading readable →
    exists-semantics applies.
    """
    raw = {
        "context": "table",
        "action": "verify",
        "target_type": "row",
        "value": "'test'999888",
        "expected": True,
        "container_anchor": {"Heading": "Service Details", "Container_type": "container"},
    }
    result = normalize_verify_intent(raw, "Verify ['test'999888] in [Service Details]")
    sem = result["target"]["semantic_locator"]
    ca = sem.get("container_anchor", {})
    heading = ca.get("heading", "")
    # If heading is empty, exists-semantics won't apply in verify_runtime
    assert heading == "Service Details", (
        f"PascalCase normalization failed — heading='{heading}' (empty means "
        f"exists-semantics won't trigger for single-token chained-locator). "
        f"Got container_anchor: {ca}"
    )
    # Verify the decision logic would apply exists-semantics
    assert _should_apply_exists_semantics(filter_token_count=1, has_container_heading=bool(heading)) is True
