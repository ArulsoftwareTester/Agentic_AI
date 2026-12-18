"""SemanticMemory — Live Memory Semantic Layer (LMSL).

Process-level singleton cache that reads AuditDomRecordEntity rows from the backend
REST API and merges them with flow.yaml fallback at READ time (replacing Merge Job).

Architecture:
    Source Chain (failover down):
        1. Memory LRU Cache       hit if CapturedAt unchanged + within TTL
        2. Backend REST (AuditDomRecordEntity)  SELECT latest per PageKey+Category
        3. flow.yaml (legacy fallback)         for projects not yet probed
        4. {} (empty)                          template runs full cascade

3-Layer Read-Time Merge (on cache miss):
    Layer A — SQL Dedup:     /api/auditdom/latest?project=&pageKey=&category=
                             returns ONE row per (PageKey, Category) — the newest
    Layer B — Field Merge:   db_data[field] wins, yaml_data[field] fills gaps
                             manual-override fields (probe whitelist excludes)
                             always come from yaml (probe never writes them)
    Layer C — Cache Version: /api/auditdom/max-captured?...&category=
                             max(CapturedAt) as cache key. ~2ms indexed query.
                             Only re-run Layer A when max changes.

Configuration:
    TTL_SECONDS = 60  (staleness window — acceptable for test runs)
    LRU_MAX     = 200 (cap memory ~20MB)
    BACKEND_URL = env LMSL_BACKEND_URL or http://localhost:5001

Why NOT over-engineered:
    - No event bus (TTL is enough; 60s staleness OK for test runs)
    - No mmap (SQL Server doesn't support; dict copy is fine)
    - No SQLite replica (sync complexity not worth it)
    - No pub/sub (single Python process per port; LRU suffices)

Reviewed by: Architecture Team · LMSL P1
"""
import json
import os
import time
import threading
from collections import OrderedDict
from datetime import datetime
from typing import Dict, Optional, Tuple
from urllib.parse import urlencode
from src.config.app_config import AppConfig

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:  # pragma: no cover
    _HAS_REQUESTS = False

try:
    import yaml
    _HAS_YAML = True
except ImportError:  # pragma: no cover
    _HAS_YAML = False


# ═══════════════════════════════════════════════════════════════════════════
#  Configuration
# ═══════════════════════════════════════════════════════════════════════════
TTL_SECONDS = int(os.environ.get("LMSL_TTL_SECONDS", "60"))
LRU_MAX = int(os.environ.get("LMSL_LRU_MAX", "200"))
BACKEND_URL = AppConfig.UPLOAD_SERVER_URL
HTTP_TIMEOUT = float(os.environ.get("LMSL_HTTP_TIMEOUT", "3.0"))

# Probe-discoverable field whitelist (DB can update these).
# Field names are WITHOUT category prefix because each DB row's SnapshotJson
# only contains that category's fields (e.g. Category=form row → {"container": ".ant-form"}).
# Manual override fields (upload_button, operation_knowledge.*, sidebar_items)
# are NOT in this list — probe never writes them, yaml always provides.
PROBE_DISCOVERABLE_FIELDS = {
    "page": {"framework", "container", "sidebar"},
    "table": {"container", "row", "cell", "header"},
    "form": {
        "framework",
        "container", "blade_form", "modal_form",
        "drawer_form", "item_label", "input_field",
        "upload_button_placeholder",  # suggested by probe, yaml can override
    },
    "icon": {"impl", "fallback_pattern"},
}


# ═══════════════════════════════════════════════════════════════════════════
#  Cache Entry
# ═══════════════════════════════════════════════════════════════════════════
class _CacheEntry:
    """One merged semantic dict + its source metadata."""

    __slots__ = ("data", "captured_at", "source", "loaded_at")

    def __init__(self, data: dict, captured_at: Optional[str], source: str):
        self.data = data
        self.captured_at = captured_at  # ISO datetime string or None
        self.source = source  # "db" | "yaml" | "empty"
        self.loaded_at = time.time()


# ═══════════════════════════════════════════════════════════════════════════
#  SemanticMemory — singleton
# ═══════════════════════════════════════════════════════════════════════════
class SemanticMemory:
    """Process-level singleton. Reads DB-first, yaml fallback, in-memory LRU + TTL.

    Public API:
        get(project, page_key=None, category=None) → dict
        invalidate(project, page_key=None) → None
        warmup(project) → preload all rows for project
        stats() → {hits, misses, db_reads, yaml_fallbacks, empty_fallbacks, entries}
    """

    _instance: Optional["SemanticMemory"] = None
    _instance_lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._init_state()
        return cls._instance

    def _init_state(self):
        """Initialize mutable state (called once on first construction)."""
        self._cache: "OrderedDict[Tuple[str, str, str], _CacheEntry]" = OrderedDict()
        self._lock = threading.RLock()
        # Stats
        self._hits = 0
        self._misses = 0
        self._db_reads = 0
        self._yaml_fallbacks = 0
        self._empty_fallbacks = 0

    # ───────────────────────────────────────────────────────────────────────
    #  Public API
    # ───────────────────────────────────────────────────────────────────────

    def get(self, project: str, page_key: Optional[str] = None,
            category: Optional[str] = None) -> dict:
        """Get merged semantic snapshot for (project, page_key, category).

        If page_key is None → returns the entire project's snapshot (all pages).
        If category is None → returns merged {page: {...}, table: {...}, form: {...}}.
        If category is set → returns just that category's dict.

        Returns:
            dict — empty {} if no data found (template runs full cascade).
        """
        if not project:
            return {}

        # If page_key is None, return all categories combined
        if page_key is None:
            return self._get_all_categories(project, page_key="_global")

        # Specific page_key + category requested
        if category is not None:
            entry = self._get_entry(project, page_key, category)
            return entry.data.get(category, {}) if category in entry.data else {}

        # All categories for this page_key
        return self._get_all_categories(project, page_key)

    def invalidate(self, project: str, page_key: Optional[str] = None) -> None:
        """Force refresh — drop cache entries for (project, page_key) or entire project."""
        with self._lock:
            keys_to_drop = []
            for key in self._cache.keys():
                p, pk, _ = key
                if p != project:
                    continue
                if page_key is None or pk == page_key:
                    keys_to_drop.append(key)
            for k in keys_to_drop:
                self._cache.pop(k, None)

    def warmup(self, project: str) -> int:
        """Preload all rows for project. Returns count of entries loaded."""
        # For warmup, we don't know all page_keys up-front.
        # Just touch the cache so first read is initialized.
        # Real warmup would require a /api/auditdom/projects endpoint — future work.
        return len(self._cache)

    def stats(self) -> dict:
        """Return cache statistics for monitoring."""
        with self._lock:
            return {
                "hits": self._hits,
                "misses": self._misses,
                "db_reads": self._db_reads,
                "yaml_fallbacks": self._yaml_fallbacks,
                "empty_fallbacks": self._empty_fallbacks,
                "entries": len(self._cache),
                "lru_max": LRU_MAX,
                "ttl_seconds": TTL_SECONDS,
                "backend_url": BACKEND_URL,
            }

    # ───────────────────────────────────────────────────────────────────────
    #  Internal — cache lookup
    # ───────────────────────────────────────────────────────────────────────

    def _get_all_categories(self, project: str, page_key: str) -> dict:
        """Get merged dict of all categories (page+table+form) for one page_key."""
        result = {}
        for cat in ("page", "table", "form"):
            entry = self._get_entry(project, page_key, cat)
            cat_data = entry.data.get(cat, {})
            if cat_data:
                result[cat] = cat_data
        return result

    def _get_entry(self, project: str, page_key: str, category: str) -> _CacheEntry:
        """Get one cache entry. Implements LRU + TTL + Layer A/B/C merge."""
        cache_key = (project, page_key, category)

        with self._lock:
            entry = self._cache.get(cache_key)
            now = time.time()

            # Cache hit path
            if entry is not None:
                age = now - entry.loaded_at
                if age < TTL_SECONDS:
                    # Within TTL — check if DB has newer data (Layer C versioning)
                    current_max = self._http_get_max_captured_at(project, page_key, category)
                    if current_max is None or current_max == entry.captured_at:
                        # No newer data — cache hit
                        self._hits += 1
                        self._cache.move_to_end(cache_key)
                        return entry
                    # Newer data exists — fall through to miss path
                # TTL expired — fall through to miss path

            # Cache miss path
            self._misses += 1
            entry = self._load_from_sources(project, page_key, category)
            with self._lock:
                self._cache[cache_key] = entry
                self._cache.move_to_end(cache_key)
                # LRU eviction
                while len(self._cache) > LRU_MAX:
                    self._cache.popitem(last=False)
            return entry

    def _load_from_sources(self, project: str, page_key: str,
                          category: str) -> _CacheEntry:
        """Layer A + B + C — load from DB first, fallback to yaml, then empty."""
        # Layer A: SQL dedup (latest row per PageKey+Category)
        db_rows = self._http_get_latest(project, page_key, category)
        if db_rows:
            self._db_reads += 1
            db_data = self._extract_category_data(db_rows, category)
            # Layer B: field-level merge with yaml (DB wins, yaml fills gaps)
            yaml_data = self._read_yaml_category(project, category)
            merged = self._merge_fields(db_data, yaml_data, category)
            # Find latest CapturedAt for cache versioning
            captured_at = max(
                (r.get("CapturedAt") for r in db_rows if r.get("CapturedAt")),
                default=None,
            )
            return _CacheEntry({category: merged}, captured_at, source="db")

        # Fallback: yaml only
        yaml_data = self._read_yaml_category(project, category)
        if yaml_data:
            self._yaml_fallbacks += 1
            return _CacheEntry({category: yaml_data}, captured_at=None, source="yaml")

        # Empty fallback (template runs full cascade)
        self._empty_fallbacks += 1
        return _CacheEntry({}, captured_at=None, source="empty")

    # ───────────────────────────────────────────────────────────────────────
    #  Layer A — HTTP calls to backend REST API
    # ───────────────────────────────────────────────────────────────────────

    def _http_get_latest(self, project: str, page_key: str,
                         category: str) -> list:
        """GET /api/auditdom/latest?project=&pageKey=&category= → list of rows."""
        if not _HAS_REQUESTS:
            return []
        try:
            params = {"project": project, "pageKey": page_key}
            if category:
                params["category"] = category
            url = f"{BACKEND_URL}/api/auditdom/latest?{urlencode(params)}"
            resp = requests.get(url, timeout=HTTP_TIMEOUT)
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if not payload or payload.get("Tag") != 1:
                return []
            return payload.get("Data", []) or []
        except Exception:
            return []

    def _http_get_max_captured_at(self, project: str, page_key: str,
                                   category: str) -> Optional[str]:
        """GET /api/auditdom/max-captured → ISO datetime string or None.

        Used for Layer C cache versioning — cheap indexed query (~2ms).
        """
        if not _HAS_REQUESTS:
            return None
        try:
            params = {
                "project": project,
                "pageKey": page_key,
                "category": category,
            }
            url = f"{BACKEND_URL}/api/auditdom/max-captured?{urlencode(params)}"
            resp = requests.get(url, timeout=HTTP_TIMEOUT)
            if resp.status_code != 200:
                return None
            payload = resp.json()
            if not payload or payload.get("Tag") != 1:
                return None
            data = payload.get("Data")
            return data  # ISO datetime string or null
        except Exception:
            return None

    # ───────────────────────────────────────────────────────────────────────
    #  Layer B — Field-level merge
    # ───────────────────────────────────────────────────────────────────────

    def _extract_category_data(self, db_rows: list, category: str) -> dict:
        """Extract the JSON payload from a DB row, filtered to the whitelist.

        DB row format: {Project, PageKey, Category, SnapshotJson (string), ...}
        """
        # Find the row matching this category (GetLatestByPageKey may return all 3)
        target_row = next((r for r in db_rows if r.get("Category") == category), None)
        if not target_row:
            return {}

        snapshot_str = target_row.get("SnapshotJson")
        if not snapshot_str:
            return {}

        try:
            snapshot = json.loads(snapshot_str)
        except Exception:
            return {}

        # Filter to whitelist (probe-discoverable fields only)
        whitelist = PROBE_DISCOVERABLE_FIELDS.get(category, set())
        return {k: v for k, v in snapshot.items() if k in whitelist}

    def _merge_fields(self, db_data: dict, yaml_data: dict, category: str) -> dict:
        """Layer B — DB wins per-field, yaml fills gaps. Manual override fields
        (NOT in whitelist) come from yaml only (probe never writes them).
        """
        merged = {}
        # Start with yaml (manual override fields stay intact)
        if yaml_data:
            merged.update(yaml_data)
        # Overlay DB values for whitelisted fields (DB wins)
        if db_data:
            merged.update(db_data)
        return merged

    # ───────────────────────────────────────────────────────────────────────
    #  Layer 3 — yaml fallback reader
    # ───────────────────────────────────────────────────────────────────────

    def _read_yaml_category(self, project: str, category: str) -> dict:
        """Read flow.yaml.semantic_snapshot.{category} as fallback (Layer 3)."""
        if not _HAS_YAML:
            return {}
        try:
            from pathlib import Path
            yaml_path = (Path(__file__).resolve().parents[2]
                         / "config" / "scan_profiles" / f"{project}.yaml")
            if not yaml_path.exists():
                # Try gen.yaml (probe-written)
                gen_path = (Path(__file__).resolve().parents[2]
                            / "config" / "scan_profiles" / f"{project}.gen.yaml")
                if not gen_path.exists():
                    return {}
                yaml_path = gen_path
            with open(yaml_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            snapshot = data.get("semantic_snapshot", {}) or {}
            return snapshot.get(category, {}) or {}
        except Exception:
            return {}


# ═══════════════════════════════════════════════════════════════════════════
#  Module-level convenience function (used by config_loader.get_semantic_snapshot)
# ═══════════════════════════════════════════════════════════════════════════
def get_semantic_snapshot(project: str, page_key: Optional[str] = None,
                         category: Optional[str] = None) -> dict:
    """Convenience entry point — delegates to SemanticMemory singleton."""
    return SemanticMemory().get(project, page_key, category)


def invalidate(project: str, page_key: Optional[str] = None) -> None:
    """Force refresh — drop cache entries for (project, page_key) or entire project."""
    SemanticMemory().invalidate(project, page_key)


def stats() -> dict:
    """Return cache statistics."""
    return SemanticMemory().stats()
