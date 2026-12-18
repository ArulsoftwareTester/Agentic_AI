"""Layer 2+3: Snapshot verification + 4 template deployment with versioning.

Per spec §3.3.1 + §3.4:
  - 4 templates (form/page/modal/table) for testing_coworker ALREADY EXIST
    and have been deeply adapted (see spec §8.4: "Do NOT re-copy from oneforma").
  - This script VERIFIES existing templates (syntax + structure) and creates
    the version pointer (template_version.json) per spec §3.4.
  - On rollback or first setup, also handles initial deployment from oneforma
    templates (with project_name + URL substitutions).

Workflow:
  1. Verify snapshot.json exists (Layer 2) — regenerate from
     static_probe_results.json if missing.
  2. For each of the 4 templates:
     a. If testing_coworker template exists → verify syntax (ast.parse)
        + verify project_name references.
     b. If missing → copy from oneforma + adapt (project name, logger).
  3. Create template_version.json with version pointer.
  4. Print summary.

Usage:
    python -m semantic_harness._40_templates.template_initializer --project testing_coworker
    python -m semantic_harness._40_templates.template_initializer --project testing_coworker --force-copy
"""
from __future__ import annotations

import argparse
import ast
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Constants ────────────────────────────────────────────────────────────────

TEMPLATE_NAMES = ["form_template", "page_template", "modal_template", "table_template"]
TEMPLATE_SUFFIX = ".py.tpl"

# Tokens to substitute when copying from oneforma → testing_coworker
# (matches project_name references in logger names, comments, snapshot keys)
SUBSTITUTIONS = [
    (re.compile(r"\boneforma\b", re.IGNORECASE), "testing_coworker"),
    (re.compile(r"\bOneForma\b"), "TestingCoworker"),
    (re.compile(r"\bONEFORMA\b"), "TESTING_COWORKER"),
]


# ── Data Models ──────────────────────────────────────────────────────────────

@dataclass
class TemplateCheckResult:
    """Per-template verification result."""
    name: str
    exists: bool = False
    syntax_ok: bool = False
    syntax_error: str = ""
    project_name_ok: bool = False
    project_name_issues: List[str] = field(default_factory=list)
    source: str = ""        # "existing" | "copied_from_oneforma"
    target_path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "exists": self.exists,
            "syntax_ok": self.syntax_ok,
            "syntax_error": self.syntax_error,
            "project_name_ok": self.project_name_ok,
            "project_name_issues": self.project_name_issues,
            "source": self.source,
            "target_path": self.target_path,
        }


# ── Helpers ──────────────────────────────────────────────────────────────────

def _project_templates_dir(config: ProjectConfig) -> Path:
    """Path to src/mcp_server/projects/<project>/templates/."""
    # CMP repo root = base_dir (from project_config.py)
    # __file__ = scripts/semantic_harness/_40_templates/template_initializer.py
    # .parent = _40_templates, .parent.parent = semantic_harness,
    # .parent.parent.parent = scripts, .parent.parent.parent.parent = CMP root
    base_dir = Path(__file__).resolve().parent.parent.parent.parent
    return base_dir / "src" / "mcp_server" / "projects" / config.project_name / "templates"


def _oneforma_templates_dir(config: ProjectConfig) -> Path:
    """Path to src/mcp_server/projects/oneforma/templates/ (copy source)."""
    base_dir = Path(__file__).resolve().parent.parent.parent.parent
    return base_dir / "src" / "mcp_server" / "projects" / "oneforma" / "templates"


def _bundle_templates_dir(config: ProjectConfig) -> Path:
    """Path to notes/<project>/harness/semantic_layer_bundle/templates/ (versioned archive)."""
    return config.output_dir / "semantic_layer_bundle" / "templates"


def _version_pointer_path(config: ProjectConfig) -> Path:
    """Path to template_version.json (version pointer per spec §3.4)."""
    return config.output_dir / "semantic_layer_bundle" / "template_version.json"


def _verify_syntax(template_path: Path) -> tuple[bool, str]:
    """Verify Python syntax of a .py.tpl file.

    .py.tpl files contain `__INTENT_JSON__` / `__SEMANTIC_SNAPSHOT_JSON__`
    placeholders which are NOT valid JSON. We substitute them with empty
    JSON objects before parsing.
    """
    if not template_path.exists():
        return False, f"File not found: {template_path}"
    try:
        content = template_path.read_text(encoding="utf-8")
    except Exception as e:
        return False, f"Read error: {e}"

    # Replace placeholders with empty JSON for syntax check
    content = content.replace("__INTENT_JSON__", "{}")
    content = content.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
    # Also replace any {LOAD_TIMEOUT}-style placeholders with a number
    content = re.sub(r"\{[A-Z_]+\}", "10000", content)

    try:
        ast.parse(content)
        return True, ""
    except SyntaxError as e:
        return False, f"SyntaxError at line {e.lineno}: {e.msg}"


def _verify_project_name(template_path: Path, project_name: str) -> tuple[bool, List[str]]:
    """Verify the template uses the correct project_name (not 'oneforma')."""
    if not template_path.exists():
        return False, ["file not found"]
    content = template_path.read_text(encoding="utf-8")
    issues: List[str] = []
    # Check for stale "oneforma" references (case-insensitive, but allow in comments
    # about OTHER projects)
    # Look for logger name first — most reliable signal
    expected_logger = f'logger = logging.getLogger("{project_name}_'
    if expected_logger not in content:
        # Check if it has a oneforma logger instead
        if re.search(r'getLogger\(["\']oneforma', content, re.IGNORECASE):
            issues.append(f"logger name still references 'oneforma' (expected '{project_name}')")
    # Check snapshot comment (e.g. "from oneforma.yaml")
    if re.search(r"from\s+oneforma[\./]", content, re.IGNORECASE):
        issues.append("snapshot comment references 'oneforma.yaml' (should be testing_coworker.yaml)")
    return len(issues) == 0, issues


def _copy_and_adapt(src: Path, dst: Path, project_name: str) -> None:
    """Copy template from oneforma → testing_coworker, substituting project name."""
    content = src.read_text(encoding="utf-8")
    for pattern, replacement in SUBSTITUTIONS:
        content = pattern.sub(replacement, content)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(content, encoding="utf-8")


# ── Snapshot Verification (Layer 2) ─────────────────────────────────────────

def _build_snapshot_from_probe(probe_results: Dict[str, Any], output_path: Path) -> None:
    """Build snapshot.json from static_probe_results (component_tree).

    The snapshot is keyed by page_name, with each page containing its
    component list (for container_anchor lookup).
    """
    # Support both flat and nested shapes
    if "frontend" in probe_results or "backend" in probe_results:
        component_tree = probe_results.get("frontend", {}).get("component_tree", [])
    else:
        component_tree = probe_results.get("component_tree", [])

    snapshot: Dict[str, Any] = {}
    for node in component_tree:
        page = node.get("page_name", "")
        if not page:
            continue
        snapshot.setdefault(page, {"components": []})
        snapshot[page]["components"].append({
            "component_name": node.get("component_name", ""),
            "component_type": node.get("component_type", "other"),
            "parent": node.get("parent", ""),
            "container_anchor_hint": node.get("container_anchor_hint"),
            "component_file": node.get("component_file", ""),
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Snapshot built at %s (%d pages)", output_path, len(snapshot))


def verify_snapshot(config: ProjectConfig) -> tuple[bool, str]:
    """Verify snapshot.json exists; build from probe results if missing."""
    snapshot_path = config.output_dir / "semantic_layer_bundle" / "snapshot.json"
    if snapshot_path.exists():
        try:
            data = json.loads(snapshot_path.read_text(encoding="utf-8"))
            if data:
                return True, f"exists ({len(data)} pages)"
        except Exception as e:
            logger.warning("snapshot.json invalid (%s), rebuilding", e)
    # Rebuild from probe results
    probe_path = config.output_dir / "static_probe_results.json"
    if not probe_path.exists():
        return False, f"neither snapshot.json nor {probe_path} exists"
    probe_results = json.loads(probe_path.read_text(encoding="utf-8"))
    _build_snapshot_from_probe(probe_results, snapshot_path)
    return True, f"rebuilt from probe results ({snapshot_path})"


# ── Template Verification + Deployment (Layer 3) ────────────────────────────

def verify_and_deploy_templates(
    config: ProjectConfig,
    force_copy: bool = False,
) -> List[TemplateCheckResult]:
    """Verify each of the 4 templates; copy from oneforma if missing/forced.

    Args:
        config: Project config
        force_copy: If True, overwrite existing templates with oneforma copies
                   (DESTRUCTIVE — only for rollback/reset scenarios)

    Returns:
        List of TemplateCheckResult, one per template.
    """
    target_dir = _project_templates_dir(config)
    source_dir = _oneforma_templates_dir(config)
    results: List[TemplateCheckResult] = []

    for name in TEMPLATE_NAMES:
        target_path = target_dir / f"{name}{TEMPLATE_SUFFIX}"
        source_path = source_dir / f"{name}{TEMPLATE_SUFFIX}"
        result = TemplateCheckResult(name=name, target_path=str(target_path))

        if force_copy:
            # Destructive: copy from oneforma
            if not source_path.exists():
                result.exists = False
                result.syntax_ok = False
                result.syntax_error = f"Source not found: {source_path}"
                results.append(result)
                continue
            _copy_and_adapt(source_path, target_path, config.project_name)
            result.exists = True
            result.source = "copied_from_oneforma"
        elif not target_path.exists():
            # Missing: copy from oneforma
            if not source_path.exists():
                result.exists = False
                result.syntax_ok = False
                result.syntax_error = f"Neither target nor source exists"
                results.append(result)
                continue
            _copy_and_adapt(source_path, target_path, config.project_name)
            result.exists = True
            result.source = "copied_from_oneforma"
        else:
            # Existing (spec §8.4: do NOT overwrite)
            result.exists = True
            result.source = "existing"

        # Verify syntax
        ok, err = _verify_syntax(target_path)
        result.syntax_ok = ok
        result.syntax_error = err

        # Verify project_name (skip if just copied — substitutions handle it)
        if result.source == "existing":
            ok, issues = _verify_project_name(target_path, config.project_name)
            result.project_name_ok = ok
            result.project_name_issues = issues
        else:
            result.project_name_ok = True  # fresh copy

        results.append(result)

    return results


# ── Version Pointer (per spec §3.4) ──────────────────────────────────────────

def create_version_pointer(
    config: ProjectConfig,
    template_results: List[TemplateCheckResult],
) -> Path:
    """Create or update template_version.json (per spec §3.4).

    Version numbering: v1, v2, v3, ... auto-incremented.
    First run → v1. Subsequent successful runs → v2, v3, etc.
    Failed runs (any template syntax error) → no version bump.
    """
    pointer_path = _version_pointer_path(config)
    bundle_templates = _bundle_templates_dir(config)
    bundle_templates.mkdir(parents=True, exist_ok=True)

    # Load existing pointer (if any)
    if pointer_path.exists():
        try:
            pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        except Exception:
            pointer = {"deployed_version": "", "versions": {}}
    else:
        pointer = {"deployed_version": "", "versions": {}}

    # Determine new version number
    existing_versions = list(pointer.get("versions", {}).keys())
    if not existing_versions:
        new_version = "v1"
    else:
        # Find max N from v1, v2, ...
        max_n = 0
        for v in existing_versions:
            m = re.match(r"^v(\d+)$", v)
            if m:
                max_n = max(max_n, int(m.group(1)))
        new_version = f"v{max_n + 1}"

    # Archive current templates to bundle with version suffix
    # (per spec §3.4: "Save new template to notes/.../templates/{name}.py.tpl.v{N}")
    target_dir = _project_templates_dir(config)
    archived_files: Dict[str, str] = {}
    for name in TEMPLATE_NAMES:
        src = target_dir / f"{name}{TEMPLATE_SUFFIX}"
        if not src.exists():
            continue
        dst = bundle_templates / f"{name}{TEMPLATE_SUFFIX}.{new_version}"
        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        archived_files[f"{name}{TEMPLATE_SUFFIX}"] = new_version

    # Determine if all templates pass (syntax_ok + project_name_ok)
    all_pass = all(r.syntax_ok and r.project_name_ok for r in template_results)

    # Add new version entry
    pointer["versions"][new_version] = {
        "created": datetime.now(timezone.utc).isoformat(),
        "source": (
            "existing (testing_coworker adapted)"
            if all(r.source == "existing" for r in template_results)
            else "copied from oneforma/templates"
        ),
        "adaptations": [
            "project name references",
            "logger names",
            "snapshot comment keys",
        ],
        "self_verify_passed": False,  # updated by self_verify_runner.py later
        "syntax_check_passed": all_pass,
        "files": archived_files,
        "template_checks": [r.to_dict() for r in template_results],
    }

    # Update deployed_version pointer ONLY if all pass
    if all_pass:
        pointer["deployed_version"] = new_version
    elif not pointer.get("deployed_version"):
        # First run with failures — leave deployed_version empty (warning)
        logger.warning(
            "Templates have issues — deployed_version not updated. "
            "Fix issues and re-run."
        )

    pointer_path.write_text(json.dumps(pointer, indent=2, ensure_ascii=False), encoding="utf-8")
    return pointer_path


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Layer 2+3: Snapshot + 4 templates setup")
    parser.add_argument("--project", required=True, help="Project name (e.g. testing_coworker)")
    parser.add_argument(
        "--force-copy",
        action="store_true",
        help="DESTRUCTIVE: overwrite existing templates with oneforma copies",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    print(f"\n=== Template Initializer for {config.project_name} ===")

    # Step 1: Verify snapshot.json (Layer 2)
    print("\n[1/3] Verifying Layer 2 (snapshot.json)...")
    snap_ok, snap_msg = verify_snapshot(config)
    print(f"   {'OK' if snap_ok else 'FAIL'}: {snap_msg}")

    # Step 2: Verify + deploy 4 templates (Layer 3)
    print("\n[2/3] Verifying Layer 3 (4 templates)...")
    template_results = verify_and_deploy_templates(config, force_copy=args.force_copy)
    all_template_ok = True
    for r in template_results:
        status = "OK" if (r.syntax_ok and r.project_name_ok) else "FAIL"
        print(f"   [{status}] {r.name}: source={r.source}, syntax={r.syntax_ok}, "
              f"project_name={r.project_name_ok}")
        if r.syntax_error:
            print(f"           syntax_error: {r.syntax_error}")
        for issue in r.project_name_issues:
            print(f"           project_name_issue: {issue}")
        if not (r.syntax_ok and r.project_name_ok):
            all_template_ok = False

    # Step 3: Create version pointer
    print("\n[3/3] Creating version pointer (template_version.json)...")
    pointer_path = create_version_pointer(config, template_results)
    print(f"   OK: {pointer_path}")

    # Summary
    print("\n=== Summary ===")
    print(f"  Layer 2 (snapshot):     {'OK' if snap_ok else 'FAIL'}")
    print(f"  Layer 3 (4 templates):  {'OK' if all_template_ok else 'FAIL'}")
    if snap_ok and all_template_ok:
        print("  → Ready for case generation (Step 4)")
    else:
        print("  → Fix issues above before proceeding to case generation")


if __name__ == "__main__":
    main()
