"""Unit tests for Centrifuge Pricing executors and routing."""

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.mcp_server.config_loader import detect_project, get_scan_profile, get_locator_profile, clear_cache
from src.mcp_server.projects.centrifuge_pricing.page_executor import (
    build_centrifuge_page_executor_sample_code,
    CentrifugePageExecutor,
)
from src.mcp_server.projects.centrifuge_pricing.form_executor import (
    build_centrifuge_form_executor_sample_code,
    CentrifugeFormExecutor,
)
from src.mcp_server.projects.centrifuge_pricing.table_executor import (
    build_centrifuge_table_executor_sample_code,
    CentrifugeTableExecutor,
)
from src.mcp_server.projects.centrifuge_pricing.modal_executor import (
    build_centrifuge_modal_executor_sample_code,
    CentrifugeModalExecutor,
)


class TestCentrifugeProjectDetection:
    def setup_method(self):
        clear_cache()

    def test_detect_centrifuge_url(self):
        assert detect_project(url="https://centrifuge-dev.azurewebsites.net/dashboard") == "centrifuge_pricing"
        assert detect_project(url="https://centrifuge.azurewebsites.net/admin") == "centrifuge_pricing"

    def test_scan_profile_has_centrifuge_categories(self):
        profile = get_scan_profile(project="centrifuge_pricing")
        assert "centrifuge_admin_tabs" in profile["categories"]
        assert "centrifuge_quotation_cards" in profile["categories"]
        assert profile["semantic_snapshot"]["admin"]["tabs"]

    def test_locator_profile_has_centrifuge_strategies(self):
        profile = get_locator_profile(project="centrifuge_pricing")
        names = [s["name"] for s in profile["button_strategies"]]
        assert "centrifuge_text_button" in names
        assert "centrifuge_card_action" in names


class TestCentrifugeExecutors:
    def test_page_executor_builds_code(self):
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"text": "Admin"}},
        })
        code = build_centrifuge_page_executor_sample_code(intent)
        assert "Admin" in code
        assert "_locate_shadcn_button" in code
        assert CentrifugePageExecutor.CONTEXT == "centrifuge_page"

    def test_form_executor_builds_code(self):
        intent = json.dumps({
            "action": "fill",
            "target": {"semantic_locator": {"label": "Email"}, "value": "test@example.com"},
        })
        code = build_centrifuge_form_executor_sample_code(intent)
        assert "_locate_input" in code
        assert CentrifugeFormExecutor.CONTEXT == "centrifuge_form"

    def test_table_executor_builds_code(self):
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "key": "Quote A", "semantic_locator": {"text": "Show Details"}},
        })
        code = build_centrifuge_table_executor_sample_code(intent)
        assert "div.bg-card" in code
        assert CentrifugeTableExecutor.CONTEXT == "centrifuge_table"

    def test_modal_executor_builds_code(self):
        intent = json.dumps({
            "action": "click",
            "target": {"semantic_locator": {"text": "Confirm"}},
        })
        code = build_centrifuge_modal_executor_sample_code(intent)
        assert "[role='dialog']" in code
        assert CentrifugeModalExecutor.CONTEXT == "centrifuge_modal"
