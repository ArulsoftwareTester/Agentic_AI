"""Standalone test: validate Check 12 catches the runGuid=ca31cc97 Step 1 bug.

Evidence (2026-08-10 20:34:28):
  Action: "Select 'Testing Coworker' in project navigator"
  LLM-parsed intent_hint (WRONG):
    {
      "context": "menu",
      "action": "select",
      "target_type": "menu_item",
      "label": "project navigator",     ← WRONG (should be "Testing Coworker")
      "value": "Testing Coworker",       ← WRONG (should not have value)
      "wait_navigation": false           ← WRONG (should be true)
    }
  Expected (CORRECT):
    {
      "context": "menu",
      "action": "navigate",
      "target_type": "menu_item",
      "label": "Testing Coworker",
      "wait_navigation": true
    }

This test verifies Check 12 predicts this conflict BEFORE the runtime
Standardize prompt ever sees the action.
"""
import sys
from pathlib import Path

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._99_audit.standardize_ambiguity_linter import (
    check_standardize_ambiguity,
)


def test_real_bug_ca31cc97_step1():
    """The exact action text from runGuid=ca31cc97 Step 1."""
    action = "Select 'Testing Coworker' in project navigator"
    passed, msg, is_warning = check_standardize_ambiguity(action)

    # Check 12 must predict a conflict (WARNING)
    assert is_warning, (
        f"Check 12 should predict AMBIG-1 conflict for: {action!r}. "
        f"Got: passed={passed}, msg={msg!r}, is_warning={is_warning}"
    )
    assert "AMBIG-1" in msg, f"Expected AMBIG-1 in message, got: {msg!r}"
    assert "project navigator" in msg, (
        f"Message should mention 'project navigator' as the misclassified region. "
        f"Got: {msg!r}"
    )
    assert "Testing Coworker" in msg, (
        f"Message should mention 'Testing Coworker' as the correct label. "
        f"Got: {msg!r}"
    )
    assert "navigate" in msg, (
        f"Message should suggest action=navigate. Got: {msg!r}"
    )
    assert "menu_item" in msg, (
        f"Message should suggest target_type=menu_item. Got: {msg!r}"
    )
    print(f"[OK] Check 12 caught the bug:")
    print(f"  Action: {action}")
    print(f"  Warning: {msg[:200]}...")


def test_variants_of_select_in_region():
    """Multiple phrasings of the same bug pattern."""
    variants = [
        "Select 'OneForma' in sidebar",
        "Select 'Admin Panel' in navigation",
        "Select 'User Profile' in navbar",
        "Select 'Dashboard' in header menu",
    ]
    for action in variants:
        passed, msg, is_warning = check_standardize_ambiguity(action)
        assert is_warning, f"Should catch: {action!r}"
        assert "AMBIG-1" in msg, f"Should be AMBIG-1: {action!r}"
        print(f"[OK] {action!r} → AMBIG-1")


def test_legitimate_select_does_not_warn():
    """Form-field selects should NOT trigger AMBIG-1."""
    legit = [
        "Select 'In Progress' from 'Status' dropdown",
        "Select 'Yes' for 'Is Certification Required?'",
        "Check the 'Enable notifications' option in 'Preferences'",
    ]
    for action in legit:
        passed, msg, is_warning = check_standardize_ambiguity(action)
        # AMBIG-3 may trigger for dropdown — that's OK, it's a different warning
        if is_warning and "AMBIG-1" in msg:
            raise AssertionError(
                f"Legitimate form select should NOT trigger AMBIG-1: {action!r}. "
                f"Got: {msg!r}"
            )
        print(f"[OK] {action!r} (no AMBIG-1 false positive)")


def test_plain_actions_pass():
    """Unambiguous actions should pass cleanly."""
    plain = [
        "Click 'Save' button",
        "Click 'Add Service' button in [Services] card",
        "Click 'Edit' icon in [Order #123] row",
        "Fill 'test123' into the search input field",
        "Verify 'Test Case Library' is visible",
        "Navigate to TestCase page",
    ]
    for action in plain:
        passed, msg, is_warning = check_standardize_ambiguity(action)
        assert not is_warning, (
            f"Plain action should not warn: {action!r}. Got: {msg!r}"
        )
        assert passed, f"Plain action should pass: {action!r}"
        print(f"[OK] {action!r} (clean pass)")


if __name__ == "__main__":
    print("=== Test 1: Real bug (runGuid=ca31cc97 Step 1) ===")
    test_real_bug_ca31cc97_step1()
    print()
    print("=== Test 2: Variants ===")
    test_variants_of_select_in_region()
    print()
    print("=== Test 3: Legitimate selects (no false positive) ===")
    test_legitimate_select_does_not_warn()
    print()
    print("=== Test 4: Plain actions ===")
    test_plain_actions_pass()
    print()
    print("ALL TESTS PASSED")
