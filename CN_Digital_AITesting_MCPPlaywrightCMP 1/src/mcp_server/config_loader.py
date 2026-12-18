"""
config_loader.py — Configuration loader for scan & locator profiles.

Design:
    - YAML-based configuration (human-readable, supports comments)
    - Deep merge with list-concat semantics (project strategies appended to default)
    - URL pattern-based project detection (not hardcoded domain checks)
    - Semi-hot reload via mtime check (no restart needed for YAML changes)

Usage:
    from src.mcp_server.config_loader import get_scan_profile, get_locator_profile, detect_project

    # Auto-detect project from page URL
    scan_profile = get_scan_profile(page=page)
    locator_profile = get_locator_profile(page=page)

    # Explicit project
    scan_profile = get_scan_profile(project="flow")

步步沉淀概念映射：
    本文件负责：语义映射加载 / 语义快照管理 / config 三层 deep-merge
        - 语义映射：目标名称在具体平台上的"长相"（web: input[aria-label='用户名']）
        - 语义快照：一个项目所有语义映射的集合（{ form:{container:...}, button:{container:...} }）
    关键方法：
        - get_semantic_snapshot(project, page, page_key, category) — 返回语义快照
          LMSL 路径（page_key 提供）：DB 为源 → yaml 兜底
          Legacy 路径（page_key 缺省）：.gen.yaml → .yaml → manual wins（deep merge）
        - get_scan_profile(project, page) — 加载并合并 scan profile（默认 + 项目）
        - get_locator_profile(project, page) — 加载并合并 locator profile
        - detect_project(page, url) — URL 模式匹配项目名（oneforma/flow/ups/intune/...）
    输入：project 名（或 page 对象自动检测）
    输出：semantic snapshot dict（{ form:{container:".el-form"}, button:{container:".el-button"}, ... }）
    例子：
        get_semantic_snapshot(project="oneforma", page_key="task_edit")
        → {"form": {"container": ".el-form"}, "button": {"container": ".el-button"},
           "menu": {"submenu_title": ".ofb-header__submenu-title"}}
"""
import re
import os
import logging
from pathlib import Path
from typing import Optional, Dict, Any

import yaml

logger = logging.getLogger(__name__)

# === URL pattern → profile name mapping (configurable) ===
_PROJECT_URL_PATTERNS: Dict[str, list] = {
    "oneforma": [
        r"oneforma\.com",
        r"oneforma2\.com",
        r"stg-web\.oneforma",
        r"app\.oneforma",
    ],
    "flow": [
        r"flow-qa\.centific\.com",
        r"flow\.centific\.com",
        r"flow\.microsoft\.com",
        r"make\.powerautomate\.com",
    ],
    "intune": [
        r"intune\.microsoft\.com",
        r"endpoint\.microsoft\.com",
    ],
    # WCX (Windows 365 Cloud PC) — Intune 技术分支，前端技术栈与 Intune 一致
    # 注意：WCX 登录后常跳转到 intune.microsoft.com，此时 detect_project 返回 "intune"
    #       此处的 wcx 专属域名仅在 WCX 独立页面（Cloud PC 控制台）生效
    "wcx": [
        r"windows365\.microsoft\.com",
        r"windows\.cloud\.microsoft",
        r"cloudpc\.microsoft\.com",
    ],
    # P27-C: Added testing_coworker URL patterns for helper injection.
    # Without this, detect_project() returns "default" for localhost:5173,
    # causing helpers NOT to be injected → NameError on _navigate_menu etc.
    # Cross-project: any project served from localhost:5173 can be added here.
    "testing_coworker": [
        r"localhost:5173",
        r"127\.0\.0\.1:5173",
    ],
    "centrifuge_pricing": [
        r"centrifuge-dev\.azurewebsites\.net",
        r"centrifuge\.azurewebsites\.net",
    ],
    "dealforce": [
        r"trustproxy\.oneforma2\.com/apps/dealforce",
        # P-Fix-RfpAnalyzerRouting: the DealForce nav "RFP Analyzer" button
        # redirects to trustproxy.oneforma2.com/rfpanalyzer (same suite,
        # different path). Without this pattern detect_project() falls back
        # to the broad oneforma2\.com match → "oneforma", building subsequent
        # steps with the WRONG project template.
        r"trustproxy\.oneforma2\.com/rfp",
    ],
    "ups": [
        r"aphms-u\.ups\.com",
        r"aphms\.ups\.com",
        r"ups2\.com",
    ],
}

# === Config cache (process-level, with mtime tracking) ===
_config_cache: Dict[str, dict] = {}
_config_mtime: Dict[str, float] = {}




def detect_project(page=None, url: str = None) -> str:
    """Detect project name from page URL.

    Uses configurable URL patterns, not hardcoded if-else.
    Among all matching patterns, returns the project whose matched
    pattern string is the longest (most specific). This prevents a
    broad pattern like ``oneforma2\\.com`` from shadowing a more specific
    pattern like ``trustproxy\\.oneforma2\\.com/apps/dealforce`` simply
    because it appears earlier in the dict — the dealforce URL would
    otherwise be misdetected as oneforma, loading the wrong snapshot
    (Element Plus selectors) for a shadcn/ui page.

    Falls back to 'default' if no pattern matches.

    Args:
        page: Playwright Page object (uses page.url)
        url: URL string (alternative to page)

    Returns:
        Project name: "oneforma", "flow", "dealforce", or "default"
    """
    if url is None and page is not None:
        url = page.url
    if not url:
        return "default"

    # 最长 pattern 优先：收集所有命中项，选 pattern 字符串最长的（最具体）。
    # 平局时保留字典插入顺序中先出现的（稳定）。
    best_project = "default"
    best_len = -1
    for project, patterns in _PROJECT_URL_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, url, re.IGNORECASE):
                if len(pattern) > best_len:
                    best_len = len(pattern)
                    best_project = project
    return best_project


def get_scan_profile(project: str = None, page=None) -> dict:
    """Load and merge scan profiles.

    Merge order: default.yaml → {project}.yaml (deep merge)
    Semi-hot reload: checks file mtime, reloads if modified.

    Args:
        project: Project name ("oneforma", "flow", "default"). Auto-detected if None.
        page: Playwright Page object for auto-detection

    Returns:
        Merged scan profile dict
    """
    if project is None and page is not None:
        project = detect_project(page)
    elif project is None:
        project = "default"

    cache_key = f"scan_{project}"
    base_path = _get_config_base() / "scan_profiles"

    return _load_and_cache_profile(cache_key, base_path, project)


def get_semantic_snapshot(project: str = None, page=None,
                          page_key: str = None, category: str = None) -> dict:
    """Load semantic snapshot — LMSL path, DB-first legacy path, or yaml fallback.

    LMSL path (preferred): When `page_key` is provided, delegates to
    SemanticMemory which reads DB-first (source of truth) → yaml fallback.
    The `category` param ("page" | "table" | "form") optionally scopes the
    returned dict to just that category.

    Legacy path (DB-first per spec harness-business-content-persist-to-db Task 9):
    When `page_key` is None, the read order is:
      1. DB ProjectEntity.SemanticSnapshotJson (via backend HTTP API
         GET /Project/GetSemanticSnapshot?slug=...) — primary source.
         This is the cross-machine source of truth: harness pipeline
         writes DB + local .gen.yaml; MCP executor reads DB first.
      2. .gen.yaml (auto-generated by snapshot_builder)
      3. .yaml (manual overrides)
      4. Deep merge: DB (or .gen.yaml) ← .yaml manual wins
      On DB hit, the .gen.yaml is NOT read (DB is authoritative). On DB
      miss, falls back to .gen.yaml → .yaml merge (legacy behavior).

    Args:
        project: Project name. Auto-detected if None and page provided.
        page: Playwright Page object for auto-detection (legacy path).
        page_key: Page logical key (e.g., "task_edit"). If provided, enables LMSL path.
        category: Optional category filter ("page" | "table" | "form").

    Returns:
        semantic snapshot dict. Empty dict if no data found.
    """
    if project is None and page is not None:
        project = detect_project(page)
    elif project is None:
        project = "default"

    # ── LMSL path — DB is source of truth, yaml as fallback ───────────────
    if page_key is not None:
        try:
            from .semantic_memory import get_semantic_snapshot as _mem_get
            return _mem_get(project=project, page_key=page_key, category=category)
        except ImportError:
            logger.warning("semantic_memory module not available — falling back to yaml")
        except Exception as e:
            logger.warning(f"SemanticMemory.get failed: {e} — falling back to yaml")

    # ── Legacy path — DB-first (Task 9), then yaml fallback ──────────────
    # DB is the cross-machine source of truth. Local .gen.yaml remains as
    # fallback for: (a) DB unreachable, (b) project created before this
    # feature shipped, (c) harness pipeline has not yet been run on this
    # project so SemanticSnapshotJson is null in DB.
    db_snapshot = _fetch_semantic_snapshot_from_db(project)
    db_source = "db"
    if db_snapshot is None:
        # DB miss — fall back to local .gen.yaml + .yaml merge (legacy)
        db_source = "yaml"
        base_path = _get_config_base() / "scan_profiles"

        # Load from .gen.yaml (P3: auto-generated by probe script)
        gen_path = base_path / f"{project}.gen.yaml"
        gen_snapshot = {}
        if gen_path.exists():
            gen_profile = _load_yaml(gen_path)
            gen_snapshot = gen_profile.get("semantic_snapshot", {})
        db_snapshot = gen_snapshot

    # Load from main .yaml (manual overrides, includes scan profile merge).
    # Manual overrides always win over DB / .gen.yaml (deep merge last).
    scan_profile = get_scan_profile(project)
    manual_snapshot = scan_profile.get("semantic_snapshot", {})

    # Deep merge: manual wins over DB / generated
    result = _deep_merge(db_snapshot, manual_snapshot)

    # P0 diagnostic logging: surface empty snapshot / missing table.container
    # before silent fallback to .ant- prefix (which breaks projects with
    # custom prefixCls like testing_coworker's .ai-testing-).
    table_container = result.get("table", {}).get("container", "")
    css_prefix = result.get("css_prefix", "")
    if not result or not table_container:
        logger.warning(
            f"[SnapshotLoader] project={project}, snapshot EMPTY — "
            f"source={db_source}, "
            f".yaml snapshot keys={list(manual_snapshot.keys())}, "
            f"merge result keys={list(result.keys())}"
        )
        logger.error(
            "[SnapshotLoader] CSS prefix will fall back to .ant- — "
            "ALL framework selectors will be wrong for projects with "
            "custom prefixCls"
        )
    else:
        logger.info(
            f"[SnapshotLoader] project={project}, source={db_source}, "
            f"table.container={table_container}, "
            f"css_prefix={css_prefix}"
        )

    return result


def _fetch_semantic_snapshot_from_db(project: str) -> Optional[dict]:
    """Fetch the project's semantic snapshot from DB via the backend HTTP API.

    spec: harness-business-content-persist-to-db Task 9

    Calls GET {base_url}/Project/GetSemanticSnapshot?slug={project} on the
    C# backend (port 5001). The backend reads ProjectEntity.SemanticSnapshotJson
    (populated by the harness pipeline's snapshot_builder.write_snapshot_yaml
    → db_persistence.upsert_project_semantic_snapshot_to_db call).

    Returns:
        The semantic_snapshot dict (unwrapped from the persisted payload's
        ``semantic_snapshot`` key) on DB hit.
        None on DB miss (no ProjectEntity matches slug, or
        SemanticSnapshotJson is null) or any HTTP/parse error.

    Non-raising — all failures are caught and logged so the caller can
    fall back to local yaml. The HTTP timeout is short (2s) so a backend
    outage does not significantly slow down the MCP executor's startup.
    """
    if not project or project == "default":
        return None
    try:
        base_url = "http://localhost:5001"
        try:
            from src.config.app_config import AppConfig
            base_url = AppConfig.UPLOAD_SERVER_URL.rstrip("/")
        except Exception:
            pass

        import httpx  # type: ignore[import-untyped]
        url = f"{base_url}/Project/GetSemanticSnapshot?slug={project}"
        with httpx.Client(timeout=2.0) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                logger.debug(
                    "[SnapshotLoader] DB fetch non-200 — project=%s, "
                    "status=%d (falling back to yaml)",
                    project, resp.status_code,
                )
                return None
            data = resp.json()
            if data.get("Tag") != 1:
                # Tag=0: DB miss (project not found / SemanticSnapshotJson null)
                logger.debug(
                    "[SnapshotLoader] DB miss — project=%s, message=%s "
                    "(falling back to yaml)",
                    project, data.get("Message", ""),
                )
                return None
            entity = data.get("Data") or {}
            snapshot_json_str = entity.get("SemanticSnapshotJson") or ""
            if not snapshot_json_str:
                return None
            # The persisted payload is
            #   {"semantic_snapshot": {...}, "_probe_meta": {...}}
            # (set by db_persistence.upsert_project_semantic_snapshot_to_db).
            # Unwrap the inner snapshot dict so the caller sees the same
            # shape as .gen.yaml's top-level ``semantic_snapshot`` field.
            import json as _json
            payload = _json.loads(snapshot_json_str)
            snapshot = payload.get("semantic_snapshot", {}) if isinstance(payload, dict) else {}
            version = entity.get("SemanticSnapshotVersion", 0)
            logger.info(
                "[SnapshotLoader] DB hit — project=%s, version=%d, "
                "snapshot_keys=%s",
                project, version, list(snapshot.keys()) if isinstance(snapshot, dict) else [],
            )
            return snapshot if isinstance(snapshot, dict) else {}
    except Exception as e:
        logger.debug(
            "[SnapshotLoader] DB fetch failed (non-blocking) — project=%s, "
            "error=%s (falling back to yaml)",
            project, e,
        )
        return None


def get_locator_profile(project: str = None, page=None) -> dict:
    """Load and merge locator profiles.

    Merge order: default.yaml → {project}.yaml (deep merge)
    Semi-hot reload: checks file mtime, reloads if modified.

    Args:
        project: Project name. Auto-detected if None.
        page: Playwright Page object for auto-detection

    Returns:
        Merged locator profile dict
    """
    if project is None and page is not None:
        project = detect_project(page)
    elif project is None:
        project = "default"

    cache_key = f"locator_{project}"
    base_path = _get_config_base() / "locator_profiles"

    return _load_and_cache_profile(cache_key, base_path, project)


def _get_config_base() -> Path:
    """Get config base directory path."""
    # src/mcp_server/config_loader.py → ../../config/
    return Path(__file__).parent.parent.parent / "config"


def _load_and_cache_profile(cache_key: str, base_path: Path, project: str) -> dict:
    """Load profile with mtime-based cache.

    Reloads config if YAML file has been modified since last load.
    """
    default_path = base_path / "default.yaml"
    project_path = base_path / f"{project}.yaml" if project != "default" else None

    # Calculate latest mtime
    latest_mtime = 0.0
    if default_path.exists():
        latest_mtime = max(latest_mtime, default_path.stat().st_mtime)
    if project_path and project_path.exists():
        latest_mtime = max(latest_mtime, project_path.stat().st_mtime)

    # Check cache
    if cache_key in _config_cache:
        cached_mtime = _config_mtime.get(cache_key, 0.0)
        if latest_mtime <= cached_mtime:
            return _config_cache[cache_key]

    # Load and merge
    profile = _load_and_merge_profile(base_path, project)

    _config_cache[cache_key] = profile
    _config_mtime[cache_key] = latest_mtime

    logger.debug(f"Loaded profile {cache_key} (mtime={latest_mtime})")
    return profile


def _load_and_merge_profile(base_path: Path, project: str) -> dict:
    """Load default.yaml and merge with project-specific YAML if exists."""
    default_path = base_path / "default.yaml"
    if not default_path.exists():
        logger.warning(f"Default profile not found: {default_path}")
        return {}

    default_profile = _load_yaml(default_path)

    if project and project != "default":
        project_path = base_path / f"{project}.yaml"
        if project_path.exists():
            project_profile = _load_yaml(project_path)
            return _deep_merge(default_profile, project_profile)

    return default_profile


def _load_yaml(path: Path) -> dict:
    """Load YAML file safely."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.error(f"Failed to load YAML {path}: {e}")
        return {}


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge two dicts.

    - Dict values: recursive deep merge
    - List values: concatenation (project strategies appended to default)
    - Scalar values: override wins
    """
    result = base.copy()
    for key, value in override.items():
        if key in result:
            if isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = _deep_merge(result[key], value)
            elif isinstance(result[key], list) and isinstance(value, list):
                # List concatenation: project strategies appended to default
                result[key] = result[key] + value
            else:
                result[key] = value
        else:
            result[key] = value
    return result


def clear_cache() -> None:
    """Clear config cache. Useful for testing."""
    _config_cache.clear()
    _config_mtime.clear()


def reload_config() -> None:
    """Force reload all configs on next access."""
    clear_cache()
