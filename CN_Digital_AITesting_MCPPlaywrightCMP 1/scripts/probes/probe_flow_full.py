"""Flow full DOM probe — reuses audit_dom inline JS for comprehensive scan.

Why a separate probe (not probe_flow_semantic.py)?
  - probe_lib.py's DOM_PROBE_JS is a simplified version (first-visible selector only).
  - audit_dom's inline JS (_build_inline_audit_js) collects 30+ selector counts,
    button semantics (ICON_SEMANTICS map), dropdown details, table headers,
    inputs, table_actions, table_row_texts — much richer data.
  - This probe reuses the richer JS by importing from src/mcp_server/playwright_tools.

Flow:
  1. Launches persistent browser context (storage_state cached across runs)
  2. User logs in manually (OTP/MFA) on first run; cached thereafter
  3. Navigates each page in FLOW_PAGES, runs full audit JS
  4. Aggregates per-page results
  5. Writes config/scan_profiles/flow.gen.yaml (probe-owned, auto-generated)

Usage:
    python scripts/probes/probe_flow_full.py            # probe all FLOW_PAGES
    python scripts/probes/probe_flow_full.py --current   # probe current page only

Prerequisite:
    pip install playwright && playwright install chromium

Output: config/scan_profiles/flow.gen.yaml
Manual overrides belong in flow.yaml (deep-merged at runtime, manual wins).

Reviewed by: 1 PO · 2 BA · Architecture Team
"""
import asyncio
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

# Add CMP root + src to sys.path so we can import _build_inline_audit_js
# scripts/probes/probe_flow_full.py → CMP root = parents[2]
CMP_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CMP_ROOT))
sys.path.insert(0, str(CMP_ROOT / "src"))

try:
    import yaml
    _HAS_YAML = True
except ImportError:
    _HAS_YAML = False

# Flow page list — mined from audit-dom-*.json logs (real pages hit by batch runs)
FLOW_PAGES = [
    ("document_list", "https://flow.centific.com/tms/document"),
    ("project_tasks", "https://flow.centific.com/tms/document/tasks?projectId=19&title=ProjectDT&projectStatus=0"),
    ("task_edit", "https://flow.centific.com/tms/document/edit?taskId=30&projectId=19&title=ProjectDT&projectStatus=0"),
    ("dashboard", "https://flow.centific.com/"),
]
FLOW_LOGIN_URL = "https://flow.centific.com/tms/login"


def get_audit_js():
    """Extract audit JS from playwright_tools.py via file read + regex.

    Why file read (not import)?
      - mcp_server/__init__.py does `from .playwright_tools import *`, which
        triggers `from ..log import logger` in nl_tools_registry.py — a relative
        import that fails when loaded as a standalone script.
      - File read + regex extraction bypasses the package import chain entirely.
    """
    import re
    tools_file = CMP_ROOT / "src" / "mcp_server" / "playwright_tools.py"
    try:
        src = tools_file.read_text(encoding="utf-8")
        # Match: def _build_inline_audit_js() -> str: ... return '''<JS>'''
        m = re.search(
            r"def _build_inline_audit_js\([^)]*\)[^:]*:\s*(?:\"\"\"[^\"]*\"\"\"\s*)?return\s+'''(.*?)'''",
            src, re.DOTALL,
        )
        if not m:
            raise RuntimeError("Could not find _build_inline_audit_js return string")
        js_template = m.group(1)
        # The template already starts with "() => {" — just replace __AUDIT_MODE__ placeholder
        return js_template.replace("__AUDIT_MODE__", "summary")
    except Exception as e:
        print(f"[probe] Warning: could not extract audit JS from {tools_file} ({e})")
        print("[probe] Falling back to minimal JS")
        return """() => ({
            page_info: { url: window.location.href, title: document.title },
            selectors: {},
            fallback: true,
        })"""


async def run_probe_on_page(page, target_url):
    """Navigate to URL and run audit JS. Returns snapshot dict."""
    try:
        await page.goto(target_url, timeout=30000)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception:
            pass
        # SPA async render
        await page.wait_for_timeout(2000)
        # Try networkidle (best effort)
        try:
            await page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass

        js = get_audit_js()
        data = await page.evaluate(js)
        return {"status": "passed", "url": data.get("page_info", {}).get("url", target_url),
                "title": data.get("page_info", {}).get("title", ""), "data": data}
    except Exception as e:
        return {"status": "failed", "error": str(e), "url": target_url}


def _print_summary(snap):
    """Print one-line summary of a probe result."""
    if snap.get("status") != "passed":
        print(f"  -> FAILED: {snap.get('error', 'unknown')}")
        return
    data = snap.get("data", {})
    sels = data.get("selectors", {})
    active = [k for k, v in sels.items() if isinstance(v, int) and v > 0]
    btns = len(data.get("buttons", []))
    dds = len(data.get("ant_select_details", [])) + len(data.get("el_select_details", []))
    headers = len(data.get("table_headers", []))
    print(f"  -> OK active_selectors={len(active)} buttons={btns} dropdowns={dds} table_headers={headers}")


def aggregate(snapshots):
    """Aggregate per-page audit results into a unified view."""
    pages = []
    selector_counts = Counter()
    button_by_semantic = defaultdict(list)
    button_classes = set()
    dropdown_placeholders = set()
    dropdown_classes = set()
    input_placeholders = set()
    table_headers_all = set()
    framework = "unknown"

    for snap in snapshots:
        if snap.get("status") != "passed":
            continue
        data = snap.get("data", {})
        pages.append({"url": snap.get("url", ""), "title": snap.get("title", "")})

        # Selectors
        for sel, cnt in data.get("selectors", {}).items():
            if isinstance(cnt, int) and cnt > 0:
                selector_counts[sel] = max(selector_counts[sel], cnt)

        # Framework detection
        if selector_counts.get("ant-table") or selector_counts.get("ant-select") or selector_counts.get("ant-form-item"):
            framework = "AntDesign"
        elif selector_counts.get("el-table") or selector_counts.get("el-select"):
            framework = "ElementUI"
        elif selector_counts.get("ms-DetailsList") or selector_counts.get("fxs-blade"):
            framework = "FluentUI"

        # Buttons grouped by semantic
        for btn in data.get("buttons", []):
            if not btn.get("visible"):
                continue
            sem = btn.get("semantic") or btn.get("text") or btn.get("aria_label") or "(unknown)"
            button_by_semantic[sem].append({
                "text": btn.get("text", ""),
                "icon_class": btn.get("icon_class", ""),
                "class": btn.get("class", ""),
                "tag": btn.get("tag", ""),
                "aria_label": btn.get("aria_label", ""),
            })
            if btn.get("class"):
                button_classes.add(btn["class"])

        # Dropdowns
        for dd in data.get("ant_select_details", []) + data.get("el_select_details", []):
            if dd.get("placeholder"):
                dropdown_placeholders.add(dd["placeholder"])
            if dd.get("class"):
                dropdown_classes.add(dd["class"])

        # Inputs
        for inp in data.get("inputs", []):
            if inp.get("placeholder"):
                input_placeholders.add(inp["placeholder"])

        # Table headers
        for h in data.get("table_headers", []):
            if h and h != "#":
                table_headers_all.add(h)

    return {
        "pages": pages,
        "selector_counts": dict(selector_counts),
        "framework": framework,
        "button_by_semantic": dict(button_by_semantic),
        "button_classes": sorted(button_classes),
        "dropdown_placeholders": sorted(dropdown_placeholders),
        "dropdown_classes": sorted(dropdown_classes),
        "input_placeholders": sorted(input_placeholders),
        "table_headers": sorted(table_headers_all),
    }


def build_snapshot(agg):
    """Build semantic_snapshot dict compatible with probe_lib.merge_snapshots format."""
    sels = agg["selector_counts"]
    table_container = ".ant-table" if sels.get("ant-table") else (".pro-list-table" if sels.get("pro-list-table") else None)
    dropdown_container = ".ant-select" if sels.get("ant-select") else None
    form_container = ".ant-form" if sels.get("ant-form-item") else None

    return {
        "framework": agg["framework"],
        "form": {
            "container": form_container,
            "item_label": ".ant-form-item-label" if sels.get("ant-form-item") else None,
            "input_field": ".ant-input" if sels.get("ant-select") else None,
        },
        "table": {
            "container": table_container,
            "row": ".ant-table-tbody tr" if table_container == ".ant-table" else None,
            "cell": ".ant-table-cell" if table_container == ".ant-table" else None,
            "header_row": ".ant-table-thead tr" if table_container == ".ant-table" else None,
            "row_action_button": ".ant-table-tbody .ant-btn-link",
            "row_expand_icon": ".anticon-caret-down.expand-icon",
            "status_indicator": ".task-status-dot",
        },
        "icon": "svg" if any("anticon" in c for c in agg["button_classes"]) else "i",
        "button": {
            "container": ".ant-btn",
            "primary": ".ant-btn-primary",
            "link": ".ant-btn-link",
            "icon_only": ".ant-btn-icon-only",
            "row_action": ".ant-table-tbody .ant-btn-link",
            "ellipsis": "button.ant-btn-icon-only:has(.anticon-more)",
        },
        "dropdown": {
            "container": dropdown_container,
            "dropdown_list": ".ant-select-dropdown:visible",
            "option": ".ant-select-item-option",
            "pagination_size": ".ant-pagination-options-size-changer",
        },
        "menu": {"container": None, "submenu_title": None},
    }


def build_known_selectors(agg):
    """Build known_selectors section — concrete selectors found in pages, grouped by role."""
    by_role = defaultdict(set)
    for sem, btns in agg["button_by_semantic"].items():
        for b in btns:
            icon = b.get("icon_class", "")
            cls = b.get("class", "")
            text = b.get("text", "")

            if "ellipsis" in icon or "more" in icon:
                by_role["ellipsis_more"].add("button.ant-btn-icon-only:has(.anticon-more)")
                by_role["ellipsis_more"].add("button.ant-btn-icon-only:has(.anticon-ellipsis)")
            elif "edit" in sem or "form" in icon:
                by_role["edit"].add(".project-edit-btn")
                by_role["edit"].add("button.ant-btn-link:has(.anticon-form)")
            elif "create" in sem or "add" in sem or "plus" in icon:
                if "plus-circle" in icon:
                    by_role["add_circle"].add("button.ant-btn-text:has(.anticon-plus-circle)")
                else:
                    by_role["add"].add("button.ant-btn-default:has(.anticon-plus)")
            elif "close" in sem or "clear" in sem:
                by_role["clear"].add(".ant-input-clear-icon")
            elif "previous" in sem or "back" in sem:
                by_role["prev_page"].add(".ant-pagination-item-link:has(.anticon-left)")
            elif "next" in sem or "forward" in sem:
                by_role["next_page"].add(".ant-pagination-item-link:has(.anticon-right)")
            elif text in ("Download", "Delete"):
                by_role[text.lower()].add("button.ant-btn-link.ant-btn-sm")
            elif "pagination" in cls.lower():
                by_role["pagination_item"].add(".ant-pagination-item")

    return {role: sorted(sels) for role, sels in by_role.items() if sels}


def build_dropdown_inventory(agg):
    """Build dropdown inventory from placeholders."""
    inv = {}
    for ph in agg["dropdown_placeholders"]:
        if "page" in ph.lower() or "size" in ph.lower():
            inv["pagination_size"] = {
                "selector": ".ant-pagination-options-size-changer",
                "placeholder": ph, "framework": "antd",
            }
        else:
            key = f"filter_{ph.lower().replace(' ', '_')}"
            inv[key] = {
                "selector": ".ant-select-multiple",
                "placeholder": ph, "framework": "antd",
            }
    return inv


def build_table_inventory(agg):
    """Build table inventory from headers."""
    if not agg["table_headers"]:
        return {}
    return {
        "main_table": {
            "container": ".ant-table",
            "row": ".ant-table-tbody tr",
            "cell": ".ant-table-cell",
            "header_columns": agg["table_headers"],
            "row_action_cell": "td:last-child",
            "expand_icon": ".anticon-caret-down.expand-icon",
            "status_indicator": ".task-status-dot",
        }
    }


def write_flow_gen_yaml(snapshot, agg, known_selectors, dropdown_inv, table_inv):
    """Write flow.gen.yaml."""
    content = {
        "_probe_meta": {
            "auto_generated": True,
            "source": "scripts/probes/probe_flow_full.py (reuses audit_dom inline JS)",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "do_not_edit": True,
            "merge_strategy": (
                ".gen.yaml (auto) deep-merged with .yaml (manual); "
                "manual wins. Delete this file to regenerate."
            ),
            "pages_covered": agg["pages"],
            "framework": agg["framework"],
        },
        "semantic_snapshot": snapshot,
        "framework": agg["framework"],
        "known_selectors": known_selectors,
        "dropdown_inventory": dropdown_inv,
        "table_inventory": table_inv,
        "input_inventory": {
            ph.lower().replace(" ", "_"): {
                "selector": f"input[placeholder='{ph}']",
                "framework": "antd",
            }
            for ph in agg["input_placeholders"]
        },
        "selector_counts": agg["selector_counts"],
        "button_semantic_groups": {
            sem: len(btns) for sem, btns in agg["button_by_semantic"].items()
        },
    }

    out_path = CMP_ROOT / "config" / "scan_profiles" / "flow.gen.yaml"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if _HAS_YAML:
        yaml_text = yaml.dump(content, default_flow_style=False, sort_keys=False, allow_unicode=True)
    else:
        yaml_text = _fallback_yaml(content)
    out_path.write_text(yaml_text, encoding="utf-8")
    return out_path


def _fallback_yaml(d, indent=0):
    lines = []
    pad = "  " * indent
    for k, v in d.items():
        if isinstance(v, dict):
            lines.append(f"{pad}{k}:")
            lines.append(_fallback_yaml(v, indent + 1))
        elif isinstance(v, list):
            lines.append(f"{pad}{k}:")
            for item in v:
                if isinstance(item, dict):
                    lines.append(f"{pad}  -")
                    lines.append(_fallback_yaml(item, indent + 2))
                else:
                    lines.append(f"{pad}  - {item}")
        elif v is None:
            lines.append(f"{pad}{k}: null")
        else:
            lines.append(f'{pad}{k}: "{v}"')
    return "\n".join(lines)


async def _try_auto_login(page, username, password):
    """Auto-fill Flow login form (Ant Design) if credentials provided.

    Reuses FlowLoginStrategy selectors:
      - #normal_login_username
      - #normal_login_password
      - button[type='submit']

    Returns True if login attempted (credentials filled + submitted).
    Returns False if no credentials → caller should fall back to manual login.
    """
    if not username or not password:
        return False

    print(f"[probe] Auto-login: filling credentials (user={username[:3]}***)")
    try:
        # Wait for login form (Ant Design: #normal_login_*)
        await page.wait_for_selector("#normal_login_username", state="visible", timeout=15000)
        await page.fill("#normal_login_username", username)
        await page.fill("#normal_login_password", password)
        print("[probe] Credentials filled, clicking submit...")
        await page.click("button[type='submit']")
        return True
    except Exception as e:
        print(f"[probe] Auto-login fill failed ({e}), falling back to manual login")
        return False


async def main_async(probe_all=True, login_user=None, login_pass=None):
    import os
    from playwright.async_api import async_playwright

    # Credential resolution: CLI arg > env var > none (manual login)
    if not login_user:
        login_user = os.environ.get("FLOW_USER") or os.environ.get("FLOW_USERNAME")
    if not login_pass:
        login_pass = os.environ.get("FLOW_PASS") or os.environ.get("FLOW_PASSWORD")

    auth_dir = CMP_ROOT / ".probe_auth" / "flow"
    auth_dir.mkdir(parents=True, exist_ok=True)
    print(f"[probe] Auth state dir: {auth_dir}")
    print(f"[probe] Pages to probe: {len(FLOW_PAGES) if probe_all else 1}")
    print(f"[probe] Auto-login: {'enabled' if login_user else 'disabled (no FLOW_USER/FLOW_PASS env)'}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(auth_dir),
            headless=False,
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else await context.new_page()

        await page.goto(FLOW_LOGIN_URL, timeout=30000)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception:
            pass

        # Detect login required → try auto-login, else manual
        current_url = page.url
        if "login" in current_url:
            # Step 1: try auto-login if credentials provided
            auto_attempted = await _try_auto_login(page, login_user, login_pass)

            if auto_attempted:
                # Step 2: poll URL to confirm login (up to 30s for auto-login)
                print("[probe] Waiting for auto-login to complete (URL leaves /tms/login)...")
                for i in range(15):
                    await page.wait_for_timeout(2000)
                    cur = page.url
                    if "login" not in cur:
                        print(f"[probe] Auto-login success (url={cur})")
                        break
                else:
                    # Auto-login may have triggered MFA/OTP → fall back to manual
                    print("[probe] Auto-login did not redirect (MFA/OTP may be required).")
                    print("[probe] Please complete login manually in the browser window...")
            else:
                # No credentials → manual login
                print("\n[probe] === MANUAL LOGIN REQUIRED ===")
                print("[probe] No FLOW_USER/FLOW_PASS env set. Please login manually.")
                print("[probe] Auto-detecting login completion (URL leaves /tms/login)...")

            # Common: poll for login completion (covers both auto-redirect and manual)
            for i in range(150):
                await page.wait_for_timeout(2000)
                cur = page.url
                if "login" not in cur:
                    print(f"[probe] Login confirmed (url={cur}), continuing...")
                    break
                if i % 5 == 0:
                    print(f"[probe] Waiting for login... ({i*2}s elapsed, url={cur})")
            else:
                print("[probe] Timeout waiting for login. Probing current page anyway.")

        snapshots = []
        if probe_all:
            for name, url in FLOW_PAGES:
                print(f"\n[probe] Probing {name}: {url}")
                snap = await run_probe_on_page(page, target_url=url)
                _print_summary(snap)
                snapshots.append(snap)
        else:
            print("\n[probe] Probing current page only")
            snap = await run_probe_on_page(page, target_url=page.url)
            _print_summary(snap)
            snapshots.append(snap)

        await context.close()

    print("\n[probe] Aggregating results...")
    agg = aggregate(snapshots)
    print(f"[probe] Framework: {agg['framework']}")
    print(f"[probe] Pages probed: {len(agg['pages'])}")
    print(f"[probe] Active selectors: {len(agg['selector_counts'])}")
    print(f"[probe]  - {dict(agg['selector_counts'])}")
    print(f"[probe] Button semantic groups: {len(agg['button_by_semantic'])}")
    print(f"[probe]  - {list(agg['button_by_semantic'].keys())}")
    print(f"[probe] Dropdown placeholders: {agg['dropdown_placeholders']}")
    print(f"[probe] Input placeholders: {agg['input_placeholders']}")
    print(f"[probe] Table headers: {agg['table_headers']}")

    snapshot = build_snapshot(agg)
    known_selectors = build_known_selectors(agg)
    dropdown_inv = build_dropdown_inventory(agg)
    table_inv = build_table_inventory(agg)

    out_path = write_flow_gen_yaml(snapshot, agg, known_selectors, dropdown_inv, table_inv)
    print(f"\n[probe] Written: {out_path}")
    print(f"[probe] Next steps:")
    print(f"  1. Review {out_path}")
    print(f"  2. Manual overrides → config/scan_profiles/flow.yaml (manual wins)")
    print(f"  3. To regenerate, delete flow.gen.yaml and re-run this script")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Flow full DOM probe (reuses audit_dom JS)")
    parser.add_argument("--current", action="store_true",
                        help="Probe current page only (skip FLOW_PAGES navigation)")
    parser.add_argument("--user", dest="login_user", default=None,
                        help="Flow login username (or set FLOW_USER env var)")
    parser.add_argument("--pass", dest="login_pass", default=None,
                        help="Flow login password (or set FLOW_PASS env var)")
    args = parser.parse_args()
    asyncio.run(main_async(
        probe_all=not args.current,
        login_user=args.login_user,
        login_pass=args.login_pass,
    ))


if __name__ == "__main__":
    main()
