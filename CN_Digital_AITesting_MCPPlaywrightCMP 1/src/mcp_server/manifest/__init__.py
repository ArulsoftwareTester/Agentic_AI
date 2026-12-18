"""Manifest package — auto-generated dev-time documentation generators.

This package was extracted from ``template_base.py`` in spec v6 P9-C follow-up
("different layers in different folders"). It contains:

  - ``helper_manifest`` (P7): scans every loaded ``.py.tpl`` template and
    produces a manifest of helper definitions, references, duplicates, and
    dead code. Output: ``helper_manifest.json``.
  - ``test_impact_map`` (P8): queries the backend (CapabilityLearned +
    Project + TestCase tables) and maps helper/template/four_tuple →
    affected case_ids. Output: ``test_impact_map.json``.
  - ``backends``: HTTP I/O helpers isolating all backend (port 5001) calls
    from the manifest generators. Mockable in tests via
    ``patch.multiple('src.mcp_server.manifest.backends', ...)``.

Why a separate package:
  - Keeps ``template_base.py`` focused on the runtime executor contract
    (ExecutorBase + TemplateHash registry). Dev-time generators are a
    different concern and belong in their own layer.
  - Enables parallel iteration on manifest generators without touching the
    runtime hot path.
  - Makes the public API explicit (``from src.mcp_server.manifest import
    generate_helper_manifest`` reads as "dev-time tooling" vs.
    ``from src.mcp_server.template_base import build`` which reads as
    "runtime contract").

Public API (re-exported here for one-line imports):
  - ``generate_helper_manifest()``, ``write_helper_manifest()``
  - ``generate_test_impact_map()``, ``write_test_impact_map()``
  - ``fetch_capability_learned_list()``, ``fetch_project_list()``,
    ``fetch_testcase_list()``

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P7 (L407-475) + P8 (L478-557)
"""
from __future__ import annotations

# P7: Helper manifest generators
from .helper_manifest import (
    generate_helper_manifest,
    write_helper_manifest,
    template_key,
    scan_template_for_helpers,
)

# P8: Test impact map generators
from .test_impact_map import (
    generate_test_impact_map,
    write_test_impact_map,
    parse_template_key_to_project_context,
)

# Backend HTTP fetch helpers (P8 dependencies)
from .backends import (
    fetch_capability_learned_list,
    fetch_project_list,
    fetch_testcase_list,
    get_backend_base_url,
)

__all__ = [
    # P7
    "generate_helper_manifest",
    "write_helper_manifest",
    "template_key",
    "scan_template_for_helpers",
    # P8
    "generate_test_impact_map",
    "write_test_impact_map",
    "parse_template_key_to_project_context",
    # backends
    "fetch_capability_learned_list",
    "fetch_project_list",
    "fetch_testcase_list",
    "get_backend_base_url",
]
