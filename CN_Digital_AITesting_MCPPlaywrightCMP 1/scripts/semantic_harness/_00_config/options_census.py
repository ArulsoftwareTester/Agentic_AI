"""Static page option census loader (action item A3, 2026-09-07).

The generator previously filled CONSTRAINED controls (native ``<select>``,
search-style combobox) with the fabricated ``AutoTest-<ts>`` text — a value
no option list contains (c740 incident: 23 dealforce NewDeal fill-value
mismatches). The per-project census file ``options_census.<project>.json``
in this directory enumerates the allowed option values per
(page_name → control label → option list) and is consumed by BOTH:

  - the case generator (:mod:`semantic_harness._50_scenarios.scenario_templates`)
    via :func:`pick_option_value`, and
  - the stage contract rule ``fill_value_membership``
    (:func:`semantic_harness._90_pipeline.stage_contracts._load_option_census`)

so generated fill values and the membership check read the same source of
truth. Data provenance per project is documented in each JSON's ``source``
field (dealforce: DealForce source enums + live intake label probes).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_CONFIG_DIR = Path(__file__).resolve().parent


def option_census_path(project: str) -> Path:
    """Path of the static option census file for ``project``."""
    return _CONFIG_DIR / f"options_census.{project}.json"


@lru_cache(maxsize=16)
def _load_pages_cached(project: str) -> Dict[str, Any]:
    """Load and cache the ``pages`` payload of the project census.

    Returns {} when the file is missing/corrupt — callers then fall back to
    their previous behavior (zero behavior change for projects without a
    census file).
    """
    path = option_census_path(project)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    pages = data.get("pages") if isinstance(data, dict) else None
    return pages if isinstance(pages, dict) else {}


def load_option_census(project: str) -> Dict[str, Any]:
    """Return the project census as ``{page_name: {label: [options]}}``."""
    return _load_pages_cached(project)


def _resolve_options(page_options: Dict[str, Any], label: str) -> List[str]:
    """Match ``label`` against census keys: exact first, then the
    required-marker-stripped variant (census keys carry the live label text,
    e.g. ``'Client Tier *'``; callers may pass either form)."""
    candidates = [label, label.strip()]
    stripped = label.strip().rstrip("*").strip()
    if stripped:
        candidates.append(stripped)
    for key in candidates:
        if not key:
            continue
        raw = page_options.get(key)
        if isinstance(raw, (list, tuple)):
            opts = [str(o).strip() for o in raw if str(o).strip()]
            if opts:
                return opts
    # last resort: normalized census keys (label text without the '*')
    for key, raw in page_options.items():
        if isinstance(raw, (list, tuple)) and str(key).strip().rstrip("*").strip() == stripped and stripped:
            opts = [str(o).strip() for o in raw if str(o).strip()]
            if opts:
                return opts
    return []


def pick_option_value(
    page: str, label: str, project: Optional[str] = None
) -> Tuple[str, str]:
    """Return ``(fill_value, evidence)`` for a constrained control.

    ``("", "")`` when the census does not constrain this (page, label) —
    the caller falls back to its free-text value (e.g. ``AutoTest-<ts>``).

    ``page`` may be the component page name (``"NewDealPage"``) or the nav
    menu label (``"New Deal"``) — scenario templates receive the menu label;
    it is resolved via the inverse of ``ROUTE_TO_MENU`` (same convention as
    ``scenario_templates._typed_fill_value``).

    The value is an EXACT option text taken from the MIDDLE of the option
    list (middle avoids the first-entry placeholder/default bias). No
    uniqueness suffix is ever appended: a suffix would break native select
    exact-option matching, and for search-style comboboxes the exact text is
    already a searchable prefix.
    """
    if project is None:
        try:
            from semantic_harness._00_config.nav_menu_config import (
                get_current_project,
            )
            project = get_current_project()
        except Exception:
            return "", ""
    pages = _load_pages_cached(project or "")
    if not pages:
        return "", ""
    page_options = pages.get(page)
    if not isinstance(page_options, dict):
        page_name = ""
        try:
            from semantic_harness._00_config.nav_menu_config import ROUTE_TO_MENU
            page_name = {v: k for k, v in ROUTE_TO_MENU.items()}.get(page) or ""
        except Exception:
            page_name = ""
        page_options = pages.get(page_name) if page_name else None
    if not isinstance(page_options, dict):
        return "", ""
    options = _resolve_options(page_options, label)
    if not options:
        return "", ""
    value = options[len(options) // 2]
    evidence = (
        f"fill value drawn from static option census "
        f"options_census.{project}.json (page={page}, label={label}) — "
        f"exact census option text, no uniqueness suffix (select needs "
        f"exact match; search combobox needs a searchable prefix)"
    )
    return value, evidence
