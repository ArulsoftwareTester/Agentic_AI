"""Probe shared library — 80% reuse logic for all projects.

Architecture (Standalone Playwright — no MCP server REST dependency):
    - DOM_PROBE_JS: JS executed in browser via page.evaluate to detect
      framework / form / table / icon / button / dropdown / menu.
    - run_probe_on_page(): execute DOM probe on a Playwright Page object.
    - run_probe_for_project(): shared entry — launches persistent browser,
      detects login (manual OTP), probes pages, writes {project}.gen.yaml.
    - merge_snapshots(): combine per-page results.
    - write_gen_yaml(): output {project}.gen.yaml (probe-owned).

Thin shell (project-specific 20%) only needs:
    1. Page list [(name, url), ...]
    2. Login URL (entry point for login detection)
    3. Call run_probe_for_project()

Why standalone Playwright (not MCP REST):
    - MCP server (port 8002) is StreamableHTTP (Mount /api), not FastAPI REST.
      /api/session_status and /api/execute_script live on FastAPI (port 8000)
      which is not started by main.py. Probe avoids this coupling by owning
      its browser via playwright library, reusing storage_state across runs.

Reviewed by: 1 PO · 2 BA · Architecture Team
"""
import json
import os
import time
from pathlib import Path
from src.config.app_config import AppConfig

try:
    import yaml
    _HAS_YAML = True
except ImportError:  # pragma: no cover
    _HAS_YAML = False

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:  # pragma: no cover
    _HAS_REQUESTS = False

# LMSL — write DOM captures to DB (POST /api/auditdom/record) in addition to yaml.
# DB is source of truth for SemanticMemory. yaml is legacy fallback.


def _infer_page_key(name, url):
    """Derive a stable PageKey from probe page name or URL.

    Priority: name > last URL path segment > 'unknown'.
    """
    if name and isinstance(name, str) and name.strip():
        return name.strip().replace(" ", "_").lower()
    if url:
        # Last path segment, strip query/hash
        path = url.split("?")[0].split("#")[0].rstrip("/")
        return path.split("/")[-1] or "unknown"
    return "unknown"


def _write_to_db(project, snapshots, run_guid=None):
    """LMSL P2 — Write probe captures to AuditDomRecordEntity via REST API.

    For each snapshot, extract_categories() splits DOM into 1-3 rows
    (page/table/form). Each row is POSTed to /api/auditdom/record (deduped
    server-side by (Project, UrlHash, Category, RunGuid)).

    Args:
        project: project name
        snapshots: list of {"status", "url", "data"} dicts from run_probe_on_page
        run_guid: batch run ID (default: probe-<timestamp>)

    Returns:
        (inserted, deduped, failed) tuple of counts.
    """
    if not _HAS_REQUESTS:
        print("[probe] requests not installed — DB write skipped (yaml only)")
        return (0, 0, 0)

    # Lazy import semantic_extractor (same project, src/mcp_server/)
    import sys
    src_dir = Path(__file__).resolve().parents[2] / "src" / "mcp_server"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    try:
        from semantic_extractor import build_db_rows
    except ImportError:
        print("[probe] semantic_extractor not importable — DB write skipped")
        return (0, 0, 0)

    if not run_guid:
        run_guid = f"probe-{int(time.time())}"

    inserted, deduped, failed = 0, 0, 0
    for snap in snapshots:
        if not snap or snap.get("status") != "passed":
            continue
        data = snap.get("data", {})
        page_url = data.get("url") or snap.get("url") or ""
        page_key = _infer_page_key(None, page_url)
        rows = build_db_rows(
            project=project,
            page_key=page_key,
            page_url=page_url,
            run_guid=run_guid,
            raw_dom=data,
            trigger="probe_explicit",
        )
        for row in rows:
            try:
                resp = requests.post(
                    f"{AppConfig.UPLOAD_SERVER_URL}/api/auditdom/record",
                    json=row,
                    timeout=5.0,
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    if payload.get("Tag") == 1:
                        if payload.get("Data"):  # True = inserted
                            inserted += 1
                            print(f"  [DB] inserted {row['Category']} row for {page_key}")
                        else:
                            deduped += 1
                    else:
                        failed += 1
                        print(f"  [DB] rejected: {payload.get('Message')}")
                else:
                    failed += 1
                    print(f"  [DB] HTTP {resp.status_code} for {row['Category']}")
            except Exception as e:
                failed += 1
                print(f"  [DB] error: {e}")

    print(f"[probe] DB write summary: inserted={inserted}, deduped={deduped}, failed={failed}")
    return (inserted, deduped, failed)


# ═══════════════════════════════════════════════════════════════════════════
#  JS DOM Probe — runs in browser, returns structured selectors
# ═══════════════════════════════════════════════════════════════════════════
DOM_PROBE_JS = r"""
() => {
    const has = s => { try { return document.querySelectorAll(s).length; } catch(e) { return 0; } };
    const vis = el => el && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0;
    const firstVis = sels => {
        for (const s of sels) {
            let el;
            try { el = document.querySelector(s); } catch(e) { continue; }
            if (el && vis(el)) return s;
        }
        return null;
    };

    // 1. Framework
    let framework = 'unknown';
    if (has('.fxs-blade') || has('.ms-DetailsList') || has('.ms-Button')) framework = 'FluentUI';
    else if (has('.ant-form') || has('.ant-btn')) framework = 'AntDesign';
    else if (has('.el-form') || has('.el-button')) framework = 'ElementUI';
    else if (has('.ofmain-dropdown') || has('.ofmain-button') || has('.ofmain-icon')) framework = 'OneForma';

    // 2. Form
    const form = {};
    form.container = firstVis([
        '.fxs-blade-content form', '[role="dialog"] form', '.ms-Dialog form',
        '.ant-modal-content:visible form', '.ant-drawer-content:visible form',
        '.ant-form', '.el-form',
        '.ofmain-dialog:visible form', '.ofmain-drawer:visible form', '.ofmain-form',
        'form'
    ]);
    form.blade_form = firstVis(['.fxs-blade-content form', '.ms-Blade form', '[role="group"] form']);
    form.modal_form = firstVis(['[role="dialog"] form', '.ms-Dialog form', '.ant-modal-content:visible form', '.ofmain-dialog:visible form']);
    form.drawer_form = firstVis(['.ant-drawer-content:visible form', '.el-drawer__content form', '.ofmain-drawer:visible form']);
    form.item_label = firstVis([
        '.ant-form-item-label', '.el-form-item__label',
        '.ofmain-form-item__label', '.ofmain-label',
        '.fxs-blade-content label', 'label'
    ]);
    form.input_field = firstVis([
        '.ant-input', '.el-input__inner',
        '.ofmain-input__inner', '.ofmain-input',
        'input[type="text"]', 'input'
    ]);

    // 3. Table
    const table = {};
    table.container = firstVis([
        '.ms-DetailsList', '.azc-listView', '.azc-grid',
        '.ant-table', '.el-table',
        '.ofmain-table', '.ofmain-table__body',
        'table'
    ]);
    table.row = firstVis([
        '.ms-DetailsList .ms-DetailsRow', '.azc-listView .azc-listRow',
        '.ant-table-tbody tr', '.el-table__body tr',
        '.ofmain-table__row', '.ofmain-table tbody tr',
        'tbody tr'
    ]);
    table.cell = firstVis([
        '.ms-DetailsList .ms-DetailsRow .ms-DetailsCell',
        '.ant-table-tbody td', '.el-table__body td',
        '.ofmain-table__cell', '.ofmain-table td',
        'td'
    ]);
    table.header_row = firstVis([
        '.ms-DetailsList .ms-DetailsHeader', '.ant-table-thead tr',
        '.el-table__header tr',
        '.ofmain-table__header tr', '.ofmain-table thead tr',
        'thead tr'
    ]);

    // 4. Icon implementation
    let icon = 'i';
    if (has('i.fabric-icon') || has('i.ms-Icon')) icon = 'i';
    else if (has('svg.anticon') || has('.anticon svg')) icon = 'svg';
    else if (has('i.ofmain-icon')) icon = 'i';
    else if (has('i')) icon = 'i';
    else if (has('svg')) icon = 'svg';

    // 5. Button
    const button = {};
    button.container = firstVis(['.ms-Button', '.ant-btn', '.el-button', '.ofmain-button', '[role="button"].ofmain-dropdown__default', 'button']);

    // 6. Dropdown / Select
    const dropdown = {};
    dropdown.container = firstVis([
        '.ms-Dropdown', '.ant-select', '.el-select',
        '.ofmain-select', '.ofmain-dropdown',
        'select'
    ]);
    dropdown.dropdown_list = firstVis([
        '.ms-Dropdown-items', '.ant-select-dropdown:visible', '.el-select-dropdown:visible',
        '.ofmain-select-dropdown:visible', '.ofmain-dropdown__menu:visible'
    ]);

    // 7. Menu / Navigation
    const menu = {};
    menu.container = firstVis([
        '.ms-Nav', '.ant-menu', '.el-menu',
        '.ofmain-menu', '.ofmain-header__nav', '.ofmain-nav',
        'nav', '.fxs-Nav'
    ]);
    menu.submenu_title = firstVis([
        '.ms-Nav-groupLink', '.ant-menu-submenu-title', '.el-submenu__title',
        '.ofmain-dropdown__default', '.ofmain-menu-submenu__title'
    ]);

    return {
        framework, form, table, icon, button, dropdown, menu,
        url: location.href, title: document.title,
        detected_at: new Date().toISOString()
    };
}
"""


# ═══════════════════════════════════════════════════════════════════════════
#  Playwright probe — execute DOM probe JS on a Page object
# ═══════════════════════════════════════════════════════════════════════════
async def run_probe_on_page(page, target_url=None):
    """Execute DOM probe JS on a Playwright page. Returns snapshot dict.

    Standalone path: probe owns the browser (Playwright library), user logs
    in manually (OTP). No dependency on MCP server REST API.

    Args:
        page: Playwright Page object (already on target site, logged in).
        target_url: Optional URL to navigate before probing. SPA hash URLs
            supported (Intune portal uses #view/... fragments).

    Returns:
        {"status": "passed"|"failed", "url": "...", "data": {...}}
    """
    try:
        if target_url:
            # Use domcontentloaded — many SPA pages (OneForma/wcx) have analytics
            # and tracking pixels that delay "load" event past reasonable timeout.
            try:
                await page.goto(target_url, timeout=30000, wait_until="domcontentloaded")
            except Exception:
                # Fallback to commit if domcontentloaded still fails (rare)
                try:
                    await page.goto(target_url, timeout=30000, wait_until="commit")
                except Exception:
                    pass
            try:
                await page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                pass
            # SPA (Intune/OneForma Vue) needs extra time for async render
            await page.wait_for_timeout(1500)
        data = await page.evaluate(DOM_PROBE_JS)
        return {"status": "passed", "url": data.get("url", ""), "data": data}
    except Exception as e:
        return {"status": "failed", "error": str(e), "url": target_url or ""}


# ═══════════════════════════════════════════════════════════════════════════
#  Merge — combine per-page snapshots into one semantic_snapshot
# ═══════════════════════════════════════════════════════════════════════════
def merge_snapshots(snapshots):
    """Merge per-page probe results into one semantic_snapshot.

    Strategy: first non-empty selector wins (keeps most generic/visible).
    """
    merged = {
        "form": {}, "table": {}, "icon": "i",
        "button": {}, "dropdown": {}, "menu": {},
        "framework": "unknown",
    }
    for snap in snapshots:
        if not snap or snap.get("status") != "passed":
            continue
        data = snap.get("data", {})
        # Form
        for k, v in data.get("form", {}).items():
            if v and not merged["form"].get(k):
                merged["form"][k] = v
        # Table
        for k, v in data.get("table", {}).items():
            if v and not merged["table"].get(k):
                merged["table"][k] = v
        # Button / Dropdown / Menu
        for section in ("button", "dropdown", "menu"):
            for k, v in data.get(section, {}).items():
                if v and not merged[section].get(k):
                    merged[section][k] = v
        # Icon
        if data.get("icon"):
            merged["icon"] = data["icon"]
        # Framework
        if data.get("framework") and data["framework"] != "unknown":
            merged["framework"] = data["framework"]
    return merged


# ═══════════════════════════════════════════════════════════════════════════
#  YAML writer — output {project}.gen.yaml
# ═══════════════════════════════════════════════════════════════════════════
def _dict_to_yaml(d, indent=0):
    """Minimal dict→yaml (fallback when pyyaml unavailable)."""
    lines = []
    pad = "  " * indent
    for k, v in d.items():
        if isinstance(v, dict):
            if v:
                lines.append(f"{pad}{k}:")
                lines.append(_dict_to_yaml(v, indent + 1))
            else:
                lines.append(f"{pad}{k}: {{}}")
        elif v is None or v == "":
            lines.append(f"{pad}{k}: null")
        else:
            lines.append(f"{pad}{k}: {v!r}" if not isinstance(v, str) else f'{pad}{k}: "{v}"')
    return "\n".join(lines)


def snapshot_to_yaml(snapshot):
    """Convert snapshot dict to yaml string."""
    content = {
        "semantic_snapshot": snapshot,
        "_probe_meta": {
            "auto_generated": True,
            "source": "scripts/probes/probe_lib.py",
            "do_not_edit": True,
            "merge_strategy": ".gen.yaml (auto) deep-merged with .yaml (manual); manual wins",
        },
    }
    if _HAS_YAML:
        return yaml.dump(content, default_flow_style=False, sort_keys=False, allow_unicode=True)
    return _dict_to_yaml(content)


def write_gen_yaml(project, snapshot, config_dir=None):
    """Write {project}.gen.yaml to scan_profiles dir.

    config_dir: absolute path to config/scan_profiles. If None, auto-detected
    relative to this file (CMP project root).
    """
    if config_dir is None:
        # scripts/probes/probe_lib.py → CMP root = parents[2]
        cmp_root = Path(__file__).resolve().parents[2]
        config_dir = cmp_root / "config" / "scan_profiles"
    config_dir = Path(config_dir)
    config_dir.mkdir(parents=True, exist_ok=True)
    out_path = config_dir / f"{project}.gen.yaml"
    out_path.write_text(snapshot_to_yaml(snapshot), encoding="utf-8")
    return out_path


# ═══════════════════════════════════════════════════════════════════════════
#  Project runner — shared entry point for all thin shells
# ═══════════════════════════════════════════════════════════════════════════
async def run_probe_for_project(project, pages, login_url, login_markers=None,
                                auth_subdir=None, probe_all=True):
    """Run probe for a project: launch browser, manual login, probe pages, write yaml.

    Centralized so each project's thin shell (20%) only needs:
        1. Page list [(name, url), ...]
        2. Login URL (entry point for login detection)
        3. Call this function

    Args:
        project: project name (e.g., "wcx", "oneforma", "flow").
        pages: list of (name, url) tuples to probe.
        login_url: URL to navigate first (for login detection).
        login_markers: substrings indicating login page (default: ["login"]).
        auth_subdir: persistent context subdir (default: project name).
        probe_all: if True probe all pages; else probe current page only.

    Returns:
        Path to written {project}.gen.yaml.
    """
    from playwright.async_api import async_playwright

    if auth_subdir is None:
        auth_subdir = project
    if login_markers is None:
        login_markers = ["login"]

    auth_dir = Path(__file__).resolve().parents[2] / ".probe_auth" / auth_subdir
    auth_dir.mkdir(parents=True, exist_ok=True)
    print(f"[probe] Project: {project}")
    print(f"[probe] Auth state dir: {auth_dir}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(auth_dir),
            headless=False,
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else await context.new_page()

        # Use domcontentloaded (not default "load") — OneForma/wcx login pages have
        # long-loading analytics/tracking resources that delay "load" event beyond 30s.
        try:
            await page.goto(login_url, timeout=60000, wait_until="domcontentloaded")
        except Exception as _goto_err:
            print(f"[probe] goto domcontentloaded failed: {_goto_err}; trying commit")
            try:
                await page.goto(login_url, timeout=60000, wait_until="commit")
            except Exception:
                pass
        # Extra settle for SPA rendering after DOM ready
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            pass

        # Detect login required (redirect to login page)
        current_url = page.url
        if any(marker in current_url for marker in login_markers):
            print(f"[probe] Login required. Please complete login (OTP/MFA) in the browser.")
            print(f"[probe] After reaching dashboard, return here and press Enter...")
            input()

        snapshots = []
        if probe_all:
            for name, url in pages:
                print(f"[probe] Probing {name}: {url}")
                snap = await run_probe_on_page(page, target_url=url)
                _print_summary(snap)
                snapshots.append(snap)
        else:
            print("[probe] Probing current page only (use --all to probe all pages)")
            snap = await run_probe_on_page(page)
            _print_summary(snap)
            if snap.get("data", {}).get("url"):
                print(f"  url: {snap['data']['url']}")
            snapshots.append(snap)

        await context.close()

    merged = merge_snapshots(snapshots)
    print(f"\n[probe] Merged semantic_snapshot:")
    print(f"  framework: {merged.get('framework')}")
    print(f"  form: {merged.get('form')}")
    print(f"  table: {merged.get('table')}")
    print(f"  icon: {merged.get('icon')}")

    # LMSL P2 — write per-page captures to DB (source of truth for SemanticMemory).
    # Each successful snapshot → 1-3 rows (page/table/form) via REST API.
    # Deduped server-side by (Project, UrlHash, Category, RunGuid).
    try:
        _write_to_db(project, snapshots)
    except Exception as e:
        print(f"[probe] DB write failed (non-fatal, yaml still written): {e}")

    path = write_gen_yaml(project, merged)
    print(f"\n[probe] Written: {path}")
    print(f"[probe] Manual overrides → config/scan_profiles/{project}.yaml (deep-merged at runtime)")
    return path


def _print_summary(snap):
    """Print one-line summary of a probe result."""
    if not snap or snap.get("status") != "passed":
        err = snap.get("error", "unknown") if snap else "no result"
        print(f"  -> FAILED: {err}")
        return
    data = snap.get("data", {})
    fw = data.get("framework", "?")
    has_form = "yes" if data.get("form", {}).get("container") else "no"
    has_table = "yes" if data.get("table", {}).get("container") else "no"
    print(f"  -> framework={fw} form={has_form} table={has_table}")
