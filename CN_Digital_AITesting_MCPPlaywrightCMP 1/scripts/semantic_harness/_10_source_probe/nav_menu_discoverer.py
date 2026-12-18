"""Nav menu discoverer — source-driven dropdown hierarchy discovery.

Per spec ``dna-handshake-rescope-and-cascade-discovery`` (P1 Tasks 7+8):
Replaces the hard-coded ``DROPDOWN_MENUS`` / ``DROPDOWN_CHILDREN`` constants in
``nav_menu_config.py`` with a source-driven approach that AST-scans a
project's ``Layout.tsx`` to auto-discover the nav menu dropdown hierarchy.

The discoverer:
  1. Parses ``Layout.tsx`` to extract the ``navMenuItems`` array literal.
  2. Detects items with a ``children`` property → dropdown trigger.
  3. Extracts child labels → builds parent→child map.
  4. Also detects Ant Design cascade controls (``<Select>``, ``<Cascader>``,
     ``<TreeSelect>``, ``<DatePicker>``) in source files under ``src/pages/``.
  5. Outputs ``nav_menu_inventory.json``.

The case generator (``case_generator_v2.py``) reads this JSON instead of
importing the constants, with a deprecation fallback to
``nav_menu_config.py`` when the JSON is missing (backward compat during
migration).

Usage (programmatic):
    from semantic_harness._10_source_probe.nav_menu_discoverer import (
        discover_nav_menu,
    )
    inv = discover_nav_menu(
        layout_file_path=Path(".../Layout.tsx"),
        project_name="testing_coworker",
    )

Usage (CLI):
    python -m semantic_harness._10_source_probe.nav_menu_discoverer \\
        --project testing_coworker
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# Ant Design cascade control JSX tags to detect (spec Task 7).
# Trailing space avoids matching derived components like ``<SelectBox>``.
_CASCADE_TAGS: List[str] = ["<Select ", "<Cascader ", "<TreeSelect ", "<DatePicker "]

# Regex to extract ``label`` value from a TSX attribute (``label="X"`` or
# ``label='X'``). Used for cascade control label extraction.
_LABEL_ATTR_RE = re.compile(r"""label\s*=\s*['"]([^'"]+)['"]""")

# Regex to extract ``label`` value from a navMenuItems object property
# (``label: 'X'`` or ``label: "X"``). The navMenuItems array uses object
# property syntax, not JSX attribute syntax.
_OBJ_LABEL_RE = re.compile(r"""label\s*:\s*['"]([^'"]+)['"]""")

# Default layout file path relative to the project's frontend root.
_DEFAULT_LAYOUT_REL = Path("src") / "components" / "Layout" / "Layout.tsx"


# ═══════════════════════════════════════════════════════════════════════════
# Layout.tsx parsing (navMenuItems array extraction)
# ═══════════════════════════════════════════════════════════════════════════

def _find_matching_bracket(content: str, open_pos: int, open_ch: str,
                           close_ch: str) -> int:
    """Return index of the bracket matching ``content[open_pos]``.

    Tracks nested bracket depth. Returns -1 if no match is found (unbalanced).

    Args:
        content: Source string.
        open_pos: Index of the opening bracket (``content[open_pos]`` must
            equal ``open_ch``).
        open_ch: Opening bracket character (``[`` or ``{``).
        close_ch: Closing bracket character (``]`` or ``}``).

    Returns:
        Index of the matching closing bracket, or -1 if unbalanced.
    """
    depth = 0
    i = open_pos
    in_string: Optional[str] = None  # current string delimiter (None = not in string)
    while i < len(content):
        ch = content[i]
        # Handle string literals — skip their contents so brackets inside
        # strings (e.g. ``label: 'a]b'``) don't affect depth tracking.
        if in_string is not None:
            if ch == "\\":
                i += 2  # skip escaped char
                continue
            if ch == in_string:
                in_string = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_string = ch
            i += 1
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _extract_top_level_objects(array_body: str) -> List[str]:
    """Extract top-level ``{...}`` object strings from an array body.

    The array body is the text between ``[`` and ``]`` of the navMenuItems
    array. Top-level objects are direct children of the array (depth 1
    relative to the array). Objects nested inside ``children: [...]`` arrays
    are NOT top-level and are handled separately.

    Returns:
        List of object body strings (without the enclosing ``{`` and ``}``).
    """
    objects: List[str] = []
    i = 0
    while i < len(array_body):
        ch = array_body[i]
        if ch == "{":
            close = _find_matching_bracket(array_body, i, "{", "}")
            if close == -1:
                break  # unbalanced — stop
            objects.append(array_body[i + 1:close])  # exclude outer braces
            i = close + 1
        else:
            i += 1
    return objects


def _extract_label_from_object(obj_body: str) -> Optional[str]:
    """Extract the ``label`` property value from a navMenuItems object body.

    The object body is the text between ``{`` and ``}`` (braces excluded).
    Matches ``label: 'Value'`` or ``label: "Value"``.

    Returns:
        Label string, or None if not found.
    """
    match = _OBJ_LABEL_RE.search(obj_body)
    return match.group(1) if match else None


def _has_children(obj_body: str) -> bool:
    """Check if a navMenuItems object body contains a ``children`` property."""
    return bool(re.search(r"\bchildren\s*:", obj_body))


def _extract_children_labels(obj_body: str) -> List[str]:
    """Extract child labels from the ``children`` array of a dropdown item.

    Finds ``children: [ ... ]`` within the object body and extracts all
    ``label`` values from the objects inside.

    Returns:
        List of child label strings (empty if no children or unparseable).
    """
    # Find "children" keyword followed by ":" then "[" (allowing whitespace)
    children_match = re.search(r"\bchildren\s*:\s*\[", obj_body)
    if not children_match:
        return []
    bracket_open = children_match.end() - 1  # index of "["
    bracket_close = _find_matching_bracket(obj_body, bracket_open, "[", "]")
    if bracket_close == -1:
        return []
    children_body = obj_body[bracket_open + 1:bracket_close]
    # Extract all label values from the children array
    return [m.group(1) for m in _OBJ_LABEL_RE.finditer(children_body)]


def _parse_nav_menu_items(content: str) -> Optional[List[Dict[str, Any]]]:
    """Parse the ``navMenuItems`` array from TSX source content.

    Returns a list of dicts, each with keys:
      - ``label``: str (always present if parseable)
      - ``children``: list[str] (only if the item has children)

    Returns None if:
      - ``navMenuItems`` is not found
      - The value is dynamic (e.g., ``navMenuItems = items.map(...)``)
      - The array literal cannot be balanced
    """
    # Find the navMenuItems assignment
    assign_match = re.search(r"\bnavMenuItems\s*=\s*", content)
    if not assign_match:
        return None

    after = content[assign_match.end():]
    # Must be an array literal (starts with "["), not dynamic (.map, function call, etc.)
    if not after.lstrip().startswith("["):
        return None  # Dynamic construction — cannot parse

    # Find the matching closing bracket for the array
    bracket_open = assign_match.end() + after.index("[")
    bracket_close = _find_matching_bracket(content, bracket_open, "[", "]")
    if bracket_close == -1:
        return None  # Unbalanced — cannot parse

    array_body = content[bracket_open + 1:bracket_close]
    objects = _extract_top_level_objects(array_body)

    items: List[Dict[str, Any]] = []
    for obj_body in objects:
        label = _extract_label_from_object(obj_body)
        if label is None:
            continue  # Skip objects without a label (shouldn't happen in navMenuItems)
        item: Dict[str, Any] = {"label": label}
        if _has_children(obj_body):
            child_labels = _extract_children_labels(obj_body)
            if child_labels:
                item["children"] = child_labels
        items.append(item)
    return items


# ═══════════════════════════════════════════════════════════════════════════
# Cascade control detection
# ═══════════════════════════════════════════════════════════════════════════

def _detect_cascade_in_file(file_path: Path, source_root: Path) -> List[Dict[str, str]]:
    """Detect cascade controls in a single .tsx file.

    Scans for ``<Select ``, ``<Cascader ``, ``<TreeSelect ``, ``<DatePicker ``
    (trailing space avoids matching derived components). For each match,
    extracts the closest ``label=`` attribute (within the same JSX element
    or the preceding Form.Item label).

    Returns:
        List of cascade_pattern dicts: ``{"type": "ant_select", "source_file": ...,
        "label": ...}``.
    """
    try:
        content = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []

    results: List[Dict[str, str]] = []
    rel_path = str(file_path.relative_to(source_root)).replace("\\", "/")

    # Map cascade tag → normalized type name
    tag_to_type = {
        "<Select ": "ant_select",
        "<Cascader ": "ant_cascader",
        "<TreeSelect ": "ant_tree_select",
        "<DatePicker ": "ant_date_picker",
    }

    for tag, type_name in tag_to_type.items():
        search_start = 0
        while True:
            idx = content.find(tag, search_start)
            if idx == -1:
                break
            # Extract label: search forward from the tag for a label= attribute
            # within a reasonable window (the JSX element's attributes).
            label = _extract_closest_label(content, idx)
            results.append({
                "type": type_name,
                "source_file": rel_path,
                "label": label,
            })
            search_start = idx + len(tag)

    return results


def _extract_closest_label(content: str, tag_pos: int) -> str:
    """Extract the closest ``label=`` attribute to a JSX tag position.

    Searches forward from ``tag_pos`` for a ``label="..."`` or ``label='...'``
    attribute within the same JSX element (up to the next ``>`` or 500 chars).
    This is a heuristic — Ant Design cascade controls often have a ``label``
    prop or are wrapped in a ``<Form.Item label="...">``.

    Returns:
        Label string, or empty string if not found.
    """
    # Search forward for label= within the element (stop at ">" or 500 chars)
    window = content[tag_pos:tag_pos + 500]
    end = window.find(">")
    if end != -1:
        window = window[:end]
    match = _LABEL_ATTR_RE.search(window)
    if match:
        return match.group(1)

    # Fallback: search backward for a Form.Item label= (common AntD pattern)
    backward = content[max(0, tag_pos - 500):tag_pos]
    bmatch = None
    for m in _LABEL_ATTR_RE.finditer(backward):
        bmatch = m  # keep the last match before the tag
    if bmatch:
        return bmatch.group(1)

    return ""


def detect_cascade_controls(source_root: Path) -> List[Dict[str, str]]:
    """Detect Ant Design cascade controls in source files.

    Scans ``.tsx`` files under ``src/pages/`` for ``<Select>``, ``<Cascader>``,
    ``<TreeSelect>``, ``<DatePicker>`` (with trailing space to avoid matching
    derived components like ``<SelectBox>``). For each match, extracts the
    closest ``label=`` attribute.

    Args:
        source_root: Frontend source root (containing ``src/pages/``).

    Returns:
        List of cascade_pattern dicts sorted by source_file then label.
        Each dict has keys: ``type``, ``source_file``, ``label``.
    """
    pages_dir = source_root / "src" / "pages"
    if not pages_dir.exists():
        logger.info("No src/pages/ directory at %s — skipping cascade detection", source_root)
        return []

    patterns: List[Dict[str, str]] = []
    for tsx_file in pages_dir.rglob("*.tsx"):
        patterns.extend(_detect_cascade_in_file(tsx_file, source_root))

    # Stable ordering: sort by source_file, then label, then type
    patterns.sort(key=lambda p: (p["source_file"], p["label"], p["type"]))
    logger.info("Detected %d cascade control patterns", len(patterns))
    return patterns


# ═══════════════════════════════════════════════════════════════════════════
# Main discoverer + output writer
# ═══════════════════════════════════════════════════════════════════════════

def _empty_inventory(project_name: str, layout_file: str,
                     needs_manual: bool = True) -> Dict[str, Any]:
    """Build an empty inventory dict (for missing/unparseable layout files)."""
    return {
        "project": project_name,
        "layout_file": layout_file,
        "dropdown_menus": [],
        "dropdown_children": {},
        "cascade_patterns": [],
        "needs_manual_config": needs_manual,
        "discovered_at": datetime.now(timezone.utc).isoformat(),
    }


def discover_nav_menu(layout_file_path: Path, project_name: str) -> Dict[str, Any]:
    """Discover nav menu structure from ``Layout.tsx``.

    Parses the project's layout file to extract the ``navMenuItems`` array
    literal, detects items with ``children`` (dropdown triggers), and builds
    a parent→child map. Also detects Ant Design cascade controls in source
    files.

    Args:
        layout_file_path: Path to ``Layout.tsx`` (or equivalent layout file).
        project_name: Project name for output.

    Returns:
        nav_menu_inventory dict matching the output format::

            {
              "project": "testing_coworker",
              "layout_file": "src/components/Layout/Layout.tsx",
              "dropdown_menus": ["Docs"],
              "dropdown_children": {"Documentation": "Docs", ...},
              "cascade_patterns": [{"type": "ant_select", ...}],
              "needs_manual_config": false,
              "discovered_at": "2026-08-01T12:00:00+00:00"
            }

        If the layout file is missing or ``navMenuItems`` is not parseable,
        returns a dict with ``needs_manual_config: true`` and empty
        collections.
    """
    logger.info("Discovering nav menu for project %s from %s", project_name, layout_file_path)

    layout_file_str = str(layout_file_path)

    # Missing layout file → needs_manual_config
    if not layout_file_path.exists():
        logger.warning("Layout.tsx not found at %s, needs_manual_config=true", layout_file_path)
        return _empty_inventory(project_name, layout_file_str, needs_manual=True)

    # Read + parse
    try:
        content = layout_file_path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("Failed to read %s: %s, needs_manual_config=true", layout_file_path, exc)
        return _empty_inventory(project_name, layout_file_str, needs_manual=True)

    items = _parse_nav_menu_items(content)
    if items is None:
        logger.warning(
            "navMenuItems not parseable (dynamic construction?), needs_manual_config=true"
        )
        return _empty_inventory(project_name, layout_file_str, needs_manual=True)

    # Build dropdown_menus + dropdown_children from parsed items
    dropdown_menus: List[str] = []
    dropdown_children: Dict[str, str] = {}
    for item in items:
        children = item.get("children")
        if children:
            parent_label = item["label"]
            dropdown_menus.append(parent_label)
            for child_label in children:
                dropdown_children[child_label] = parent_label

    # Stable ordering: sort dropdown_menus alphabetically, dropdown_children by key
    dropdown_menus.sort()
    dropdown_children = dict(sorted(dropdown_children.items()))

    logger.info(
        "Found %d dropdown menus with %d children",
        len(dropdown_menus), len(dropdown_children),
    )

    # Detect cascade controls in src/pages/
    # The frontend source root is the parent of the layout file's src/ dir.
    # Layout is at <frontend_root>/src/components/Layout/Layout.tsx
    # → frontend_root = layout_file_path.parents[3]
    try:
        frontend_root = layout_file_path.parents[3]
    except IndexError:
        frontend_root = layout_file_path.parent
    cascade_patterns = detect_cascade_controls(frontend_root)

    return {
        "project": project_name,
        "layout_file": layout_file_str,
        "dropdown_menus": dropdown_menus,
        "dropdown_children": dropdown_children,
        "cascade_patterns": cascade_patterns,
        "needs_manual_config": False,
        "discovered_at": datetime.now(timezone.utc).isoformat(),
    }


def write_inventory(inventory: Dict[str, Any], output_path: Path) -> None:
    """Write inventory to JSON file.

    Args:
        inventory: The inventory dict from ``discover_nav_menu``.
        output_path: Destination JSON file path. Parent directories are
            created automatically.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Nav menu inventory written to %s", output_path)


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

def main() -> None:
    """CLI entry point: discover nav menu for a project and write JSON."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Discover nav menu structure from Layout.tsx (source-driven)"
    )
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument(
        "--layout",
        default=None,
        help="Path to Layout.tsx (default: <frontend_root>/src/components/Layout/Layout.tsx)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON path (default: <output_dir>/nav_menu_inventory.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(args.project)

    # Resolve layout file path
    if args.layout:
        layout_path = Path(args.layout)
    elif config.layout_path and config.layout_path.exists():
        layout_path = config.layout_path
    else:
        # Default: <frontend_root>/src/components/Layout/Layout.tsx
        # fe_src_path points to <frontend_root>/src — parent is frontend_root
        frontend_root = config.fe_src_path.parent if config.fe_src_path else Path(".")
        layout_path = frontend_root / _DEFAULT_LAYOUT_REL

    inventory = discover_nav_menu(layout_path, args.project)

    # Resolve output path
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = config.output_dir / "nav_menu_inventory.json"

    write_inventory(inventory, output_path)

    # Print summary
    print(f"\n=== Nav Menu Discovery Summary for {args.project} ===")
    print(f"  Layout:        {inventory['layout_file']}")
    print(f"  Dropdowns:     {len(inventory['dropdown_menus'])} — {inventory['dropdown_menus']}")
    print(f"  Children:      {len(inventory['dropdown_children'])}")
    print(f"  Cascades:      {len(inventory['cascade_patterns'])}")
    print(f"  Manual config: {inventory['needs_manual_config']}")
    print(f"  Output:        {output_path}")


if __name__ == "__main__":
    main()
