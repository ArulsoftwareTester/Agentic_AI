"""Unit tests for element_dna_registry.py — DNA Registry loader & query API.

Covers:
  - load_registry: global-only load, global + per_project merge
  - lookup: hit (project_selector exists), miss (returns None)
  - get_strategy_chain: correct ordering (per_project first),
                        variable placeholder presence
  - record_miss: writes warning log
  - compute_source_hash: correct aggregated SHA256
  - resolve_dna_params: full string substitution in localization_strategies
  - Edge cases: empty project, missing files, missing params
"""
import hashlib
import logging
import sys
from pathlib import Path

import pytest

# Add project root to path (mirrors conftest.py)
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.mcp_server.element_dna_registry import (
    load_registry,
    lookup,
    get_candidates,
    get_strategy_chain,
    record_miss,
    compute_source_hash,
    resolve_dna_params,
)


# ── Constants ───────────────────────────────────────────────────────────────

PROJECT_SELECTOR_ID = "project_selector"
TESTING_COWORKER = "testing_coworker"
PROJECT_NAME = "Testing Coworker"

# Strategy ids defined in global.yaml and testing_coworker.yaml
PER_PROJECT_STRAT_ID = "per_project_icon_specific"
GLOBAL_STRAT_IDS = ["primary", "fallback_role_text", "fallback_custom_positional"]


# ============================================================================
# 1. load_registry
# ============================================================================

class TestLoadRegistry:
    """Test load_registry — global and merged loading."""

    def test_load_global_only_success(self):
        """load_registry with empty project loads global.yaml successfully."""
        registry = load_registry(project="")

        assert registry is not None
        assert "elements" in registry
        assert len(registry["elements"]) >= 1

        # The global registry must contain project_selector
        ids = [e["id"] for e in registry["elements"]]
        assert PROJECT_SELECTOR_ID in ids

    def test_global_registry_has_only_project_selector(self):
        """After DNA scope contraction, global registry has exactly 1 entry.

        Spec: dna-handshake-rescope-and-cascade-discovery
        DNA scope contracted from 9 entries to 1 (project_selector only).
        Stable-label controls (header buttons, form inputs, tabs, modals) were
        removed — they are handled by page_template.py.tpl / shared_ui_helpers.py.
        """
        registry = load_registry(project="")
        ids = [e["id"] for e in registry["elements"]]
        assert ids == [PROJECT_SELECTOR_ID], (
            f"Expected only [{PROJECT_SELECTOR_ID!r}], got {ids}"
        )

    def test_load_global_has_full_fields(self):
        """Global element has all expected fields from schema."""
        registry = load_registry(project="")
        elem = next(
            e for e in registry["elements"] if e["id"] == PROJECT_SELECTOR_ID
        )

        # Verify schema-required fields exist
        assert "description" in elem
        assert "component_type" in elem
        assert "confidence" in elem
        assert "needs_human_review" in elem
        assert "dom_signature" in elem
        assert "localization_strategies" in elem
        assert "params_schema" in elem
        assert "maintenance" in elem

    def test_load_global_only_strategies_count(self):
        """Global registry has exactly 3 strategies for project_selector."""
        registry = load_registry(project="")
        elem = next(
            e for e in registry["elements"] if e["id"] == PROJECT_SELECTOR_ID
        )
        assert len(elem["localization_strategies"]) == 3

    def test_load_merged_global_and_per_project_success(self):
        """load_registry with project=testing_coworker merges both files."""
        registry = load_registry(project=TESTING_COWORKER)

        assert "elements" in registry
        elem = next(
            e for e in registry["elements"] if e["id"] == PROJECT_SELECTOR_ID
        )

        # Merged: 1 per_project + 3 global = 4 strategies
        assert len(elem["localization_strategies"]) == 4

    def test_load_merged_preserves_global_fields(self):
        """Merged element keeps global fields not overridden by per_project."""
        registry = load_registry(project=TESTING_COWORKER)
        elem = next(
            e for e in registry["elements"] if e["id"] == PROJECT_SELECTOR_ID
        )

        # per_project.yaml does NOT have these — must come from global
        assert "description" in elem
        assert "component_type" in elem
        assert "confidence" in elem
        assert "dom_signature" in elem
        assert "params_schema" in elem
        assert "fallback_ead_alias" in elem
        assert "maintenance" in elem

    def test_load_merged_per_project_strategies_first(self):
        """Per_project strategies are prepended BEFORE global (higher priority)."""
        registry = load_registry(project=TESTING_COWORKER)
        elem = next(
            e for e in registry["elements"] if e["id"] == PROJECT_SELECTOR_ID
        )
        strategies = elem["localization_strategies"]

        # First strategy must be the per_project one
        assert strategies[0]["id"] == PER_PROJECT_STRAT_ID

        # Remaining 3 must be global strategies (in original order)
        for i, expected_id in enumerate(GLOBAL_STRAT_IDS):
            assert strategies[i + 1]["id"] == expected_id

    def test_load_registry_does_not_mutate_global(self):
        """Loading merged registry should not affect subsequent global-only load."""
        merged = load_registry(project=TESTING_COWORKER)
        merged_elem = next(
            e for e in merged["elements"] if e["id"] == PROJECT_SELECTOR_ID
        )
        # Mutate the merged result
        merged_elem["localization_strategies"].append({"id": "injected"})

        # Reload global — should NOT have the injected strategy
        global_reg = load_registry(project="")
        global_elem = next(
            e for e in global_reg["elements"] if e["id"] == PROJECT_SELECTOR_ID
        )
        strat_ids = [s["id"] for s in global_elem["localization_strategies"]]
        assert "injected" not in strat_ids
        assert len(global_elem["localization_strategies"]) == 3


# ============================================================================
# 2. lookup
# ============================================================================

class TestLookup:
    """Test lookup — hit and miss scenarios."""

    def test_lookup_hit_global(self):
        """lookup finds project_selector in global registry."""
        record = lookup(PROJECT_SELECTOR_ID, project="")

        assert record is not None
        assert record["id"] == PROJECT_SELECTOR_ID
        assert "description" in record
        assert "localization_strategies" in record

    def test_lookup_hit_merged(self):
        """lookup finds project_selector with merged strategies."""
        record = lookup(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)

        assert record is not None
        assert record["id"] == PROJECT_SELECTOR_ID
        # Merged: per_project (1) + global (3) = 4
        assert len(record["localization_strategies"]) == 4
        # per_project first
        assert record["localization_strategies"][0]["id"] == PER_PROJECT_STRAT_ID

    def test_lookup_miss_returns_none(self):
        """lookup returns None for non-existent dna_id."""
        result = lookup("nonexistent_dna_id_xyz", project="")
        assert result is None

    def test_lookup_miss_with_project(self):
        """lookup returns None for non-existent dna_id even with project."""
        result = lookup("nonexistent_dna_id_xyz", project=TESTING_COWORKER)
        assert result is None

    def test_lookup_returns_deep_copy(self):
        """lookup returns a deep copy — mutations do not affect future calls."""
        rec1 = lookup(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)
        rec1["localization_strategies"].append({"id": "mutated"})
        rec1["description"] = "OVERWRITTEN"

        rec2 = lookup(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)
        assert rec2["description"] != "OVERWRITTEN"
        strat_ids = [s["id"] for s in rec2["localization_strategies"]]
        assert "mutated" not in strat_ids

    def test_lookup_with_params_substitutes_item_selector(self):
        """lookup with params substitutes {project_name} in item_selector."""
        record = lookup(
            PROJECT_SELECTOR_ID,
            project=TESTING_COWORKER,
            params={"project_name": PROJECT_NAME},
        )

        assert record is not None
        # Check item_selector in the per_project strategy (index 0)
        strat = record["localization_strategies"][0]
        item_selector = strat["params"]["item_selector"]
        assert "{project_name}" not in item_selector
        assert PROJECT_NAME in item_selector

    def test_lookup_with_params_substitutes_target_in_custom_steps(self):
        """lookup with params substitutes {project_name} in custom_steps target."""
        record = lookup(
            PROJECT_SELECTOR_ID,
            project="",
            params={"project_name": PROJECT_NAME},
        )

        assert record is not None
        # fallback_custom_positional is the 3rd strategy (index 2) in global
        custom_strat = record["localization_strategies"][2]
        assert custom_strat["id"] == "fallback_custom_positional"
        # The last custom step has target with {project_name}
        last_step = custom_strat["custom_steps"][-1]
        assert "{project_name}" not in last_step["target"]
        assert PROJECT_NAME in last_step["target"]

    def test_lookup_with_params_leaves_unknown_placeholders(self):
        """lookup with params leaves unknown placeholders intact."""
        record = lookup(
            PROJECT_SELECTOR_ID,
            project="",
            params={"project_name": PROJECT_NAME},
        )

        # fallback_role_text has {current_project_name} which is NOT in params
        role_strat = record["localization_strategies"][1]
        assert role_strat["id"] == "fallback_role_text"
        target_pattern = role_strat["params"]["target_text_pattern"]
        # {current_project_name} should remain (not in params)
        assert "{current_project_name}" in target_pattern


# ============================================================================
# 2b. get_candidates  (intent-hint-dna-reference-mandate Phase 3)
# ============================================================================

class TestGetCandidates:
    """Test get_candidates — candidate_labels aggregation for executor.

    Phase 3 (intent-hint-dna-reference-mandate): the executor calls
    get_candidates to pull the full candidate label set for a dna_id,
    then iterates labels instead of strict-matching a single literal.
    """

    def test_get_candidates_nonexistent_returns_empty(self):
        """Unknown dna_id returns empty dict (non-blocking for executor)."""
        result = get_candidates("nonexistent_dna_id_xyz", project=TESTING_COWORKER)
        assert result == {}

    def test_get_candidates_global_project_selector(self):
        """project_selector (global DNA) resolves via get_candidates."""
        result = get_candidates(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)
        assert result, "project_selector should resolve"
        assert result.get("dna_id") == PROJECT_SELECTOR_ID
        assert isinstance(result.get("candidate_labels"), list)


# ============================================================================
# 3. get_strategy_chain
# ============================================================================

class TestGetStrategyChain:
    """Test get_strategy_chain — ordering and placeholder handling."""

    def test_strategy_chain_correct_order_per_project_first(self):
        """Strategy chain returns per_project strategies before global."""
        chain = get_strategy_chain(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)

        assert len(chain) == 4
        # per_project first
        assert chain[0]["id"] == PER_PROJECT_STRAT_ID
        # Then global strategies in order
        for i, expected_id in enumerate(GLOBAL_STRAT_IDS):
            assert chain[i + 1]["id"] == expected_id

    def test_strategy_chain_global_only(self):
        """Strategy chain for global-only project has 3 strategies."""
        chain = get_strategy_chain(PROJECT_SELECTOR_ID, project="")
        assert len(chain) == 3
        for i, expected_id in enumerate(GLOBAL_STRAT_IDS):
            assert chain[i]["id"] == expected_id

    def test_strategy_chain_missing_dna_returns_empty(self):
        """Strategy chain for non-existent dna_id returns empty list."""
        chain = get_strategy_chain("nonexistent_xyz", project=TESTING_COWORKER)
        assert chain == []

    def test_strategy_chain_contains_project_name_placeholder(self):
        """Strategy chain contains {project_name} placeholder (unsubstituted).

        The caller is expected to substitute placeholders via lookup(params=...)
        or resolve_dna_params. get_strategy_chain itself returns raw chain.
        """
        chain = get_strategy_chain(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)

        # Find item_selector with {project_name} placeholder
        found_placeholder = False
        for strat in chain:
            params = strat.get("params", {})
            if "item_selector" in params:
                if "{project_name}" in params["item_selector"]:
                    found_placeholder = True
                    break
        assert found_placeholder, (
            "Expected {project_name} placeholder in item_selector of strategy chain"
        )

    def test_strategy_chain_variable_substitution_via_lookup(self):
        """Verify {project_name} -> 'Testing Coworker' substitution end-to-end.

        get_strategy_chain returns raw chain with placeholders. Calling
        lookup with params substitutes them. This test verifies the full
        substitution flow on the strategy chain.
        """
        # Raw chain has placeholder
        raw_chain = get_strategy_chain(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)
        raw_item = raw_chain[0]["params"]["item_selector"]
        assert "{project_name}" in raw_item

        # lookup with params substitutes the placeholder
        record = lookup(
            PROJECT_SELECTOR_ID,
            project=TESTING_COWORKER,
            params={"project_name": PROJECT_NAME},
        )
        substituted_chain = record["localization_strategies"]
        substituted_item = substituted_chain[0]["params"]["item_selector"]
        assert "{project_name}" not in substituted_item
        assert PROJECT_NAME in substituted_item


# ============================================================================
# 4. record_miss
# ============================================================================

class TestRecordMiss:
    """Test record_miss — log recording."""

    def test_record_miss_writes_warning_log(self, caplog):
        """record_miss writes a WARNING log with dna_id and source."""
        with caplog.at_level(logging.WARNING, logger="src.mcp_server.element_dna_registry"):
            record_miss("missing_element_xyz", discovery_source="runtime")

        # At least one WARNING record contains the dna_id
        warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warning_records) >= 1
        msg = warning_records[-1].getMessage()
        assert "DNA miss" in msg
        assert "missing_element_xyz" in msg
        assert "runtime" in msg

    def test_record_miss_default_source(self, caplog):
        """record_miss uses 'runtime' as default discovery_source."""
        with caplog.at_level(logging.WARNING, logger="src.mcp_server.element_dna_registry"):
            record_miss("missing_element_abc")

        warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warning_records) >= 1
        msg = warning_records[-1].getMessage()
        assert "source=runtime" in msg

    def test_record_miss_custom_source(self, caplog):
        """record_miss accepts custom discovery_source."""
        with caplog.at_level(logging.WARNING, logger="src.mcp_server.element_dna_registry"):
            record_miss("missing_element_def", discovery_source="scan")

        warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warning_records) >= 1
        msg = warning_records[-1].getMessage()
        assert "source=scan" in msg

    def test_record_miss_returns_none(self):
        """record_miss returns None (no return value)."""
        result = record_miss("any_id")
        assert result is None


# ============================================================================
# 5. compute_source_hash
# ============================================================================

class TestComputeSourceHash:
    """Test compute_source_hash — aggregated SHA256 computation."""

    def test_compute_hash_single_file(self, tmp_path):
        """compute_source_hash returns correct aggregated SHA256 for a single file.

        Even with one file, the function computes per-file hash, concatenates,
        then hashes the concatenation (two-level hash).
        """
        f = tmp_path / "a.txt"
        content = b"hello world"
        f.write_bytes(content)

        per_file_hash = hashlib.sha256(content).hexdigest()
        expected = hashlib.sha256(per_file_hash.encode("utf-8")).hexdigest()
        result = compute_source_hash([str(f)])
        assert result == expected

    def test_compute_hash_multiple_files(self, tmp_path):
        """compute_source_hash aggregates per-file hashes correctly."""
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.txt"
        c1, c2 = b"hello", b"world"
        f1.write_bytes(c1)
        f2.write_bytes(c2)

        h1 = hashlib.sha256(c1).hexdigest()
        h2 = hashlib.sha256(c2).hexdigest()
        concatenated = (h1 + h2).encode("utf-8")
        expected = hashlib.sha256(concatenated).hexdigest()

        result = compute_source_hash([str(f1), str(f2)])
        assert result == expected
        assert result != h1
        assert result != h2

    def test_compute_hash_empty_list(self):
        """compute_source_hash returns SHA256 of empty bytes for empty list."""
        expected = hashlib.sha256(b"").hexdigest()
        result = compute_source_hash([])
        assert result == expected

    def test_compute_hash_missing_file(self, tmp_path, caplog):
        """compute_source_hash handles missing files (contributes empty hash)."""
        existing = tmp_path / "exists.txt"
        existing.write_bytes(b"data")
        missing = tmp_path / "missing.txt"

        with caplog.at_level(logging.WARNING):
            result = compute_source_hash([str(existing), str(missing)])

        # Recompute expected: existing file hash + empty hash for missing
        h_existing = hashlib.sha256(b"data").hexdigest()
        h_empty = hashlib.sha256(b"").hexdigest()
        expected = hashlib.sha256((h_existing + h_empty).encode("utf-8")).hexdigest()
        assert result == expected

    def test_compute_hash_deterministic(self, tmp_path):
        """compute_source_hash is deterministic for same inputs."""
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.txt"
        f1.write_bytes(b"content1")
        f2.write_bytes(b"content2")

        h1 = compute_source_hash([str(f1), str(f2)])
        h2 = compute_source_hash([str(f1), str(f2)])
        assert h1 == h2

    def test_compute_hash_order_matters(self, tmp_path):
        """compute_source_hash is sensitive to file order."""
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.txt"
        f1.write_bytes(b"AAA")
        f2.write_bytes(b"BBB")

        h1 = compute_source_hash([str(f1), str(f2)])
        h2 = compute_source_hash([str(f2), str(f1)])
        assert h1 != h2

    def test_compute_hash_returns_hex_string(self, tmp_path):
        """compute_source_hash returns a 64-char hex string."""
        f = tmp_path / "a.txt"
        f.write_bytes(b"x")
        result = compute_source_hash([str(f)])
        assert isinstance(result, str)
        assert len(result) == 64
        # All chars must be hex
        int(result, 16)


# ============================================================================
# 6. resolve_dna_params
# ============================================================================

class TestResolveDnaParams:
    """Test resolve_dna_params — full string substitution."""

    def test_resolve_substitutes_all_string_values(self):
        """resolve_dna_params substitutes {param} in all string values."""
        record = resolve_dna_params(
            PROJECT_SELECTOR_ID,
            params={"project_name": PROJECT_NAME},
            project=TESTING_COWORKER,
        )

        assert record is not None
        assert record["id"] == PROJECT_SELECTOR_ID

        # Walk all string values in localization_strategies and verify
        # no {project_name} placeholder remains
        def _has_placeholder(obj):
            if isinstance(obj, str):
                return "{project_name}" in obj
            if isinstance(obj, list):
                return any(_has_placeholder(i) for i in obj)
            if isinstance(obj, dict):
                return any(_has_placeholder(v) for v in obj.values())
            return False

        assert not _has_placeholder(record["localization_strategies"]), (
            "Found unsubstituted {project_name} in localization_strategies"
        )

    def test_resolve_substitutes_in_params_and_custom_steps(self):
        """resolve_dna_params substitutes in both params and custom_steps."""
        record = resolve_dna_params(
            PROJECT_SELECTOR_ID,
            params={"project_name": PROJECT_NAME},
            project="",  # global only — has custom_steps with {project_name}
        )

        # fallback_custom_positional has custom_steps with {project_name}
        custom_strat = next(
            s for s in record["localization_strategies"]
            if s["id"] == "fallback_custom_positional"
        )
        last_step = custom_strat["custom_steps"][-1]
        assert PROJECT_NAME in last_step["target"]
        assert "{project_name}" not in last_step["target"]

        # primary strategy has item_selector with {project_name}
        primary_strat = next(
            s for s in record["localization_strategies"]
            if s["id"] == "primary"
        )
        assert PROJECT_NAME in primary_strat["params"]["item_selector"]
        assert "{project_name}" not in primary_strat["params"]["item_selector"]

    def test_resolve_leaves_unknown_placeholders_intact(self):
        """resolve_dna_params leaves unknown placeholders intact."""
        record = resolve_dna_params(
            PROJECT_SELECTOR_ID,
            params={"project_name": PROJECT_NAME},
            project="",
        )

        # fallback_role_text has {current_project_name} not in params
        role_strat = next(
            s for s in record["localization_strategies"]
            if s["id"] == "fallback_role_text"
        )
        assert "{current_project_name}" in role_strat["params"]["target_text_pattern"]

    def test_resolve_missing_dna_returns_empty_dict(self):
        """resolve_dna_params returns empty dict for non-existent dna_id."""
        result = resolve_dna_params(
            "nonexistent_xyz",
            params={"project_name": PROJECT_NAME},
            project=TESTING_COWORKER,
        )
        assert result == {}

    def test_resolve_does_not_mutate_registry(self):
        """resolve_dna_params returns a deep copy (no registry mutation)."""
        resolved = resolve_dna_params(
            PROJECT_SELECTOR_ID,
            params={"project_name": PROJECT_NAME},
            project=TESTING_COWORKER,
        )
        # Mutate
        resolved["localization_strategies"][0]["id"] = "MUTATED"

        # Re-resolve — should not have the mutation
        fresh = resolve_dna_params(
            PROJECT_SELECTOR_ID,
            params={"project_name": PROJECT_NAME},
            project=TESTING_COWORKER,
        )
        assert fresh["localization_strategies"][0]["id"] == PER_PROJECT_STRAT_ID

    def test_resolve_with_empty_params_leaves_placeholders(self):
        """resolve_dna_params with empty params leaves placeholders intact."""
        record = resolve_dna_params(
            PROJECT_SELECTOR_ID,
            params={},
            project=TESTING_COWORKER,
        )
        # {project_name} should still be present
        item_selector = record["localization_strategies"][0]["params"]["item_selector"]
        assert "{project_name}" in item_selector


# ============================================================================
# Edge cases & integration
# ============================================================================

class TestEdgeCases:
    """Test edge cases and integration scenarios."""

    def test_nonexistent_project_falls_back_to_global(self):
        """load_registry with non-existent project falls back to global."""
        registry = load_registry(project="nonexistent_project")
        assert "elements" in registry
        # Should have global elements (project_selector)
        ids = [e["id"] for e in registry["elements"]]
        assert PROJECT_SELECTOR_ID in ids
        # Should have global-only 3 strategies
        elem = next(e for e in registry["elements"] if e["id"] == PROJECT_SELECTOR_ID)
        assert len(elem["localization_strategies"]) == 3

    def test_lookup_nonexistent_project_falls_back_to_global(self):
        """lookup with non-existent project falls back to global."""
        record = lookup(PROJECT_SELECTOR_ID, project="nonexistent_project")
        assert record is not None
        assert len(record["localization_strategies"]) == 3

    def test_full_flow_lookup_then_substitute(self):
        """Full flow: load -> lookup -> get_strategy_chain -> substitute."""
        # 1. Load registry
        registry = load_registry(project=TESTING_COWORKER)
        assert PROJECT_SELECTOR_ID in [e["id"] for e in registry["elements"]]

        # 2. Lookup raw (no params)
        raw = lookup(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)
        assert raw is not None
        raw_chain = raw["localization_strategies"]
        assert len(raw_chain) == 4

        # 3. Get strategy chain
        chain = get_strategy_chain(PROJECT_SELECTOR_ID, project=TESTING_COWORKER)
        assert len(chain) == 4
        assert chain[0]["id"] == PER_PROJECT_STRAT_ID

        # 4. Resolve with params
        resolved = resolve_dna_params(
            PROJECT_SELECTOR_ID,
            params={"project_name": PROJECT_NAME},
            project=TESTING_COWORKER,
        )
        item_sel = resolved["localization_strategies"][0]["params"]["item_selector"]
        assert PROJECT_NAME in item_sel
        assert "{project_name}" not in item_sel
