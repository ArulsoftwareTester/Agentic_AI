"""Pytest configuration for semantic_harness tests.

Adds scripts/ to sys.path so `from semantic_harness.xxx import yyy` works.
Per spec §8.6.7 PYTHONPATH trap documentation.
"""
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))


@pytest.fixture(autouse=True)
def _isolate_nav_menu_config():
    """Snapshot & restore nav_menu_config module state around every test.

    Pollution attribution (2026-09-25, semantic_harness dir-run triage):
    ``configure_for_project()`` MUTATES the module-level ROUTE_TO_MENU /
    ACTUAL_MENUS / MENU_TO_ROUTE dicts IN PLACE (clear+update) and rebinds
    ROUTE_TO_URL / DEFAULT_START_URL / CURRENT_PROJECT. The generator
    chain calls it internally (narrative_journey_builder /
    case_matrix_generators / case_quality_gate), so ANY test exercising
    the generator silently re-scopes the singleton for every LATER test
    in the same pytest process (alphabetical collection): tests that read
    the static tables via the fallback path then observe another
    project's data — green when run alone, red in a directory run.

    Restore mirrors the proven guard in
    tests/semantic_harness/test_generator_fixes_b5a1efdf.py: dicts are
    restored via clear+update (consumers hold references from
    ``from ... import ROUTE_TO_MENU``), scalars are rebound via setattr.
    """
    from semantic_harness._00_config import nav_menu_config as nmc

    snap = {
        "route_to_menu": dict(nmc.ROUTE_TO_MENU),
        "actual_menus": set(nmc.ACTUAL_MENUS),
        "menu_to_route": dict(nmc.MENU_TO_ROUTE),
        "route_to_url": dict(getattr(nmc, "ROUTE_TO_URL", {}) or {}),
        "start_url": nmc.DEFAULT_START_URL,
        "current_project": getattr(nmc, "CURRENT_PROJECT", None),
    }
    yield
    nmc.ROUTE_TO_MENU.clear()
    nmc.ROUTE_TO_MENU.update(snap["route_to_menu"])
    nmc.ACTUAL_MENUS.clear()
    nmc.ACTUAL_MENUS.update(snap["actual_menus"])
    nmc.MENU_TO_ROUTE.clear()
    nmc.MENU_TO_ROUTE.update(snap["menu_to_route"])
    if hasattr(nmc, "ROUTE_TO_URL"):
        nmc.ROUTE_TO_URL.clear()
        nmc.ROUTE_TO_URL.update(snap["route_to_url"])
    nmc.DEFAULT_START_URL = snap["start_url"]
    nmc.CURRENT_PROJECT = snap["current_project"]
