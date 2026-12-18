"""P7 (v6 Spec) Helper Manifest generator.

Scans every loaded ``.py.tpl`` template (shared + project + verify_engine)
and produces a manifest of:
  - Which templates DEFINE each helper? (defined_in)
  - Which templates CALL each helper? (used_by)
  - Is any helper defined >1 time inside the SAME template? (duplicated_in)
  - Is any helper defined but never called? (dead_code)
  - Are there unintentional duplicates (defined in multiple templates
    WITHOUT a ``# OVERRIDDEN`` marker)? (duplicates list)

Manifest is dev-time documentation only — runtime still uses
``ExecutorBase.discover_helpers()`` for execution. Manifest is regenerated
on every MCP startup so it always reflects the current template state.

This module was extracted from ``template_base.py`` for readability
(spec v6 P9 follow-up: "different layers in different folders").

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P7 (L407-475)
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ============================================================
# Pre-compiled regex for helper detection
# ============================================================

# _DEF_RE matches top-level "def name(" or "async def name(" lines. We
# accept leading whitespace so helpers defined inside `if/else:` blocks
# (rare, but allowed syntactically) are still detected.
_DEF_RE = re.compile(r'^\s*(?:async\s+)?def\s+(_[a-zA-Z_]\w*)\s*\(')
# _REF_RE matches any reference to a name starting with `_` (word boundary).
# This catches BOTH direct calls (`_helper(args)`) AND references where the
# helper is passed as an argument (`_search_all_frames(_btn_search_fn)`) or
# assigned to a variable (`_fn = _btn_search_fn`). Without this broader
# pattern, factory functions passed as callbacks would be false-positive dead
# code (defined but never "called" in the narrow `name(` sense).
# Comment lines (starting with `#`) are skipped in _scan_template_for_helpers
# to avoid false positives from documentation mentioning helper names.
_REF_RE = re.compile(r'\b(_[a-zA-Z_]\w*)\b')
# _OVERRIDE_MARKER_RE matches the `# OVERRIDDEN` marker (case-insensitive)
# that P6 added above intentionally-overridden project helpers.
_OVERRIDE_MARKER_RE = re.compile(r'#\s*OVERRIDDEN', re.IGNORECASE)
# Lines within this range above a `def` are scanned for the OVERRIDDEN marker.
_OVERRIDE_LOOKBACK_LINES = 5


def _find_all_template_files() -> List[Path]:
    """Locate every .py.tpl file that participates in template rendering.

    Searches three locations:
      1. ``shared_ui_helpers.py.tpl`` — the canonical shared-helpers file.
      2. ``projects/<name>/templates/*.py.tpl`` — every project template
         (page/form/table/modal for each registered project).
      3. ``verify_engine/templates/*.py.tpl`` — verify_runtime.py.tpl and
         any future verify templates.

    Returns:
        Sorted list of absolute Path objects (sorted for deterministic
        manifest output regardless of OS file-listing order).
    """
    # Two levels up from this module:
    #   src/mcp_server/manifest/helper_manifest.py → src/mcp_server/manifest
    #   → src/mcp_server → look there for templates
    base = Path(__file__).parent.parent
    files: List[Path] = []
    # 1. Shared
    shared = base / "shared_ui_helpers.py.tpl"
    if shared.exists():
        files.append(shared)
    # 2. Project templates
    projects_dir = base / "projects"
    if projects_dir.exists():
        files.extend(sorted(projects_dir.glob("*/templates/*.py.tpl")))
    # 3. Verify engine templates
    verify_dir = base / "verify_engine" / "templates"
    if verify_dir.exists():
        files.extend(sorted(verify_dir.glob("*.py.tpl")))
    return sorted(files)


def template_key(path: Path) -> str:
    """Convert a template file path to a stable manifest identifier.

    Examples::

        shared_ui_helpers.py.tpl
            → "shared_ui_helpers.py.tpl"
        projects/centrifuge_pricing/templates/form_template.py.tpl
            → "centrifuge_pricing.form_template"
        verify_engine/templates/verify_runtime.py.tpl
            → "verify_engine.verify_runtime"

    The key is stable across runs (does not include absolute paths) so
    manifests are diffable across machines.
    """
    name = path.name
    if name == "shared_ui_helpers.py.tpl":
        return name
    if "projects" in path.parts:
        idx = path.parts.index("projects")
        project = path.parts[idx + 1] if idx + 1 < len(path.parts) else "unknown"
        template_type = name.replace("_template.py.tpl", "").replace(".py.tpl", "")
        return f"{project}.{template_type}"
    if "verify_engine" in path.parts:
        template_type = name.replace("_template.py.tpl", "").replace(".py.tpl", "")
        return f"verify_engine.{template_type}"
    return name


def scan_template_for_helpers(
    text: str,
) -> Tuple[List[Tuple[str, int, bool]], List[str]]:
    """Scan a single template file for helper definitions and references.

    Args:
        text: Raw template text (UTF-8 decoded).

    Returns:
        Tuple of ``(definitions, references)`` where:

        - ``definitions``: list of ``(helper_name, line_number, has_override_marker)``
          tuples. ``line_number`` is 1-based for human readability.
          ``has_override_marker`` is True if a ``# OVERRIDDEN`` comment appears
          within the previous ``_OVERRIDE_LOOKBACK_LINES`` lines above the def.
        - ``references``: deduplicated list of helper names referenced in the
          template body (via call, argument pass, or assignment). Excludes
          the ``def`` lines themselves. Pure comment lines (``# ...``) and
          lines inside multi-line docstrings (``\"\"\" ... \"\"\"``) are
          skipped to avoid false positives from documentation mentioning
          helper names.
    """
    definitions: List[Tuple[str, int, bool]] = []
    references: set = set()

    # Track multi-line docstring state to skip refs inside docstrings
    in_docstring = False

    for i, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue

        # Multi-line docstring toggle (""" or ''')
        # Detect triple-quote delimiters; if line contains an odd number of
        # triple-quotes, the docstring state flips.
        if '"""' in line:
            # Count triple-quote occurrences; flip state if odd
            count = line.count('"""')
            if count % 2 == 1:
                in_docstring = not in_docstring
            # If line contains both open and close (count == 2) AND we're not
            # currently in a docstring, this is a single-line docstring — skip
            # the contents inside but don't change state.
            continue

        if in_docstring:
            continue

        # Check for definitions
        def_match = _DEF_RE.match(line)
        if def_match:
            name = def_match.group(1)
            # Look back for # OVERRIDDEN marker
            lines_so_far = text.splitlines()
            lookback_start = max(0, i - 1 - _OVERRIDE_LOOKBACK_LINES)
            lookback_end = i - 1
            lookback_text = "\n".join(
                lines_so_far[lookback_start:lookback_end]
            )
            has_override = bool(_OVERRIDE_MARKER_RE.search(lookback_text))
            definitions.append((name, i, has_override))
            # Skip the def line for reference scanning (its own name would
            # otherwise be counted as a reference)
            continue

        # Skip pure comment lines for reference scanning
        if stripped.startswith("#"):
            continue

        # Check for references (calls, argument passes, assignments)
        for rm in _REF_RE.finditer(line):
            references.add(rm.group(1))

    return definitions, sorted(references)


def generate_helper_manifest() -> dict:
    """Generate the helper manifest dict (P7 spec).

    Scans every loaded ``.py.tpl`` template and produces a manifest of:

      - ``helpers``: list of ``{name, defined_in, used_by, duplicated_in,
        dead_code, has_override}`` entries. One entry per unique helper name
        across all templates.
      - ``duplicates``: list of helpers defined in multiple templates
        **without** an OVERRIDDEN marker (unintentional duplicates).
        After P6 consolidation, this should be empty.
      - ``dead_code``: list of helper names defined but never called by any
        template (including the defining template itself).

    The manifest also includes metadata:

      - ``generated_at``: ISO-8601 UTC timestamp
      - ``template_hash``: combined SHA-256 from P5 (stale-cache detection)
      - ``_metadata``: documentation block ("manifest is documentation, not
        enforcement") + template_count

    Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P7 (L407-475)
    """
    # Lazy import to avoid circular dependency: template_base imports this
    # module at load time, but get_current_template_hash lives in
    # template_base. By importing inside the function body, we defer the
    # lookup until the manifest is actually generated (well after both
    # modules are fully loaded).
    from ..template_base import get_current_template_hash

    template_files = _find_all_template_files()

    # Per-template: definitions and calls
    # Per-helper: defined_in, used_by, duplicated_in, has_override
    template_data: Dict[str, dict] = {}

    for path in template_files:
        key = template_key(path)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            logger.warning(f"P7: failed to read template {path}: {e}")
            continue
        definitions, references = scan_template_for_helpers(text)
        template_data[key] = {
            "definitions": definitions,
            "references": references,
        }

    # Aggregate per-helper info
    helper_info: Dict[str, dict] = {}

    for tkey, tdata in template_data.items():
        # Track which helpers are defined multiple times in THIS template
        defs_in_this_template: Dict[str, int] = {}
        for (name, _line, has_override) in tdata["definitions"]:
            defs_in_this_template[name] = defs_in_this_template.get(name, 0) + 1

            if name not in helper_info:
                helper_info[name] = {
                    "defined_in": [],
                    "used_by": [],
                    "duplicated_in": [],
                    "has_override": has_override,
                }
            if tkey not in helper_info[name]["defined_in"]:
                helper_info[name]["defined_in"].append(tkey)
            # If any definition has the OVERRIDDEN marker, mark it True
            if has_override:
                helper_info[name]["has_override"] = True

        # Mark duplicated_in for helpers defined >1 time inside one template
        for name, count in defs_in_this_template.items():
            if count > 1:
                if tkey not in helper_info[name]["duplicated_in"]:
                    helper_info[name]["duplicated_in"].append(tkey)

    # Compute used_by: a template "uses" a helper if it references it (via call,
    # argument pass, or assignment), whether or not the template also defines it.
    # We only track references to names that are DEFINED as helpers somewhere —
    # other `_`-prefixed identifiers are local variables / loop vars / private
    # names, not helpers, and including them would balloon the manifest with
    # irrelevant entries. Undefined references (helper called but not defined
    # anywhere) are tracked separately in `undefined_references` so developers
    # can spot stale helper calls.
    undefined_refs: Dict[str, List[str]] = {}
    for tkey, tdata in template_data.items():
        for name in tdata["references"]:
            if name in helper_info:
                if tkey not in helper_info[name]["used_by"]:
                    helper_info[name]["used_by"].append(tkey)
            else:
                # Reference to a name not defined as a helper in any template.
                # This is either a local variable (filtered out — not a helper)
                # OR a stale call to a deleted helper (worth surfacing).
                # Heuristic: only record names that look like helper calls
                # (start with `_` followed by a letter, not `_asyncio`-style
                # stdlib imports or `_0`-style throwaway vars).
                if len(name) > 2 and name[1].isalpha():
                    undefined_refs.setdefault(name, []).append(tkey)

    # Build manifest output
    helpers_list: List[dict] = []
    duplicates: List[dict] = []
    dead_code: List[str] = []

    for name in sorted(helper_info.keys()):
        info = helper_info[name]
        is_dead = (len(info["used_by"]) == 0) and (len(info["defined_in"]) > 0)
        # A "duplicate" is a helper defined in 2+ templates WITHOUT any
        # OVERRIDDEN marker on any of those definitions. OVERRIDDEN markers
        # signal intentional shadowing (P6 spec), so they are NOT duplicates.
        is_unintentional_duplicate = (
            len(info["defined_in"]) > 1 and not info["has_override"]
        )

        helpers_list.append({
            "name": name,
            "defined_in": sorted(info["defined_in"]),
            "used_by": sorted(info["used_by"]),
            "duplicated_in": sorted(info["duplicated_in"]),
            "dead_code": is_dead,
            "has_override": info["has_override"],
        })

        if is_unintentional_duplicate:
            duplicates.append({
                "name": name,
                "defined_in": sorted(info["defined_in"]),
                "reason": "Defined in multiple templates without # OVERRIDDEN marker",
            })
        if is_dead:
            dead_code.append(name)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "template_hash": get_current_template_hash(),
        "helpers": helpers_list,
        "duplicates": duplicates,
        "dead_code": dead_code,
        "undefined_references": [
            {"name": name, "referenced_in": sorted(templates)}
            for name, templates in sorted(undefined_refs.items())
        ],
        "_metadata": {
            "description": (
                "Auto-generated manifest of helpers across all loaded .py.tpl "
                "templates (shared + project + verify_engine)."
            ),
            "warning": (
                "This is documentation, NOT enforcement. Runtime still uses "
                "discover_helpers() from ExecutorBase. If manifest says 'no "
                "duplicates' but runtime still loads a stale version, that's "
                "a separate bug to fix — manifest is not enforcement."
            ),
            "template_count": len(template_files),
            "helper_count": len(helpers_list),
            "duplicate_count": len(duplicates),
            "dead_code_count": len(dead_code),
            "undefined_reference_count": len(undefined_refs),
        },
    }


def write_helper_manifest(output_path: Optional[Path] = None) -> Path:
    """Generate the helper manifest and write it to a JSON file.

    Called once at MCP startup (after all executor modules are imported so
    every template is registered). The file is overwritten on each startup
    so it always reflects the current state of the templates.

    Args:
        output_path: Optional path. Defaults to ``<repo_root>/helper_manifest.json``
            (the MCP project root, three levels up from this module:
            manifest → mcp_server → src → repo_root).

    Returns:
        The path where the manifest was written.
    """
    if output_path is None:
        # Repo root = three levels up from src/mcp_server/manifest/helper_manifest.py
        # → manifest → mcp_server → src → repo_root
        output_path = Path(__file__).parent.parent.parent.parent / "helper_manifest.json"

    try:
        manifest = generate_helper_manifest()
        output_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            f"P7: helper_manifest.json written to {output_path} "
            f"({manifest['_metadata']['helper_count']} helpers, "
            f"{len(manifest['duplicates'])} duplicates, "
            f"{len(manifest['dead_code'])} dead code)"
        )
    except Exception as e:
        logger.warning(f"P7: failed to write helper_manifest.json: {e}")
        # Never block MCP startup on manifest write failure — it is dev-time
        # documentation only. Runtime path is unaffected.
    return output_path
