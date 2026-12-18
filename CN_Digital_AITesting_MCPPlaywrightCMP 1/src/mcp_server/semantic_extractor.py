"""Semantic Extractor — splits raw DOM probe result into 3 categories.

Used by:
    - probe_lib.py (probe script → writes 3 rows per page to DB)
    - playwright_manager.py capture hook (failure → writes 3 rows to DB)

Each raw DOM probe result has the shape:
    {
        "framework": "AntDesign",
        "form":   {"container": "...", "item_label": "...", ...},
        "table":  {"container": "...", "row": "...", ...},
        "icon":   {"impl": "...", ...},
        "button": {...}, "dropdown": {...}, "menu": {...},
        "url": "...", "title": "..."
    }

This module splits it into 3 category payloads (page/table/form), each containing
ONLY that category's fields (no prefix), aligned with PROBE_DISCOVERABLE_FIELDS
in semantic_memory.py:

    page_payload  = {"framework": ..., "container": ..., "sidebar": ...}
    table_payload = {"container": ..., "row": ..., "cell": ..., "header": ...}
    form_payload  = {"framework": ..., "container": ..., "item_label": ..., ...}

Row schema (one per category, deduped by (Project, UrlHash, Category, RunGuid)):
    AuditDomRecordEntity.SnapshotJson = json.dumps(category_payload)

Reviewed by: Architecture Team · LMSL P2
"""
import json
import hashlib
from typing import Dict, List, Optional, Tuple


# ═══════════════════════════════════════════════════════════════════════════
#  Category → Source Field Mapping
# ═══════════════════════════════════════════════════════════════════════════
# Each category maps a raw DOM field → its target field name in the payload.
# Fields not in any map (button, dropdown, menu, icon) are dropped (future use).

PAGE_FIELD_MAP = {
    # raw_dom_key  →  payload_key
    "framework": "framework",
    # page-level navigation (extracted from raw "menu" if present)
    "page_container": "container",
    "page_sidebar": "sidebar",
}

TABLE_FIELD_MAP = {
    # raw_dom.table.*  → payload_key (no prefix)
    "container": "container",
    "row": "row",
    "cell": "cell",
    "header": "header",
}

FORM_FIELD_MAP = {
    # raw_dom.form.*  → payload_key (no prefix)
    "framework": "framework",        # also in form (page may differ per page)
    "container": "container",
    "blade_form": "blade_form",
    "modal_form": "modal_form",
    "drawer_form": "drawer_form",
    "item_label": "item_label",
    "input_field": "input_field",
}


def extract_categories(raw_dom: dict) -> Dict[str, dict]:
    """Split raw DOM probe result into 3 category payloads.

    Args:
        raw_dom: Full DOM probe result (from DOM_PROBE_JS / audit_js).

    Returns:
        dict with keys "page", "table", "form" (each is a dict of category fields).
        Empty categories are omitted (caller checks key existence).
    """
    if not raw_dom or not isinstance(raw_dom, dict):
        return {}

    result = {}

    # ─── page category ─────────────────────────────────────────────────────
    page_payload = {}
    if raw_dom.get("framework"):
        page_payload["framework"] = raw_dom["framework"]
    # Pull sidebar from raw "menu" if present
    raw_menu = raw_dom.get("menu", {}) or {}
    if raw_menu.get("sidebar"):
        page_payload["sidebar"] = raw_menu["sidebar"]
    if raw_menu.get("container"):
        page_payload["container"] = raw_menu["container"]
    if page_payload:
        result["page"] = page_payload

    # ─── table category ───────────────────────────────────────────────────
    raw_table = raw_dom.get("table", {}) or {}
    table_payload = {}
    for raw_key, payload_key in TABLE_FIELD_MAP.items():
        val = raw_table.get(raw_key)
        if val:
            table_payload[payload_key] = val
    if table_payload:
        result["table"] = table_payload

    # ─── form category ─────────────────────────────────────────────────────
    raw_form = raw_dom.get("form", {}) or {}
    form_payload = {}
    # framework from top-level (may differ per page)
    if raw_dom.get("framework"):
        form_payload["framework"] = raw_dom["framework"]
    for raw_key, payload_key in FORM_FIELD_MAP.items():
        if raw_key == "framework":
            continue  # already added above
        val = raw_form.get(raw_key)
        if val:
            form_payload[payload_key] = val
    if form_payload:
        result["form"] = form_payload

    return result


def build_db_rows(
    project: str,
    page_key: str,
    page_url: str,
    run_guid: str,
    raw_dom: dict,
    trigger: str = "probe_explicit",
    step_index: int = 0,
) -> List[dict]:
    """Build up to 3 DB row dicts (one per non-empty category).

    Each row dict has the shape AuditDomRecordEntity expects (POST /api/auditdom/record).

    Returns:
        List of dicts (0 to 3 rows). Caller inserts each via HTTP POST.
    """
    categories = extract_categories(raw_dom)
    if not categories:
        return []

    url_hash = sha256(page_url) if page_url else None
    captured_at = _now_iso()

    rows = []
    for category, payload in categories.items():
        rows.append({
            "Project": project,
            "PageKey": page_key,
            "Category": category,
            "PageUrl": page_url,
            "UrlHash": url_hash,
            "RunGuid": run_guid,
            "Trigger": trigger,
            "StepIndex": step_index,
            "SnapshotJson": json.dumps(payload, ensure_ascii=False),
            "CapturedAt": captured_at,
            "MergedToYaml": False,
            "MergeBatchId": None,
        })

    return rows


# ═══════════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════════
def sha256(input: str) -> str:
    """SHA256 hash of input string (for dedup index)."""
    if not input:
        return None
    return hashlib.sha256(input.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    """Current UTC time as ISO 8601 string (e.g. 2026-06-30T10:00:00Z)."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
