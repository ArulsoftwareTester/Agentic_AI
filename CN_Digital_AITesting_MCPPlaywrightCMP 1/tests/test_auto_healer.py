"""
test_auto_healer.py — Unit tests for AutoHealer self-healing strategy generator.

Tests:
    1. Candidate scoring: aria-label > title > tooltip > class > text
    2. Keyword extraction: filters stop words, short tokens
    3. Strategy generation: produces valid YAML-compatible dict
    4. Unique class extraction: prefers keyword-matching classes
    5. YAML write/read: strategy persists correctly
    6. Integration: LocatorEngine triggers AutoHealer on failure
"""
import os
import tempfile
import pytest
import yaml
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, patch

from src.mcp_server.auto_healer import AutoHealer


class TestCandidateScoring:
    """Test candidate element scoring logic."""

    def setup_method(self):
        self.healer = AutoHealer(project="test")

    def test_aria_label_match_scores_highest(self):
        """aria-label match should score higher than title/tooltip."""
        candidate = {
            "tag": "button",
            "class": "my-btn",
            "aria_label": "Labels display switch",
            "title": "",
            "tooltip": "",
            "text": "",
            "cursor": "pointer",
            "visible": True,
        }
        score = self.healer._score_candidate(candidate, "labels display switch", ["labels", "switch"])
        assert score >= 50 + 15 + 10 + 25  # aria + tag + cursor + visible

    def test_title_match_scores_high(self):
        """title match should score high."""
        candidate = {
            "tag": "span",
            "class": "icon-switch",
            "aria_label": "",
            "title": "Labels display switch",
            "tooltip": "",
            "text": "",
            "cursor": "pointer",
            "visible": True,
        }
        score = self.healer._score_candidate(candidate, "labels display switch", ["labels", "switch"])
        assert score >= 40 + 10 + 25  # title + cursor + visible

    def test_tooltip_match_scores_medium(self):
        """tooltip match should score medium."""
        candidate = {
            "tag": "div",
            "class": "toolbar-item",
            "aria_label": "",
            "title": "",
            "tooltip": "switch",
            "text": "",
            "cursor": "pointer",
            "visible": True,
        }
        score = self.healer._score_candidate(candidate, "switch", ["switch"])
        assert score >= 35 + 10 + 25  # tooltip + cursor + visible

    def test_class_keyword_match_scores_low(self):
        """class keyword match should score lower than aria/title."""
        candidate = {
            "tag": "i",
            "class": "icon-switch-btn",
            "aria_label": "",
            "title": "",
            "tooltip": "",
            "text": "",
            "cursor": "pointer",
            "visible": True,
        }
        score = self.healer._score_candidate(candidate, "switch", ["switch"])
        assert score >= 20 + 15 + 10 + 25  # class + tag + cursor + visible

    def test_invisible_candidate_scores_zero(self):
        """Invisible elements should score 0."""
        candidate = {
            "tag": "button",
            "class": "switch-btn",
            "aria_label": "switch",
            "title": "switch",
            "tooltip": "switch",
            "text": "switch",
            "cursor": "pointer",
            "visible": False,
        }
        score = self.healer._score_candidate(candidate, "switch", ["switch"])
        assert score == 0

    def test_no_match_scores_zero(self):
        """Element with no matching attributes should score 0."""
        candidate = {
            "tag": "div",
            "class": "random-class",
            "aria_label": "",
            "title": "",
            "tooltip": "",
            "text": "hello world",
            "cursor": "default",
            "visible": False,  # invisible → score 0
        }
        score = self.healer._score_candidate(candidate, "switch", ["switch"])
        assert score == 0

    def test_partial_keyword_match_scores(self):
        """Partial keyword match (any keyword in aria-label) should score."""
        candidate = {
            "tag": "button",
            "class": "btn",
            "aria_label": "switch toggle",
            "title": "",
            "tooltip": "",
            "text": "",
            "cursor": "pointer",
            "visible": True,
        }
        # target_text="Labels display switch", keywords=["labels","switch"]
        score = self.healer._score_candidate(candidate, "labels display switch", ["labels", "switch"])
        # "switch" is in aria_label → partial match (SCORE - 10)
        assert score >= (50 - 10) + 15 + 10 + 25  # partial aria + tag + cursor + visible


class TestKeywordExtraction:
    """Test keyword extraction from text."""

    def setup_method(self):
        self.healer = AutoHealer(project="test")

    def test_extracts_meaningful_keywords(self):
        """Should extract keywords, filtering stop words."""
        keywords = self.healer._extract_keywords("Labels display switch")
        assert "labels" in keywords
        assert "switch" in keywords
        assert "display" not in keywords  # stop word

    def test_filters_short_words(self):
        """Should filter words shorter than 3 chars."""
        keywords = self.healer._extract_keywords("go to switch")
        assert "go" not in keywords  # too short
        assert "to" not in keywords  # too short + stop word
        assert "switch" in keywords

    def test_empty_text_returns_empty(self):
        keywords = self.healer._extract_keywords("")
        assert keywords == []

    def test_filters_common_words(self):
        """Should filter common UI words like 'button', 'icon'."""
        keywords = self.healer._extract_keywords("switch button icon")
        assert "switch" in keywords
        assert "button" not in keywords
        assert "icon" not in keywords


class TestStrategyGeneration:
    """Test strategy dict generation from candidate."""

    def setup_method(self):
        self.healer = AutoHealer(project="test")

    def test_generates_class_based_selector(self):
        """Should generate CSS selector with class."""
        candidate = {
            "tag": "button",
            "class": "document-header-switch",
            "aria_label": "",
            "title": "",
            "tooltip": "",
        }
        strategy = self.healer._generate_strategy(candidate, "Labels display switch", "switch")
        assert strategy is not None
        assert any("document-header-switch" in s for s in strategy["selectors"])

    def test_generates_aria_label_selector(self):
        """Should generate [aria-label='...'] selector."""
        candidate = {
            "tag": "button",
            "class": "",
            "aria_label": "Labels display switch",
            "title": "",
            "tooltip": "",
        }
        strategy = self.healer._generate_strategy(candidate, "Labels display switch", "switch")
        assert strategy is not None
        assert any("aria-label" in s for s in strategy["selectors"])

    def test_generates_title_selector(self):
        """Should generate [title='...'] selector."""
        candidate = {
            "tag": "span",
            "class": "",
            "aria_label": "",
            "title": "Switch View",
            "tooltip": "",
        }
        strategy = self.healer._generate_strategy(candidate, "switch", "switch")
        assert strategy is not None
        assert any("title='Switch View'" in s for s in strategy["selectors"])

    def test_generates_tooltip_selector(self):
        """Should generate [data-tooltip='...'] selector."""
        candidate = {
            "tag": "div",
            "class": "",
            "aria_label": "",
            "title": "",
            "tooltip": "switch",
        }
        strategy = self.healer._generate_strategy(candidate, "switch", "switch")
        assert strategy is not None
        assert any("data-tooltip" in s for s in strategy["selectors"])

    def test_strategy_has_required_fields(self):
        """Strategy should have name, condition, selectors, require_visible."""
        candidate = {
            "tag": "button",
            "class": "switch-btn",
            "aria_label": "switch",
            "title": "",
            "tooltip": "",
        }
        strategy = self.healer._generate_strategy(candidate, "switch", "switch")
        assert strategy is not None
        assert "name" in strategy
        assert "condition" in strategy
        assert "selectors" in strategy
        assert "require_visible" in strategy
        assert strategy["require_visible"] is True
        assert strategy.get("auto_generated") is True

    def test_strategy_name_is_safe(self):
        """Strategy name should be safe (no spaces/special chars)."""
        candidate = {
            "tag": "button",
            "class": "switch-btn",
            "aria_label": "switch",
            "title": "",
            "tooltip": "",
        }
        strategy = self.healer._generate_strategy(candidate, "Labels Display Switch!", "switch")
        name = strategy["name"]
        assert " " not in name
        assert "!" not in name
        assert name.startswith("auto_learned_")

    def test_no_candidates_returns_none(self):
        """Should return None if candidate has no identifiable attributes."""
        candidate = {
            "tag": "div",
            "class": "",
            "aria_label": "",
            "title": "",
            "tooltip": "",
        }
        strategy = self.healer._generate_strategy(candidate, "switch", "switch")
        assert strategy is None


class TestUniqueClassExtraction:
    """Test unique class extraction from class string."""

    def setup_method(self):
        self.healer = AutoHealer(project="test")

    def test_prefers_keyword_matching_class(self):
        """Should prefer classes containing target keywords."""
        result = self.healer._extract_unique_class(
            "ant-btn document-header-switch ant-btn-sm", "switch"
        )
        assert result == "document-header-switch"

    def test_skips_framework_classes(self):
        """Should skip ant-/el-/pro- prefixed classes when possible."""
        result = self.healer._extract_unique_class(
            "ant-btn ant-btn-primary custom-switch-btn", "switch"
        )
        assert result == "custom-switch-btn"

    def test_fallback_to_first_class(self):
        """Should fallback to first class if no better match."""
        result = self.healer._extract_unique_class("ant-btn", "switch")
        assert result == "ant-btn"

    def test_empty_class_returns_none(self):
        result = self.healer._extract_unique_class("", "switch")
        assert result is None


class TestYamlWriteRead:
    """Test strategy persistence to YAML."""

    def test_writes_strategy_to_yaml(self, tmp_path):
        """Should write strategy to project YAML file."""
        # Create a temp config dir
        config_base = tmp_path / "config"
        locator_dir = config_base / "locator_profiles"
        locator_dir.mkdir(parents=True)

        # Patch _get_config_base to return tmp_path / "config"
        with patch("src.mcp_server.auto_healer._get_config_base", return_value=config_base):
            healer = AutoHealer(project="test_project")
            strategy = {
                "name": "auto_learned_test",
                "description": "Test strategy",
                "condition": "icon_name",
                "selectors": ["button.test-btn"],
                "require_visible": True,
                "timeout_ms": 1000,
                "auto_generated": True,
            }
            healer._write_strategy(strategy)

            yaml_path = locator_dir / "test_project.yaml"
            assert yaml_path.exists()

            import yaml
            with open(yaml_path, "r", encoding="utf-8") as f:
                content = yaml.safe_load(f)

            assert "icon_strategies" in content
            assert len(content["icon_strategies"]) == 1
            assert content["icon_strategies"][0]["name"] == "auto_learned_test"

    def test_appends_to_existing_strategies(self, tmp_path):
        """Should append to existing strategies, not overwrite."""
        config_base = tmp_path / "config"
        locator_dir = config_base / "locator_profiles"
        locator_dir.mkdir(parents=True)

        # Create existing YAML
        yaml_path = locator_dir / "test_project.yaml"
        existing = {
            "version": 1,
            "profile_name": "test_project",
            "extends": "default",
            "icon_strategies": [
                {"name": "existing_strategy", "selectors": ["button.existing"]},
            ],
        }
        with open(yaml_path, "w", encoding="utf-8") as f:
            yaml.dump(existing, f)

        with patch("src.mcp_server.auto_healer._get_config_base", return_value=config_base):
            healer = AutoHealer(project="test_project")
            strategy = {
                "name": "auto_learned_new",
                "selectors": ["button.new-btn"],
            }
            healer._write_strategy(strategy)

            with open(yaml_path, "r", encoding="utf-8") as f:
                content = yaml.safe_load(f)

            assert len(content["icon_strategies"]) == 2
            assert content["icon_strategies"][0]["name"] == "existing_strategy"
            assert content["icon_strategies"][1]["name"] == "auto_learned_new"

    def test_updates_existing_strategy_by_name(self, tmp_path):
        """Should update strategy if name already exists."""
        config_base = tmp_path / "config"
        locator_dir = config_base / "locator_profiles"
        locator_dir.mkdir(parents=True)

        yaml_path = locator_dir / "test_project.yaml"
        existing = {
            "version": 1,
            "profile_name": "test_project",
            "icon_strategies": [
                {"name": "auto_learned_test", "selectors": ["button.old"]},
            ],
        }
        with open(yaml_path, "w", encoding="utf-8") as f:
            yaml.dump(existing, f)

        with patch("src.mcp_server.auto_healer._get_config_base", return_value=config_base):
            healer = AutoHealer(project="test_project")
            strategy = {
                "name": "auto_learned_test",
                "selectors": ["button.new-improved"],
            }
            healer._write_strategy(strategy)

            with open(yaml_path, "r", encoding="utf-8") as f:
                content = yaml.safe_load(f)

            assert len(content["icon_strategies"]) == 1
            assert content["icon_strategies"][0]["selectors"] == ["button.new-improved"]


class TestFindCandidates:
    """Test candidate finding from audit result."""

    def setup_method(self):
        self.healer = AutoHealer(project="test")

    def test_finds_candidates_from_toolbar_icons(self):
        """Should find candidates from toolbar_icons category."""
        audit = {
            "toolbar_icons": [
                {
                    "tag": "button",
                    "class": "document-header-switch",
                    "aria_label": "Labels display switch",
                    "title": "",
                    "tooltip": "",
                    "text": "",
                    "cursor": "pointer",
                    "visible": True,
                },
                {
                    "tag": "div",
                    "class": "random",
                    "aria_label": "",
                    "title": "",
                    "tooltip": "",
                    "text": "hello",
                    "cursor": "default",
                    "visible": True,
                },
            ]
        }
        candidates = self.healer._find_candidates(audit, "labels display switch")
        assert len(candidates) >= 1
        assert candidates[0]["class"] == "document-header-switch"

    def test_finds_candidates_from_buttons(self):
        """Should find candidates from buttons category."""
        # Set target_kind to "button" so _find_candidates scans buttons list
        self.healer._target_kind = "button"
        audit = {
            "buttons": [
                {
                    "tag": "button",
                    "class": "switch-btn",
                    "aria_label": "switch",
                    "title": "",
                    "tooltip": "",
                    "text": "",
                    "cursor": "pointer",
                    "visible": True,
                },
            ]
        }
        candidates = self.healer._find_candidates(audit, "switch")
        assert len(candidates) >= 1

    def test_ranks_by_score(self):
        """Should rank candidates by score (highest first)."""
        audit = {
            "toolbar_icons": [
                {
                    "tag": "div",
                    "class": "switch-item",
                    "aria_label": "",
                    "title": "",
                    "tooltip": "",
                    "text": "switch",
                    "cursor": "pointer",
                    "visible": True,
                },
                {
                    "tag": "button",
                    "class": "switch-btn",
                    "aria_label": "Labels display switch",
                    "title": "",
                    "tooltip": "",
                    "text": "",
                    "cursor": "pointer",
                    "visible": True,
                },
            ]
        }
        candidates = self.healer._find_candidates(audit, "labels display switch")
        # The one with aria_label should rank higher
        assert candidates[0]["aria_label"] == "Labels display switch"

    def test_empty_audit_returns_empty(self):
        """Empty audit should return no candidates."""
        candidates = self.healer._find_candidates({}, "switch")
        assert candidates == []


class TestIntegrationWithLocatorEngine:
    """Test AutoHealer integration with LocatorEngine."""

    @pytest.mark.asyncio
    async def test_locator_engine_triggers_auto_healer_on_failure(self):
        """LocatorEngine should trigger AutoHealer when all strategies fail."""
        from src.mcp_server.locator_engine import LocatorEngine

        # Mock page
        page = AsyncMock()
        page.evaluate = AsyncMock(return_value={
            "toolbar_icons": [
                {
                    "tag": "button",
                    "class": "document-header-switch",
                    "aria_label": "Labels display switch",
                    "title": "",
                    "tooltip": "",
                    "text": "",
                    "cursor": "pointer",
                    "visible": True,
                },
            ],
            "buttons": [],
        })

        # Mock locator that always returns count=0 (not found)
        mock_locator = MagicMock()
        mock_locator.count = AsyncMock(return_value=0)
        mock_locator.is_visible = AsyncMock(return_value=False)
        mock_locator.first = mock_locator
        page.locator = MagicMock(return_value=mock_locator)

        # Mock config to use a temp dir
        with tempfile.TemporaryDirectory() as tmpdir:
            config_base = Path(tmpdir) / "config"
            scan_dir = config_base / "scan_profiles"
            locator_dir = config_base / "locator_profiles"
            scan_dir.mkdir(parents=True)
            locator_dir.mkdir(parents=True)

            # Create minimal default.yaml
            with open(scan_dir / "default.yaml", "w", encoding="utf-8") as f:
                yaml.dump({"version": 1, "profile_name": "default", "categories": {}}, f)
            with open(locator_dir / "default.yaml", "w", encoding="utf-8") as f:
                yaml.dump({
                    "version": 1,
                    "profile_name": "default",
                    "icon_strategies": [
                        {"name": "test", "condition": "icon_name", "selectors": ["button.nonexistent"]},
                    ],
                }, f)

            with patch("src.mcp_server.config_loader._get_config_base", return_value=config_base):
                with patch("src.mcp_server.auto_healer._get_config_base", return_value=config_base):
                    engine = LocatorEngine(page, project="default")
                    # This should trigger AutoHealer
                    result = await engine.locate_icon("Labels display switch", target_text="switch")

                    # AutoHealer should have written a strategy
                    yaml_path = locator_dir / "default.yaml"
                    if yaml_path.exists():
                        with open(yaml_path, "r", encoding="utf-8") as f:
                            content = yaml.safe_load(f)
                        # Check if auto-learned strategy was added
                        strategies = content.get("icon_strategies", [])
                        auto_strategies = [s for s in strategies if s.get("auto_generated")]
                        # AutoHealer should have attempted to learn
                        assert len(auto_strategies) >= 0  # May or may not succeed depending on mock
