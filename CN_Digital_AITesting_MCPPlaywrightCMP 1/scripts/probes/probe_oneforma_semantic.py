"""OneForma semantic probe — thin shell (20% project-specific).

Standalone Playwright path (no MCP server REST dependency):
    - Launches persistent browser context (storage_state cached across runs)
    - User logs in manually (OTP/MFA) on first run; cached thereafter
    - Probes DOM on each OneForma page, outputs oneforma.gen.yaml

Usage (from CMP project root):
    python scripts/probes/probe_oneforma_semantic.py --all
    python scripts/probes/probe_oneforma_semantic.py   # current page only

Prerequisite:
    pip install playwright && playwright install chromium

Output: config/scan_profiles/oneforma.gen.yaml (probe-owned, auto-generated).
Manual overrides belong in oneforma.yaml (deep-merged at runtime, manual wins).

NOTE: OneForma SPA routes (Vue Router history mode) — URLs below are the key
pages where form/table operations happen. Supplement as needed for new blades.

Reviewed by: 1 PO · 2 BA · Architecture Team
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_lib import run_probe_for_project

# OneForma page list — key pages where form/table ops happen.
# Aligned with oneforma.yaml operation_knowledge.pages (17 pages, excluding Login).
# Environment: ch-stg-web.oneforma2.com (UAT) — matches test_superadmin@centific.com (UAT env).
# Module mapping:
#   PROJECT (pm)       → dashboard, projects
#   RECRUITMENT (rm)   → jobs, applicants, certifications, manual_grading,
#                        manual_grading_assignment, question_bank, surveys,
#                        resources, service_management
#   PAYMENTS (pym)     → payments
#   ADMINISTRATION (um)→ groups_and_roles, users, template_management, whitelist
#   TASKS (emt)        → tasks
ONEFORMA_BASE = "https://ch-stg-web.oneforma2.com"
ONEFORMA_PAGES = [
    # ── PROJECT 模块 (/webapp/pm/) ──
    ("dashboard",        f"{ONEFORMA_BASE}/webapp/pm/dashboardPage"),
    ("projects",         f"{ONEFORMA_BASE}/webapp/pm/"),
    # ── RECRUITMENT 模块 (/webapp/rm/) ──
    ("jobs",                          f"{ONEFORMA_BASE}/webapp/rm/"),
    ("applicants",                    f"{ONEFORMA_BASE}/webapp/rm/applicants"),
    ("certifications",                f"{ONEFORMA_BASE}/webapp/rm/certifications"),
    ("manual_grading",                f"{ONEFORMA_BASE}/webapp/rm/manual-grading-sme"),
    ("manual_grading_assignment",     f"{ONEFORMA_BASE}/webapp/rm/manual-grading-assignment"),
    ("question_bank",                 f"{ONEFORMA_BASE}/webapp/rm/questionsBank"),
    ("surveys",                       f"{ONEFORMA_BASE}/webapp/rm/survey"),
    ("resources",                     f"{ONEFORMA_BASE}/webapp/rm/vendor"),
    ("service_management",            f"{ONEFORMA_BASE}/webapp/rm/serviceOffering"),
    # ── PAYMENTS 模块 (/webapp/pym/) ──
    ("payments",                      f"{ONEFORMA_BASE}/webapp/pym/"),
    # ── ADMINISTRATION 模块 (/webapp/um/) ──
    ("groups_and_roles",              f"{ONEFORMA_BASE}/webapp/um/groupsAndRoles"),
    ("users",                         f"{ONEFORMA_BASE}/webapp/um/users"),
    ("template_management",           f"{ONEFORMA_BASE}/webapp/um/template-management"),
    ("whitelist",                     f"{ONEFORMA_BASE}/webapp/um/whitelist"),
    # ── TASKS 模块 (/webapp/emt/) ──
    ("tasks",                         f"{ONEFORMA_BASE}/webapp/emt/"),
]

ONEFORMA_LOGIN_URL = f"{ONEFORMA_BASE}/center/login"


def main():
    import argparse
    parser = argparse.ArgumentParser(description="OneForma semantic probe")
    parser.add_argument("--all", action="store_true",
                        help="Auto-navigate all known OneForma pages and probe each")
    args = parser.parse_args()
    asyncio.run(run_probe_for_project(
        project="oneforma",
        pages=ONEFORMA_PAGES,
        login_url=ONEFORMA_LOGIN_URL,
        probe_all=args.all,
    ))


if __name__ == "__main__":
    main()
