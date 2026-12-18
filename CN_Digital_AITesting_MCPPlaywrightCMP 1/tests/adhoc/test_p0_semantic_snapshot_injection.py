"""Contract test: get_semantic_snapshot(project) returns a valid snapshot.

This is a CONTRACT TEST — it does NOT mock anything. It calls the REAL
get_semantic_snapshot() function with real project names and verifies the
real YAML files under config/scan_profiles/ are loaded correctly.

Background (Phase 0 of harness-step-determinism-css-prefix-and-container-anchor):
    The CSS prefix injection chain was suspected to be broken: audit_dom and
    table templates were falling back to .ant- even for projects with custom
    prefixCls (e.g., testing_coworker uses prefixCls='ai-testing').

    This test verifies the DATA LAYER (config_loader.get_semantic_snapshot)
    returns the correct snapshot. If this test fails, the bug is in the YAML
    files or the loader logic. If this test passes but runtime still shows
    .ant-, the bug is in the injection chain (executor templates).

Test coverage:
    1. For each registered project, get_semantic_snapshot returns non-empty
    2. table.container is non-empty for every project
    3. If css_prefix is set, table.container starts with .{css_prefix}-
    4. testing_coworker specifically uses .ai-testing- prefix (regression)
    5. _extract_css_prefix(snapshot) returns expected prefix per project
    6. Regression: testing_coworker extracted prefix is NOT .ant-
"""
import re
import sys
from pathlib import Path

import pytest

# Make src/ importable when run from repo root or adhoc dir
# (tests/adhoc/ is not a package — see pyproject.toml norecursedirs).
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.mcp_server import config_loader  # noqa: E402


# All registered projects that should have a semantic_snapshot.
# P1-Task4: Dynamic project discovery — scan config/scan_profiles/*.yaml
# (excluding *.gen.yaml and _template.yaml) so new projects are automatically
# covered without editing this test.
# _PROJECT_ROOT (parents[2] of tests/adhoc/) = CN_Digital_AITesting_MCPPlaywrightCMP/
_SCAN_PROFILES_DIR = _PROJECT_ROOT / "config" / "scan_profiles"


def _discover_projects():
    """Discover project names from scan_profiles/*.yaml.

    A "project" yaml is one that has a top-level `semantic_snapshot` field
    (in either the manual .yaml or the generated .gen.yaml). Non-project
    files (business_flows.yaml, default.yaml, *.ontology.yaml) do NOT have
    this field and are excluded.

    Project name is derived from the filename's first segment before any
    dot (e.g. "flow.yaml" -> "flow", "flow.gen.yaml" -> "flow",
    "centrifuge_pricing.ontology.yaml" -> "centrifuge_pricing").
    """
    import yaml as _yaml

    if not _SCAN_PROFILES_DIR.exists():
        return []
    projects = []
    for yaml_file in sorted(_SCAN_PROFILES_DIR.glob("*.yaml")):
        name = yaml_file.stem  # filename without extension
        # Skip templates and underscore-prefixed files
        if name.startswith("_"):
            continue
        # Read yaml and check for semantic_snapshot field — this excludes
        # non-project configs (business_flows, default, *.ontology) that
        # don't have semantic_snapshot
        try:
            with open(yaml_file, "r", encoding="utf-8") as f:
                data = _yaml.safe_load(f) or {}
            if isinstance(data, dict) and "semantic_snapshot" in data:
                # Project name = first segment before any dot
                # e.g. "flow.gen" -> "flow", "centrifuge_pricing" -> "centrifuge_pricing"
                project_name = name.split(".")[0]
                projects.append(project_name)
        except Exception:
            continue
    # Deduplicate (flow.yaml and flow.gen.yaml both resolve to "flow")
    seen = set()
    unique = []
    for p in projects:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


PROJECTS = _discover_projects()


def _extract_css_prefix(snapshot):
    """Replicate _css_prefix_from_snapshot from shared_ui_helpers.py.tpl.

    The .py.tpl file is a template (not a Python module), so it cannot be
    imported directly. We replicate the prefix-extraction regex here for
    testing. The source of truth is shared_ui_helpers.py.tpl; if that logic
    changes, this helper must be updated to match.
    """
    table_container = (snapshot.get("table") or {}).get("container", "")
    if not table_container:
        return ".ant-"  # default fallback
    m = re.match(r'^(\.[a-z0-9-]+-)([a-z][a-z0-9-]*)$', table_container)
    if m:
        return m.group(1)
    return ".ant-"


@pytest.fixture(autouse=True)
def _clear_config_cache():
    """Clear config cache before each test for fresh YAML reads."""
    config_loader.clear_cache()
    yield
    config_loader.clear_cache()


@pytest.mark.parametrize("project", PROJECTS)
def test_snapshot_non_empty(project):
    """Contract: get_semantic_snapshot(project) returns a non-empty dict."""
    snapshot = config_loader.get_semantic_snapshot(project)
    assert snapshot, f"project={project} returned empty snapshot"


@pytest.mark.parametrize("project", PROJECTS)
def test_table_container_non_empty(project):
    """Contract: table.container is non-empty for every registered project."""
    snapshot = config_loader.get_semantic_snapshot(project)
    table_container = (snapshot.get("table") or {}).get("container", "")
    assert table_container, (
        f"project={project} table.container is empty — "
        "harness has no static table selector (harness inaction)"
    )


@pytest.mark.parametrize("project", PROJECTS)
def test_table_container_matches_css_prefix(project):
    """Contract: if css_prefix is set, table.container starts with .{css_prefix}-.

    Projects without css_prefix (e.g., oneforma/ups use default .el-,
    centrifuge_pricing uses shadcn/ui without prefix) are skipped — only
    projects that explicitly declare a custom prefixCls are checked.
    """
    snapshot = config_loader.get_semantic_snapshot(project)
    css_prefix = snapshot.get("css_prefix")
    if not css_prefix:
        pytest.skip(f"project={project} has no css_prefix field — skip prefix match")
    table_container = (snapshot.get("table") or {}).get("container", "")
    expected = f".{css_prefix}-"
    assert table_container.startswith(expected), (
        f"project={project} css_prefix={css_prefix!r} but table.container="
        f"{table_container!r} does not start with {expected!r}"
    )


def test_testing_coworker_uses_ai_testing_prefix():
    """Regression: testing_coworker uses prefixCls='ai-testing', NOT 'ant'.

    testing_coworker's frontend (antdConfig.ts) sets ConfigProvider
    prefixCls='ai-testing', which rewrites all .ant-* classes to
    .ai-testing-*. The semantic_snapshot must reflect this — table.container
    must start with .ai-testing-, not .ant-.
    """
    snapshot = config_loader.get_semantic_snapshot("testing_coworker")
    table_container = (snapshot.get("table") or {}).get("container", "")
    assert table_container.startswith(".ai-testing-"), (
        f"Expected .ai-testing- prefix but got table.container="
        f"{table_container!r} — snapshot injection is broken or YAML is "
        "missing prefixCls!"
    )
    # Regression: must NOT be .ant- (proves prefixCls was injected)
    assert not table_container.startswith(".ant-"), (
        f"table.container={table_container!r} starts with .ant- — "
        "prefixCls='ai-testing' was NOT injected (bug: harness inaction)!"
    )


@pytest.mark.parametrize("project", PROJECTS)
def test_extract_css_prefix_returns_expected(project):
    """Contract: _extract_css_prefix returns the prefix from snapshot.

    For projects with css_prefix set, the extracted prefix should equal
    .{css_prefix}-. For projects without css_prefix, the extracted prefix
    should still be derivable from table.container when it matches the
    .{prefix}-{component} pattern.
    """
    snapshot = config_loader.get_semantic_snapshot(project)
    prefix = _extract_css_prefix(snapshot)
    css_prefix = snapshot.get("css_prefix")
    if css_prefix:
        expected = f".{css_prefix}-"
        assert prefix == expected, (
            f"project={project} css_prefix={css_prefix!r} but extracted prefix="
            f"{prefix!r} (expected {expected!r})"
        )
    else:
        # No css_prefix declared: when table.container matches the
        # .{prefix}-{component} pattern, extracted prefix must match the
        # leading component. Containers that don't match (e.g.,
        # "main [role='tabpanel']") fall back to .ant- — acceptable.
        table_container = (snapshot.get("table") or {}).get("container", "")
        if table_container:
            m = re.match(r'^(\.[a-z0-9-]+-)([a-z][a-z0-9-]*)$', table_container)
            if m:
                assert prefix == m.group(1), (
                    f"project={project} extracted prefix={prefix!r} doesn't "
                    f"match table.container's leading component "
                    f"(expected {m.group(1)!r})"
                )


def test_testing_coworker_prefix_is_not_ant():
    """Regression: testing_coworker extracted prefix is NOT .ant-.

    This is the canary test for spec Task 4: if this fails, the snapshot
    injection chain is broken and table templates will fall back to .ant-
    selectors that never match testing_coworker's .ai-testing-* DOM.
    """
    snapshot = config_loader.get_semantic_snapshot("testing_coworker")
    prefix = _extract_css_prefix(snapshot)
    assert prefix == ".ai-testing-", (
        f"Expected .ai-testing- but got {prefix!r} — "
        "snapshot injection is broken!"
    )
