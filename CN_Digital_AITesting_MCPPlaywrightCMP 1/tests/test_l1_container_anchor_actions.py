"""Verify L1_container_anchor strategy supports click/fill/verify actions.

P-ExpandDNA: Extended _build_dna_script_l1_container to support 3 action types:
  - click (default): for table_action_button
  - fill: for form_input_field (requires value param)
  - verify: for drawer_visible (returns pass/fail JSON)

This test guards against regression and verifies the generated scripts contain
the correct Playwright operations for each action type.
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

# Avoid circular import by importing the function directly
# _build_dna_script_l1_container is in nl_tools_registry.py
from src.mcp_server.nl_tools_registry import _build_dna_script_l1_container


class TestL1ContainerAnchorClickAction:
    """Verify click action (default) for table_action_button DNA."""

    def test_click_generates_click_script(self):
        """Action=click generates script with target.click()."""
        params = {
            "container_selector": "table",
            "target_role": "button",
            "target_text_pattern": "Remove",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        assert "await target.click()" in script
        assert "action=click" in script

    def test_click_default_when_no_action(self):
        """When action not specified, defaults to click (backward compat)."""
        params = {
            "container_selector": "table",
            "target_role": "button",
            "target_text_pattern": "Edit",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        assert "await target.click()" in script
        assert "action=click" in script  # default

    def test_click_no_fill_operation(self):
        """Click script must NOT contain fill()."""
        params = {
            "container_selector": "table",
            "target_role": "button",
            "target_text_pattern": "Delete",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        assert "fill(" not in script

    def test_click_no_verify_operation(self):
        """Click script must NOT contain verify_result."""
        params = {
            "container_selector": "table",
            "target_role": "button",
            "target_text_pattern": "View",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        assert "verify_result" not in script


class TestL1ContainerAnchorFillAction:
    """Verify fill action for form_input_field DNA."""

    def test_fill_generates_fill_script(self):
        """Action=fill generates script with target.fill(value)."""
        params = {
            "container_selector": "form",
            "target_role": "textbox",
            "target_text_pattern": "From Library",
            "action": "fill",
            "value": "{AutoTest-1785569287}",
        }
        script = _build_dna_script_l1_container(params, "form_input_field")
        assert script is not None
        assert "await target.fill(" in script
        assert "{AutoTest-1785569287}" in script
        assert "action=fill" in script

    def test_fill_no_click_operation(self):
        """Fill script must NOT contain click()."""
        params = {
            "container_selector": "form",
            "target_role": "textbox",
            "target_text_pattern": "Name",
            "action": "fill",
            "value": "test",
        }
        script = _build_dna_script_l1_container(params, "form_input_field")
        assert script is not None
        assert "target.click()" not in script

    def test_fill_missing_value_returns_none(self):
        """Action=fill without value param returns None."""
        params = {
            "container_selector": "form",
            "target_role": "textbox",
            "target_text_pattern": "Name",
            "action": "fill",
            # no "value" key
        }
        script = _build_dna_script_l1_container(params, "form_input_field")
        assert script is None

    def test_fill_empty_value_returns_none(self):
        """Action=fill with empty value returns None."""
        params = {
            "container_selector": "form",
            "target_role": "textbox",
            "target_text_pattern": "Name",
            "action": "fill",
            "value": "",
        }
        script = _build_dna_script_l1_container(params, "form_input_field")
        assert script is None


class TestL1ContainerAnchorVerifyAction:
    """Verify verify action for drawer_visible DNA."""

    def test_verify_generates_verify_script(self):
        """Action=verify generates script with verify_result."""
        params = {
            "container_selector": ".ai-testing-drawer-header",
            "target_role": "heading",
            "target_text_pattern": "Dynamic Execution Plan",
            "action": "verify",
        }
        script = _build_dna_script_l1_container(params, "drawer_visible")
        assert script is not None
        assert "verify_result" in script
        assert "verify_message" in script
        assert "action=verify" in script

    def test_verify_no_click_operation(self):
        """Verify script must NOT contain click()."""
        params = {
            "container_selector": ".ai-testing-drawer-header",
            "target_role": "heading",
            "target_text_pattern": "Test",
            "action": "verify",
        }
        script = _build_dna_script_l1_container(params, "drawer_visible")
        assert script is not None
        assert "target.click()" not in script

    def test_verify_no_fill_operation(self):
        """Verify script must NOT contain fill()."""
        params = {
            "container_selector": ".ai-testing-drawer-header",
            "target_role": "heading",
            "target_text_pattern": "Test",
            "action": "verify",
        }
        script = _build_dna_script_l1_container(params, "drawer_visible")
        assert script is not None
        assert "fill(" not in script

    def test_verify_returns_json_result(self):
        """Verify script must return JSON with status and message."""
        params = {
            "container_selector": ".drawer",
            "target_role": "heading",
            "target_text_pattern": "Title",
            "action": "verify",
        }
        script = _build_dna_script_l1_container(params, "drawer_visible")
        assert script is not None
        assert "json.dumps" in script
        assert "status" in script
        assert "message" in script


class TestL1ContainerAnchorErrorHandling:
    """Verify error handling for invalid params and unsupported actions."""

    def test_unsupported_action_returns_none(self):
        """Unsupported action returns None."""
        params = {
            "container_selector": "table",
            "target_role": "button",
            "target_text_pattern": "X",
            "action": "scroll",  # unsupported
        }
        script = _build_dna_script_l1_container(params, "test_dna")
        assert script is None

    def test_missing_container_selector_returns_none(self):
        """Missing container_selector returns None."""
        params = {
            "target_role": "button",
            "target_text_pattern": "X",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "test_dna")
        assert script is None

    def test_missing_target_text_pattern_returns_none(self):
        """Missing target_text_pattern returns None."""
        params = {
            "container_selector": "table",
            "target_role": "button",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "test_dna")
        assert script is None

    def test_empty_params_returns_none(self):
        """Empty params returns None."""
        script = _build_dna_script_l1_container({}, "test_dna")
        assert script is None


class TestL1ContainerAnchorHeadingFilter:
    """Verify container_anchor.heading filters multiple containers (P-ExpandDNA).

    When container_anchor.heading is present and non-empty, the generated
    script iterates all containers matching container_selector and selects
    the one whose heading text matches. This disambiguates pages with
    multiple <table> elements (e.g., "Click 'Remove' button in 'Site' table").

    When container_anchor is absent or heading is empty, the script falls
    back to .first (backward compatible with single-container pages).
    """

    def test_container_anchor_heading_generates_filtering_script(self):
        """When container_anchor.heading is present, script filters by heading."""
        params = {
            "container_selector": "table",
            "container_anchor": {"heading": "Site"},
            "target_role": "button",
            "target_text_pattern": "Remove",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        # Heading filter logic must be present (not just .first)
        assert "containers = page.locator(container_selector)" in script
        assert "container_anchor_heading = 'Site'" in script
        assert "for _i in range(_count)" in script
        assert "get_by_role('heading', name=container_anchor_heading)" in script
        # Fallback to .first when no heading match found
        assert "if container is None:" in script
        assert "containers.first" in script
        # Must NOT use the simple .first shortcut on container
        assert "container = page.locator(container_selector).first" not in script

    def test_no_container_anchor_falls_back_to_first(self):
        """When container_anchor is absent, script uses .first (backward compat)."""
        params = {
            "container_selector": "table",
            "target_role": "button",
            "target_text_pattern": "Remove",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        # Must use the simple .first shortcut (backward compat)
        assert "container = page.locator(container_selector).first" in script
        # Must NOT contain heading filter logic
        assert "container_anchor_heading" not in script
        assert "containers = page.locator(container_selector)" not in script
        assert "for _i in range(_count)" not in script

    def test_container_anchor_heading_empty_string_falls_back_to_first(self):
        """When container_anchor.heading is empty string, fallback to .first."""
        params = {
            "container_selector": "table",
            "container_anchor": {"heading": ""},
            "target_role": "button",
            "target_text_pattern": "Remove",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        # Must use the simple .first shortcut (backward compat)
        assert "container = page.locator(container_selector).first" in script
        # Must NOT contain heading filter logic
        assert "container_anchor_heading" not in script
        assert "containers = page.locator(container_selector)" not in script

    def test_container_anchor_heading_unsubstituted_placeholder_falls_back_to_first(self):
        """When container_anchor.heading is an unsubstituted placeholder (e.g.,
        '{table_heading}' left intact because dna_params omitted the key),
        fallback to .first. This guards the real runtime path where
        _substitute_string leaves missing-key placeholders intact.
        """
        params = {
            "container_selector": "table",
            "container_anchor": {"heading": "{table_heading}"},
            "target_role": "button",
            "target_text_pattern": "Remove",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        # Must use the simple .first shortcut (placeholder treated as empty)
        assert "container = page.locator(container_selector).first" in script
        # Must NOT contain heading filter logic
        assert "container_anchor_heading" not in script
        assert "containers = page.locator(container_selector)" not in script

    def test_container_anchor_heading_non_string_falls_back_to_first(self):
        """When container_anchor.heading is a non-string (e.g., None), fallback
        to .first. Defensive: YAML may parse empty heading as None."""
        params = {
            "container_selector": "table",
            "container_anchor": {"heading": None},
            "target_role": "button",
            "target_text_pattern": "Remove",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        # Must use the simple .first shortcut (backward compat)
        assert "container = page.locator(container_selector).first" in script
        assert "container_anchor_heading" not in script

    def test_container_anchor_not_dict_falls_back_to_first(self):
        """When container_anchor is present but not a dict (e.g., a string),
        fallback to .first. Defensive against malformed DNA config."""
        params = {
            "container_selector": "table",
            "container_anchor": "Site",  # not a dict
            "target_role": "button",
            "target_text_pattern": "Remove",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        # Must use the simple .first shortcut (backward compat)
        assert "container = page.locator(container_selector).first" in script
        assert "container_anchor_heading" not in script

    def test_heading_filter_preserves_click_action(self):
        """Heading filter branch must still produce a valid click action body."""
        params = {
            "container_selector": "table",
            "container_anchor": {"heading": "Users"},
            "target_role": "button",
            "target_text_pattern": "Delete",
            "action": "click",
        }
        script = _build_dna_script_l1_container(params, "table_action_button")
        assert script is not None
        # Click body must be present after the heading-filter header
        assert "await target.click()" in script
        assert "action=click" in script

    def test_heading_filter_preserves_fill_action(self):
        """Heading filter branch must still produce a valid fill action body."""
        params = {
            "container_selector": "form",
            "container_anchor": {"heading": "Profile"},
            "target_role": "textbox",
            "target_text_pattern": "Name",
            "action": "fill",
            "value": "Alice",
        }
        script = _build_dna_script_l1_container(params, "form_input_field")
        assert script is not None
        # Fill body must be present after the heading-filter header
        assert "await target.fill('Alice')" in script
        assert "action=fill" in script

    def test_heading_filter_preserves_verify_action(self):
        """Heading filter branch must still produce a valid verify action body."""
        params = {
            "container_selector": ".drawer",
            "container_anchor": {"heading": "Settings"},
            "target_role": "heading",
            "target_text_pattern": "Title",
            "action": "verify",
        }
        script = _build_dna_script_l1_container(params, "drawer_visible")
        assert script is not None
        # Verify body must be present after the heading-filter header
        assert "verify_result" in script
        assert "action=verify" in script


if __name__ == "__main__":
    # Run tests manually
    import pytest
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
