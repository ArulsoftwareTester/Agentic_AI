"""W11.2: Source-code change detector.

Compares two ``static_probe_results.json`` snapshots (old vs new) and emits a
``change_impact_report.json`` consumed by ``case_importer`` in incremental
mode (spec §10).

The report enumerates:
  - added_pages / removed_pages  (from route_inventory, by page_name)
  - modified_elements             (from label_registry, menu_items,
                                   route_handlers, api_contracts)
  - affected_case_ids             (always [] here — case_importer maps
                                   modified_elements to real case IDs at
                                   import time; this module has no DB
                                   access)
  - summary                       (per-bucket counts + total_affected=0 /
                                   total_preserved=0 since no DB query is
                                   performed)

CLI:
    python -m semantic_harness._90_pipeline.change_detector \
        --old old.json --new new.json --output report.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _compute_md5(data: Any) -> str:
    """Serialize ``data`` to deterministic JSON and return its md5 hex digest.

    Used to fingerprint a probe-results dict so callers can decide whether
    the source tree changed between two pipeline runs without deep
    comparison. ``sort_keys=True`` + tight separators give a stable hash
    regardless of dict insertion order.
    """
    payload = json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


# ── Dimension-specific diff functions ───────────────────────────────────────


def _diff_route_inventory(
    old_routes: List[Dict], new_routes: List[Dict]
) -> Tuple[List[str], List[str]]:
    """Compare ``route_inventory`` entries by ``page_name``.

    Each entry is ``{path, page_name, ...}``. Returns
    ``(added_pages, removed_pages)`` — sorted lists of page_name strings.
    """
    old_pages = {
        str(r.get("page_name", "")) for r in old_routes if r.get("page_name")
    }
    new_pages = {
        str(r.get("page_name", "")) for r in new_routes if r.get("page_name")
    }
    added = sorted(new_pages - old_pages)
    removed = sorted(old_pages - new_pages)
    return added, removed


def _diff_label_registry(
    old_labels: List[Dict], new_labels: List[Dict]
) -> List[Dict]:
    """Compare ``label_registry`` entries keyed by ``(page_name, label)``.

    Emits one entry per change. ``change_type`` is one of:
      - ``added``          : element present in new but not in old
      - ``removed``        : element present in old but not in new
      - ``label_changed``  : same ``(page_name, element_type, container)``
        signature but different label text (carries ``old_value`` /
        ``new_value``)

    Pairs of removed+added entries that share ``(page, element_type,
    container)`` are reinterpreted as ``label_changed`` so downstream
    case_importer can mark the corresponding cases for regeneration rather
    than treating them as two independent add/remove events.
    """
    Key = Tuple[str, str]
    Sig = Tuple[str, str, str]

    def _key(lbl: Dict) -> Key:
        return (str(lbl.get("page_name", "")), str(lbl.get("label", "")))

    def _sig(lbl: Dict) -> Sig:
        # Stable signature for label_changed pairing. Falls back to
        # label_type (legacy field) when element_type is absent.
        element = str(lbl.get("element_type") or lbl.get("label_type", ""))
        container = str(
            lbl.get("container") or lbl.get("container_anchor", "")
        )
        return (str(lbl.get("page_name", "")), element, container)

    def _element_field(lbl: Dict) -> str:
        return str(lbl.get("element_type") or lbl.get("label_type", ""))

    old_map: Dict[Key, Dict] = {_key(l): l for l in old_labels}
    new_map: Dict[Key, Dict] = {_key(l): l for l in new_labels}

    removed_keys: Set[Key] = set(old_map.keys()) - set(new_map.keys())
    added_keys: Set[Key] = set(new_map.keys()) - set(old_map.keys())

    # Bucket removed entries by signature so an added entry can find its
    # removed counterpart (same logical element, different label text).
    removed_by_sig: Dict[Sig, List[Dict]] = {}
    for key in removed_keys:
        lbl = old_map[key]
        removed_by_sig.setdefault(_sig(lbl), []).append(lbl)

    label_changed: List[Dict] = []
    consumed_removed: Set[Key] = set()
    consumed_added: Set[Key] = set()
    for added_key in added_keys:
        added_lbl = new_map[added_key]
        for cand in removed_by_sig.get(_sig(added_lbl), []):
            cand_key = _key(cand)
            if cand_key in consumed_removed:
                continue
            if cand.get("label", "") != added_lbl.get("label", ""):
                label_changed.append(
                    {
                        "page": added_lbl.get("page_name", ""),
                        "element": _element_field(added_lbl),
                        "label": cand.get("label", ""),
                        "change_type": "label_changed",
                        "old_value": cand.get("label", ""),
                        "new_value": added_lbl.get("label", ""),
                    }
                )
                consumed_removed.add(cand_key)
                consumed_added.add(added_key)
                break

    modified: List[Dict] = []
    for key in added_keys - consumed_added:
        lbl = new_map[key]
        modified.append(
            {
                "page": lbl.get("page_name", ""),
                "element": _element_field(lbl),
                "label": lbl.get("label", ""),
                "change_type": "added",
            }
        )
    for key in removed_keys - consumed_removed:
        lbl = old_map[key]
        modified.append(
            {
                "page": lbl.get("page_name", ""),
                "element": _element_field(lbl),
                "label": lbl.get("label", ""),
                "change_type": "removed",
            }
        )
    modified.extend(label_changed)
    return modified


def _diff_menu_items(
    old_menus: List[Dict], new_menus: List[Dict]
) -> List[Dict]:
    """Compare ``menu_items`` and emit one ``menu_changed`` entry per change.

    Each menu item is keyed by ``(label, path)`` so reordering alone does not
    trigger a report. Adds and removes are both surfaced as
    ``change_type="menu_changed"``.
    """
    Key = Tuple[str, str]

    def _key(m: Dict) -> Key:
        return (str(m.get("label", "")), str(m.get("path", "")))

    old_map: Dict[Key, Dict] = {_key(m): m for m in old_menus}
    new_map: Dict[Key, Dict] = {_key(m): m for m in new_menus}

    removed_keys: Set[Key] = set(old_map.keys()) - set(new_map.keys())
    added_keys: Set[Key] = set(new_map.keys()) - set(old_map.keys())

    modified: List[Dict] = []
    for key in added_keys:
        m = new_map[key]
        modified.append(
            {
                "page": m.get("page_name", "Menu"),
                "element": "menu",
                "label": m.get("label", ""),
                "change_type": "menu_changed",
                "old_value": "",
                "new_value": m.get("label", ""),
            }
        )
    for key in removed_keys:
        m = old_map[key]
        modified.append(
            {
                "page": m.get("page_name", "Menu"),
                "element": "menu",
                "label": m.get("label", ""),
                "change_type": "menu_changed",
                "old_value": m.get("label", ""),
                "new_value": "",
            }
        )
    return modified


def _diff_route_handlers(
    old_handlers: List[Dict], new_handlers: List[Dict]
) -> List[Dict]:
    """Compare ``route_handlers`` keyed by ``(http_method, path)``.

    Emits ``api_added`` for new endpoints and ``api_removed`` for removed
    ones. Accepts either ``http_method`` (RouteHandler dataclass field) or
    ``method`` (ApiContract field) — both are normalized to upper case.
    """
    Key = Tuple[str, str]

    def _key(h: Dict) -> Key:
        method = str(h.get("http_method") or h.get("method", "")).upper()
        return (method, str(h.get("path", "")))

    old_map: Dict[Key, Dict] = {_key(h): h for h in old_handlers}
    new_map: Dict[Key, Dict] = {_key(h): h for h in new_handlers}

    removed_keys: Set[Key] = set(old_map.keys()) - set(new_map.keys())
    added_keys: Set[Key] = set(new_map.keys()) - set(old_map.keys())

    modified: List[Dict] = []
    for key in added_keys:
        h = new_map[key]
        modified.append(
            {
                "page": h.get("controller", ""),
                "element": "api",
                "label": f"{key[0]} {key[1]}",
                "change_type": "api_added",
            }
        )
    for key in removed_keys:
        h = old_map[key]
        modified.append(
            {
                "page": h.get("controller", ""),
                "element": "api",
                "label": f"{key[0]} {key[1]}",
                "change_type": "api_removed",
            }
        )
    return modified


def _diff_api_contracts(
    old_contracts: List[Dict], new_contracts: List[Dict]
) -> List[Dict]:
    """Compare ``api_contracts`` keyed by ``(method, path)``.

    Emits ``validation_changed`` when the ``validation_rules`` list of an
    endpoint differs between snapshots. JSON-encoded old/new rule lists are
    attached as ``old_value`` / ``new_value`` so the report stays
    plain-text serializable.
    """
    Key = Tuple[str, str]

    def _key(c: Dict) -> Key:
        return (str(c.get("method", "")).upper(), str(c.get("path", "")))

    old_map: Dict[Key, Dict] = {_key(c): c for c in old_contracts}
    new_map: Dict[Key, Dict] = {_key(c): c for c in new_contracts}

    modified: List[Dict] = []
    for key in set(old_map.keys()) & set(new_map.keys()):
        old_rules = old_map[key].get("validation_rules", [])
        new_rules = new_map[key].get("validation_rules", [])
        if old_rules != new_rules:
            modified.append(
                {
                    "page": new_map[key].get("controller", ""),
                    "element": "api_contract",
                    "label": f"{key[0]} {key[1]}",
                    "change_type": "validation_changed",
                    "old_value": json.dumps(old_rules, sort_keys=True),
                    "new_value": json.dumps(new_rules, sort_keys=True),
                }
            )
    return modified


# ── Main entry point ────────────────────────────────────────────────────────


def detect_changes(
    old_results: Dict,
    new_results: Dict,
    old_hash: str = "",
    new_hash: str = "",
) -> Dict[str, Any]:
    """Compare two ``static_probe_results`` snapshots.

    Args:
        old_results: previous ``static_probe_results.json`` loaded as a dict
            (contains ``route_inventory``, ``label_registry``, ``menu_items``,
            ``route_handlers``, ``api_contracts``).
        new_results: current ``static_probe_results.json`` loaded as a dict.
        old_hash: optional md5 of the old snapshot. When empty, it is
            recomputed from ``old_results`` via :func:`_compute_md5`.
        new_hash: optional md5 of the new snapshot. When empty, it is
            recomputed from ``new_results``.

    Returns:
        A ``change_impact_report`` dict with the schema documented in the
        module docstring. ``affected_case_ids`` is always ``[]`` —
        ``case_importer`` resolves it from ``modified_elements`` during
        incremental import (spec §10). Likewise, ``summary.total_affected``
        and ``summary.total_preserved`` are 0 because this module performs
        no DB query.
    """
    last_run_hash = old_hash or _compute_md5(old_results)
    current_run_hash = new_hash or _compute_md5(new_results)

    added_pages, removed_pages = _diff_route_inventory(
        old_results.get("route_inventory", []),
        new_results.get("route_inventory", []),
    )

    modified_elements: List[Dict] = []
    modified_elements.extend(
        _diff_label_registry(
            old_results.get("label_registry", []),
            new_results.get("label_registry", []),
        )
    )
    modified_elements.extend(
        _diff_menu_items(
            old_results.get("menu_items", []),
            new_results.get("menu_items", []),
        )
    )
    modified_elements.extend(
        _diff_route_handlers(
            old_results.get("route_handlers", []),
            new_results.get("route_handlers", []),
        )
    )
    modified_elements.extend(
        _diff_api_contracts(
            old_results.get("api_contracts", []),
            new_results.get("api_contracts", []),
        )
    )

    # affected_case_ids is intentionally empty: case_importer resolves it
    # from modified_elements during incremental import (spec §10).
    affected_case_ids: List[int] = []

    report: Dict[str, Any] = {
        "last_run_hash": last_run_hash,
        "current_run_hash": current_run_hash,
        "added_pages": added_pages,
        "removed_pages": removed_pages,
        "modified_elements": modified_elements,
        "affected_case_ids": affected_case_ids,
        "summary": {
            "total_affected": 0,
            "total_preserved": 0,
            "total_added_pages": len(added_pages),
            "total_removed_pages": len(removed_pages),
            "total_modified_elements": len(modified_elements),
        },
    }
    return report


# ── CLI ────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Detect source-code changes between two static_probe_results.json "
            "snapshots and write change_impact_report.json."
        )
    )
    parser.add_argument(
        "--old",
        required=True,
        help="Path to the old static_probe_results.json",
    )
    parser.add_argument(
        "--new",
        required=True,
        help="Path to the new static_probe_results.json",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Path to write change_impact_report.json (default: "
        "<dir of --new>/change_impact_report.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )

    old_path = Path(args.old)
    new_path = Path(args.new)
    if not old_path.exists():
        parser.error(f"--old file not found: {old_path}")
    if not new_path.exists():
        parser.error(f"--new file not found: {new_path}")

    old_results = json.loads(old_path.read_text(encoding="utf-8"))
    new_results = json.loads(new_path.read_text(encoding="utf-8"))

    report = detect_changes(old_results, new_results)

    output_path = (
        Path(args.output)
        if args.output
        else new_path.parent / "change_impact_report.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    summary = report["summary"]
    print("\n=== Change Impact Report ===")
    print(f"  last_run_hash:     {report['last_run_hash']}")
    print(f"  current_run_hash:  {report['current_run_hash']}")
    print(f"  added_pages:        {summary['total_added_pages']}")
    print(f"  removed_pages:      {summary['total_removed_pages']}")
    print(f"  modified_elements: {summary['total_modified_elements']}")
    print(f"  affected_case_ids: {len(report['affected_case_ids'])}")
    print(f"  output:             {output_path}")


if __name__ == "__main__":
    main()
