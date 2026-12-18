"""WCX (Intune) semantic probe — thin shell (20% project-specific).

Standalone Playwright path (no MCP server REST dependency):
    - Launches persistent browser context (storage_state cached across runs)
    - User logs in manually (OTP/MFA) on first run; cached thereafter
    - Probes DOM on each WCX page, outputs wcx.gen.yaml

Usage (from CMP project root):
    python scripts/probes/probe_wcx_semantic.py --all
    python scripts/probes/probe_wcx_semantic.py   # current page only

Prerequisite:
    pip install playwright && playwright install chromium

Output: config/scan_profiles/wcx.gen.yaml (probe-owned, auto-generated).
Manual overrides belong in wcx.yaml (deep-merged at runtime, manual wins).

Reviewed by: 1 PO · 2 BA · Architecture Team
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_lib import run_probe_for_project

# WCX page list (Intune SPA hash URLs) — key pages where form/table ops happen.
WCX_PAGES = [
    ("groups_list", "https://intune.microsoft.com/#view/Microsoft_AAD_IAM/GroupsManagementMenuBlade/~/AllGroups"),
    ("devices", "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesMenuBlade/~/devices"),
    ("apps", "https://intune.microsoft.com/#view/Microsoft_Intune_Apps/AppsMenuBlade/~/apps"),
]

WCX_LOGIN_URL = "https://intune.microsoft.com/"


def main():
    import argparse
    parser = argparse.ArgumentParser(description="WCX (Intune) semantic probe")
    parser.add_argument("--all", action="store_true",
                        help="Auto-navigate all known WCX pages and probe each")
    args = parser.parse_args()
    asyncio.run(run_probe_for_project(
        project="wcx",
        pages=WCX_PAGES,
        login_url=WCX_LOGIN_URL,
        probe_all=args.all,
    ))


if __name__ == "__main__":
    main()
