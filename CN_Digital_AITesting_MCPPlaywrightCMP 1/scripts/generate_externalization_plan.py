"""Regenerate externalization_plan.json from helper_manifest.json.

Spec: mcp-script-size-reduction-layered-externalization (Task 0 / P2.0)

Reads the freshly-built helper_manifest.json (rebuilt at MCP startup by P7's
write_helper_manifest) and reclassifies every helper into three buckets:
  - direct_externalize:    !has_override AND used_by_count >= 3
  - parameterize_externalize: has_override AND used_by_count > 2
  - project_specific:      used_by_count <= 2 (regardless of has_override)

The plan is consumed by helper_bundle._build_namespace_uncached, which only
injects direct_externalize + parameterize_externalize helpers into the runtime
namespace; project_specific helpers must be inlined by codegen.

When a new project is added (e.g. dealforce), helper_manifest.json is rebuilt
at MCP startup to include the new project's templates, but externalization_plan.json
is a static file that is NOT auto-rebuilt — so it goes stale and the new project's
helpers are missing from the plan, causing runtime NameError (the helper is
externalized by codegen but not injected by the bundle). Running this script
regenerates the plan from the current manifest so the new project's helpers are
recorded.

CLI:
  python scripts/generate_externalization_plan.py
  python scripts/generate_externalization_plan.py --manifest path/to/manifest.json --output path/to/plan.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Classification thresholds (mirrored from the original generator).
DIRECT_EXTERNALIZE_MIN_USED_BY = 3
PROJECT_SPECIFIC_MAX_USED_BY = 2

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_MANIFEST = _REPO_ROOT / "helper_manifest.json"
_DEFAULT_OUTPUT = _REPO_ROOT / "externalization_plan.json"


def _classify_helper(helper: dict) -> str:
    """Classify a manifest helper entry into a plan bucket.

    Rules (derived from the existing plan's distribution):
      - dead_code=True            -> 'skip'
      - used_by_count <= 2        -> 'project_specific' (regardless of override)
      - has_override AND > 2      -> 'parameterize'
      - !has_override AND >= 3    -> 'direct'
    """
    if helper.get("dead_code", False):
        return "skip"
    used_by_count = len(helper.get("used_by", []))
    if used_by_count <= PROJECT_SPECIFIC_MAX_USED_BY:
        return "project_specific"
    if helper.get("has_override", False):
        return "parameterize"
    return "direct"


def _infer_diff_hint(helper: dict) -> str:
    """Diff hint for parameterize entries (informational; not read at runtime)."""
    defined_in = helper.get("defined_in", [])
    has_shared = any(d == "shared_ui_helpers.py.tpl" for d in defined_in)
    if has_shared:
        return "project_overrides_shared (verify prefix/behavior diff)"
    return f"override across {len(defined_in)} locations (verify signature diff)"


def _entry(helper: dict, *, with_diff_hint: bool = False) -> dict:
    """Build a plan entry dict from a manifest helper entry."""
    used_by = helper.get("used_by", [])
    entry = {
        "name": helper["name"],
        "defined_in": list(helper.get("defined_in", [])),
        "used_by": list(used_by),
        "used_by_count": len(used_by),
        "has_override": helper.get("has_override", False),
        "dead_code": helper.get("dead_code", False),
    }
    if with_diff_hint:
        entry["diff_hint"] = _infer_diff_hint(helper)
    return entry


def generate_plan(manifest_path: Path = _DEFAULT_MANIFEST) -> dict:
    """Build the externalization_plan dict from a helper_manifest.json file."""
    if not manifest_path.exists():
        raise FileNotFoundError(f"helper_manifest.json not found at {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    helpers = manifest.get("helpers", [])

    direct: list = []
    parameterize: list = []
    project_specific: list = []
    dead_skipped = 0

    for h in helpers:
        bucket = _classify_helper(h)
        if bucket == "skip":
            dead_skipped += 1
            continue
        if bucket == "direct":
            direct.append(_entry(h))
        elif bucket == "parameterize":
            parameterize.append(_entry(h, with_diff_hint=True))
        else:  # project_specific
            project_specific.append(_entry(h))

    # priority_order: all live helpers sorted by used_by_count desc, then name.
    priority_order = sorted(
        direct + parameterize + project_specific,
        key=lambda e: (-e["used_by_count"], e["name"]),
    )

    total_live = len(direct) + len(parameterize) + len(project_specific)
    plan = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "bundle_version": manifest.get("template_hash", ""),
        "manifest_generated_at": manifest.get("generated_at", ""),
        "summary": {
            "total_helpers": total_live,
            "direct_externalize_count": len(direct),
            "parameterize_externalize_count": len(parameterize),
            "project_specific_count": len(project_specific),
            "dead_code_skipped": dead_skipped,
        },
        "thresholds": {
            "direct_externalize_min_used_by": DIRECT_EXTERNALIZE_MIN_USED_BY,
            "project_specific_max_used_by": PROJECT_SPECIFIC_MAX_USED_BY,
        },
        "direct_externalize": direct,
        "parameterize_externalize": parameterize,
        "project_specific": project_specific,
        "priority_order": priority_order,
    }
    return plan


def main(argv: list = None) -> int:
    parser = argparse.ArgumentParser(description="Regenerate externalization_plan.json from helper_manifest.json")
    parser.add_argument("--manifest", type=Path, default=_DEFAULT_MANIFEST, help="Path to helper_manifest.json")
    parser.add_argument("--output", type=Path, default=_DEFAULT_OUTPUT, help="Path to write externalization_plan.json")
    args = parser.parse_args(argv)

    plan = generate_plan(args.manifest)
    args.output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    s = plan["summary"]
    print(f"[generate_externalization_plan] wrote {args.output}")
    print(f"  bundle_version: {plan['bundle_version']}")
    print(f"  total_helpers={s['total_helpers']} direct={s['direct_externalize_count']} "
          f"parameterize={s['parameterize_externalize_count']} "
          f"project_specific={s['project_specific_count']} dead_skipped={s['dead_code_skipped']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
