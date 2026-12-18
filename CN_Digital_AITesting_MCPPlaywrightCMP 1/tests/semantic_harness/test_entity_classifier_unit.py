"""Unit tests for entity_classifier (spec: harness-pipeline-deep-audit-and-clean-restart Task 1).

Tests the 4-layer classification standard in isolation:

    Layer 1: Heuristic rules (deterministic regex matching)
    Layer 2: LLM semantic classification (with safe fallback when not configured)
    Layer 3: Project-level override file
    Layer 4: Persistent cache file

Coverage:

    - Public API surface (``__all__``) exposes the spec-required symbols.
    - Heuristic classification on a 29-entity test set:
        8 business caught by heuristic +
        12 technical caught by heuristic +
        9 gray-zone entities (no heuristic match → need LLM or fallback).
    - LLM unconfigured fallback: gray-zone entities default to "business".
    - Override file loading (missing / valid / invalid verdicts / malformed JSON).
    - Cache file save + load roundtrip (and degraded-input handling).
    - End-to-end ``classify_entities`` + ``filter_business_entities`` behaviour.

The 29-entity test set mirrors the project's actual entity names documented in
``scripts/semantic_harness/_05_ontology/test_entity_classifier.py`` so the
regex patterns are exercised against real-world names.

Run::

    pytest tests/semantic_harness/test_entity_classifier_unit.py -v
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

import pytest

from semantic_harness._05_ontology.entity_classifier import (
    EntityClassification,
    __all__ as _module_all,
    classify_by_heuristic,
    classify_entities,
    classify_with_llm,
    filter_business_entities,
    load_cache,
    load_override,
    save_cache,
)


class _UnconfiguredLLM:
    """Hermetic stand-in: llm_client=None now AUTO-CREATES a real
    AzureOpenAIClient in entity_classifier (documented behavior). Tests that
    verify the "LLM unavailable → fallback" path must pass an explicit
    unconfigured client, otherwise they hit the real LLM in environments
    where credentials exist (non-hermetic, source='llm' instead of
    'fallback')."""

    def is_configured(self):
        return False

    def __call__(self, *args, **kwargs):  # pragma: no cover
        raise AssertionError(
            "LLM must not be called when client reports is_configured()=False"
        )


# ─── Public API surface guard ──────────────────────────────────────────────

def test___all__exports_required_public_api():
    """``__all__`` must list every public symbol required by the spec
    (Task 1 of harness-pipeline-deep-audit-and-clean-restart)."""
    expected = {
        "classify_entities",
        "filter_business_entities",
        "classify_by_heuristic",
        "classify_with_llm",
        "EntityClassification",
        "load_override",
        "load_cache",
        "save_cache",
    }
    assert set(_module_all) == expected, (
        f"__all__ mismatch.\n  expected: {sorted(expected)}\n"
        f"  got:      {sorted(_module_all)}"
    )


# ─── Test data: 29-entity set (mirrors the project's actual entities) ──────
# Breakdown:
#   - 8 entities caught by BUSINESS heuristic patterns
#   - 12 entities caught by TECHNICAL heuristic patterns
#   - 9 gray-zone entities (no heuristic match — routed to LLM/fallback)

# Layer 1 — business matches (high-confidence, no LLM required)
BUSINESS_BY_HEURISTIC: List[str] = [
    "TestCaseRunHistoryEntity",        # matches "RunHistory$"
    "TestCaseRunResultEntity",         # matches "RunResult(?!Video)"
    "TestCasePreProcessEntity",        # matches "PreProcess(?:Entity|Config)$"
    "TestCaseReferenceEntity",         # matches "Reference(?:Entity)?$"
    "TestCaseVariableEntity",          # matches "Variable(?!History)"
    "AccountEntity",                  # matches "Account(?:Entity)?$"
    "EnvironmentEntity",               # matches "Environment(?:Entity|Config)?$"
    "ServiceAccountEntity",           # matches "ServiceAccount(?:Entity)?$"
]

# Layer 1 — technical matches (high-confidence, no LLM required)
TECHNICAL_BY_HEURISTIC: List[str] = [
    "TestCaseCurrentRunningEntity",          # matches "CurrentRunning"
    "TestCaseLoginMutexChainEntity",        # matches "Mutex"
    "TestCaseTempEntity",                   # matches "Temp(?:Entity)?$"
    "TestCaseRunResultVideoEntity",         # matches "Video(?:Entity)?$"
    "SuitTestCaseMapEntity",                # matches "Map(?:Entity)?$"
    "BatchRunRelationShipEntity",           # matches "Relationship$" (IGNORECASE)
    "IntentMappingEntity",                  # matches "Mapping(?:Entity)?$"
    "TestCaseVariableHistoryEntity",        # matches "VariableHistory(?:Entity)?$"
    "TestCaseDependencyEdge",               # matches "Edge(?:Entity)?$"
    "SiteAwareSyncLogEntity",               # matches "(?:Sync)?Log(?:Entity)?$"
    "BreakingChangeAndTestCaseMappingEntity",  # matches "And\w+Mapping(?:Entity)?$"
    "BreakingChangeImportHistoryEntity",       # matches "ImportHistory(?:Entity)?$"
]

# Gray zone — heuristic inconclusive, requires LLM (or fallback to business)
GRAY_ZONE_ENTITIES: List[str] = [
    "TestCaseEntity",          # no pattern match
    "SuiteEntity",             # no pattern match
    "BatchRunEntity",          # no pattern match
    "TermKnowledgeEntity",     # no pattern match
    "TerminologyEntity",       # no pattern match
    "IntentEntity",            # no pattern match
    "BreakingChangeEntity",    # no pattern match
    "CapabilityGapEntity",     # no pattern match
    "CapabilityLearnedEntity",  # no pattern match
]


# ─── Layer 1: Heuristic tests ──────────────────────────────────────────────

class TestHeuristicClassification:
    """Layer 1: deterministic regex matching (no LLM, no IO)."""

    @pytest.mark.parametrize("name", BUSINESS_BY_HEURISTIC)
    def test_business_entities_matched_by_heuristic(self, name: str):
        """Each entity in BUSINESS_BY_HEURISTIC must be classified as business
        by the regex patterns — without invoking LLM."""
        result = classify_by_heuristic(name)
        assert result is not None, f"{name} should match a business pattern"
        assert result.verdict == "business", (
            f"{name}: expected business, got {result.verdict} ({result.reason})"
        )
        assert result.source == "heuristic"
        assert result.confidence == "high"

    @pytest.mark.parametrize("name", TECHNICAL_BY_HEURISTIC)
    def test_technical_entities_matched_by_heuristic(self, name: str):
        """Each entity in TECHNICAL_BY_HEURISTIC must be classified as technical
        by the regex patterns — without invoking LLM."""
        result = classify_by_heuristic(name)
        assert result is not None, f"{name} should match a technical pattern"
        assert result.verdict == "technical", (
            f"{name}: expected technical, got {result.verdict} ({result.reason})"
        )
        assert result.source == "heuristic"
        assert result.confidence == "high"

    @pytest.mark.parametrize("name", GRAY_ZONE_ENTITIES)
    def test_gray_zone_entities_return_none(self, name: str):
        """Gray-zone entities must return None from heuristic (no match)
        so they get routed to LLM/fallback."""
        result = classify_by_heuristic(name)
        assert result is None, (
            f"{name} should be in gray zone (no heuristic match), got {result}"
        )

    def test_heuristic_counts_match_expected(self):
        """Sanity check on the test data: 8 business + 12 technical + 9 gray
        zone = 29 unique entities. Catches accidental test-data drift."""
        all_entities = (
            BUSINESS_BY_HEURISTIC + TECHNICAL_BY_HEURISTIC + GRAY_ZONE_ENTITIES
        )
        assert len(set(all_entities)) == len(all_entities), (
            "duplicate entity names in test set"
        )
        assert len(BUSINESS_BY_HEURISTIC) == 8
        assert len(TECHNICAL_BY_HEURISTIC) == 12
        assert len(GRAY_ZONE_ENTITIES) == 9
        assert len(all_entities) == 29

    def test_business_patterns_take_priority_over_technical_history(self):
        """Regression guard: "RunHistory" must match business FIRST, before
        the technical "(?<!Run)History$" pattern catches it."""
        result = classify_by_heuristic("TestCaseRunHistoryEntity")
        assert result is not None
        assert result.verdict == "business"
        assert result.reason == "execution_history"

    def test_negative_lookahead_prevents_variable_history_misclassification(self):
        """Regression guard: "Variable(?!History)" business pattern must NOT
        match "TestCaseVariableHistoryEntity" (which should be technical)."""
        result = classify_by_heuristic("TestCaseVariableHistoryEntity")
        assert result is not None
        assert result.verdict == "technical"
        assert result.reason == "audit_trail"

    def test_video_anchor_does_not_match_runresult_business(self):
        """Regression guard: "RunResult(?!Video)" must not match
        "TestCaseRunResultVideoEntity" (which should be technical media_storage)."""
        result = classify_by_heuristic("TestCaseRunResultVideoEntity")
        assert result is not None
        assert result.verdict == "technical"
        assert result.reason == "media_storage"

    def test_edge_pattern_is_case_sensitive(self):
        """Regression guard: the "(?:Dependency)?Edge$" pattern is the only
        regex without IGNORECASE — it must match "DependencyEdge" but NOT
        "Knowledge" (which contains lowercase "edge")."""
        assert classify_by_heuristic("TestCaseDependencyEdge").verdict == "technical"
        # "Knowledge" alone falls in gray zone (no Edge match without IGNORECASE).
        assert classify_by_heuristic("KnowledgeEntity") is None


# ─── Layer 2: LLM fallback tests ───────────────────────────────────────────

class TestLLMFallback:
    """Layer 2: when LLM is unconfigured, gray-zone entities default to
    "business" (safe fallback — better to include than to miss)."""

    def test_classify_with_llm_no_client_returns_business_fallback(self):
        """Without a usable LLM client, gray-zone entities default to business
        with source="fallback" and confidence="low".

        Note: llm_client=None now AUTO-CREATES a real AzureOpenAIClient in
        entity_classifier (documented behavior). To test the fallback path
        hermetically we must pass an explicit unconfigured client."""
        gray = ["TestCaseEntity", "SuiteEntity", "BatchRunEntity"]
        result = classify_with_llm(gray, llm_client=_UnconfiguredLLM())

        assert set(result.keys()) == set(gray)
        for name, c in result.items():
            assert c.verdict == "business", (
                f"{name}: expected business fallback, got {c.verdict}"
            )
            assert c.source == "fallback"
            assert c.confidence == "low"
            assert "default_business" in c.reason

    def test_unconfigured_llm_client_returns_business_fallback(self):
        """An LLM client that reports is_configured()=False must trigger
        the same safe fallback, and the LLM must NOT be called."""
        class _UnconfiguredClient:
            def is_configured(self):
                return False

            def __call__(self, *args, **kwargs):  # pragma: no cover
                raise AssertionError(
                    "LLM must not be called when client reports is_configured()=False"
                )

        gray = ["TestCaseEntity", "SuiteEntity"]
        result = classify_with_llm(gray, llm_client=_UnconfiguredClient())

        assert set(result.keys()) == set(gray)
        for name, c in result.items():
            assert c.verdict == "business"
            assert c.source == "fallback"
            assert c.confidence == "low"
            assert "default_business" in c.reason

    def test_empty_input_returns_empty_dict(self):
        """Empty entity list → empty result (no LLM call attempted)."""
        assert classify_with_llm([], llm_client=None) == {}

    def test_classify_entities_uses_fallback_when_llm_unconfigured(self):
        """End-to-end: classify_entities on gray-zone entities without a
        configured LLM must still classify every entity (no entity dropped)
        — gray zone defaults to business. project_dir=None to skip cache
        writes."""
        gray = ["TestCaseEntity", "SuiteEntity", "BatchRunEntity"]
        result = classify_entities(
            gray, project_dir=None, llm_client=_UnconfiguredLLM(),
        )

        assert set(result.keys()) == set(gray)
        for name, c in result.items():
            assert c.verdict == "business", (
                f"{name}: expected business via fallback, got {c.verdict}"
            )
            assert c.source == "fallback"


# ─── Layer 3: Override file tests ──────────────────────────────────────────

class TestOverrideFile:
    """Layer 3: project-level override JSON forces a verdict manually."""

    def test_load_override_returns_empty_when_file_missing(self, tmp_path: Path):
        """Missing override file → empty dict (no error)."""
        assert load_override(tmp_path) == {}

    def test_load_override_reads_business_and_technical_verdicts(
        self, tmp_path: Path,
    ):
        """Override file with valid verdicts is parsed as expected."""
        override_path = tmp_path / "entity_classification_override.json"
        override_path.write_text(
            json.dumps({
                "TestCaseEntity": "technical",
                "SomeBusinessEntity": "business",
            }),
            encoding="utf-8",
        )
        result = load_override(tmp_path)
        assert result == {
            "TestCaseEntity": "technical",
            "SomeBusinessEntity": "business",
        }

    def test_load_override_ignores_invalid_verdicts(self, tmp_path: Path):
        """Verdicts other than "business"/"technical" are filtered out
        (no exception raised)."""
        override_path = tmp_path / "entity_classification_override.json"
        override_path.write_text(
            json.dumps({
                "ValidBusiness": "business",
                "InvalidVerdict": "maybe",  # not a valid verdict
                "AlsoInvalid": 42,           # not a string at all
            }),
            encoding="utf-8",
        )
        result = load_override(tmp_path)
        assert result == {"ValidBusiness": "business"}

    def test_load_override_malformed_json_returns_empty(self, tmp_path: Path):
        """Malformed JSON → empty dict (no exception, just a warning logged)."""
        override_path = tmp_path / "entity_classification_override.json"
        override_path.write_text("not valid json {{{", encoding="utf-8")
        assert load_override(tmp_path) == {}

    def test_load_override_non_dict_root_returns_empty(self, tmp_path: Path):
        """Root JSON value that isn't a dict → empty dict."""
        override_path = tmp_path / "entity_classification_override.json"
        override_path.write_text(
            json.dumps(["not", "a", "dict"]), encoding="utf-8",
        )
        assert load_override(tmp_path) == {}

    def test_classify_entities_override_takes_top_priority(self, tmp_path: Path):
        """Override has the highest priority — it beats both heuristic and
        the LLM fallback. We force a gray-zone entity to "technical" via
        override even though fallback would call it "business"."""
        override_path = tmp_path / "entity_classification_override.json"
        override_path.write_text(
            json.dumps({"TestCaseEntity": "technical"}),
            encoding="utf-8",
        )
        result = classify_entities(
            ["TestCaseEntity"], project_dir=tmp_path, llm_client=None,
        )
        c = result["TestCaseEntity"]
        assert c.verdict == "technical"
        assert c.source == "override"
        assert c.confidence == "override"

    def test_override_beats_existing_cache(self, tmp_path: Path):
        """Override must win even when a cache entry exists for the same
        entity (priority: override > cache)."""
        # Seed cache with "business" for TestCaseEntity.
        save_cache(
            {"TestCaseEntity": EntityClassification(
                name="TestCaseEntity", verdict="business",
                confidence="low", source="fallback",
                reason="cached_business",
            )},
            tmp_path,
        )
        # Override says "technical".
        override_path = tmp_path / "entity_classification_override.json"
        override_path.write_text(
            json.dumps({"TestCaseEntity": "technical"}),
            encoding="utf-8",
        )
        result = classify_entities(
            ["TestCaseEntity"], project_dir=tmp_path, llm_client=None,
        )
        c = result["TestCaseEntity"]
        assert c.verdict == "technical"
        assert c.source == "override"


# ─── Layer 4: Cache file tests ─────────────────────────────────────────────

class TestCacheFile:
    """Layer 4: persistent cache avoids re-calling LLM on subsequent runs."""

    def test_load_cache_returns_empty_when_file_missing(self, tmp_path: Path):
        """Missing cache file → empty dict (no error)."""
        assert load_cache(tmp_path) == {}

    def test_load_cache_malformed_json_returns_empty(self, tmp_path: Path):
        """Malformed cache JSON → empty dict (no exception)."""
        cache_path = tmp_path / "entity_classification.json"
        cache_path.write_text("garbage {{{", encoding="utf-8")
        assert load_cache(tmp_path) == {}

    def test_save_and_load_cache_roundtrip(self, tmp_path: Path):
        """save_cache → load_cache roundtrip preserves every field of
        every EntityClassification."""
        original = {
            "EntityA": EntityClassification(
                name="EntityA", verdict="business", confidence="high",
                source="heuristic", reason="user_account",
            ),
            "EntityB": EntityClassification(
                name="EntityB", verdict="technical", confidence="medium",
                source="llm", reason="llm_semantic_classification",
            ),
            "EntityC": EntityClassification(
                name="EntityC", verdict="business", confidence="low",
                source="fallback", reason="llm_unconfigured_default_business",
            ),
        }
        save_cache(original, tmp_path)

        cache_path = tmp_path / "entity_classification.json"
        assert cache_path.exists(), "cache file was not written"

        loaded = load_cache(tmp_path)
        assert set(loaded.keys()) == set(original.keys())
        for name, expected in original.items():
            actual = loaded[name]
            assert actual.name == expected.name
            assert actual.verdict == expected.verdict
            assert actual.confidence == expected.confidence
            assert actual.source == expected.source
            assert actual.reason == expected.reason

    def test_save_cache_creates_parent_directory(self, tmp_path: Path):
        """save_cache must create missing parent directories (mkdir parents=True)."""
        nested = tmp_path / "deep" / "nested" / "dir"
        assert not nested.exists()
        save_cache({}, nested)
        assert (nested / "entity_classification.json").exists()

    def test_load_cache_skips_entry_missing_verdict_key(self, tmp_path: Path):
        """Cache entries that don't contain a "verdict" key are silently
        skipped on load (the outer ``if "verdict" in entry`` filter rejects
        them before the .get default can kick in)."""
        cache_path = tmp_path / "entity_classification.json"
        cache_path.write_text(
            json.dumps({
                "EntityWithMissingVerdict": {"source": "cache", "reason": "old"},
                "ValidEntity": {"verdict": "business", "source": "cache"},
            }),
            encoding="utf-8",
        )
        loaded = load_cache(tmp_path)
        # Only the entry with "verdict" survives; the other is dropped silently.
        assert set(loaded.keys()) == {"ValidEntity"}
        assert loaded["ValidEntity"].verdict == "business"

    def test_load_cache_non_dict_root_returns_empty(self, tmp_path: Path):
        """Cache root not being a dict → empty dict (no crash)."""
        cache_path = tmp_path / "entity_classification.json"
        cache_path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
        assert load_cache(tmp_path) == {}

    def test_load_cache_skips_non_dict_entries(self, tmp_path: Path):
        """Cache entries whose value is not a dict are silently skipped."""
        cache_path = tmp_path / "entity_classification.json"
        cache_path.write_text(
            json.dumps({
                "ValidEntity": {"verdict": "business", "source": "cache"},
                "BrokenEntry": "just a string",  # not a dict, must be skipped
                "AnotherBroken": 42,
            }),
            encoding="utf-8",
        )
        loaded = load_cache(tmp_path)
        assert set(loaded.keys()) == {"ValidEntity"}
        assert loaded["ValidEntity"].verdict == "business"


# ─── Combined pipeline: classify_entities end-to-end ──────────────────────

class TestClassifyEntitiesEndToEnd:
    """End-to-end behaviour of the combined 4-layer entry point."""

    def test_empty_input_returns_empty_dict(self):
        assert classify_entities([], project_dir=None, llm_client=None) == {}

    def test_every_entity_gets_a_classification_no_drops(self, tmp_path: Path):
        """Every input entity must end up in the result dict — no entity is
        dropped, even when LLM is unconfigured."""
        all_entities = (
            BUSINESS_BY_HEURISTIC
            + TECHNICAL_BY_HEURISTIC
            + GRAY_ZONE_ENTITIES
        )
        result = classify_entities(
            all_entities, project_dir=tmp_path, llm_client=None,
        )
        assert set(result.keys()) == set(all_entities)
        for name, c in result.items():
            assert c.verdict in ("business", "technical"), (
                f"{name}: invalid verdict {c.verdict!r}"
            )
            assert c.source in ("heuristic", "fallback", "override", "cache", "llm"), (
                f"{name}: invalid source {c.source!r}"
            )

    def test_full_29_entity_set_breakdown_without_llm(self, tmp_path: Path):
        """On the full 29-entity set without LLM, the breakdown must be:

            - 8 business from heuristic
            - 9 business from fallback (gray zone)
            - 12 technical from heuristic

        Total: 17 business + 12 technical = 29."""
        all_entities = (
            BUSINESS_BY_HEURISTIC
            + TECHNICAL_BY_HEURISTIC
            + GRAY_ZONE_ENTITIES
        )
        result = classify_entities(
            all_entities, project_dir=tmp_path, llm_client=None,
        )
        business_names = {n for n, c in result.items() if c.verdict == "business"}
        technical_names = {n for n, c in result.items() if c.verdict == "technical"}

        # 8 heuristic-business + 9 fallback-business = 17 business total
        assert len(business_names) == 17, (
            f"expected 17 business, got {len(business_names)}: {sorted(business_names)}"
        )
        assert (
            set(BUSINESS_BY_HEURISTIC) | set(GRAY_ZONE_ENTITIES) == business_names
        )

        # All 12 technical caught by heuristic
        assert len(technical_names) == 12, (
            f"expected 12 technical, got {len(technical_names)}: {sorted(technical_names)}"
        )
        assert set(TECHNICAL_BY_HEURISTIC) == technical_names

    def test_cache_persisted_after_first_run_with_gray_zone(
        self, tmp_path: Path,
    ):
        """After running classify_entities on gray-zone entities, the cache
        file must be written so subsequent runs skip the LLM call."""
        gray = ["TestCaseEntity", "SuiteEntity"]
        classify_entities(
            gray, project_dir=tmp_path, llm_client=_UnconfiguredLLM(),
        )

        cache_path = tmp_path / "entity_classification.json"
        assert cache_path.exists(), "cache file was not written"

        loaded = load_cache(tmp_path)
        assert set(loaded.keys()) == set(gray)
        for name, c in loaded.items():
            assert c.verdict == "business"  # fallback default
            assert c.source == "fallback"

    def test_cache_skipped_when_no_gray_zone(self, tmp_path: Path):
        """When the heuristic catches every entity (no gray zone), the cache
        file must NOT be written (nothing to cache for next run)."""
        classify_entities(
            BUSINESS_BY_HEURISTIC[:1],  # single business-matchable entity
            project_dir=tmp_path,
            llm_client=None,
        )
        cache_path = tmp_path / "entity_classification.json"
        assert not cache_path.exists(), (
            "cache file should not be written when there are no gray-zone entities"
        )

    def test_filter_business_entities_returns_only_business(self, tmp_path: Path):
        """filter_business_entities must return only business entity names."""
        all_entities = (
            BUSINESS_BY_HEURISTIC
            + TECHNICAL_BY_HEURISTIC
            + GRAY_ZONE_ENTITIES
        )
        business = filter_business_entities(
            all_entities, project_dir=tmp_path, llm_client=None,
        )
        # 8 heuristic-business + 9 gray-zone fallback business = 17
        assert len(business) == 17
        assert set(business) == (
            set(BUSINESS_BY_HEURISTIC) | set(GRAY_ZONE_ENTITIES)
        )
        # No technical entities leak through.
        assert not (set(business) & set(TECHNICAL_BY_HEURISTIC))

    def test_filter_business_entities_preserves_input_order(self, tmp_path: Path):
        """filter_business_entities must preserve the input order of the
        business entities (callers downstream may rely on stable ordering)."""
        ordered_input = list(reversed(
            BUSINESS_BY_HEURISTIC + TECHNICAL_BY_HEURISTIC + GRAY_ZONE_ENTITIES,
        ))
        business = filter_business_entities(
            ordered_input, project_dir=tmp_path, llm_client=None,
        )
        expected_order = [n for n in ordered_input if n not in TECHNICAL_BY_HEURISTIC]
        assert business == expected_order
