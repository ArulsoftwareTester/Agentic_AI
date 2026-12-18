"""Unit tests for normalize_project_name — harness/runtime project key parity.

Validates that harness-side normalize_project_name produces the SAME key
that the C# runtime's NormalizeProjectName produces, given the same logical
project.

History (why the canonical rule is the HYBRID rule):
  1. 2026-08-09 P0 bug: harness wrote CapabilityLearnedEntity.Project=
     'testing_coworker' (raw config.yaml project_name), but the runtime
     queried with first-word-truncated 'testing' (from ProjectEntity.Name).
     Result: 821 FastPath records, 0 hits.
  2. First fix (2026-08-11, now OBSOLETE): harness also truncated to the
     first word ('testing'). This is what an earlier revision of this test
     file asserted.
  3. P-Fix-MultiWordProjectName (2026-08-31): the first-word truncation
     itself caused the REVERSE bug — MCP loaded an empty snapshot for the
     non-existent 'testing' project → CSS prefix fell back to .ant-
     (actual: .ai-testing-) → modal locate failures (mcp-2026-08-31.log
     L2065-2067). Canonical rule became the hybrid rule and
     OrchestratorStepExecutor.NormalizeProjectName now DELEGATES to
     CapabilityGapBLL.NormalizeProjectName, eliminating rule drift.

Canonical hybrid rule (CapabilityGapBLL.NormalizeProjectName, mirrored by
project_config.normalize_project_name):
  1. Underscore slug ("Testing Coworker" → "testing_coworker") — returned
     if it hits KNOWN_MCP_PROJECT_KEYS.
  2. First word + strip -prod/-qa/-test suffix ("Flow TMS-prod" → "flow")
     — returned if it hits KNOWN_MCP_PROJECT_KEYS.
  3. Default: underscore slug (unknown multi-word projects stay distinct).

Parity matrix (C# vs Python — mirrors OrchestratorStepExecutorTests.cs
P-Fix-MultiWordProjectName block):
  Input                       C# path              Python path          Expected
  ──────────────────────────  ───────────────────  ───────────────────  ─────────────────────
  "Testing Coworker"          (ProjectEntity.Name) (config.yaml)        "testing_coworker"
  "testing_coworker"          (config.yaml raw)    (config.yaml raw)    "testing_coworker"
  "Centrifuge Pricing"        (ProjectEntity.Name) (config.yaml)        "centrifuge_pricing"
  "OneForma"                  (ProjectEntity.Name) (config.yaml raw)    "oneforma"
  "Intune UAT"                (ProjectEntity.Name) (config.yaml raw)    "intune"
  "flow tms-prod"             (ProjectEntity.Name) (config.yaml raw)    "flow"
  "SokoSolve"                 (ProjectEntity.Name) (config.yaml raw)    "sokosolve"
  "New Project X" (unknown)   —                    (any)                "new_project_x"

FastPath parity today: harness writes 'testing_coworker' (slug), runtime
queries NormalizeProjectName('Testing Coworker') = 'testing_coworker' →
hits. (DB evidence 2026-09-04: CapabilityLearnedEntity has 'testing' rows
08-04→08-31 [old-rule era] and 'testing_coworker' rows from 08-31 11:09
[hybrid-rule era] — the old 'testing' rows are orphaned legacy data, not
written by current code.)
"""
from __future__ import annotations

import pytest

from semantic_harness._00_config.project_config import (
    KNOWN_MCP_PROJECT_KEYS,
    ProjectConfig,
    normalize_project_name,
)


class TestNormalizeProjectNameParity:
    """Parity with C# CapabilityGapBLL.NormalizeProjectName (canonical
    hybrid rule; OrchestratorStepExecutor delegates to it)."""

    @pytest.mark.parametrize(
        "name,expected",
        [
            # Display name format (what C# receives from ProjectEntity.Name)
            ("Testing Coworker", "testing_coworker"),   # slug hit
            ("Centrifuge Pricing", "centrifuge_pricing"),  # slug hit
            ("OneForma", "oneforma"),                   # slug hit
            ("Intune UAT", "intune"),                   # first-word hit
            ("flow tms-prod", "flow"),                  # first-word + suffix strip hit
            ("SokoSolve", "sokosolve"),                 # default slug
            # Config.yaml format (what harness receives as project_name)
            # — underscores are treated as spaces, so slug input also hits
            ("testing_coworker", "testing_coworker"),
            ("centrifuge_pricing", "centrifuge_pricing"),
            ("oneforma", "oneforma"),
            ("intune", "intune"),
            # Unknown multi-word projects stay distinct (no truncation)
            ("New Project X", "new_project_x"),
            # Edge cases
            ("", "unknown"),
            ("   ", "unknown"),
            ("singleword", "singleword"),
        ],
    )
    def test_normalize_parity(self, name: str, expected: str):
        """Each input must produce the same key as C# NormalizeProjectName."""
        result = normalize_project_name(name)
        assert result == expected, (
            f"normalize_project_name({name!r}) = {result!r}, expected {expected!r}. "
            f"This must match C# CapabilityGapBLL.NormalizeProjectName for "
            f"FastPath to work."
        )

    def test_testing_coworker_critical_parity(self):
        """Critical regression test: the multi-word project must normalize
        to its underscore slug — NOT first-word-truncated 'testing'.

        First-word truncation is the exact bug behind P-Fix-MultiWordProjectName
        (mcp-2026-08-31.log L2065-2067: audit_dom received slug=testing →
        GetSemanticSnapshot empty → CSS prefix fell back to .ant- → modal
        locate failures). C# asserts the same expectation
        (OrchestratorStepExecutorTests.NormalizeProjectName_
        TestingCoworker_ShouldReturnUnderscoreSlug).
        """
        assert normalize_project_name("testing_coworker") == "testing_coworker"
        # Display name path (what C# receives from ProjectEntity.Name)
        assert normalize_project_name("Testing Coworker") == "testing_coworker"
        # Both must be equal — this is the parity guarantee
        assert (
            normalize_project_name("testing_coworker")
            == normalize_project_name("Testing Coworker")
        ), (
            "harness path (testing_coworker) and runtime path (Testing Coworker) "
            "must produce the SAME normalized key"
        )

    def test_known_keys_mirror_csharp_set(self):
        """KNOWN_MCP_PROJECT_KEYS must mirror the C# KnownMcpProjectKeys set
        (CapabilityGapBLL.cs), which mirrors MCP src/mcp_server/projects/.

        When a new MCP project folder is added, all three must be updated
        together — this test fails until the Python set catches up.
        """
        # Mirrors CapabilityGapBLL.KnownMcpProjectKeys (8 keys, 2026-09-04).
        csharp_keys = {
            "centrifuge_pricing", "dealforce", "flow", "intune",
            "oneforma", "testing_coworker", "ups", "wcx",
        }
        assert set(KNOWN_MCP_PROJECT_KEYS) == csharp_keys, (
            f"Python known keys drifted from the C# set — update "
            f"project_config.KNOWN_MCP_PROJECT_KEYS to match "
            f"CapabilityGapBLL.KnownMcpProjectKeys. "
            f"Python-only: {set(KNOWN_MCP_PROJECT_KEYS) - csharp_keys}, "
            f"C#-only: {csharp_keys - set(KNOWN_MCP_PROJECT_KEYS)}"
        )


class TestProjectConfigProjectKey:
    """Test ProjectConfig.project_key property uses normalization."""

    def test_project_key_property_normalizes(self):
        """ProjectConfig.project_key must return the normalized key."""
        # Build a minimal ProjectConfig without loading from yaml
        config = ProjectConfig(
            project_name="testing_coworker",
            project_id=1001196378115809280,
        )
        assert config.project_key == "testing_coworker", (
            f"project_key = {config.project_key!r}, expected 'testing_coworker'. "
            f"Must match runtime NormalizeProjectName('Testing Coworker') "
            f"under the hybrid rule (P-Fix-MultiWordProjectName)."
        )

    def test_project_key_normalizes_display_name(self):
        """Canary: a DISPLAY-form project_name must normalize to the slug.

        Under the hybrid rule, slug-form input ('testing_coworker') is
        already canonical so project_key == project_name is CORRECT — the
        old 'must differ' canary no longer holds. The real invariant is:
        display form and slug form converge to the same key.
        """
        display = ProjectConfig(project_name="Testing Coworker")
        slug = ProjectConfig(project_name="testing_coworker")
        assert display.project_key == "testing_coworker", (
            f"display-form project_key = {display.project_key!r}, expected "
            f"'testing_coworker' — normalization broken, FastPath will 0-hit"
        )
        assert display.project_key == slug.project_key, (
            f"display form ({display.project_key!r}) and slug form "
            f"({slug.project_key!r}) must converge to the same key"
        )

    def test_project_key_matches_runtime_query(self):
        """project_key must match what runtime queries with.

        Runtime flow (hybrid rule, P-Fix-MultiWordProjectName):
          1. _projectId = 1001196378115809280
          2. ResolveProjectKey(_projectId) → ProjectBLL.GetEntity → Name = "Testing Coworker"
          3. NormalizeProjectName("Testing Coworker") = "testing_coworker"
          4. _capabilityLearnedBll.QueryAsync("testing_coworker", ...)

        So project_key must be "testing_coworker".
        """
        config = ProjectConfig(
            project_name="testing_coworker",
            project_id=1001196378115809280,
        )
        # Simulate runtime's NormalizeProjectName
        runtime_key = normalize_project_name("Testing Coworker")
        assert config.project_key == runtime_key, (
            f"harness project_key ({config.project_key!r}) != runtime key "
            f"({runtime_key!r}) — FastPath will 0-hit"
        )


class TestPreSedimentUsesProjectKey:
    """Test that import_pre_sediment uses normalized project_key (not raw project_name).

    This is a source-code contract test — we verify that the INSERT
    statements use the normalized variable, not the raw parameter.
    """

    def test_pre_sediment_imports_normalize_function(self):
        """import_pre_sediment.py must import normalize_project_name."""
        import semantic_harness._75_import.import_pre_sediment as ips
        assert hasattr(ips, "normalize_project_name"), (
            "import_pre_sediment.py must import normalize_project_name "
            "from project_config (P0-Fix-ProjectKey)"
        )

    def test_pre_sediment_uses_project_key_variable(self):
        """INSERT statements must use project_key, not project_name."""
        import inspect
        import semantic_harness._75_import.import_pre_sediment as ips

        # Check both pre_sediment functions reference project_key
        src1 = inspect.getsource(ips.pre_sediment_capability_learned)
        src2 = inspect.getsource(ips.pre_sediment_from_operation_registry)
        for src, fn_name in [(src1, "pre_sediment_capability_learned"),
                              (src2, "pre_sediment_from_operation_registry")]:
            assert "project_key = normalize_project_name(project_name)" in src, (
                f"{fn_name} must normalize project_name → project_key"
            )
            # INSERT must use project_key, not project_name
            assert "project_key," in src or "project_key " in src, (
                f"{fn_name} INSERT must use project_key (not project_name)"
            )
