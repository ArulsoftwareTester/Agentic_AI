"""Flow semantic probe — thin shell (20% project-specific).

Standalone Playwright path (no MCP server REST dependency):
    - Launches persistent browser context (storage_state cached across runs)
    - User logs in manually (OTP/MFA) on first run; cached thereafter
    - Probes DOM on each Flow page, outputs flow.gen.yaml

Usage (from CMP project root):
    python scripts/probes/probe_flow_semantic.py --all
    python scripts/probes/probe_flow_semantic.py   # current page only

Prerequisite:
    pip install playwright && playwright install chromium

Output: config/scan_profiles/flow.gen.yaml (probe-owned, auto-generated).
Manual overrides belong in flow.yaml (deep-merged at runtime, manual wins).

NOTE: Flow QA is the default environment (flow-qa.centific.com). For prod,
override the URL constants below. Supplement page list as new blades are added.

Reviewed by: 1 PO · 2 BA · Architecture Team
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_lib import run_probe_for_project

# Flow page list — key pages where form/table ops happen.
# URLs mined from existing audit-dom-*.json logs (real pages hit by batch runs).
# Supplement as new blades are mapped.
FLOW_PAGES = [
    # 1. Document Translation list (main menu, router-link-active)
    ("document_list", "https://flow.centific.com/tms/document"),
    # 2. Project-internal task list (filter dropdowns + table + row actions)
    ("project_tasks", "https://flow.centific.com/tms/document/tasks?projectId=19&title=ProjectDT&projectStatus=0"),
    # 3. Task edit page (form fields + upload + save)
    ("task_edit", "https://flow.centific.com/tms/document/edit?taskId=30&projectId=19&title=ProjectDT&projectStatus=0"),
    # 4. Dashboard / home (nav menu + quick actions)
    ("dashboard", "https://flow.centific.com/"),
]

FLOW_LOGIN_URL = "https://flow.centific.com/tms/login"


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Flow semantic probe")
    parser.add_argument("--all", action="store_true",
                        help="Auto-navigate all known Flow pages and probe each")
    args = parser.parse_args()
    asyncio.run(run_probe_for_project(
        project="flow",
        pages=FLOW_PAGES,
        login_url=FLOW_LOGIN_URL,
        probe_all=args.all,
    ))


if __name__ == "__main__":
    main()
