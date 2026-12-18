"""AST business rule extractor — Phase A entry point (spec §2.1, §6, §13.19).

Orchestrates:
  1. TS/TSX extraction (via Node.js Babel subprocess — `ts_extractor.mjs`)
  2. C# extraction (via `tree-sitter-c-sharp` — `csharp_extractor.py`)
  3. Role discovery (from TS role_patterns — `role_discoverer.py`)
  4. Merge into a unified URR document (using Phase U's `to_urr()`)

Output:
  - `<output_dir>/business_rules.json` (URR format)
  - `<output_dir>/roles_config.json` (spec §13.19.2)

Usage (CLI):
    python -m semantic_harness._30_ast_rules.ast_rule_extractor \\
        --project testing_coworker

Usage (programmatic):
    from semantic_harness._30_ast_rules.ast_rule_extractor import extract_project
    extract_project(fe_src_path, be_src_path, project_name, output_dir)
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._30_ast_rules.csharp_extractor import extract_csharp_directory
from semantic_harness._30_ast_rules.role_discoverer import (
    RolesConfigDocument,
    discover_roles,
    save_roles_config,
)
from semantic_harness._30_ast_rules.rule_schemas import BusinessRule, RuleType, RuleSeverity
from semantic_harness._30_ast_rules.urr_serializer import to_urr, save_urr

logger = logging.getLogger(__name__)

# Path to the Node.js TS extractor script (sibling of this module)
_TS_EXTRACTOR_MJS = Path(__file__).parent / "ts_extractor.mjs"


# ── TS extraction (subprocess Node.js) ─────────────────────────────────────

def _run_ts_extractor(fe_src_path: Path) -> Dict[str, Any]:
    """Run ts_extractor.mjs via Node.js subprocess.

    Returns the parsed JSON output. If Node.js is unavailable or the script
    fails, returns an empty result dict (rules from TS will be missing, but
    C# extraction still runs).
    """
    if not _TS_EXTRACTOR_MJS.exists():
        logger.error("ts_extractor.mjs not found at %s", _TS_EXTRACTOR_MJS)
        return {"files": []}

    # frontend_root = parent of fe_src_path (contains node_modules)
    frontend_root = fe_src_path.parent

    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as tmp:
        tmp_path = Path(tmp.name)

    try:
        # Args: <frontend_root> <project_src_path> <output_json_path>
        cmd = ["node", str(_TS_EXTRACTOR_MJS),
               str(frontend_root), str(fe_src_path), str(tmp_path)]
        logger.info("Running TS extractor: %s", " ".join(cmd))
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
            cwd=str(frontend_root),  # run from frontend root so node_modules is nearby
        )
        if result.returncode != 0:
            logger.error("TS extractor failed (exit %d): %s", result.returncode, result.stderr)
            return {"files": []}

        if result.stderr:
            # Log progress info (ts_extractor writes progress to stderr)
            for line in result.stderr.strip().split("\n"):
                logger.info("[ts_extractor] %s", line)

        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            logger.error("TS extractor produced no output file")
            return {"files": []}

        return json.loads(tmp_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.error("Node.js (node) not found on PATH — skipping TS extraction")
        return {"files": []}
    except subprocess.TimeoutExpired:
        logger.error("TS extractor timed out after 5 minutes")
        return {"files": []}
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass


# ── Convert raw extractor output to BusinessRule objects ───────────────────

def _hints_to_business_rule(raw: Dict[str, Any], source: str = "ast") -> BusinessRule:
    """Convert a raw rule dict from ts_extractor/csharp_extractor to BusinessRule.

    The raw dict has `type_hint` and `severity_hint`; we map these to the
    canonical `type` and `severity` fields. Caller should call .validate()
    before serialization.
    """
    return BusinessRule(
        id=raw.get("id", ""),
        source=source,
        source_file=raw.get("source_file", ""),
        source_section="",  # handler name is in parent; not preserved per-rule
        source_line=int(raw.get("source_line", 0) or 0),
        condition=raw.get("condition", ""),
        action=raw.get("action", ""),
        type=raw.get("type_hint", "data_display"),
        severity=raw.get("severity_hint", "minor"),
        dependencies=[],
        precondition="",
        postcondition="",
        extraction_method="structured",
    )


def _raw_to_business_rules(raw_extract: Dict[str, Any], source: str = "ast") -> List[BusinessRule]:
    """Convert the full extractor output dict to a flat list of BusinessRule."""
    rules: List[BusinessRule] = []
    for file_info in raw_extract.get("files", []):
        source_file = file_info.get("path", "")
        for handler in file_info.get("handlers", []):
            handler_name = handler.get("name", "")
            for raw_rule in handler.get("rules", []):
                # Inject source_section = handler name (so we know which handler the rule came from)
                raw_rule["source_file"] = source_file
                rule = _hints_to_business_rule(raw_rule, source=source)
                rule.source_section = handler_name
                # Re-id with a stable scheme: <source>-<file_stem>-<seq>
                # (the extractor uses R-001 which collides across files)
                # Keep the original ID for now; merging will handle dedup
                rules.append(rule)
    return rules


# ── Re-ID rules with stable global IDs ─────────────────────────────────────

def _reid_rules(rules: List[BusinessRule], prefix: str = "R") -> None:
    """Re-assign IDs in a stable global sequence: R-001, R-002, ..."""
    for i, rule in enumerate(rules, start=1):
        rule.id = f"{prefix}-{i:03d}"


# ── Main entry point ────────────────────────────────────────────────────────

def extract_project(fe_src_path: Path,
                    be_src_path: Path,
                    project_name: str,
                    output_dir: Path,
                    save_outputs: bool = True) -> Dict[str, Any]:
    """Extract business rules + roles from a project's source code.

    Args:
        fe_src_path: Frontend source root (containing .tsx/.ts files).
        be_src_path: Backend source root (containing .cs controllers).
        project_name: Project name (e.g. "testing_coworker").
        output_dir: Where to write business_rules.json and roles_config.json.
        save_outputs: If True, write JSON files to output_dir.

    Returns:
        {
            "rules": List[BusinessRule],
            "urr": URRDocument,
            "roles_config": RolesConfigDocument,
            "stats": {ts_files, ts_handlers, ts_rules, cs_files, cs_rules, ...}
        }
    """
    fe_src_path = Path(fe_src_path)
    be_src_path = Path(be_src_path)
    output_dir = Path(output_dir)

    logger.info("=== Phase A: AST extraction for project '%s' ===", project_name)
    logger.info("FE source: %s", fe_src_path)
    logger.info("BE source: %s", be_src_path)

    # ── 1. TS/TSX extraction ────────────────────────────────────────────────
    ts_raw = {"files": []}
    all_role_patterns: List[Dict[str, Any]] = []
    if fe_src_path.exists():
        ts_raw = _run_ts_extractor(fe_src_path)
        for file_info in ts_raw.get("files", []):
            all_role_patterns.extend(file_info.get("role_patterns", []))
    else:
        logger.warning("FE source path does not exist: %s", fe_src_path)

    ts_rules = _raw_to_business_rules(ts_raw, source="ast")
    ts_handlers = sum(len(f.get("handlers", [])) for f in ts_raw.get("files", []))
    logger.info("TS extraction: %d files, %d handlers, %d rules, %d role patterns",
                len(ts_raw.get("files", [])), ts_handlers, len(ts_rules), len(all_role_patterns))

    # ── 2. C# extraction ────────────────────────────────────────────────────
    cs_raw = {"files": [], "tree_sitter_available": True}
    if be_src_path.exists():
        cs_raw = extract_csharp_directory(be_src_path)
    else:
        logger.warning("BE source path does not exist: %s", be_src_path)

    cs_rules = _raw_to_business_rules(cs_raw, source="ast")
    cs_tree_sitter_ok = cs_raw.get("tree_sitter_available", True)
    logger.info("C# extraction: %d files with handlers, %d rules (tree-sitter: %s)",
                len(cs_raw.get("files", [])), len(cs_rules),
                "OK" if cs_tree_sitter_ok else "FALLBACK_REGEX")

    # ── 3. Merge + re-ID ────────────────────────────────────────────────────
    all_rules = ts_rules + cs_rules
    _reid_rules(all_rules)

    # Validate all rules (skip invalid ones with a warning)
    valid_rules: List[BusinessRule] = []
    for r in all_rules:
        try:
            r.validate()
            valid_rules.append(r)
        except ValueError as e:
            logger.warning("Skipping invalid rule (will not be in URR): %s", e)

    # ── 4. Build URR ────────────────────────────────────────────────────────
    urr = to_urr(
        valid_rules,
        project=project_name,
        source="source-driven",
        doc_sources_analyzed=[],
    )

    # ── 5. Role discovery ───────────────────────────────────────────────────
    roles_config = discover_roles(all_role_patterns, project=project_name)
    logger.info("Role discovery: %d roles found (fallback: %s)",
                len(roles_config.roles), roles_config.fallback or "none")

    # ── 6. Save outputs ─────────────────────────────────────────────────────
    if save_outputs:
        output_dir.mkdir(parents=True, exist_ok=True)
        save_urr(urr, output_dir / "business_rules.json")
        save_roles_config(roles_config, output_dir / "roles_config.json")
        logger.info("Wrote %s/business_rules.json (%d rules)", output_dir, len(valid_rules))
        logger.info("Wrote %s/roles_config.json (%d roles)", output_dir, len(roles_config.roles))

    return {
        "rules": valid_rules,
        "urr": urr,
        "roles_config": roles_config,
        "stats": {
            "ts_files": len(ts_raw.get("files", [])),
            "ts_handlers": ts_handlers,
            "ts_rules": len(ts_rules),
            "ts_role_patterns": len(all_role_patterns),
            "cs_files": len(cs_raw.get("files", [])),
            "cs_rules": len(cs_rules),
            "cs_tree_sitter_available": cs_tree_sitter_ok,
            "total_rules": len(valid_rules),
            "total_roles": len(roles_config.roles),
            "roles_fallback": roles_config.fallback,
        },
    }


# ── CLI ─────────────────────────────────────────────────────────────────────

def _main_cli() -> int:
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )

    parser = argparse.ArgumentParser(description="AST business rule extractor (Phase A)")
    parser.add_argument("--project", required=True, help="Project name (e.g. testing_coworker)")
    parser.add_argument("--fe-src", help="Override FE source path")
    parser.add_argument("--be-src", help="Override BE source path")
    parser.add_argument("--output-dir", help="Override output directory")
    args = parser.parse_args()

    config = ProjectConfig.load(args.project)
    fe_src = Path(args.fe_src) if args.fe_src else config.fe_src_path
    be_src = Path(args.be_src) if args.be_src else config.be_src_path
    output_dir = Path(args.output_dir) if args.output_dir else config.output_dir

    result = extract_project(fe_src, be_src, config.project_name, output_dir)
    stats = result["stats"]
    print(f"\n=== Phase A Summary ===")
    print(f"Project: {config.project_name}")
    print(f"TS files:    {stats['ts_files']} (handlers: {stats['ts_handlers']}, rules: {stats['ts_rules']})")
    print(f"C# files:    {stats['cs_files']} (rules: {stats['cs_rules']}, tree-sitter: {stats['cs_tree_sitter_available']})")
    print(f"Total rules: {stats['total_rules']}")
    print(f"Roles:       {stats['total_roles']} (fallback: {stats['roles_fallback'] or 'none'})")
    print(f"Output:      {output_dir}/business_rules.json + roles_config.json")
    return 0


if __name__ == "__main__":
    sys.exit(_main_cli())
