"""Project configuration loader for semantic harness.

Each project has a config.yaml in scripts/semantic_harness/_00_config/projects/<name>/.
Paths in config.yaml are relative to the CMP repo root.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore


@dataclass
class ProjectConfig:
    """Project configuration for semantic harness."""
    project_name: str
    project_id: int = 0
    fe_src_path: Path = field(default_factory=Path)
    be_src_path: Path = field(default_factory=Path)
    entity_src_path: Path = field(default_factory=Path)
    routes_config_path: Path = field(default_factory=Path)
    layout_path: Path = field(default_factory=Path)
    output_dir: Path = field(default_factory=Path)
    login_url: str = ""
    dashboard_url: str = ""
    # CMP repo root (.../CN_Digital_AITesting_MCPPlaywrightCMP). Resolved from
    # base_dir in load(). Used by stages to locate src/mcp_server/projects/...
    # without positional output_dir.parents[N] indexing (spec §A1 —
    # pipeline-execution-bugs-from-log-analysis: parents[1] was wrong because
    # output_dir = .../notes/<project>/harness has parents[2] = CMP root).
    repo_root: Path = field(default_factory=Path)
    # Phase B Task B1 (Dual-Entry Pipeline): scenario identifies which entry
    # mode the pipeline runs in. "source_driven" (default) runs the full
    # pipeline starting from source_probe; "cases_only" skips source_probe
    # + runtime_census and case_generator reads cases from DB Library
    # (TestCaseEntity WHERE ProjectId={project}). Set by run_pipeline()
    # based on the --cases-only CLI flag. Surfaced in pipeline_run_report.json
    # via _finalize_pipeline_report() so the frontend can show an entry-mode
    # indicator on the Home report.
    scenario: str = "source_driven"  # "source_driven" or "cases_only"
    # Census auth seam mode (spec migrate-census-probe-async Task 4.2):
    # "legacy" (default) keeps the historical three-branch census login;
    # "adapter_login" opts external SUTs (no session-restore capability)
    # into in-context harness login. Unrecognized values fall back to
    # legacy with an explicit WARNING in census_auth.resolve_provider —
    # never a silent revert.
    census_auth_mode: str = "legacy"
    # Platform carrier (spec adapt-appium-to-harness Task 3): project-level
    # platform源头 for Phase 1/2 branching (runtime_census / semantic_finalize).
    # "web" (default) = Playwright path; "app" = Appium path (page_source
    # census, template gate bypass). Case-level platform is stamped onto each
    # case dict by save_cases (see is_app_case in case_importer.py) — same
    # source, so the two levels stay consistent. Never a DB column.
    platform: str = "web"  # "web" or "app"

    @classmethod
    def load(cls, project_name: str, base_dir: Optional[Path] = None) -> "ProjectConfig":
        """Load project config from _00_config/projects/<name>/config.yaml.

        Args:
            project_name: e.g. "testing_coworker"
            base_dir: CMP repo root (auto-detected if None)

        Returns:
            ProjectConfig with resolved absolute paths.
        """
        if base_dir is None:
            # Auto-detect: scripts/semantic_harness/_00_config/ → ../../../ = CMP repo root
            here = Path(__file__).resolve().parent  # .../semantic_harness/_00_config
            base_dir = here.parent.parent.parent  # → CMP root

        config_path = (
            base_dir / "scripts" / "semantic_harness" / "_00_config"
            / "projects" / project_name / "config.yaml"
        )
        if not config_path.exists():
            raise FileNotFoundError(f"Project config not found: {config_path}")

        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")

        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))

        def _resolve(p: str) -> Path:
            if not p:
                return Path()
            path = Path(p)
            if not path.is_absolute():
                path = (base_dir / path).resolve()
            return path

        return cls(
            project_name=raw.get("project_name", project_name),
            project_id=int(raw.get("project_id", 0)),
            fe_src_path=_resolve(raw.get("fe_src_path", "")),
            be_src_path=_resolve(raw.get("be_src_path", "")),
            entity_src_path=_resolve(raw.get("entity_src_path", "")),
            routes_config_path=_resolve(raw.get("routes_config_path", "")),
            layout_path=_resolve(raw.get("layout_path", "")),
            output_dir=_resolve(raw.get("output_dir", "")),
            login_url=raw.get("login_url", ""),
            dashboard_url=raw.get("dashboard_url", ""),
            census_auth_mode=str(raw.get("census_auth_mode", "legacy") or "legacy"),
            repo_root=base_dir,
            platform=_normalize_platform(raw.get("platform", "web")),
        )

    def ensure_output_dir(self) -> None:
        """Create output directory if it doesn't exist."""
        if self.output_dir:
            self.output_dir.mkdir(parents=True, exist_ok=True)

    @property
    def project_key(self) -> str:
        """Normalized project key for runtime-aligned DB writes.

        Returns the project name normalized to match the C# runtime's
        NormalizeProjectName rule (OrchestratorStepExecutor.cs L795-806):
          1. Trim + lowercase
          2. Take first word (split by space)
          3. Strip -prod/-qa/-test suffix

        Use this when writing to tables keyed by normalized project name
        (e.g. CapabilityLearnedEntity.Project). DO NOT use raw project_name
        for these tables — runtime queries use NormalizeProjectName and
        will miss records written with the un-normalized form.

        Evidence: harness wrote Project='testing_coworker' but runtime
        queried with NormalizeProjectName('Testing Coworker')='testing',
        causing 821 FastPath records to be 0-hit (runGuid=d0f9d255-e7a2
        2026-08-09, all FastPath SKIP with misleading "template_hash
        mismatch" log).
        """
        return normalize_project_name(self.project_name)


# ── Platform alias contract (unify-platform-alias-contract) ─────────────────
# Single authoritative alias set for the "platform" string carrier across the
# harness (audit-appium-harness-conformance 中危缺口统一). All consumers
# (is_app_case / _is_app_project / _is_app_platform / prompt variant pickers /
# stamping normalization) MUST go through resolve_platform_value instead of
# hard-coding ("app", "mobile").
#
# CONTRACT LOCK: the C# test TestPlatformHelperContractTests
# (YiSha.BusinessTest/AIMCPPlaywright/Orchestrator/) cross-repo regex-parses
# THESE EXACT LINES — keep single-line literal tuples with double-quoted
# space-separated elements; do not reformat.
PLATFORM_WEB_ALIASES = ("web",)
PLATFORM_APP_ALIASES = ("app", "android", "mobile")
PLATFORM_IOS_ALIASES = ("ios",)


def resolve_platform_value(raw: object) -> str:
    """Resolve a raw platform string to the canonical value contract.

    Unified alias mapping (mirrors C# TestPlatformHelper.ResolveFromEntity):
      "web"                        -> "web"  explicit short-circuit, no fallback
      "app" / "android" / "mobile" -> "app"  Appium Android (route int 1)
      "ios"                        -> "ios"  Appium iOS (route int 2)
      empty / missing / unknown    -> ""     caller decides the fallback
                                             (case-level: start_url "app://"
                                             prefix; project-level: "web")

    Returning "" (not "web") for unknown values is deliberate: consumers must
    distinguish an explicit web stamp (short-circuit, test-locked) from a
    garbage value that should fall through to the carrier fallback (C#
    switch fall-through -> StartUrl "app://" check).

    Input is trimmed + lowercased before matching (case-insensitive).
    """
    v = str(raw or "").strip().lower()
    if v in PLATFORM_WEB_ALIASES:
        return "web"
    if v in PLATFORM_APP_ALIASES:
        return "app"
    if v in PLATFORM_IOS_ALIASES:
        return "ios"
    return ""


def _normalize_platform(value: object) -> str:
    """Normalize a config.yaml platform value to "web" | "app".

    Project-level platform is a two-value field (census / Phase 1-2
    branching), so both Appium route values collapse onto "app": "ios"
    normalizes to "app" exactly like "app"/"android"/"mobile". Unknown or
    garbage values (empty/None/"desktop"/...) still fall back to "web" so a
    malformed yaml can never flip the pipeline onto the Appium path
    silently (behavior locked by tests).
    """
    return "app" if resolve_platform_value(value) in ("app", "ios") else "web"


def normalize_project_name(name: str) -> str:
    """Normalize a project name to match the C# runtime's NormalizeProjectName.

    Mirrors CapabilityGapBLL.NormalizeProjectName (canonical hybrid rule,
    P-Fix-MultiWordProjectName):
      1. Underscore slug ("Testing Coworker" → "testing_coworker") —
         returned if it hits KNOWN_MCP_PROJECT_KEYS.
      2. First word + strip -prod/-qa/-test suffix ("Flow TMS-prod" →
         "flow") — returned if it hits KNOWN_MCP_PROJECT_KEYS.
      3. Default: underscore slug (new multi-word projects stay distinct).

    KNOWN_MCP_PROJECT_KEYS mirrors the C# KnownMcpProjectKeys set, which
    mirrors the MCP src/mcp_server/projects/ directory. Keep all three
    in sync when a new MCP project folder is added.

    Bug evidence: the old first-word truncation turned "Testing Coworker"
    into "testing" → MCP loaded an empty snapshot for the non-existent
    "testing" project → CSS prefix fell back to .ant- (actual:
    .ai-testing-) → modal locate failures.

    Examples (C# → Python parity):
      "Testing Coworker" → "testing_coworker"   (slug hit)
      "testing_coworker" → "testing_coworker"   (slug hit, underscore input)
      "OneForma" → "oneforma"                   (slug hit)
      "Intune Devices" → "intune"               (first-word hit)
      "flow tms-prod" → "flow"                  (first-word + suffix strip hit)
      "SokoSolve" → "sokosolve"                 (default slug)

    Used by:
      - ProjectConfig.project_key (property)
      - import_pre_sediment.py (writes CapabilityLearnedEntity.Project)
      - Any future harness code that writes to runtime-aligned tables

    Args:
        name: Raw project name (e.g. "Testing Coworker", "testing_coworker",
              "OneForma UAT").

    Returns:
        Normalized project key, or "unknown" if name is empty.
    """
    if not name:
        return "unknown"
    lower = name.strip().lower().replace("_", " ")
    slug = lower.replace(" ", "_")
    if slug in KNOWN_MCP_PROJECT_KEYS:
        return slug
    space_idx = lower.find(" ")
    first_word = lower[:space_idx] if space_idx > 0 else lower
    dash_idx = first_word.find("-")
    if dash_idx > 0:
        first_word = first_word[:dash_idx]
    if first_word in KNOWN_MCP_PROJECT_KEYS:
        return first_word
    return slug if slug else "unknown"


# Mirrors C# CapabilityGapBLL.KnownMcpProjectKeys / MCP projects/ dir.
KNOWN_MCP_PROJECT_KEYS = frozenset({
    "centrifuge_pricing", "dealforce", "flow", "intune",
    "oneforma", "testing_coworker", "ups", "wcx",
})
