"""P71 narrative-journey case builder — approved draft candidates → cases.

Task 5.3 (spec unify-min-steps-and-restore-e2e-case-yield): the P71 DRAFTER
(``_72_diagnosis.narrative_journey_candidates``) mines narrative-journey
DRAFT candidates, every one gated behind ``confirmation.approved`` (spec §3:
"叙事旅程入池前人工确认"). Nothing expanded them into executable cases —
this builder closes that gap:

  1. Draft resolution — ``config.output_dir`` (the pipeline's
     notes/{project}/harness dir) preferred, else the drafter's own path
     (REPO_ROOT/notes/{project}/harness). Missing draft → 0 cases.
  2. Approval gate — only ``confirmation.approved=True`` candidates are
     expanded; :func:`count_pending_narrative_candidates` exposes the
     pending (approved=False) count for the pipeline report.
  3. Evidence-gated expansion — each semantic step expands into the chain
     navigate → action → verify. Navigation evidence is PROBE TRUTH only:
     the nav menu label (nav_menu_config: route_to_menu.json + live
     overrides) or the route URL (static_probe_results.json
     route_inventory). A candidate whose steps carry unattributed pages,
     unresolved endpoints, or pages without navigation evidence is SKIPPED
     with an explicit reason record (:func:`drain_narrative_skip_records`)
     — never emitted as a phantom-label case (same fail-visible contract
     as P70: "journeys never guess labels").
  4. Step floor — a case needs >= NJ_MIN_STEPS (10 — the same journey
     floor as MIN_STEPS["P70"]) HONEST steps; a candidate whose semantic
     material cannot reach the floor without padding is skipped.
  5. Token flow — the entity token "AutoTest-{timestamp}" (the SAME
     builtin-variable convention as P70's ``_P70_TOKEN``: the C#
     BuiltinVariableManager resolves ``{timestamp}`` at runtime and the
     standardizer single-resolves it per case, so fill and verify share
     one value) is introduced by the first create step's action and flows
     into later steps' actions.

Case shape mirrors ``generate_project_boundary_cases`` (standard schema:
case_id / case_name / page_name / steps[{step_no, action, intent, target,
expectation}] / variant_type / source / start_url) with
``scenario_id="P71"``, ``source="narrative_journey"`` and the "[NJ] ..."
naming tag.

NOT wired into case_generator_v2.py / run_pipeline.py here — the
orchestrator owns that wiring.
"""
from __future__ import annotations

import json
import logging
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Repo layout: _60_generator → semantic_harness → scripts → repo root.
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

# Draft file: EXACTLY the name the drafter writes (no new format).
DRAFT_FILENAME = "narrative_journey_candidates.draft.json"

NJ_SCENARIO_ID = "P71"
NJ_SOURCE = "narrative_journey"
NJ_NAME_TAG = "[NJ]"
# Same journey floor as MIN_STEPS["P70"]=10 (scenario_templates.py) — a
# narrative journey below the floor would fail the supervision gate anyway.
NJ_MIN_STEPS = 10
# Cross-step entity token — the SAME builtin-variable convention as P70's
# _P70_TOKEN: {timestamp} is resolved by the C# BuiltinVariableManager and
# single-resolved per case by batch_standardizer, so the create step's
# token and the later verifies' references always match at runtime.
NJ_TOKEN = "AutoTest-{timestamp}"

# Semantic step kinds that perform a WRITE on the entity.
_WRITE_KINDS = {"create", "update", "delete"}


# ── Skip-record ledger (mirror of scenario_router's journey-skip pattern) ───
# Skipped candidates are reported explicitly, never silently dropped.
_SKIP_LOCK = threading.Lock()
_SKIP_RECORDS: List[Dict[str, Any]] = []


def _record_skip(cq_id: str, title: str, reason: str, detail: str) -> None:
    with _SKIP_LOCK:
        _SKIP_RECORDS.append({
            "scenario_id": NJ_SCENARIO_ID,
            "cq_id": cq_id,
            "title_en": title,
            "reason": reason,
            "detail": detail,
        })


def drain_narrative_skip_records() -> List[Dict[str, Any]]:
    """Return and clear accumulated skip records (generator hand-off)."""
    with _SKIP_LOCK:
        records = list(_SKIP_RECORDS)
        _SKIP_RECORDS.clear()
    return records


# ── Draft path resolution + loading ─────────────────────────────────────────

def _config_output_dir(config: Any) -> Optional[Path]:
    """Extract output_dir from a config object or dict (pipeline convention:
    config.output_dir IS notes/{project}/harness)."""
    if config is None:
        return None
    out = getattr(config, "output_dir", None)
    if out is None and isinstance(config, dict):
        out = config.get("output_dir")
    return Path(out) if out else None


def resolve_draft_path(project: str, config: Any = None) -> Path:
    """Draft location: config.output_dir preferred, else the drafter's own
    path (REPO_ROOT/notes/{project}/harness/<DRAFT_FILENAME>)."""
    harness_dir = _config_output_dir(config)
    if harness_dir is None:
        harness_dir = REPO_ROOT / "notes" / project.strip().lower() / "harness"
    return harness_dir / DRAFT_FILENAME


def _load_draft(path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        logger.warning("[P71-builder] draft unreadable at %s: %s", path, exc)
        return None


def count_pending_narrative_candidates(project: str, config: Any = None) -> int:
    """Count candidates whose ``confirmation.approved`` is not True (the
    "pending approval" surface for the pipeline report). Missing draft → 0."""
    draft = _load_draft(resolve_draft_path(project, config))
    if not draft:
        return 0
    return sum(
        1
        for cand in draft.get("candidates", []) or []
        if (cand.get("confirmation") or {}).get("approved") is not True
    )


# ── Navigation evidence (probe truth only — never guessed) ──────────────────

def _load_route_urls(harness_dir: Path) -> Dict[str, str]:
    """page_name → route path from static_probe_results.json route_inventory
    (the same probe evidence case_matrix_generators._get_page_url reads)."""
    try:
        data = json.loads(
            (harness_dir / "static_probe_results.json").read_text(encoding="utf-8")
        )
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    urls: Dict[str, str] = {}
    for route in data.get("route_inventory", []) or []:
        page_name = route.get("page_name", "")
        path = route.get("path", "")
        if page_name and path and page_name not in urls:
            urls[page_name] = path
    return urls


def _resolve_nav(page: str, route_urls: Dict[str, str]) -> Optional[Dict[str, str]]:
    """Probe-truth navigation for a page: menu label preferred, URL fallback.

    Returns None when NEITHER evidence source knows the page — the caller
    skips the candidate instead of emitting a phantom "Navigate to X" step.
    """
    try:
        from semantic_harness._00_config import nav_menu_config
        label = nav_menu_config.get_menu_label(page) or ""
    except Exception as exc:  # noqa: BLE001 — menu lookup degrades to URL
        logger.warning("[P71-builder] menu lookup failed for %r: %s", page, exc)
        label = ""
    if label:
        return {"mode": "menu", "label": label, "page": page}
    url = route_urls.get(page, "")
    if url:
        return {"mode": "url", "url": url, "page": page}
    return None


# ── Step builders (boundary-generator step schema) ──────────────────────────

def _nav_step(step_no: int, nav: Dict[str, str]) -> Dict[str, Any]:
    if nav["mode"] == "menu":
        action = f"Click header menu '{nav['label']}'"
        target = nav["page"]
    else:
        action = f"Access page url {nav['url']}"
        target = nav["url"]
    return {
        "step_no": step_no,
        "action": action,
        "intent": "navigate",
        "target": target,
        "expectation": f"{nav['page']} page loads",
    }


def _action_step(
    step_no: int, sem_step: Dict[str, Any], page: str, token_ref: bool
) -> Dict[str, Any]:
    kind = sem_step.get("kind", "")
    client_fn = sem_step.get("client_fn", "")
    action_text = sem_step.get("action_en") or ""
    if token_ref:
        action_text = f"{action_text} (entity token: '{NJ_TOKEN}')"
    return {
        "step_no": step_no,
        "action": action_text,
        "intent": "form_submit" if kind in _WRITE_KINDS else "verify",
        "target": page,
        "expectation": f"'{client_fn}' action accepted on {page}"
        if kind in _WRITE_KINDS
        else f"'{client_fn}' data returned on {page}",
        "client_fn": client_fn,
        "endpoint": sem_step.get("endpoint"),
    }


def _verify_step(
    step_no: int, sem_step: Dict[str, Any], page: str, token_ref: bool
) -> Dict[str, Any]:
    expected = sem_step.get("expected_en") or "the expected outcome is observed"
    action_text = f"Verify {expected}"
    if token_ref:
        action_text = f"{action_text} for entity '{NJ_TOKEN}'"
    return {
        "step_no": step_no,
        "action": action_text,
        "intent": "verify",
        "target": page,
        "expectation": expected,
    }


# ── Candidate → case expansion ───────────────────────────────────────────────

def _evidence_gaps(cand: Dict[str, Any]) -> Optional[str]:
    """Return a skip reason when a semantic step lacks concrete evidence."""
    steps = cand.get("steps") or []
    if not steps:
        return "empty_candidate"
    for sem in steps:
        if not sem.get("page"):
            return "unattributed_page"
        if not sem.get("endpoint"):
            return "unresolved_step"
        if not (sem.get("action_en") or "").strip():
            return "missing_action_text"
    return ""


def _skip_detail(cand: Dict[str, Any], reason: str) -> str:
    steps = cand.get("steps") or []
    if reason == "empty_candidate":
        return "candidate has no semantic steps"
    if reason == "unattributed_page":
        bad = [s.get("client_fn", "?") for s in steps if not s.get("page")]
        return (
            f"step(s) {bad} have no attributed page — navigation would be "
            "a guess (journeys never guess labels)"
        )
    if reason == "unresolved_step":
        bad = [s.get("client_fn", "?") for s in steps if not s.get("endpoint")]
        return f"step(s) {bad} have no endpoint evidence (client_fn unresolved)"
    if reason == "missing_action_text":
        bad = [s.get("client_fn", "?") for s in steps if not (s.get("action_en") or "").strip()]
        return f"step(s) {bad} carry no action text"
    if reason == "too_few_steps":
        return (
            f"only {3 * len(steps)} honest steps from {len(steps)} semantic "
            f"steps (floor {NJ_MIN_STEPS}) — padding would fabricate labels"
        )
    return reason


def _build_case_for_candidate(
    cand: Dict[str, Any], route_urls: Dict[str, str]
) -> Optional[Dict[str, Any]]:
    """Expand ONE approved candidate into a P71 case (None → skipped)."""
    cq_id = cand.get("cq_id", "?")
    title = cand.get("title_en", "")
    reason = _evidence_gaps(cand)
    if reason:
        _record_skip(cq_id, title, reason, _skip_detail(cand, reason))
        return None

    sem_steps: List[Dict[str, Any]] = cand["steps"]
    # Navigation evidence gate — every touched page must be probe-known.
    navs: Dict[str, Dict[str, str]] = {}
    for sem in sem_steps:
        page = sem["page"]
        if page in navs:
            continue
        nav = _resolve_nav(page, route_urls)
        if nav is None:
            _record_skip(
                cq_id, title, "no_navigation_evidence",
                f"page '{page}' has no route_to_menu label and no "
                "route_inventory URL — navigation would be a guess",
            )
            return None
        navs[page] = nav

    # navigate → action → verify per semantic step (P70 leg convention: every
    # leg re-enters its page, e.g. "Re-open the pipeline deal list").
    steps: List[Dict[str, Any]] = []
    n = 1
    token_introduced = False
    for sem in sem_steps:
        page = sem["page"]
        steps.append(_nav_step(n, navs[page]))
        n += 1
        is_write = sem.get("kind", "") in _WRITE_KINDS
        # Every write action carries the entity token: the FIRST write
        # (typically the create) introduces it, later writes reference the
        # same entity. Verifies reference it once a write exists.
        steps.append(_action_step(n, sem, page, is_write))
        token_introduced = token_introduced or is_write
        n += 1
        steps.append(_verify_step(n, sem, page, token_introduced))
        n += 1

    # Honest-step floor: a shorter chain cannot reach the journey floor
    # without padding — skip instead of fabricating steps.
    if len(steps) < NJ_MIN_STEPS:
        _record_skip(cq_id, title, "too_few_steps", _skip_detail(cand, "too_few_steps"))
        return None

    first_page = sem_steps[0]["page"]
    first_nav = navs[first_page]
    start_url = (
        first_nav["url"]
        if first_nav["mode"] == "url"
        else route_urls.get(first_page, "") or _default_start_url()
    )
    role = cand.get("role", "")
    goal = cand.get("goal_en", "")
    return {
        "case_id": cq_id,
        "case_name": f"{NJ_NAME_TAG} {title} ({cq_id})",
        "scenario_id": NJ_SCENARIO_ID,
        "page_name": first_page,
        "template_type": "narrative_journey",
        "description": f"{role}: {goal}" if role else goal,
        "steps": steps,
        "variant_type": "narrative_journey",
        "source": NJ_SOURCE,
        "start_url": start_url,
        "role": role,
        "cq_id": cq_id,
        "skip_reason": "",
    }


def _default_start_url() -> str:
    try:
        from semantic_harness._00_config import nav_menu_config
        return nav_menu_config.DEFAULT_START_URL
    except Exception:  # noqa: BLE001 — defensive fallback
        return "/home"


def build_narrative_journey_cases(
    project: str, config: Any = None
) -> List[Dict[str, Any]]:
    """Expand APPROVED P71 narrative-journey candidates into cases.

    Args:
        project: project name (e.g. "dealforce") — no hardcoding.
        config: optional pipeline ProjectConfig (or dict) whose
            ``output_dir`` is the project's harness dir.

    Returns:
        List of standard-schema P71 case dicts (0 when the draft is missing
        or no candidate is approved). Skipped candidates are recorded via
        :func:`drain_narrative_skip_records` — never silent.
    """
    draft_path = resolve_draft_path(project, config)
    draft = _load_draft(draft_path)
    if not draft:
        logger.info(
            "[P71-builder] no narrative draft at %s — 0 P71 cases", draft_path
        )
        return []

    # Project-scope the nav truth (menu labels + start URL), non-blocking.
    try:
        from semantic_harness._00_config import nav_menu_config
        nav_menu_config.configure_for_project(project.strip().lower())
    except Exception as exc:  # noqa: BLE001 — menu scoping degrades
        logger.warning(
            "[P71-builder] nav_menu_config.configure_for_project(%r) failed: %s",
            project, exc,
        )

    route_urls = _load_route_urls(draft_path.parent)
    cases: List[Dict[str, Any]] = []
    pending = 0
    for cand in draft.get("candidates", []) or []:
        if (cand.get("confirmation") or {}).get("approved") is not True:
            pending += 1  # approval gate — pending candidates NEVER enter
            continue
        case = _build_case_for_candidate(cand, route_urls)
        if case is not None:
            cases.append(case)

    with _SKIP_LOCK:
        skip_count = len(_SKIP_RECORDS)  # drained by the caller, not here
    logger.info(
        "[P71-builder] project %r: %d P71 case(s) built, %d candidate(s) "
        "pending approval, %d skipped (draft: %s)",
        project, len(cases), pending, skip_count,
        draft_path,
    )
    return cases
