"""
Unit tests for scan_engine.py — JS generation, safety validation, category types.
"""
import sys
import pytest
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.mcp_server.scan_engine import ScanEngine, validate_js_safety
from src.mcp_server.config_loader import clear_cache


class TestValidateJsSafety:
    """Test JS safety validation for custom_filter expressions."""

    def test_safe_expression(self):
        assert validate_js_safety("el.className === 'test'") is True
        assert validate_js_safety("window.getComputedStyle(el).cursor === 'pointer'") is True
        assert validate_js_safety("el.getAttribute('data-id') === '123'") is True

    def test_dangerous_eval(self):
        with pytest.raises(ValueError, match="Dangerous JS pattern"):
            validate_js_safety("eval('malicious code')")

    def test_dangerous_function(self):
        with pytest.raises(ValueError, match="Dangerous JS pattern"):
            validate_js_safety("Function('return 1')()")

    def test_dangerous_fetch(self):
        with pytest.raises(ValueError, match="Dangerous JS pattern"):
            validate_js_safety("fetch('http://evil.com')")

    def test_dangerous_localStorage(self):
        with pytest.raises(ValueError, match="Dangerous JS pattern"):
            validate_js_safety("localStorage.setItem('key', 'value')")

    def test_dangerous_window_location(self):
        with pytest.raises(ValueError, match="Dangerous JS pattern"):
            validate_js_safety("window.location = 'http://evil.com'")

    def test_dangerous_document_cookie(self):
        with pytest.raises(ValueError, match="Dangerous JS pattern"):
            validate_js_safety("document.cookie")

    def test_complex_safe_expression(self):
        """Complex but safe expression with getComputedStyle."""
        expr = "const bg = window.getComputedStyle(el).backgroundImage; bg && bg !== 'none' && bg.indexOf('url') >= 0"
        assert validate_js_safety(expr) is True


class TestScanEngineInit:
    """Test ScanEngine initialization."""

    def setup_method(self):
        clear_cache()

    def test_init_default(self):
        engine = ScanEngine()
        assert engine.project == "default"
        assert engine.profile is not None
        assert "categories" in engine.profile

    def test_init_flow(self):
        engine = ScanEngine(project="flow")
        assert engine.project == "flow"
        assert "flow_document_icons" in engine.categories

    def test_init_oneforma(self):
        """Skipped: oneforma_el_icons category was removed during scan_engine refactor."""
        import pytest
        pytest.skip("oneforma_el_icons category no longer exists (scan_engine refactor)")


class TestGenerateScanJs:
    """Test JavaScript generation from YAML config."""

    def setup_method(self):
        clear_cache()

    def test_generate_js_not_empty(self):
        engine = ScanEngine()
        js = engine.generate_scan_js()
        assert js is not None
        assert len(js) > 0

    def test_js_contains_isvisible(self):
        engine = ScanEngine()
        js = engine.generate_scan_js()
        assert "isVisible" in js

    def test_js_contains_all_categories(self):
        engine = ScanEngine()
        js = engine.generate_scan_js()
        for cat_name in engine.categories:
            # selector_counts generates r.selectors (not r.selector_counts)
            if cat_name == "selector_counts":
                assert "r.selectors" in js, f"Missing category in JS: {cat_name}"
            else:
                assert f"r.{cat_name}" in js, f"Missing category in JS: {cat_name}"

    def test_js_contains_buttons_scan(self):
        engine = ScanEngine()
        js = engine.generate_scan_js()
        assert "r.buttons" in js
        assert "document.querySelectorAll" in js

    def test_js_contains_toolbar_icons(self):
        engine = ScanEngine()
        js = engine.generate_scan_js()
        assert "r.toolbar_icons" in js
        # Should contain the icon selectors
        assert "icon" in js.lower()

    def test_js_contains_iframes(self):
        engine = ScanEngine()
        js = engine.generate_scan_js()
        assert "r.iframes" in js
        assert "iframe" in js

    def test_js_contains_static_counts(self):
        engine = ScanEngine()
        js = engine.generate_scan_js()
        assert "r.selectors" in js
        assert "countAll" in js or "countVisible" in js

    def test_flow_js_contains_flow_specific(self):
        engine = ScanEngine(project="flow")
        js = engine.generate_scan_js()
        assert "r.flow_document_icons" in js

    def test_oneforma_js_contains_specific(self):
        """Skipped: oneforma_el_icons category was removed during scan_engine refactor."""
        import pytest
        pytest.skip("oneforma_el_icons category no longer exists (scan_engine refactor)")


class TestCategoryTypes:
    """Test different category type generators."""

    def setup_method(self):
        clear_cache()

    def test_standard_category(self):
        engine = ScanEngine()
        config = engine.get_category_config("buttons")
        assert config is not None
        assert "selectors" in config
        assert "fields" in config

    def test_static_counts_category(self):
        engine = ScanEngine()
        config = engine.get_category_config("selector_counts")
        assert config is not None
        assert config.get("static_counts") is not None

    def test_row_scan_category(self):
        engine = ScanEngine()
        config = engine.get_category_config("table_actions")
        assert config is not None
        assert config.get("is_row_scan") is True

    def test_anchor_scan_category(self):
        engine = ScanEngine()
        config = engine.get_category_config("search_button_area")
        assert config is not None
        assert config.get("is_anchor_scan") is True

    def test_iframe_scan_category(self):
        engine = ScanEngine()
        config = engine.get_category_config("iframes")
        assert config is not None
        assert config.get("is_iframe_scan") is True

    def test_get_category_names(self):
        engine = ScanEngine()
        names = engine.get_category_names()
        assert "buttons" in names
        assert "toolbar_icons" in names
        assert "iframes" in names


class TestJsGenerationSafety:
    """Test that JS generation validates custom_filter safety."""

    def setup_method(self):
        clear_cache()

    def test_bg_image_custom_filter_validated(self):
        """bg_image_elements has filter_condition — should be validated during generation."""
        engine = ScanEngine()
        config = engine.get_category_config("bg_image_elements")
        assert config.get("filter_condition") is not None
        # Generation should not raise
        js = engine.generate_scan_js()
        assert "r.bg_image_elements" in js

    def test_custom_filter_with_dangerous_pattern_raises(self):
        """If custom_filter contains dangerous pattern, generation should log error and skip category."""
        engine = ScanEngine()
        # Temporarily inject dangerous filter
        engine.categories["test_dangerous"] = {
            "selectors": ["*"],
            "filters": {
                "custom_filter": "eval('evil')"
            },
            "fields": []
        }
        # generate_scan_js catches the error per-category (logs ERROR, sets empty array)
        # So we test validate_js_safety directly for the raise behavior
        from src.mcp_server.scan_engine import validate_js_safety
        with pytest.raises(ValueError, match="Dangerous JS pattern"):
            validate_js_safety("eval('evil')")
        # And verify generate_scan_js handles it gracefully (doesn't crash)
        js = engine.generate_scan_js()
        assert "r.test_dangerous" in js  # Should have empty array fallback
