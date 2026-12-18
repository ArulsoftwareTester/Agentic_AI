"""Static dialog census loader (batch 61e5e391 action item 4, 2026-09-08).

The P3 Delete template previously fabricated a "Click 'OK' button in the
confirmation dialog" step in scenario-first mode — a dialog the deployed
app never renders (batches c740 + 61e5e391: 24 cases failed
``click_button_not_found`` label='OK'). The per-project census file
``dialogs_census.<project>.json`` in this directory enumerates the
live-observed confirmation flows per (page → flow → confirm button) so the
generator only ever emits buttons a census recorded:

  - ``confirm_button: ""``  → NO separate confirmation dialog exists for
    that flow; the caller SKIPS the confirm click step and proceeds
    directly to the post-delete verify.
  - non-empty string        → a live-probed dialog button label.

``page`` may be the component page name (``"DictionaryPage"``) or the nav
menu label (``"⚙️Configuration"``) — menu labels are resolved via the
inverse of ``ROUTE_TO_MENU`` (same convention as
``options_census.pick_option_value``).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

_CONFIG_DIR = Path(__file__).resolve().parent


def dialogs_census_path(project: str) -> Path:
    """Path of the static dialog census file for ``project``."""
    return _CONFIG_DIR / f"dialogs_census.{project}.json"


@lru_cache(maxsize=16)
def _load_flows_cached(project: str) -> Dict[str, Any]:
    """Load and cache the ``delete_confirm`` payload of the project census.

    Returns {} when the file is missing/corrupt — callers then keep their
    previous behavior (zero behavior change for projects without a census).
    """
    path = dialogs_census_path(project)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    flows = data.get("delete_confirm") if isinstance(data, dict) else None
    return flows if isinstance(flows, dict) else {}


def delete_confirm_button(page: str, project: Optional[str] = None) -> Optional[str]:
    """Return the census-recorded confirm button for ``page``'s delete flow.

    ``""``   → the census recorded NO confirmation dialog (skip the confirm
               click step).
    ``None`` → the census does not cover this project/page — the caller
               keeps its previous behavior.

    Unlisted pages fall back to the ``_default`` census entry when present.
    """
    if project is None:
        try:
            from semantic_harness._00_config.nav_menu_config import (
                get_current_project,
            )
            project = get_current_project()
        except Exception:
            return None
    flows = _load_flows_cached(project or "")
    if not flows:
        return None
    entry = flows.get(page)
    if not isinstance(entry, dict):
        page_name = ""
        try:
            from semantic_harness._00_config.nav_menu_config import ROUTE_TO_MENU
            page_name = {v: k for k, v in ROUTE_TO_MENU.items()}.get(page) or ""
        except Exception:
            page_name = ""
        if page_name:
            entry = flows.get(page_name)
    if not isinstance(entry, dict):
        entry = flows.get("_default")
    if not isinstance(entry, dict):
        return None
    return str(entry.get("confirm_button", ""))
