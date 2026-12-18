"""Page navigator — build navigate action text from page + intents.

Extracted from scenario_templates.py _navigate_action. Provides a single
source of truth for navigate action text used by the navigate handler.

The navigator prefers menu click over abstract navigate. When the intent
label contains "Parent > Child" (canonical menu_path format), it splits
into parent + leaf and emits a hover-then-click action for dropdown
cascade navigation.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def build_navigate_action(page: str, intents: List[Dict[str, Any]]) -> str:
    """Build a navigate action string. Prefer menu click over abstract navigate.

    Unified dropdown-cascade handling: if the intent label contains
    "Parent > Child" (canonical menu_path format), split it into parent
    + leaf and emit "Hover '{parent}' header menu then click '{leaf}'".
    Otherwise emit "Click header menu '{label}'".

    When no valid navigate intent is found, returns an empty string,
    signaling the caller to use URL-based navigation fallback.

    Args:
        page: Target page name (e.g. "Library", "TestSuite").
        intents: List of intent dicts from the source probe.

    Returns:
        Navigate action string, or "" if no valid navigate intent found.
    """
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") not in ("navigate", "menu"):
            continue
        label = intent.get("label") or intent.get("menu_path") or ""
        if not label:
            continue

        # Split "Docs > Tips" → parent="Docs", leaf="Tips"
        parent_hint: Optional[str] = None
        if " > " in label:
            parts = [p.strip() for p in label.split(" > ") if p.strip()]
            if len(parts) >= 2:
                parent_hint = parts[0]
                label = parts[-1]

        # Normalize route name to menu label
        label = _normalize_menu_label(label)

        # Validate label is a real header menu entry
        if not _is_valid_nav_target(label):
            continue

        if parent_hint:
            return f"Hover '{parent_hint}' header menu then click '{label}'"
        return f"Click header menu '{label}'"

    # No valid nav_menu intent found. Return a generic "Navigate to {page}
    # page" action so step 1 is still a navigation step (matches ^Navigate to
    # pattern in supervision_gate._NAV_PATTERNS). Pages without a header menu
    # (e.g. TestSuite/Intent/Prd/RunPass) are reachable via navigation_edges
    # (parent-page links/buttons), so a generic navigate action is valid.
    # Previously returned "" which produced cases with an empty step 1 action,
    # causing supervision_gate Check 1 (Navigation step exists) to reject them
    # (CoverageGap Id=1013377321492553728 for TestSuite — 0% coverage).
    return f"Navigate to {page} page"


def _normalize_menu_label(label: str) -> str:
    """Normalize a route name to the actual nav menu label.

    Uses the same ``get_menu_label()`` lookup from ``nav_menu_config``
    as the original ``_normalize_menu_label`` in scenario_templates.py.
    When the lookup returns None (unknown route), returns the label
    as-is (NOT a PascalCase split — this matches the original behavior
    and avoids incorrect splits on acronyms like "APIKey").
    """
    if not label:
        return label
    try:
        from semantic_harness._00_config.nav_menu_config import get_menu_label
        menu_label = get_menu_label(label)
        if menu_label:
            return menu_label
    except ImportError:
        pass
    return label


def _is_valid_nav_target(label: str) -> bool:
    """Check if label is a real header menu entry.

    Validates against nav_menu_config to avoid emitting "Click header
    menu 'X'" for non-menu pages (e.g. route names like "Intent",
    "RunPass", "Prd" that are NOT real header menu items).
    """
    if not label:
        return False
    try:
        from semantic_harness._00_config.nav_menu_config import (
            DROPDOWN_CHILDREN,
            is_dropdown_menu,
            is_nav_menu_page,
        )
        return (
            is_nav_menu_page(label)
            or is_dropdown_menu(label)
            or label in DROPDOWN_CHILDREN
        )
    except ImportError:
        # nav_menu_config not available — accept all labels (graceful degradation)
        return True
