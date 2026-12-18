"""Ontology LLM filler — spec `ontology-llm-augmentation-and-scale` Phase 1.

SubTask 1.1 + SubTask 1.2. LLM infers ontology data from frontend source
code AST, route config, and component tree:
  1. entity_properties (name / dom_label / dom_selector_hint) from `<Form.Item>`
     occurrences scanned across the FE source tree.   [SubTask 1.1]
  2. scenarios (target_url + navigation_preconditions) from `routes.config.tsx`.
     [SubTask 1.1]
  3. runtime_states (name / detect / affects) from component-tree state hooks
     (useState / useRecoilState), conditional rendering (`{cond && <Comp>}`),
     and loading flags (isLoading / `<Spin>` / `<Skeleton>`).  [SubTask 1.2]
  4. navigation_preconditions detect expressions inferred from the component
     tree (e.g. antd icon imports `AppstoreAddOutlined` → `.anticon-appstore-add`
     for the ProjectSelector readiness signal).  [SubTask 1.2]

Per spec §4 "横切原则" (cross-cutting fallback principle):
  - Rules are primary; LLM is a plugin. Every LLM feature MUST fall back to
    rule-based mode when the LLM API key is missing (the spec names this
    ``OPENAI_API_KEY``; the harness' canonical client reads
    ``AZURE_OPENAI_API_KEY`` + ``AZURE_OPENAI_ENDPOINT`` — see
    ``AzureOpenAIClient.is_configured()``).
  - LLM call failures MUST NOT block the pipeline: log WARNING + fall back
    to rules (spec §4 Principle 6).
  - Proposals are written to ``ontology_updates_pending.yaml`` — they are
    NEVER merged into ``ontology.yaml`` directly (human review gate).
  - LLM-inferred entries are marked ``llm_inferred: true`` to distinguish
    them from manual fills; rule-based fallback entries are marked
    ``llm_inferred: false``.

The module reuses the existing ``AzureOpenAIClient`` and the process-wide
``RateLimiter`` singleton — it does NOT create new LLM client / rate limiter
implementations. The client already enforces the 60s timeout + 1 retry per
spec §4 Principle 6; the rate limiter enforces the RPM quota.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._00_common.llm_rate_limiter import (
    RateLimitExceeded,
    get_rate_limiter,
)

logger = logging.getLogger(__name__)


# ── Exceptions ────────────────────────────────────────────────────────────


class LLMConfigError(RuntimeError):
    """Raised when an LLM feature is invoked but no LLM API key is configured.

    Per spec 横切原则: callers MUST catch this and fall back to rule-based
    mode rather than propagating the failure. The public API in this module
    swallows it internally and returns rule-based proposals.
    """


# ── Rule 1: entity_properties from <Form.Item> scans (rule-based) ──────────
#
# Scans .tsx/.jsx files for ``<Form.Item label="X" name="y">`` occurrences.
# This is the rule-based fallback that ALSO feeds the LLM prompt as context.
# Mirrors the fe_probe DOM-truth alignment concept from ontology_schema B3.

# Match a full <Form.Item ...> opening tag (self-closed or paired). Captures
# the attribute blob so label/name can be extracted regardless of order.
_FORM_ITEM_OPEN_RE = re.compile(
    r"<Form\.Item\b([^>]*)/?>",
    re.MULTILINE | re.DOTALL,
)
_ATTR_RE = {
    "label": re.compile(r"""label\s*=\s*["']([^"']+)["']"""),
    "name": re.compile(r"""name\s*=\s*["']([A-Za-z_][\w]*)["']"""),
}
# Skip commented-out Form.Item lines — the codebase has many
# `{/* <Form.Item label="Priority" ...> */}` legacy blocks.
_JSX_COMMENT_RE = re.compile(r"\{\s*/\*")


def _derive_entity_hint(prop_name: str, src_file: Path) -> str:
    """Best-effort entity hint for a property.

    Heuristic: strip a trailing ``Id``/``ID`` from the property name and
    capitalize (``testCaseId`` → ``TestCase``). When the property name does
    not end in Id, fall back to the page directory name (the parent of the
    file's ``pages/<X>`` segment).
    """
    stripped = re.sub(r"[Ii]d$", "", prop_name)
    if stripped and stripped != prop_name:
        return stripped[0].upper() + stripped[1:]
    # Fall back to the pages/<segment> directory when present.
    parts = src_file.parts
    if "pages" in parts:
        idx = parts.index("pages")
        if idx + 1 < len(parts):
            seg = parts[idx + 1]
            return seg[0].upper() + seg[1:] if seg else ""
    return ""


def _extract_form_items(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Rule-based: extract Form.Item labels + names from FE source.

    Args:
        fe_source_dir: frontend source root (e.g., ../Web/src).

    Returns:
        List of dicts with keys: entity, name, dom_label,
        dom_selector_hint, source_file, line_no. Empty when FE source
        not found.
    """
    if not fe_source_dir.exists():
        logger.debug("[llm_filler] FE source dir not found: %s", fe_source_dir)
        return []

    items: List[Dict[str, Any]] = []
    for ext in ("*.tsx", "*.jsx"):
        for src_file in fe_source_dir.rglob(ext):
            if "node_modules" in src_file.parts:
                continue
            if src_file.name.endswith((".test.tsx", ".spec.tsx")):
                continue
            try:
                text = src_file.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in _FORM_ITEM_OPEN_RE.finditer(text):
                attr_blob = m.group(1)
                # Skip commented-out Form.Item blocks.
                # Look backwards a few chars for a {/* opener on the same line.
                line_start = text.rfind("\n", 0, m.start()) + 1
                line_prefix = text[line_start:m.start()]
                if _JSX_COMMENT_RE.search(line_prefix):
                    continue
                label_m = _ATTR_RE["label"].search(attr_blob)
                name_m = _ATTR_RE["name"].search(attr_blob)
                if not label_m or not name_m:
                    continue
                dom_label = label_m.group(1).strip()
                prop_name = name_m.group(1).strip()
                if not dom_label:
                    continue
                line_no = text.count("\n", 0, m.start()) + 1
                items.append({
                    "entity": _derive_entity_hint(prop_name, src_file),
                    "name": prop_name,
                    "dom_label": dom_label,
                    "dom_selector_hint": f"form item[label='{dom_label}']",
                    "source_file": str(src_file.relative_to(fe_source_dir)),
                    "line_no": line_no,
                })
    return items


# ── Rule 2: routes from routes.config.tsx (rule-based) ─────────────────────
#
# Parses the ``routes.config.tsx`` route table for ``{ path: 'x', element: <Foo/> }``
# entries. Each entry yields a scenario candidate (target_url + page_name).
# This is the rule-based fallback AND the LLM prompt context.

_ROUTE_ENTRY_RE = re.compile(
    r"path:\s*['\"]([^'\"]+)['\"]\s*,\s*\n?\s*element:\s*<(\w+)\s*/?>",
    re.MULTILINE,
)


def _extract_routes(route_config_path: Path) -> List[Dict[str, str]]:
    """Rule-based: parse route entries from routes.config.tsx.

    Args:
        route_config_path: path to routes.config.tsx.

    Returns:
        List of dicts with keys: target_url, page_name. Empty when file
        not found or no routes matched.
    """
    if not route_config_path.exists():
        logger.debug(
            "[llm_filler] route config not found: %s", route_config_path,
        )
        return []

    try:
        text = route_config_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    routes: List[Dict[str, str]] = []
    for m in _ROUTE_ENTRY_RE.finditer(text):
        path = m.group(1).strip()
        page = m.group(2).strip()
        # Normalize path: ensure leading slash for SPA route resolution.
        target_url = path if path.startswith("/") else f"/{path}"
        routes.append({"target_url": target_url, "page_name": page})
    return routes


def _rule_based_precondition(
    target_url: str,
    detect_hint: Optional[str] = None,
) -> Dict[str, Any]:
    """Rule-based navigation_precondition hint for a target_url.

    Heuristic mirroring the existing manual ontology fills: app pages (not
    ``/login``, not the ``*`` catch-all, not parameterised detail routes)
    require the project context to be ready before navigation. The detect
    expression ``.anticon-appstore-add`` matches the ProjectSelector icon
    used throughout the testing_coworker app.

    SubTask 1.2 enhancement: ``detect_hint`` lets the caller pass a
    component-tree-inferred detect expression (e.g. a specific icon class
    scanned from the FE source). When ``None`` (default) the canonical
    ``.anticon-appstore-add`` is used — preserving the legacy behaviour
    expected by existing callers/tests.
    """
    if not target_url or target_url == "*":
        return {}
    if target_url == "/login":
        return {}
    # Detail routes with path params (e.g. /suite/Detail/:id) still need
    # the project context — keep the precondition.
    detect = detect_hint or ".anticon-appstore-add"
    return {
        "type": "project_context_ready",
        "wait_for": "ProjectSelector renders active project (isLoading complete)",
        "timeout_ms": 5000,
        "detect": detect,
    }


def _rule_based_scenarios(
    routes: List[Dict[str, str]],
    detect_hints: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Build rule-based scenario proposals (the LLM-free fallback).

    SubTask 1.2: ``detect_hints`` optionally maps target_url → detect
    expression inferred from the component tree. Missing entries fall back
    to the canonical ``.anticon-appstore-add`` (legacy behaviour).
    """
    hints = detect_hints or {}
    out: List[Dict[str, Any]] = []
    for r in routes:
        # Look up by target_url first, then by page_name (the route's
        # ``element: <PageName />`` value, which matches the FE page dir
        # name in most cases). This lets component-tree detect hints
        # keyed by page flow through to the precondition builder.
        hint = hints.get(r["target_url"]) or hints.get(r["page_name"])
        pre = _rule_based_precondition(r["target_url"], hint)
        out.append({
            "target_url": r["target_url"],
            "page_name": r["page_name"],
            "navigation_preconditions": [pre] if pre else [],
        })
    return out


# ── Rule 3: runtime_states from component tree (rule-based) ───────────────
#
# SubTask 1.2. Scans .tsx/.jsx files for useState/useRecoilState hooks,
# conditional rendering ({cond && <Comp>}, {cond ? <A> : <B>}), and
# loading flags (isLoading, loading={...}, <Spin/>, <Skeleton/>). Each
# signal yields a runtime_state candidate describing a UI state that
# affects/preconditions operations (spec §2.3 B5 — RuntimeState dimension).
# This is the rule-based fallback AND the LLM prompt context. Mirrors the
# ontology_schema.RuntimeState {name, detect, affects} schema so proposals
# can be reviewed in ontology_updates_pending.yaml then merged.

# const [varName, setVarName] = useState(...)  |  useRecoilState(...)
_STATE_HOOK_RE = re.compile(
    r"\bconst\s*\[\s*(\w+)\s*,\s*\w+\s*\]\s*=\s*"
    r"(?:useState|useRecoilState)\b",
)
# {condition && <Component   (JSX short-circuit render)
_COND_RENDER_RE = re.compile(r"\{\s*([A-Za-z_][\w.]*)\s*&&\s*<")
# {condition ? <Component   (JSX ternary render)
_COND_TERNARY_RE = re.compile(r"\{\s*([A-Za-z_][\w.]*)\s*\?\s*<")
# Loading-state signals: isLoading identifier, loading={...} prop, Spin/Skeleton.
_LOADING_FLAG_RE = re.compile(r"\bisLoading\b")
_LOADING_PROP_RE = re.compile(r"\bloading\s*=\s*\{")
_SPIN_RE = re.compile(r"<Spin\b")
_SKELETON_RE = re.compile(r"<Skeleton\b")

# State name → (detect expression, affected operations). Mirrors the manual
# ontology fills + ontology_manager.infer_runtime_states table/modal mapping.
_STATE_DETECT_AFFECTS: Dict[str, tuple] = {
    "modal_open": (".ant-modal-content", ["modal_submit", "modal_cancel"]),
    "drawer_open": (".ant-drawer-content", ["drawer_submit", "drawer_cancel"]),
    "table_has_data": ("table tbody tr", ["delete_row", "edit_row", "row_select"]),
    "data_loaded": ("table tbody tr", ["refresh", "row_select"]),
    "item_selected": ("", ["edit", "delete"]),
    "project_selected": (".anticon-appstore-add", ["navigate_to_detail"]),
}


def _derive_state_name(signal: str) -> str:
    """Derive a runtime_state name from a state hook / condition / loading flag.

    Heuristic: inspect the signal text for modal/drawer/loading/selected/visible
    keywords and map to a canonical ``RuntimeState.name``. Falls back to a
    snake_cased form of the signal so unknown states still get a stable key.
    """
    s = signal.lower()
    if "modal" in s or "dialog" in s:
        return "modal_open"
    if "drawer" in s:
        return "drawer_open"
    if "project" in s and ("select" in s or "chosen" in s):
        return "project_selected"
    if "loading" in s or "pending" in s or "fetching" in s:
        return "data_loaded"
    if "selected" in s or "selectedproject" in s:
        return "item_selected"
    if "visible" in s or "open" in s or "show" in s:
        return "modal_open"
    if "table" in s or "list" in s:
        return "table_has_data"
    # Fallback: snake_case the raw signal.
    cleaned = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return cleaned or "unknown_state"


def _page_hint_from_path(src_file: Path, fe_root: Path) -> str:
    """Best-effort page name for a source file (mirrors _derive_entity_hint).

    Uses the pages/<segment> directory when present; otherwise the file
    stem. Empty when the file is outside a ``pages`` subtree.
    """
    try:
        rel = src_file.relative_to(fe_root)
    except ValueError:
        return ""
    parts = rel.parts
    if "pages" in parts:
        idx = parts.index("pages")
        if idx + 1 < len(parts):
            seg = parts[idx + 1]
            return seg
    return src_file.stem


def _iter_fe_source_files(fe_source_dir: Path, exts=("*/*.tsx", "*.tsx", "*.jsx")):
    """Yield (path, text) for each non-test FE source file.

    Shared by the runtime_states + page-ready-selector extractors. Skips
    node_modules and *.test/*.spec files (mirrors _extract_form_items).
    """
    if not fe_source_dir.exists():
        return
    seen = set()
    for ext in exts:
        for src_file in fe_source_dir.rglob(ext):
            if "node_modules" in src_file.parts:
                continue
            if src_file.name.endswith((".test.tsx", ".spec.tsx",
                                       ".test.jsx", ".spec.jsx")):
                continue
            if src_file in seen:
                continue
            seen.add(src_file)
            try:
                text = src_file.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            yield src_file, text


def _extract_state_hooks(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Rule-based: extract useState/useRecoilState variable names from FE source.

    Returns a list of evidence dicts with keys: variable, page,
    source_file, line_no. Empty when FE source not found. This is the
    rule-based fallback AND the LLM prompt context.
    """
    out: List[Dict[str, Any]] = []
    for src_file, text in _iter_fe_source_files(fe_source_dir):
        for m in _STATE_HOOK_RE.finditer(text):
            var = m.group(1)
            line_no = text.count("\n", 0, m.start()) + 1
            out.append({
                "variable": var,
                "page": _page_hint_from_path(src_file, fe_source_dir),
                "source_file": str(src_file.relative_to(fe_source_dir)),
                "line_no": line_no,
            })
    return out


def _extract_conditional_renders(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Rule-based: extract ``{cond && <Comp>}`` / ``{cond ? <Comp>}`` conditions.

    Returns a list of evidence dicts with keys: condition, kind
    (``&&`` or ``ternary``), page, source_file, line_no. Empty when FE
    source not found.
    """
    out: List[Dict[str, Any]] = []
    for src_file, text in _iter_fe_source_files(fe_source_dir):
        page = _page_hint_from_path(src_file, fe_source_dir)
        rel = str(src_file.relative_to(fe_source_dir))
        for m in _COND_RENDER_RE.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            out.append({
                "condition": m.group(1), "kind": "&&",
                "page": page, "source_file": rel, "line_no": line_no,
            })
        for m in _COND_TERNARY_RE.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            out.append({
                "condition": m.group(1), "kind": "ternary",
                "page": page, "source_file": rel, "line_no": line_no,
            })
    return out


def _extract_loading_states(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Rule-based: extract loading-state signals (isLoading / Spin / Skeleton).

    Returns a list of evidence dicts with keys: signal, page,
    source_file, line_no. Empty when FE source not found.
    """
    out: List[Dict[str, Any]] = []
    for src_file, text in _iter_fe_source_files(fe_source_dir):
        page = _page_hint_from_path(src_file, fe_source_dir)
        rel = str(src_file.relative_to(fe_source_dir))
        for pat, label in (
            (_LOADING_FLAG_RE, "isLoading"),
            (_LOADING_PROP_RE, "loading={...}"),
            (_SPIN_RE, "<Spin>"),
            (_SKELETON_RE, "<Skeleton>"),
        ):
            for m in pat.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                out.append({
                    "signal": label, "page": page,
                    "source_file": rel, "line_no": line_no,
                })
    return out


def _rule_based_runtime_states(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Build rule-based runtime_states proposals (the LLM-free fallback).

    Combines state hooks + conditional renders + loading signals into a
    flat list of RuntimeState-compatible proposals. Each entry has keys:
    page, name, detect, affects, source_file, line_no. De-duplicated by
    (page, name) so the same state inferred from multiple signals collapses
    to one proposal. Empty when FE source not found.
    """
    if not fe_source_dir.exists():
        return []

    # Collect (page, signal, source_file, line_no) tuples from each signal.
    signals: List[tuple] = []
    for ev in _extract_state_hooks(fe_source_dir):
        signals.append((ev["page"], ev["variable"], ev["source_file"], ev["line_no"]))
    for ev in _extract_conditional_renders(fe_source_dir):
        # Strip dotted access (foo.bar → foo) for name derivation.
        cond = ev["condition"].split(".")[0]
        signals.append((ev["page"], cond, ev["source_file"], ev["line_no"]))
    for ev in _extract_loading_states(fe_source_dir):
        signals.append((ev["page"], ev["signal"], ev["source_file"], ev["line_no"]))

    out: List[Dict[str, Any]] = []
    seen: set = set()
    for page, signal, source_file, line_no in signals:
        state_name = _derive_state_name(signal)
        # Coarse filter: skip noise states that don't gate any action.
        if state_name not in _STATE_DETECT_AFFECTS and state_name in (
            "unknown_state", "",
        ):
            continue
        detect, affects = _STATE_DETECT_AFFECTS.get(
            state_name, ("", []),
        )
        # Skip states with no detect AND no affects (no signal for the
        # executor nor the action set) — keeps proposals actionable.
        if not detect and not affects:
            continue
        key = (page or source_file, state_name)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "page": page,
            "name": state_name,
            "detect": detect,
            "affects": list(affects),
            "source_file": source_file,
            "line_no": line_no,
        })
    return out


# ── Rule 4: page-ready selectors from component tree (rule-based) ──────────
#
# SubTask 1.2. Scans FE source for antd icon component usages
# (``<AppstoreAddOutlined />``) and converts them to ``.anticon-<kebab>``
# detect expressions. The ProjectSelector's ``AppstoreAddOutlined`` icon
# renders as ``<span class="anticon anticon-appstore-add">`` — this is the
# page-ready signal the executor's _navigate_menu waits for. This extractor
# also doubles as LLM evidence for navigation_preconditions inference.

_ICON_USAGE_RE = re.compile(
    r"<(Appstore(?:Add)?Outlined|[A-Z]\w*Outlined|[A-Z]\w*Filled|[A-Z]\w*TwoTone)\b",
)
# ProjectSelector component usage — the canonical page-ready signal.
_PROJECT_SELECTOR_RE = re.compile(r"<ProjectSelector\b", re.MULTILINE)


def _camel_to_kebab(name: str) -> str:
    """Convert CamelCase to kebab-case (AppstoreAdd → appstore-add)."""
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1-\2", name)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1-\2", s)
    return s.lower()


def _icon_to_detect_expr(icon_name: str) -> str:
    """Convert an antd icon component name to a ``.anticon-<kebab> selector.

    ``AppstoreAddOutlined`` → ``.anticon-appstore-add``.
    ``SettingOutlined`` → ``.anticon-setting``. Suffixes Outlined/Filled/
    TwoTone are stripped before kebab-casing (matches antd's rendered class).
    """
    stripped = re.sub(r"(Outlined|Filled|TwoTone)$", "", icon_name)
    return f".anticon-{_camel_to_kebab(stripped)}"


def _extract_page_ready_selectors(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Rule-based: extract page-ready detect expressions from FE source.

    Returns a list of evidence dicts with keys: detect, source (icon name
    or ``ProjectSelector``), source_file, line_no. The canonical signal
    for app pages is the ProjectSelector component (renders
    ``AppstoreAddOutlined`` → ``.anticon-appstore-add``). Empty when FE
    source not found.
    """
    out: List[Dict[str, Any]] = []
    for src_file, text in _iter_fe_source_files(fe_source_dir):
        rel = str(src_file.relative_to(fe_source_dir))
        # ProjectSelector usage → canonical appstore-add signal.
        for m in _PROJECT_SELECTOR_RE.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            out.append({
                "detect": ".anticon-appstore-add",
                "source": "ProjectSelector",
                "source_file": rel, "line_no": line_no,
            })
        # Generic antd icon usages → candidate detect expressions.
        for m in _ICON_USAGE_RE.finditer(text):
            icon = m.group(1)
            line_no = text.count("\n", 0, m.start()) + 1
            out.append({
                "detect": _icon_to_detect_expr(icon),
                "source": icon,
                "source_file": rel, "line_no": line_no,
            })
    return out


def _infer_detect_hints(fe_source_dir: Path) -> Dict[str, str]:
    """Map page hint → best detect expression from the component tree.

    Used by ``infer_scenarios`` / ``infer_navigation_preconditions`` to
    pass component-tree-inferred detect expressions to the rule-based
    precondition builder. Falls back to ``.anticon-appstore-add`` when no
    stronger signal is found (legacy behaviour).
    """
    if not fe_source_dir.exists():
        return {}
    hints: Dict[str, str] = {}
    # Prefer the canonical ProjectSelector signal when present anywhere —
    # it gates all app pages (project context propagation).
    selectors = _extract_page_ready_selectors(fe_source_dir)
    has_appstore = any(s["detect"] == ".anticon-appstore-add" for s in selectors)
    if has_appstore:
        # Apply to every page dir seen with a selector; absent pages keep
        # the legacy default via _rule_based_precondition's own fallback.
        for s in selectors:
            page = _page_hint_from_path(
                fe_source_dir / s["source_file"], fe_source_dir,
            )
            hints.setdefault(page or "*", s["detect"])
    return hints


# ── Rule 5: action_preconditions from disabled buttons (rule-based) ──────
#
# SubTask 3.3. Scans .tsx/.jsx files for disabled button patterns
# (<Button disabled>Delete</Button>, <button aria-disabled="true">Save</button>,
# <Button className="ant-btn-disabled">...</Button>) and infers an
# ActionPrecondition per disabled action. The action name is derived from
# the button text or aria-label (delete/save/edit/export/cancel/submit). The
# precondition runtime_state is inferred from context:
#   - delete/edit inside a table row context → item_selected
#   - save/cancel inside a modal context → modal_open
#   - submit inside a form context → form_valid
# This is the rule-based fallback AND the LLM prompt context. Mirrors the
# ontology_schema.ActionPrecondition {action, preconditions, selector_hint,
# llm_inferred} schema so proposals can be reviewed in
# ontology_updates_pending.yaml then merged.

# Match a <Button>...</Button> or <button>...</button> opening + content +
# close. Captures: group(1) = tag (Button|button), group(2) = attributes
# blob, group(3) = inner content (may include nested tags). Tolerates
# multiline tags. Used to scan for disabled buttons and extract their
# action label.
_BUTTON_BLOCK_RE = re.compile(
    r"<([Bb]utton)\b([^>]*?)>(.*?)</\1\s*>",
    re.DOTALL,
)
# Disabled-indicator pattern inside a button attribute blob. Matches the
# literal `disabled` attribute (HTML/JSX), `aria-disabled="true"`, and the
# antd disabled class `ant-btn-disabled`. Case-insensitive to catch HTML
# `Disabled` and JSX `aria-disabled="true"`.
_DISABLED_INDICATOR_RE = re.compile(r"disabled", re.IGNORECASE)
_ARIA_LABEL_ATTR_RE = re.compile(
    r"""aria-label\s*=\s*["']([^"']+)["']"""
)
# Strip JSX/HTML tags from a string, leaving only text. Used to extract
# the action label from a button's inner content (which may contain
# nested <Icon> / <span> children).
_TAG_STRIP_RE = re.compile(r"<[^>]+>")

# Action name → canonical preconditions (rule-based fallback). Mirrors the
# testing_coworker.ontology.yaml baseline (delete→item_selected,
# save→modal_open, export→table_has_data) + extends with the common CRUD
# actions the LLM would otherwise infer (edit/remove/cancel/submit).
_ACTION_DEFAULT_PRECONDITIONS: Dict[str, List[str]] = {
    "delete": ["item_selected"],
    "remove": ["item_selected"],
    "edit": ["item_selected"],
    "save": ["modal_open"],
    "cancel": ["modal_open"],
    "submit": ["form_valid"],
    "export": ["table_has_data"],
}

# Action name → canonical selector_hint (CSS for the action button). Mirrors
# the testing_coworker.ontology.yaml action_preconditions baseline so the
# rule-based fallback proposals match the hand-authored shape.
_ACTION_DEFAULT_SELECTORS: Dict[str, str] = {
    "delete": "button[aria-label='Delete'], button:has(.anticon-delete)",
    "remove": "button[aria-label='Remove'], button:has(.anticon-delete)",
    "edit": "button[aria-label='Edit'], button:has(.anticon-edit)",
    "save": "button[type='submit'], button:has(.anticon-check)",
    "cancel": "button:has(.anticon-close)",
    "submit": "button[type='submit']",
    "export": "button[aria-label='Export'], button:has(.anticon-export)",
}

# Context signals — used by the context-aware precondition inference when the
# rule-based action map is silent (e.g., a non-canonical action label).
_TABLE_CONTEXT_RE = re.compile(
    r"<Table\b|rowSelection|selectedRowKeys|<tr\b",
)
_MODAL_CONTEXT_RE = re.compile(
    r"<Modal\b|isModalVisible|visible\s*=\s*\{true\}",
)
_FORM_CONTEXT_RE = re.compile(
    r"<Form\b|required\s*:\s*true|rules\s*=\s*\{\[\s*\{\s*required",
)

# Context window size (chars before the button) for inferring the gating
# container. Antd components typically wrap buttons in a <Modal> / <Form> /
# <Table> parent; scanning 2000 chars before the match captures the wrapping
# context without false-matching an unrelated sibling container.
_CONTEXT_WINDOW = 2000


def _strip_tags(s: str) -> str:
    """Strip JSX/HTML tags from s, leaving only text content."""
    return _TAG_STRIP_RE.sub("", s).strip()


def _derive_action_name(text: str, aria_label: str) -> str:
    """Derive a canonical action name (lowercase) from button text/aria-label.

    Scans the combined text for known action keywords (delete/save/edit/
    export/cancel/submit/remove). Returns the first match in priority order
    (delete > remove > edit > save > cancel > submit > export). Empty string
    when no known action keyword is found.
    """
    haystack = f"{aria_label} {text}".lower()
    # Priority order: most specific action keywords first.
    for kw in ("delete", "remove", "edit", "save", "cancel", "submit", "export"):
        if kw in haystack:
            return kw
    return ""


def _extract_disabled_buttons(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Rule-based: extract disabled-button evidence from FE source.

    Returns a list of evidence dicts with keys: action_text, aria_label,
    action_name, page, source_file, line_no, in_table, in_modal, in_form.
    Empty when FE source not found. This is the rule-based fallback AND
    the LLM prompt context.
    """
    out: List[Dict[str, Any]] = []
    for src_file, text in _iter_fe_source_files(fe_source_dir):
        rel = str(src_file.relative_to(fe_source_dir))
        page = _page_hint_from_path(src_file, fe_source_dir)
        for m in _BUTTON_BLOCK_RE.finditer(text):
            attrs = m.group(2)
            if not _DISABLED_INDICATOR_RE.search(attrs):
                continue
            inner = _strip_tags(m.group(3))
            aria_m = _ARIA_LABEL_ATTR_RE.search(attrs)
            aria_label = aria_m.group(1).strip() if aria_m else ""
            action_name = _derive_action_name(inner, aria_label)
            if not action_name:
                continue
            # Context flags — used by the LLM prompt as evidence and by the
            # rule-based fallback when the action is non-canonical.
            window_start = max(0, m.start() - _CONTEXT_WINDOW)
            window = text[window_start:m.start()]
            line_no = text.count("\n", 0, m.start()) + 1
            out.append({
                "action_text": inner,
                "aria_label": aria_label,
                "action_name": action_name,
                "page": page,
                "source_file": rel,
                "line_no": line_no,
                "in_table": bool(_TABLE_CONTEXT_RE.search(window)),
                "in_modal": bool(_MODAL_CONTEXT_RE.search(window)),
                "in_form": bool(_FORM_CONTEXT_RE.search(window)),
            })
    return out


def _rule_based_action_preconditions(fe_source_dir: Path) -> List[Dict[str, Any]]:
    """Build rule-based action_preconditions proposals (the LLM-free fallback).

    Combines the disabled-button evidence with the canonical action→precondition
    map into a flat list of ActionPrecondition-compatible proposals. Each entry
    has keys: action, preconditions, selector_hint, source_file, line_no,
    llm_inferred=False. De-duplicated by action name so multiple disabled Delete
    buttons collapse to one proposal. Empty when FE source not found.
    """
    if not fe_source_dir.exists():
        return []
    evidence = _extract_disabled_buttons(fe_source_dir)
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for ev in evidence:
        action = ev["action_name"]
        if action in seen:
            continue
        seen.add(action)
        preconditions = _ACTION_DEFAULT_PRECONDITIONS.get(action, [])
        if not preconditions:
            # Unknown action — derive from context flags.
            if ev["in_table"]:
                preconditions = ["item_selected"]
            elif ev["in_modal"]:
                preconditions = ["modal_open"]
            elif ev["in_form"]:
                preconditions = ["form_valid"]
        selector = _ACTION_DEFAULT_SELECTORS.get(action, "")
        out.append({
            "action": action,
            "preconditions": list(preconditions),
            "selector_hint": selector,
            "source_file": ev.get("source_file", ""),
            "line_no": ev.get("line_no", 0),
            "llm_inferred": False,
        })
    return out


# ── LLM prompt builders ────────────────────────────────────────────────────


def _build_entity_properties_prompt(
    form_items: List[Dict[str, Any]],
    entity_names: Optional[List[str]] = None,
) -> str:
    """Build the LLM prompt for entity_properties inference.

    The prompt embeds the rule-based Form.Item scan as evidence and asks the
    LLM to consolidate it into entity_properties (resolving which entity each
    property belongs to and normalising the selector hint).
    """
    entities_block = ""
    if entity_names:
        entities_block = (
            "Known entities (from ontology.yaml): "
            + ", ".join(entity_names) + "\n\n"
        )
    evidence = json.dumps(form_items, ensure_ascii=False, indent=2)
    return (
        "You are an ontology engineer. From the frontend Form.Item evidence "
        "below, infer entity_properties. Return a JSON ARRAY where each "
        "element has keys: entity, name, dom_label, dom_selector_hint.\n"
        "- entity: the business entity this property belongs to (use a known "
        "entity when the property name matches; otherwise derive from the "
        "property name by stripping a trailing 'Id' and capitalising).\n"
        "- name: the stable property key (the Form.Item name attribute).\n"
        "- dom_label: the DOM-rendered label text.\n"
        "- dom_selector_hint: a Playwright selector, e.g. "
        "\"form item[label='<dom_label>']\".\n"
        "Return ONLY the JSON array — no prose, no code fences.\n\n"
        f"{entities_block}"
        f"Form.Item evidence:\n{evidence}"
    )


def _build_scenarios_prompt(
    routes: List[Dict[str, str]],
) -> str:
    """Build the LLM prompt for scenarios inference.

    The prompt embeds the route table and asks the LLM to infer, per route,
    a navigation_preconditions list. The LLM may decide a route needs no
    precondition (e.g. a documentation page) — in that case return an empty
    navigation_preconditions array for it.
    """
    evidence = json.dumps(routes, ensure_ascii=False, indent=2)
    return (
        "You are an ontology engineer for a Single Page Application. For "
        "each route below, infer navigation_preconditions (readiness checks "
        "the executor must satisfy BEFORE page.goto). Return a JSON ARRAY "
        "where each element has keys: target_url, page_name, "
        "navigation_preconditions.\n"
        "- navigation_preconditions: array of {type, wait_for, timeout_ms, "
        "detect}. Use type='project_context_ready' with detect="
        "'.anticon-appstore-add' for app pages that need the project context "
        "propagated; use an empty array for pages that need no precondition "
        "(e.g. /login, documentation pages).\n"
        "Return ONLY the JSON array — no prose, no code fences.\n\n"
        f"Routes:\n{evidence}"
    )


def _build_runtime_states_prompt(
    state_evidence: List[Dict[str, Any]],
    entity_names: Optional[List[str]] = None,
) -> str:
    """Build the LLM prompt for runtime_states inference (SubTask 1.2).

    The prompt embeds the rule-based state-hook + conditional-render +
    loading-signal evidence and asks the LLM to consolidate it into
    runtime_states (name / detect / affects), grouping by page.
    """
    entities_block = ""
    if entity_names:
        entities_block = (
            "Known entities (from ontology.yaml): "
            + ", ".join(entity_names) + "\n\n"
        )
    evidence = json.dumps(state_evidence, ensure_ascii=False, indent=2)
    return (
        "You are an ontology engineer. From the component-tree evidence "
        "below (state hooks, conditional renders, loading flags), infer "
        "runtime_states — UI states that gate or are preconditions for "
        "operations. Return a JSON ARRAY where each element has keys: "
        "page, name, detect, affects.\n"
        "- page: the page this state belongs to (use the evidence page or "
        "derive from the source_file path).\n"
        "- name: a canonical state name (e.g. 'modal_open', "
        "'table_has_data', 'data_loaded', 'project_selected', "
        "'drawer_open').\n"
        "- detect: a Playwright DOM selector that confirms the state is "
        "met (e.g. '.ant-modal-content' for modal_open, 'table tbody tr' "
        "for table_has_data, '.anticon-appstore-add' for project_selected).\n"
        "- affects: array of operation names gated by this state (e.g. "
        "['modal_submit','modal_cancel'], ['delete_row','edit_row']).\n"
        "De-duplicate by (page, name). Return ONLY the JSON array — no "
        "prose, no code fences.\n\n"
        f"{entities_block}"
        f"Component-tree evidence:\n{evidence}"
    )


def _build_navigation_preconditions_prompt(
    routes: List[Dict[str, str]],
    detect_evidence: List[Dict[str, Any]],
) -> str:
    """Build the LLM prompt for navigation_preconditions detect inference.

    SubTask 1.2. The prompt embeds the route table AND the component-tree
    page-ready selector evidence, asking the LLM to infer a per-route
    detect expression grounded in the actual rendered DOM (not just the
    canonical ``.anticon-appstore-add`` default).
    """
    routes_ev = json.dumps(routes, ensure_ascii=False, indent=2)
    detect_ev = json.dumps(detect_evidence, ensure_ascii=False, indent=2)
    return (
        "You are an ontology engineer for a Single Page Application. For "
        "each route below, infer navigation_preconditions with a detect "
        "expression grounded in the component-tree evidence. Return a "
        "JSON ARRAY where each element has keys: target_url, page_name, "
        "navigation_preconditions.\n"
        "- navigation_preconditions: array of {type, wait_for, "
        "timeout_ms, detect}. Use type='project_context_ready'. The "
        "detect value MUST be a Playwright selector observed in the "
        "component-tree evidence (e.g. '.anticon-appstore-add' from the "
        "ProjectSelector's AppstoreAddOutlined icon). Use an empty array "
        "for pages that need no precondition (e.g. /login).\n"
        "Return ONLY the JSON array — no prose, no code fences.\n\n"
        f"Routes:\n{routes_ev}\n\n"
        f"Component-tree detect evidence:\n{detect_ev}"
    )


def _build_action_preconditions_prompt(
    button_evidence: List[Dict[str, Any]],
    runtime_state_names: Optional[List[str]] = None,
) -> str:
    """Build the LLM prompt for action_preconditions inference (SubTask 3.3).

    The prompt embeds the rule-based disabled-button evidence and asks the
    LLM to consolidate it into action_preconditions (action / preconditions /
    selector_hint). The LLM may use context flags (in_table/in_modal/in_form)
    to map non-canonical actions to runtime_state preconditions.
    """
    states_block = ""
    if runtime_state_names:
        states_block = (
            "Known runtime_states (from ontology.yaml): "
            + ", ".join(runtime_state_names) + "\n\n"
        )
    evidence = json.dumps(button_evidence, ensure_ascii=False, indent=2)
    return (
        "You are an ontology engineer. From the disabled-button evidence "
        "below (button text, aria-label, surrounding context flags), infer "
        "action_preconditions — operation-level preconditions naming the "
        "runtime_states that must hold before a button click is allowed. "
        "Return a JSON ARRAY where each element has keys: action, "
        "preconditions, selector_hint.\n"
        "- action: the operation name in lowercase (e.g. 'delete', 'save', "
        "'edit', 'export', 'cancel', 'submit').\n"
        "- preconditions: array of runtime_state names that must be true "
        "before the action (e.g. ['item_selected'] for a Delete button in a "
        "table; ['modal_open'] for a Save button inside a Modal; "
        "['form_valid'] for a Submit button inside a Form with required "
        "fields). Use names from the known runtime_states list when given.\n"
        "- selector_hint: a Playwright CSS selector for the action button "
        "(e.g. \"button[aria-label='Delete']\", \"button[type='submit']\", "
        "\"button:has(.anticon-delete)\").\n"
        "De-duplicate by action. Return ONLY the JSON array — no prose, no "
        "code fences.\n\n"
        f"{states_block}"
        f"Disabled-button evidence:\n{evidence}"
    )


# ── LLM call wrapper (rate-limited, never raises) ──────────────────────────


def _call_llm(
    llm_client: AzureOpenAIClient,
    rate_limiter: Optional[Any],
    prompt: str,
    context: str,
) -> str:
    """Call the LLM with rate limiting. NEVER raises — returns "" on failure.

    Per spec §4 Principle 6: AI failure never breaks the pipeline. This
    wrapper catches ``RateLimitExceeded`` and any other exception, logs a
    WARNING, and returns an empty string so callers can fall back to rules.
    """
    if rate_limiter is not None:
        try:
            rate_limiter.acquire_sync()
        except RateLimitExceeded as exc:
            logger.warning(
                "[llm_filler] rate limit exceeded — skipping LLM call "
                "(context=%s): %s", context, exc,
            )
            return ""
    try:
        return llm_client(prompt, context=context)
    except Exception as exc:  # defensive — AzureOpenAIClient already swallows
        logger.warning(
            "[llm_filler] LLM call failed (context=%s): %s", context, exc,
        )
        return ""


def _parse_llm_json_array(response: str, context: str) -> List[Dict[str, Any]]:
    """Parse an LLM response as a JSON array of dicts.

    Tolerates surrounding prose / code fences by extracting the first
    ``[`` ... ``]`` block. Returns [] on any parse failure (logged WARNING).
    """
    if not response:
        return []
    text = response.strip()
    # Strip ```json ... ``` fences if present.
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        # Fall back to the first [...] span.
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end != -1 and end > start:
            text = text[start:end + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [p for p in parsed if isinstance(p, dict)]
        return []
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning(
            "[llm_filler] failed to parse LLM JSON array (context=%s): %s",
            context, exc,
        )
        return []


def _ensure_llm_configured(llm_client: Optional[AzureOpenAIClient]) -> AzureOpenAIClient:
    """Return a configured LLM client or raise LLMConfigError.

    Per spec 横切原则: when no API key is set, raise so the caller can fall
    back to rule-based proposals. ``AzureOpenAIClient.is_configured()`` is
    the source of truth (reads AZURE_OPENAI_* env vars).
    """
    client = llm_client if llm_client is not None else AzureOpenAIClient()
    if not client.is_configured():
        raise LLMConfigError(
            "LLM not configured — set AZURE_OPENAI_ENDPOINT + "
            "AZURE_OPENAI_API_KEY (spec 横切原则: OPENAI_API_KEY missing → "
            "rule-based fallback)"
        )
    return client


# ── Public API ────────────────────────────────────────────────────────────


def infer_entity_properties(
    fe_source_dir: Path,
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    entity_names: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Infer entity_properties proposals from FE source AST.

    Rule-based Form.Item scan ALWAYS runs (it is the fallback AND the LLM
    evidence). When the LLM is configured + the call succeeds, LLM output
    replaces the rule-based list (marked ``llm_inferred: true``). On any
    failure (no key, rate limit, parse error) the rule-based list is
    returned marked ``llm_inferred: false``.

    Args:
        fe_source_dir: frontend source root (e.g., ../Web/src).
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).
        entity_names: optional known entity names to anchor LLM inference.

    Returns:
        List of proposal dicts: {entity, name, dom_label,
        dom_selector_hint, source_file?, line_no?, llm_inferred}.
    """
    rule_based = _extract_form_items(fe_source_dir)

    try:
        client = _ensure_llm_configured(llm_client)
    except LLMConfigError as exc:
        logger.warning(
            "[llm_filler] %s — falling back to rule-based entity_properties",
            exc,
        )
        return [_mark(p, False) for p in rule_based]

    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()
    prompt = _build_entity_properties_prompt(rule_based, entity_names)
    response = _call_llm(
        client, rl, prompt,
        context="ontology_llm_filler.entity_properties",
    )
    if not response:
        logger.warning(
            "[llm_filler] LLM entity_properties call returned empty — "
            "falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_based]

    llm_props = _parse_llm_json_array(
        response, context="entity_properties",
    )
    if not llm_props:
        logger.warning(
            "[llm_filler] LLM entity_properties produced no parseable "
            "entries — falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_based]

    return [_normalise_entity_prop(p) for p in llm_props]


def infer_scenarios(
    route_config_path: Path,
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    fe_source_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Infer scenario proposals (target_url + navigation_preconditions).

    Rule-based route parsing ALWAYS runs. When the LLM is configured + the
    call succeeds, LLM output replaces the rule-based list (marked
    ``llm_inferred: true``). On any failure the rule-based list is returned
    marked ``llm_inferred: false``.

    SubTask 1.2: when ``fe_source_dir`` is provided, the rule-based
    fallback enriches ``navigation_preconditions[].detect`` with
    component-tree-inferred selectors (e.g. ``.anticon-appstore-add`` from
    the ProjectSelector). When ``None`` (default) the canonical detect
    expression is used — preserving the legacy behaviour.

    Args:
        route_config_path: path to routes.config.tsx.
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).
        fe_source_dir: optional FE source root for detect inference.

    Returns:
        List of proposal dicts: {target_url, page_name,
        navigation_preconditions: [{type, wait_for, timeout_ms, detect}],
        llm_inferred}.
    """
    routes = _extract_routes(route_config_path)
    detect_hints = _infer_detect_hints(fe_source_dir) if fe_source_dir else {}
    rule_based = _rule_based_scenarios(routes, detect_hints=detect_hints)

    try:
        client = _ensure_llm_configured(llm_client)
    except LLMConfigError as exc:
        logger.warning(
            "[llm_filler] %s — falling back to rule-based scenarios", exc,
        )
        return [_mark(s, False) for s in rule_based]

    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()
    detect_evidence = (
        _extract_page_ready_selectors(fe_source_dir) if fe_source_dir else []
    )
    prompt = _build_navigation_preconditions_prompt(routes, detect_evidence)
    response = _call_llm(
        client, rl, prompt,
        context="ontology_llm_filler.scenarios",
    )
    if not response:
        logger.warning(
            "[llm_filler] LLM scenarios call returned empty — "
            "falling back to rule-based"
        )
        return [_mark(s, False) for s in rule_based]

    llm_scenarios = _parse_llm_json_array(
        response, context="scenarios",
    )
    if not llm_scenarios:
        logger.warning(
            "[llm_filler] LLM scenarios produced no parseable entries — "
            "falling back to rule-based"
        )
        return [_mark(s, False) for s in rule_based]

    return [_normalise_scenario_prop(s) for s in llm_scenarios]


def infer_runtime_states(
    fe_source_dir: Path,
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    entity_names: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Infer runtime_states proposals from the FE component tree (SubTask 1.2).

    Rule-based state-hook + conditional-render + loading-signal extraction
    ALWAYS runs (it is the fallback AND the LLM evidence). When the LLM is
    configured + the call succeeds, LLM output replaces the rule-based list
    (marked ``llm_inferred: true``). On any failure the rule-based list is
    returned marked ``llm_inferred: false``.

    Args:
        fe_source_dir: frontend source root (e.g., ../Web/src).
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).
        entity_names: optional known entity names to anchor LLM inference.

    Returns:
        List of proposal dicts: {page, name, detect, affects,
        source_file?, line_no?, llm_inferred}.
    """
    rule_based = _rule_based_runtime_states(fe_source_dir)

    try:
        client = _ensure_llm_configured(llm_client)
    except LLMConfigError as exc:
        logger.warning(
            "[llm_filler] %s — falling back to rule-based runtime_states",
            exc,
        )
        return [_mark(p, False) for p in rule_based]

    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()
    prompt = _build_runtime_states_prompt(rule_based, entity_names)
    response = _call_llm(
        client, rl, prompt,
        context="ontology_llm_filler.runtime_states",
    )
    if not response:
        logger.warning(
            "[llm_filler] LLM runtime_states call returned empty — "
            "falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_based]

    llm_states = _parse_llm_json_array(
        response, context="runtime_states",
    )
    if not llm_states:
        logger.warning(
            "[llm_filler] LLM runtime_states produced no parseable "
            "entries — falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_based]

    out = [_normalise_runtime_state_prop(p) for p in llm_states]
    # Drop empties (incomplete entries return {} from the normaliser).
    return [p for p in out if p]


def infer_navigation_preconditions(
    route_config_path: Path,
    fe_source_dir: Optional[Path] = None,
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """Infer navigation_preconditions (detect expressions) per route.

    SubTask 1.2. Focused API for callers that only want the
    navigation_preconditions list (not the full scenario). Rule-based route
    parsing + component-tree detect extraction ALWAYS runs. When the LLM is
    configured + the call succeeds, LLM output replaces the rule-based list
    (marked ``llm_inferred: true``). On any failure the rule-based list is
    returned marked ``llm_inferred: false``.

    Args:
        route_config_path: path to routes.config.tsx.
        fe_source_dir: optional FE source root for detect inference.
            When ``None`` the canonical ``.anticon-appstore-add`` detect
            is used (legacy behaviour).
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).

    Returns:
        List of proposal dicts: {target_url, navigation_preconditions:
        [{type, wait_for, timeout_ms, detect}], llm_inferred}.
    """
    routes = _extract_routes(route_config_path)
    detect_hints = _infer_detect_hints(fe_source_dir) if fe_source_dir else {}
    rule_based = _rule_based_scenarios(routes, detect_hints=detect_hints)
    # Strip page_name — this API returns only precondition entries.
    rule_pre = [
        {
            "target_url": s["target_url"],
            "navigation_preconditions": s["navigation_preconditions"],
        }
        for s in rule_based
    ]

    try:
        client = _ensure_llm_configured(llm_client)
    except LLMConfigError as exc:
        logger.warning(
            "[llm_filler] %s — falling back to rule-based "
            "navigation_preconditions", exc,
        )
        return [_mark(p, False) for p in rule_pre]

    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()
    detect_evidence = (
        _extract_page_ready_selectors(fe_source_dir) if fe_source_dir else []
    )
    prompt = _build_navigation_preconditions_prompt(routes, detect_evidence)
    response = _call_llm(
        client, rl, prompt,
        context="ontology_llm_filler.navigation_preconditions",
    )
    if not response:
        logger.warning(
            "[llm_filler] LLM navigation_preconditions call returned empty "
            "— falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_pre]

    llm_pre = _parse_llm_json_array(
        response, context="navigation_preconditions",
    )
    if not llm_pre:
        logger.warning(
            "[llm_filler] LLM navigation_preconditions produced no "
            "parseable entries — falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_pre]

    out = [_normalise_navigation_precondition_prop(p) for p in llm_pre]
    return [p for p in out if p]


def infer_action_preconditions(
    fe_source_dir: Path,
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    runtime_state_names: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Infer action_preconditions proposals from disabled buttons (SubTask 3.3).

    Rule-based disabled-button extraction ALWAYS runs (it is the fallback AND
    the LLM evidence). When the LLM is configured + the call succeeds, LLM
    output replaces the rule-based list (marked ``llm_inferred: true``). On
    any failure (no key, rate limit, parse error) the rule-based list is
    returned marked ``llm_inferred: false``.

    Args:
        fe_source_dir: frontend source root (e.g., ../Web/src).
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).
        runtime_state_names: optional known runtime_state names to anchor
            LLM inference (so the LLM only emits names the executor knows).

    Returns:
        List of proposal dicts: {action, preconditions, selector_hint,
        source_file?, line_no?, llm_inferred}.
    """
    rule_based = _rule_based_action_preconditions(fe_source_dir)

    try:
        client = _ensure_llm_configured(llm_client)
    except LLMConfigError as exc:
        logger.warning(
            "[llm_filler] %s — falling back to rule-based "
            "action_preconditions", exc,
        )
        return [_mark(p, False) for p in rule_based]

    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()
    evidence = _extract_disabled_buttons(fe_source_dir)
    prompt = _build_action_preconditions_prompt(evidence, runtime_state_names)
    response = _call_llm(
        client, rl, prompt,
        context="ontology_llm_filler.action_preconditions",
    )
    if not response:
        logger.warning(
            "[llm_filler] LLM action_preconditions call returned empty — "
            "falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_based]

    llm_pre = _parse_llm_json_array(
        response, context="action_preconditions",
    )
    if not llm_pre:
        logger.warning(
            "[llm_filler] LLM action_preconditions produced no parseable "
            "entries — falling back to rule-based"
        )
        return [_mark(p, False) for p in rule_based]

    out = [_normalise_action_precondition_prop(p) for p in llm_pre]
    # Drop empties (incomplete entries return {} from the normaliser).
    return [p for p in out if p]


def generate_proposals(
    project: str,
    source_paths: Dict[str, Any],
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    entity_names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Top-level: run entity_properties + scenarios + runtime_states inference.

    SubTask 1.2: now also runs ``infer_runtime_states`` (component-tree
    state hooks + conditional renders + loading flags) and passes
    ``fe_src`` to ``infer_scenarios`` so the rule-based fallback enriches
    ``navigation_preconditions[].detect`` with component-tree selectors.

    Args:
        project: project name (e.g., "testing_coworker").
        source_paths: dict with keys:
            - "fe_src_path": frontend source root (Path or str).
            - "route_config_path": path to routes.config.tsx (Path or str).
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).
        entity_names: optional known entity names for LLM anchoring.

    Returns:
        Proposal dict with keys: project, generated_at, source,
        entity_properties, scenarios, runtime_states. ``source`` is "llm"
        when at least one LLM call succeeded, else "rule_fallback".
    """
    fe_src = Path(source_paths.get("fe_src_path", "")) if source_paths.get("fe_src_path") else Path()
    route_cfg = Path(source_paths.get("route_config_path", "")) if source_paths.get("route_config_path") else Path()

    # Reuse ONE client for all calls so cost/state is shared. When the
    # caller did not pass one, a single AzureOpenAIClient is constructed
    # here (and flagged not-configured → all calls fall back to rules).
    client = llm_client if llm_client is not None else AzureOpenAIClient()
    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()

    entity_props = infer_entity_properties(
        fe_src,
        llm_client=client,
        rate_limiter=rl,
        entity_names=entity_names,
    )
    scenarios = infer_scenarios(
        route_cfg,
        llm_client=client,
        rate_limiter=rl,
        fe_source_dir=fe_src if fe_src.exists() else None,
    )
    runtime_states = infer_runtime_states(
        fe_src,
        llm_client=client,
        rate_limiter=rl,
        entity_names=entity_names,
    )
    # SubTask 3.3: infer action_preconditions from disabled-button patterns.
    # Pass the runtime_state names inferred above so the LLM only emits
    # preconditions referencing states the executor can detect.
    runtime_state_names = [
        r.get("name") for r in runtime_states if r.get("name")
    ]
    action_preconditions = infer_action_preconditions(
        fe_src,
        llm_client=client,
        rate_limiter=rl,
        runtime_state_names=runtime_state_names,
    )

    any_llm = (
        any(p.get("llm_inferred") for p in entity_props)
        or any(s.get("llm_inferred") for s in scenarios)
        or any(r.get("llm_inferred") for r in runtime_states)
        or any(a.get("llm_inferred") for a in action_preconditions)
    )
    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "llm" if any_llm else "rule_fallback",
        "entity_properties": entity_props,
        "scenarios": scenarios,
        "runtime_states": runtime_states,
        "action_preconditions": action_preconditions,
    }


def pending_proposals_path(
    project: str, config_dir: Optional[str] = None,
) -> Path:
    """Return the path to ``ontology_updates_pending.yaml`` for a project.

    Sibling to ``<project>.ontology.yaml`` so a human reviewer sees both
    files together in config/scan_profiles.
    """
    slug = project.strip().lower().replace(" ", "_")
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # → CMP repo root
    base = Path(config_dir) if config_dir else cmp_root / "config" / "scan_profiles"
    return base / f"{slug}.ontology_updates_pending.yaml"


def write_pending_proposals(
    proposal: Dict[str, Any],
    project: str,
    config_dir: Optional[str] = None,
) -> Path:
    """Write the proposal dict to ``ontology_updates_pending.yaml``.

    Per spec: NEVER overwrites ontology.yaml — only writes the pending file
    for human review. Returns the written path.
    """
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")

    out_path = pending_proposals_path(project, config_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "project": proposal.get("project", project),
        "generated_at": proposal.get("generated_at"),
        "source": proposal.get("source", "rule_fallback"),
        "entity_properties": proposal.get("entity_properties", []),
        "scenarios": proposal.get("scenarios", []),
        "runtime_states": proposal.get("runtime_states", []),
        "action_preconditions": proposal.get("action_preconditions", []),
    }
    text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    out_path.write_text(text, encoding="utf-8")
    logger.info(
        "[llm_filler] wrote %d entity_properties + %d scenarios + %d "
        "runtime_states + %d action_preconditions proposals to %s "
        "(source=%s)",
        len(payload["entity_properties"]),
        len(payload["scenarios"]),
        len(payload["runtime_states"]),
        len(payload["action_preconditions"]),
        out_path,
        payload["source"],
    )
    return out_path


# ── Helpers ───────────────────────────────────────────────────────────────


def _mark(entry: Dict[str, Any], llm_inferred: bool) -> Dict[str, Any]:
    """Return a copy of ``entry`` with ``llm_inferred`` set."""
    out = dict(entry)
    out["llm_inferred"] = llm_inferred
    return out


def _normalise_entity_prop(p: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise an LLM-produced entity_property entry + mark inferred."""
    name = str(p.get("name", "")).strip()
    dom_label = str(p.get("dom_label", "")).strip()
    if not name or not dom_label:
        # Skip incomplete entries — caller should have caught empty already.
        return {}
    dom_selector_hint = str(p.get("dom_selector_hint", "")).strip()
    if not dom_selector_hint:
        dom_selector_hint = f"form item[label='{dom_label}']"
    return {
        "entity": str(p.get("entity", "")).strip(),
        "name": name,
        "dom_label": dom_label,
        "dom_selector_hint": dom_selector_hint,
        "llm_inferred": True,
    }


def _normalise_scenario_prop(s: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise an LLM-produced scenario entry + mark inferred."""
    target_url = str(s.get("target_url", "")).strip()
    if not target_url:
        return {}
    pre_raw = s.get("navigation_preconditions", []) or []
    preconditions: List[Dict[str, Any]] = []
    if isinstance(pre_raw, list):
        for pre in pre_raw:
            if not isinstance(pre, dict):
                continue
            if not pre.get("type"):
                continue
            preconditions.append({
                "type": str(pre.get("type", "")).strip(),
                "wait_for": str(pre.get("wait_for", "")).strip(),
                "timeout_ms": int(pre.get("timeout_ms", 5000) or 5000),
                "detect": str(pre.get("detect", "")).strip(),
            })
    return {
        "target_url": target_url,
        "page_name": str(s.get("page_name", "")).strip(),
        "navigation_preconditions": preconditions,
        "llm_inferred": True,
    }


def _normalise_runtime_state_prop(p: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise an LLM-produced runtime_state entry + mark inferred.

    SubTask 1.2. Mirrors the ontology_schema.RuntimeState {name, detect,
    affects} schema. Drops entries missing a name (caller filters empties).
    """
    name = str(p.get("name", "")).strip()
    if not name:
        return {}
    affects_raw = p.get("affects", []) or []
    affects = (
        [str(a).strip() for a in affects_raw if str(a).strip()]
        if isinstance(affects_raw, list) else []
    )
    return {
        "page": str(p.get("page", "")).strip(),
        "name": name,
        "detect": str(p.get("detect", "")).strip(),
        "affects": affects,
        "llm_inferred": True,
    }


def _normalise_navigation_precondition_prop(
    p: Dict[str, Any],
) -> Dict[str, Any]:
    """Normalise an LLM-produced navigation_precondition entry + mark inferred.

    SubTask 1.2. Focused variant of ``_normalise_scenario_prop``: returns
    ``{target_url, navigation_preconditions, llm_inferred}`` (no page_name,
    matching ``infer_navigation_preconditions``'s contract).
    """
    target_url = str(p.get("target_url", "")).strip()
    if not target_url:
        return {}
    pre_raw = p.get("navigation_preconditions", []) or []
    preconditions: List[Dict[str, Any]] = []
    if isinstance(pre_raw, list):
        for pre in pre_raw:
            if not isinstance(pre, dict):
                continue
            if not pre.get("type"):
                continue
            preconditions.append({
                "type": str(pre.get("type", "")).strip(),
                "wait_for": str(pre.get("wait_for", "")).strip(),
                "timeout_ms": int(pre.get("timeout_ms", 5000) or 5000),
                "detect": str(pre.get("detect", "")).strip(),
            })
    return {
        "target_url": target_url,
        "navigation_preconditions": preconditions,
        "llm_inferred": True,
    }


def _normalise_action_precondition_prop(p: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise an LLM-produced action_precondition entry + mark inferred.

    SubTask 3.3. Mirrors the ontology_schema.ActionPrecondition {action,
    preconditions, selector_hint} schema. Drops entries missing an action
    name (caller filters empties).
    """
    action = str(p.get("action", "")).strip().lower()
    if not action:
        return {}
    pre_raw = p.get("preconditions", []) or []
    preconditions = (
        [str(s).strip() for s in pre_raw if str(s).strip()]
        if isinstance(pre_raw, list) else []
    )
    selector_hint = str(p.get("selector_hint", "")).strip()
    if not selector_hint:
        selector_hint = _ACTION_DEFAULT_SELECTORS.get(action, "")
    return {
        "action": action,
        "preconditions": preconditions,
        "selector_hint": selector_hint,
        "llm_inferred": True,
    }


__all__ = [
    "LLMConfigError",
    "generate_proposals",
    "infer_action_preconditions",
    "infer_entity_properties",
    "infer_navigation_preconditions",
    "infer_runtime_states",
    "infer_scenarios",
    "pending_proposals_path",
    "write_pending_proposals",
]
