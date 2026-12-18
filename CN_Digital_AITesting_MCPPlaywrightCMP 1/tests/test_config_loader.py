"""
Unit tests for config_loader.py — profile loading, merging, project detection.
"""
import os
import sys
import time
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.mcp_server.config_loader import (
    detect_project,
    get_scan_profile,
    get_locator_profile,
    clear_cache,
    _deep_merge,
    _load_yaml,
)


class TestDetectProject:
    """Test project detection from URL."""

    def test_detect_oneforma(self):
        assert detect_project(url="https://oneforma.com/dashboard") == "oneforma"
        assert detect_project(url="https://app.oneforma.com/home") == "oneforma"
        assert detect_project(url="https://stg-web.oneforma.com/test") == "oneforma"

    def test_detect_flow(self):
        assert detect_project(url="https://flow-qa.centific.com/tms/document") == "flow"
        assert detect_project(url="https://flow.centific.com/dashboard") == "flow"
        assert detect_project(url="https://make.powerautomate.com/flow") == "flow"

    def test_detect_default_fallback(self):
        assert detect_project(url="https://example.com") == "default"
        assert detect_project(url="https://google.com") == "default"

    def test_detect_empty_url(self):
        assert detect_project(url=None) == "default"
        assert detect_project(url="") == "default"

    def test_detect_with_page_object(self):
        """Test detection using Playwright Page-like object."""
        mock_page = MagicMock()
        mock_page.url = "https://flow-qa.centific.com/tms/document/edit"
        assert detect_project(page=mock_page) == "flow"

        mock_page.url = "https://oneforma.com/projects"
        assert detect_project(page=mock_page) == "oneforma"

    def test_detect_case_insensitive(self):
        assert detect_project(url="https://ONEFORMA.COM/Test") == "oneforma"
        assert detect_project(url="https://Flow-QA.Centific.com/test") == "flow"

    def test_detect_centrifuge_pricing(self):
        assert detect_project(url="https://centrifuge-dev.azurewebsites.net/dashboard") == "centrifuge_pricing"
        assert detect_project(url="https://centrifuge.azurewebsites.net/auth") == "centrifuge_pricing"


class TestGetScanProfile:
    """Test scan profile loading and merging."""

    def setup_method(self):
        clear_cache()

    def test_load_default_profile(self):
        profile = get_scan_profile(project="default")
        assert profile is not None
        assert profile["version"] == 1
        assert profile["profile_name"] == "default"
        assert "categories" in profile

    def test_default_profile_has_all_categories(self):
        profile = get_scan_profile(project="default")
        categories = profile["categories"]
        expected_categories = [
            "buttons",
            "inputs",
            "toolbar_icons",
            "img_elements",
            "bg_image_elements",
            "svg_elements",
            "search_button_area",
            "iframes",
            "dropdown_labels",
            "table_actions",
            "modals",
            "link_diagnostics",
        ]
        for cat in expected_categories:
            assert cat in categories, f"Missing category: {cat}"

    def test_load_flow_profile_with_merge(self):
        """Flow profile should merge with default — have both default and flow categories."""
        profile = get_scan_profile(project="flow")
        assert profile is not None
        # Default categories should be present (merged)
        assert "buttons" in profile["categories"]
        assert "toolbar_icons" in profile["categories"]
        # Flow-specific category should be present
        assert "flow_document_icons" in profile["categories"]

    def test_load_oneforma_profile_with_merge(self):
        profile = get_scan_profile(project="oneforma")
        assert profile is not None
        assert "buttons" in profile["categories"]
        # oneforma_el_icons was removed during scan_engine refactor;
        # just verify the profile loads with at least buttons category

    def test_nonexistent_project_falls_back_to_default(self):
        """Nonexistent project YAML should fall back to default only."""
        profile = get_scan_profile(project="nonexistent")
        assert profile is not None
        assert "buttons" in profile["categories"]


class TestGetLocatorProfile:
    """Test locator profile loading and merging."""

    def setup_method(self):
        clear_cache()

    def test_load_default_locator_profile(self):
        profile = get_locator_profile(project="default")
        assert profile is not None
        assert "icon_strategies" in profile
        assert "button_strategies" in profile
        assert "link_strategies" in profile

    def test_default_has_icon_strategies(self):
        profile = get_locator_profile(project="default")
        strategies = profile["icon_strategies"]
        strategy_names = [s["name"] for s in strategies]
        assert "icon_class_plus_aria" in strategy_names
        assert "class_based_match" in strategy_names
        assert "tooltip_based" in strategy_names
        assert "toolbar_sibling_scan" in strategy_names
        assert "iframe_search" in strategy_names

    def test_flow_locator_profile_merged(self):
        """Flow profile should append strategies to default."""
        profile = get_locator_profile(project="flow")
        strategies = profile["icon_strategies"]
        strategy_names = [s["name"] for s in strategies]
        # Default strategies present
        assert "class_based_match" in strategy_names
        # Flow-specific strategy appended
        assert "flow_document_header_switch" in strategy_names

    def test_oneforma_locator_profile_merged(self):
        profile = get_locator_profile(project="oneforma")
        strategies = profile["icon_strategies"]
        strategy_names = [s["name"] for s in strategies]
        assert "oneforma_el_icon" in strategy_names

    def test_centrifuge_scan_profile_merged(self):
        profile = get_scan_profile(project="centrifuge_pricing")
        assert "buttons" in profile["categories"]
        assert "centrifuge_admin_tabs" in profile["categories"]

    def test_centrifuge_locator_profile_merged(self):
        profile = get_locator_profile(project="centrifuge_pricing")
        btn_names = [s["name"] for s in profile["button_strategies"]]
        assert "centrifuge_text_button" in btn_names


class TestDeepMerge:
    """Test deep merge logic."""

    def test_merge_dicts(self):
        base = {"a": 1, "b": {"c": 2, "d": 3}}
        override = {"b": {"d": 4, "e": 5}, "f": 6}
        result = _deep_merge(base, override)
        assert result == {"a": 1, "b": {"c": 2, "d": 4, "e": 5}, "f": 6}

    def test_merge_lists_concatenation(self):
        base = {"strategies": [{"name": "a"}, {"name": "b"}]}
        override = {"strategies": [{"name": "c"}]}
        result = _deep_merge(base, override)
        assert len(result["strategies"]) == 3
        assert result["strategies"][2]["name"] == "c"

    def test_merge_scalar_override(self):
        base = {"version": 1, "name": "default"}
        override = {"name": "flow"}
        result = _deep_merge(base, override)
        assert result["version"] == 1
        assert result["name"] == "flow"

    def test_merge_empty_override(self):
        base = {"a": 1, "b": 2}
        result = _deep_merge(base, {})
        assert result == base

    def test_merge_empty_base(self):
        override = {"a": 1}
        result = _deep_merge({}, override)
        assert result == override


class TestConfigCache:
    """Test config caching and mtime-based reload."""

    def setup_method(self):
        clear_cache()

    def test_cache_returns_same_object(self):
        """Second call should return cached object (same reference)."""
        p1 = get_scan_profile(project="default")
        p2 = get_scan_profile(project="default")
        assert p1 is p2  # Same object reference (cached)

    def test_clear_cache_forces_reload(self):
        p1 = get_scan_profile(project="default")
        clear_cache()
        p2 = get_scan_profile(project="default")
        # After clear, should reload (may be different object)
        assert p2 is not None
        assert p2["version"] == p1["version"]


class TestLoadYaml:
    """Test YAML loading."""

    def test_load_existing_file(self):
        yaml_path = PROJECT_ROOT / "config" / "scan_profiles" / "default.yaml"
        result = _load_yaml(yaml_path)
        assert result is not None
        assert result["version"] == 1
        assert "categories" in result

    def test_load_nonexistent_file(self):
        result = _load_yaml(Path("/nonexistent/file.yaml"))
        assert result == {}
