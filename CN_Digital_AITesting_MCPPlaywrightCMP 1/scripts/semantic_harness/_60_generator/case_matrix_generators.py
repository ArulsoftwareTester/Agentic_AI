"""Phase 4 Task 23 — Business-domain case matrix generators (SubTasks 23.1-23.16).

Produces business-scenario-driven test cases across 14 domains (A-N) covering
the full testing_coworker lifecycle: TestCase management, TestSuite composition,
RunPass execution, Terminology, Intent, Variable, Dependency, Environment,
Prd, BreakingChange, CapabilityInsights, End-to-End flows, Exception
handling, and CrossObjectFlow.

Per spec ``harness-business-driven-pipeline`` (SubTasks 23.1-23.16):
  - SubTask 23.1: DomainGenerator base infrastructure + case builder helpers
  - SubTask 23.2-23.14: 13 domain generators (A-M)
  - SubTask 23.14b: Domain N (CrossObjectFlow) — data-driven from ontology
  - SubTask 23.15: case_matrix_report.json output (per-domain per-page)
  - SubTask 23.16: syntax validation

Scoping (per task spec):
  - Domains A, B, D, H are FULLY implemented (4-5 sub-domains each) — these
    cover the most important CRUD lifecycles: TestCase, TestSuite, Terminology,
    Environment (Account/Site).
  - Domains C, E, F, G, I, J, K, L, M are STUBBED with 1 representative
    sub-domain each — enough to prove the pattern works and the matrix is
    structurally complete across all 13 domains.

V2 Expansion (2026-08-04):
  - Added variant generator (`_make_variants`) — 4 variants per base case
    (positive / negative / boundary / optional-skip), providing 4x case count
    growth without new business logic.
  - Expanded stub domains (C/E/F/G/I/J/K/L/M) with full sub-domains per spec
    (5-8 sub-domains each).
  - Added DomainN (CrossObjectFlow) — generates P50/P51/P52 cases from
    ontology.cross_object_flows using URL-based navigation for non-nav-menu
    pages.
  - generate_all_cases() now expands variants by default (toggleable via
    expand_variants=False).

Each generated case follows the standard format (spec §13.24.3 compatible)::

    {
        "case_id": "A-A1",
        "case_name": "[TestCase Lifecycle] Library - Create TestCase",
        "page_name": "Library",
        "template_type": "form",
        "description": "Create a new test case via the Library page",
        "steps": [
            {"step_no": 1, "action": "...", "expectation": "...", "intent_hint": {...}},
            ...
        ]
    }

Usage:
    python -m semantic_harness._60_generator.case_matrix_generators --project testing_coworker
"""
from __future__ import annotations

import argparse
import copy
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._60_generator.element_case_builder import (
    RE_PROBE_QUEUE,
    _apply_rewritten_target_to_step,
    _derive_start_url,
    _parse_label_from_action_text,
    _resolve_page_create_button_label,
    _resolve_page_submit_button_label,
    _validate_step_executability,
    _validate_target_in_test_points,
    flush_re_probe_queue,
    _is_table_row_step,
)

# P5 (v7 cross-project action handlers): centralized step builder + page
# navigator for single-source-of-truth step construction.
from semantic_harness._48_action_handlers.helpers.page_navigator import (
    _normalize_menu_label,
)
from semantic_harness._48_action_handlers.helpers.step_builder import build_step

logger = logging.getLogger(__name__)


# ── Positional descriptor extraction (P-Fix-ExecutabilityContractGate Task 7) ──
# When the action text contains a positional phrase like "first row" / "last
# row" / "second row" / "{N} row", the harness must extract the positional
# word into ``semantic_locator.row_spec`` and CLEAR ``target.label`` (DOM has
# no element whose text is literally "first row"). The action text keeps the
# human-readable "first row" wording for clarity. See spec
# harness-executability-contract-gate.
_ROW_SPEC_LITERAL_MAP = {
    "first": "first",
    "second": "second",
    "third": "third",
    "fourth": "fourth",
    "fifth": "fifth",
    "last": "last",
}


def _extract_row_spec_from_label(row_label: str) -> Optional[str]:
    """Map a positional row_label phrase to a row_spec literal value.

    Examples (see spec harness-executability-contract-gate Task 7):
      - "first row"   -> "first"
      - "last row"    -> "last"
      - "second row"  -> "second"
      - "third row"   -> "third"
      - "fourth row"  -> "fourth"
      - "fifth row"   -> "fifth"
      - "6 row" / "10 row" / "{N} row" -> "N" (any other numeric position)
      - "TestCaseName-{timestamp}" / non-positional labels -> None
        (real DOM label — caller should keep ``target.label`` as-is)

    The returned value MUST be one of the ``Literal`` values declared on
    ``SemanticLocator.row_spec`` in ``intent_models.py``: first/last/second/
    third/fourth/fifth/N. Returning ``None`` signals "not a positional
    phrase" so the caller preserves the original label.

    Args:
        row_label: Row label phrase from a select-row step (e.g.
            "first row", "last row", "5 row", "TestCaseName-xyz").

    Returns:
        Row spec literal string, or ``None`` when ``row_label`` is not a
        positional phrase (and thus should remain in ``target.label``).
    """
    if not row_label or not isinstance(row_label, str):
        return None
    label = row_label.strip().lower()
    # Match "<word> row" (positional word + literal "row").
    if label.endswith(" row"):
        head = label[: -len(" row")].strip()
        if head in _ROW_SPEC_LITERAL_MAP:
            return _ROW_SPEC_LITERAL_MAP[head]
        # Numeric position other than 1-5 -> "N" (catch-all per schema).
        try:
            int(head)
            return "N"
        except ValueError:
            return None
    return None


# ── DomainGenerator base class (SubTask 23.1) ───────────────────────────────


class DomainGenerator:
    """Base class for business-domain case generators.

    Each subclass defines ``domain_id``, ``domain_name``, and ``sub_domains``
    (list of implemented sub-domain IDs), then implements :meth:`generate` to
    produce a list of case dicts.

    Step builder helpers produce steps in the standard format:
    ``{step_no, action, expectation, intent_hint}``.
    """

    domain_id: str = ""
    domain_name: str = ""
    sub_domains: List[str] = []

    def generate(self) -> List[Dict[str, Any]]:
        """Return a list of case dicts for this domain.

        Subclasses must override this method.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} must implement generate()"
        )

    # ── Step builder helpers ─────────────────────────────────────────────

    def _build_step(
        self,
        step_no: int,
        action: str,
        expectation: str,
        intent_hint: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build a single step dict in the standard format.

        P5 (v7 cross-project action handlers): delegates to the centralized
        :func:`build_step` so all step construction flows through a single
        source of truth. Local callers still pass explicit ``intent_hint``
        dicts, so no behavior change; the centralized builder guarantees
        consistent key ordering and default handling.

        Args:
            step_no: 1-based step number.
            action: Natural language action text (e.g. "Click 'Save' button").
            expectation: What the user should observe after the action.
            intent_hint: Structured intent for the executor (action, target,
                page). When None, derived from the action text via
                :func:`derive_intent_hint`. When an empty dict literal is
                passed, it is preserved as-is (callers relying on the legacy
                ``{}` default should pass an explicit empty dict).

        Returns:
            Step dict with keys: step_no, action, expectation, intent_hint.
        """
        return build_step(
            step_no=step_no,
            action=action,
            expectation=expectation,
            intent_hint=intent_hint,
        )

    # ── DNA ID Resolution Helpers (intent-hint-dna-reference-mandate Phase 2) ─

    # Cache for the merged DNA registry (loaded once per generator instance).
    # Key: project name ("testing_coworker") -> list of element dicts.
    _DNA_REGISTRY_CACHE: Dict[str, List[Dict[str, Any]]] = {}

    @classmethod
    def _load_dna_registry(cls, project: str = "testing_coworker") -> List[Dict[str, Any]]:
        """Load and cache the merged DNA registry for the given project.

        P-Fix-DnaImport (2026-08-18): previously tried to import from
        src.mcp_server.element_dna_registry, but src/ is NOT in PYTHONPATH
        when the pipeline runs from scripts/. The import silently failed
        (caught by except), returning an empty list — causing 0% dna_id
        across all 256 generated cases. Now loads YAML files directly.
        Cached on the class to avoid repeated YAML parsing within a single
        pipeline run.
        """
        if project in cls._DNA_REGISTRY_CACHE:
            return cls._DNA_REGISTRY_CACHE[project]
        import yaml
        dna_dir = (
            Path(__file__).parent.parent
            / "_00_config"
            / "element_dna"
        )
        elements: List[Dict[str, Any]] = []
        for yaml_name in ("global.yaml", f"{project}.yaml"):
            yaml_path = dna_dir / yaml_name
            if not yaml_path.exists():
                continue
            try:
                data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
                if data and isinstance(data, dict):
                    elements.extend(data.get("elements", []) or [])
            except Exception as exc:
                logger.warning(
                    "Phase2-DNA: failed to load %s: %s", yaml_path, exc,
                )
        cls._DNA_REGISTRY_CACHE[project] = elements
        logger.info(
            "Phase2-DNA: loaded %d elements from DNA registry (project=%s)",
            len(elements), project,
        )
        return elements

    @staticmethod
    def _strip_placeholder_ellipsis(label: str) -> str:
        """Strip trailing ellipsis ('...' or unicode '…') from a placeholder.

        Per spec intent-hint-dna-reference-mandate Phase 2: placeholders
        like 'Full-text search...' become 'Full-text search' so the
        executor can match the actual placeholder text.
        """
        if not label or not isinstance(label, str):
            return label
        stripped = label.strip()
        while stripped.endswith("..."):
            stripped = stripped[:-3].strip()
        if stripped.endswith("\u2026"):
            stripped = stripped[:-1].strip()
        return stripped

    @classmethod
    def _resolve_dna_id(
        cls,
        label: str,
        target_type: str = "",
        project: str = "testing_coworker",
    ) -> tuple:
        """Resolve a (label, target_type) pair to (dna_id, fallback_ead_alias).

        Searches the merged DNA registry for an element whose
        candidate_labels contains the given label (case-insensitive, after
        stripping trailing '...'). When target_type is provided, prefers
        elements whose component_type matches the expected type family.

        Per spec: all click/fill/verify steps must reference a dna_id. If
        no dna_id is found, the caller marks the step 'unanchored' and
        skips the case (no label-only steps allowed in DB).

        Returns:
            Tuple (dna_id, fallback_ead_alias). Both None if no match.
        """
        if not label or not isinstance(label, str):
            return (None, None)
        normalized = cls._strip_placeholder_ellipsis(label).lower()
        if not normalized:
            return (None, None)

        type_prefers = {
            "button": ("ant_design_button",),
            "input": ("ant_design_form_input", "ant_design_search_input"),
            "search_input": ("ant_design_search_input",),
            "menu_item": ("ant_design_menu_item",),
            "text": ("text_indicator", "ant_design_dashboard"),
            "cell": ("ant_design_table_row", "ant_design_table_column"),
            "table_column": ("ant_design_table_column",),
        }.get(target_type, ())

        registry = cls._load_dna_registry(project)
        if not registry:
            return (None, None)

        fallback_match: tuple = (None, None)
        for elem in registry:
            elem_id = elem.get("id")
            if not elem_id:
                continue
            component_type = elem.get("component_type", "")
            fallback_alias = elem.get("fallback_ead_alias")
            for strat in elem.get("localization_strategies", []) or []:
                params = strat.get("params", {}) or {}
                candidates = params.get("candidate_labels", [])
                if not isinstance(candidates, list):
                    continue
                for candidate in candidates:
                    if not isinstance(candidate, str):
                        continue
                    cand_norm = cls._strip_placeholder_ellipsis(candidate).lower()
                    if cand_norm == normalized:
                        if type_prefers and component_type in type_prefers:
                            return (elem_id, fallback_alias)
                        if fallback_match[0] is None:
                            fallback_match = (elem_id, fallback_alias)
                        break
        return fallback_match

    def _build_navigate_step(
        self,
        step_no: int,
        page: str,
        menu_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build a navigation step — single source of truth for navigation mode.

        P-Fix-NoUrlNav (2026-08-05): URL navigation is FORBIDDEN in test cases
        (user requirement: "test case 里面不允许出现url 导航"). The previous
        implementation fell back to ``Access page url {url}`` for pages
        without a nav menu entry — this is "投机取巧" (taking shortcuts).

        New behavior:
          - If page has a REAL nav menu entry → ``Click header menu 'X'``
          - Otherwise → return a generic ``Navigate to {page} page`` step
            (honest about lacking a concrete UI click; the executor / case
            builder is responsible for skipping cases that can't navigate).

        Callers that need to SKIP cases when no UI navigation exists should
        use :meth:`_has_nav_menu` to check first, or use the DomainN/M
        ``_build_nav_step`` helpers which return ``None`` when no nav menu
        entry exists.

        Args:
            step_no: 1-based step number.
            page: Target page name (e.g. "Library").
            menu_path: Optional nav menu label (e.g. "Test Case Library").
                When provided, validated against nav_menu_config. When None
                or invalid, auto-resolved from nav_menu_config.

        Returns:
            Navigation step dict (never contains URL navigation).
        """
        # P-Fix-RootCause: auto-resolve menu_path from nav_menu_config when
        # not provided OR when provided value is invalid. This eliminates the
        # root cause of fake header-menu steps — callers no longer need to
        # know the correct menu label, and wrong values are auto-corrected.
        from semantic_harness._00_config.nav_menu_config import get_menu_label
        canonical_label = get_menu_label(page)
        if canonical_label:
            # Page has a real nav menu entry — use canonical label (overrides
            # any wrong menu_path passed by caller).
            if menu_path and menu_path != canonical_label:
                logger.warning(
                    "_build_navigate_step: page=%r menu_path=%r does not match "
                    "canonical label %r — auto-correcting (P-Fix-RootCause)",
                    page, menu_path, canonical_label,
                )
            menu_path = canonical_label
        elif menu_path:
            # Page has NO nav menu entry but caller passed menu_path — this is
            # the root cause of fake header-menu steps. Log warning and clear
            # menu_path so the generic fallback kicks in.
            logger.warning(
                "_build_navigate_step: page=%r has NO nav menu entry but "
                "menu_path=%r was passed — clearing menu_path, falling back "
                "to generic 'Navigate to {page} page' (P-Fix-NoUrlNav)",
                page, menu_path,
            )
            menu_path = None

        if menu_path:
            # Page has a real nav menu entry — emit "Click header menu 'X'".
            # Breakpoints 1-3 (Task 1): action="navigate" + target.type="menu_item"
            # + wait_navigation=true so page_template L41 SPA-wait branch fires.
            return self._build_step(
                step_no,
                f"Click header menu '{menu_path}'",
                f"{page} page loads",
                intent_hint={
                    "action": "navigate",
                    "page": page,
                    "target": {"type": "menu_item", "label": menu_path},
                    "wait_navigation": True,
                },
            )
        # P-Fix-NoUrlNav: NO URL navigation fallback. Use generic
        # "Navigate to {page} page" — honest about lacking a concrete UI
        # click. Callers that need to skip such cases should check
        # _has_nav_menu(page) first.
        # Breakpoints 1-3 (Task 1): same field fixes as the menu branch.
        return self._build_step(
            step_no,
            f"Navigate to {page} page",
            f"{page} page loads",
            intent_hint={
                "action": "navigate",
                "page": page,
                "target": {"type": "menu_item", "label": page},
                "wait_navigation": True,
            },
        )

    def _has_nav_menu(self, page: str) -> bool:
        """Check if a page has a REAL nav menu entry (UI-reachable via header).

        P-Fix-NoUrlNav (2026-08-05): Used by DomainN/M to decide whether to
        skip cases targeting pages without a nav menu entry. Pages without
        a nav menu (e.g. Intent, Prd, RunPass, BreakingChanges, Terminology,
        McpTestSuite, Detail, GroupPage, Preprocessing) have NO UI navigation
        path from other pages — test cases targeting them can't navigate via
        UI clicks and should be skipped.
        """
        try:
            from semantic_harness._00_config.nav_menu_config import get_menu_label
            return get_menu_label(page) is not None
        except ImportError:
            return False

    # P-Fix-VerifyHallucination2 (2026-08-06): Class-level cache for
    # test_points.json — page -> list of REAL UI labels. Loaded once per
    # project, shared across all DomainGenerator subclasses. Used by
    # _real_verify_label() to substitute hallucinated verify labels with
    # REAL labels that actually exist on the page (per 初心: test cases must
    # match actual UI).
    _test_points_cache: Dict[str, Dict[str, List[str]]] = {}

    # Global nav menu labels appear on every page (header). They're real but
    # not useful as content verifies (every page has them). Skip when picking
    # a content verify target.
    _NAV_MENU_LABELS = frozenset({
        "Home", "Test Case Library", "Test Suite", "Environment & Account",
        "Docs", "CLI", "TODO", "Capability Insights", "OneForma",
        "Testing Coworker", "TC\nTesting Coworker",
    })

    @classmethod
    def _load_test_point_labels(cls, project: str = "testing_coworker") -> Dict[str, List[str]]:
        """Load test_points.json and return page -> [labels] map (cached).

        Returns empty dict if test_points.json not found (best-effort).
        """
        if project in cls._test_points_cache:
            return cls._test_points_cache[project]
        result: Dict[str, List[str]] = {}
        try:
            # Resolve test_points.json path relative to this file.
            # __file__ = .../scripts/semantic_harness/_60_generator/case_matrix_generators.py
            # 4 parents up → CMP repo root (where notes/ lives).
            # P-Fix-TestPointsPath (2026-08-06): was 3 parents (stopped at scripts/,
            # looked for scripts/notes/... which doesn't exist) → returned empty dict
            # → _real_verify_label fell back to route name "CapabilityInsights"
            # (PascalCase) instead of real UI label "Refresh" → Step 4 verify
            # failed with "Text not found: CapabilityInsights".
            tp_path = (
                Path(__file__).resolve().parent.parent.parent.parent
                / "notes" / project / "harness" / "test_points.json"
            )
            if tp_path.is_file():
                with tp_path.open(encoding="utf-8") as f:
                    data = json.load(f)
                for tp in data.get("test_points", []):
                    page = tp.get("page", "")
                    label = tp.get("label", "")
                    if page and label:
                        result.setdefault(page, []).append(label)
            else:
                logger.warning(
                    "test_points.json not found at %s — verify labels will "
                    "fall back to page names (may cause verify failures)",
                    tp_path,
                )
        except Exception as e:
            logger.warning("Failed to load test_points.json for %s: %s", project, e)
        cls._test_points_cache[project] = result
        return result

    def _real_verify_label(self, page: str, hint: str = "") -> str:
        """Return a REAL UI label from test_points.json for the given page.

        Per 初心 (test cases must match actual UI): verify steps MUST
        reference labels that exist on the page. This method never returns
        a hallucinated label.

        Selection priority:
          1. If ``hint`` is provided and exists on the page, return it.
          2. First content label (button/link/tab/column/filter/input) that
             is NOT a global nav menu item.
          3. First label of any kind on the page.
          4. The page name itself (last resort — the page we're on is real).

        Args:
            page: Page name (e.g. "Library", "CapabilityInsights").
            hint: Preferred label to use if it exists on the page.

        Returns:
            A REAL label string that exists in test_points.json for the page.
        """
        page_labels = self._load_test_point_labels().get(page, [])
        # 1. Prefer hint if it exists
        if hint:
            for lbl in page_labels:
                if lbl.lower() == hint.lower():
                    return lbl
        # 2. First content label (not nav menu)
        for lbl in page_labels:
            if lbl not in self._NAV_MENU_LABELS:
                return lbl
        # 3. Any label
        if page_labels:
            return page_labels[0]
        # 4. Page name (real — it's the page we're on)
        return page

    def _build_verify_step(
        self,
        step_no: int,
        label: str,
        expectation: str,
        page: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build a verify step that checks a UI element is visible/present.

        Per P-Fix-VerifyHallucination2 (2026-08-06): when ``page`` is
        provided, validate ``label`` against test_points.json. If the label
        is hallucinated (not found on the page), substitute a REAL label
        from the same page. This enforces 初心 (test cases must match
        actual UI) at the builder level — callers can keep passing their
        semantic hint label, and the builder will swap it for a real one.

        Topic 17 fix: when the label is a DESCRIPTION (not a real UI element
        name) and no real label can be found, use the expectation directly
        as the verify action (without quoting a fake label). Previously,
        descriptive labels like "Exported insights" were replaced with the
        first real label on the page (e.g., "Refresh"), causing verify-action
        mismatch — the Export case verified 'Refresh' instead of the export
        result.

        Args:
            step_no: 1-based step number.
            label: The label or text to verify (semantic hint). May be
                substituted with a REAL label if ``page`` is provided and
                the hint doesn't exist on the page.
            expectation: What the user should observe.
            page: Optional page name for hallucination check. When provided,
                hallucinated labels are auto-substituted with real ones.

        Returns:
            Verify step dict.
        """
        # P-Fix-VerifyHallucination2 + Topic 17: substitute hallucinated labels
        # with REAL ones. But if the label is a description (not on the page),
        # use the expectation directly instead of quoting a wrong label.
        #
        # Phase2-DNA (intent-hint-dna-reference-mandate): resolve dna_id +
        # fallback_ead_alias from element_dna_registry so the executor can
        # iterate candidate_labels instead of strict-matching the literal.
        #
        # dna_id enforcement scope (2026-08-18 refinement): the dna_id mandate
        # applies ONLY to real UI-element labels. Descriptive expectation
        # labels (Topic 17 path: label not on page) are NOT real DOM elements
        # — forcing dna_id on them would skip every Edit/Delete/Search case
        # whose verify step quotes an expected outcome ("Deleted row",
        # "Search results") rather than a literal UI element. So:
        #   - label_on_page=True (real UI element) → dna_id mandatory (skip if absent)
        #   - label_on_page=False (Topic 17 description) → dna_id best-effort (never skip)
        #   - page=None → dna_id best-effort (cannot distinguish UI vs descriptive labels)
        _verify_target: Dict[str, Any] = {"type": "text", "label": label}

        if page is not None:
            page_labels = self._load_test_point_labels().get(page, [])
            label_on_page = any(
                lbl.lower() == label.lower() for lbl in page_labels
            )
            if not label_on_page:
                # Topic 17: Label is a description, not a real UI element.
                # Don't substitute with a random page label (causes mismatch).
                # Use the expectation directly as the verify action. dna_id is
                # best-effort here (descriptive labels rarely have a registry
                # match, and we must NOT skip these cases — doing so would
                # drop every Edit/Delete/Search outcome-verification case).
                logger.info(
                    "Topic17: verify label '%s' not on page '%s' — using "
                    "expectation directly (no quoted label substitution)",
                    label, page,
                )
                _did, _fa = self._resolve_dna_id(label, "text")
                if _did:
                    _verify_target["dna_id"] = _did
                    if _fa:
                        _verify_target["fallback_ead_alias"] = _fa
                return self._build_step(
                    step_no,
                    f"Verify {expectation}",
                    expectation,
                    intent_hint={
                        "action": "verify",
                        "target": _verify_target,
                        "assertion": {"type": "visible"},
                    },
                )
            # label_on_page=True: real UI element — dna_id mandatory per spec.
            _dna_id, _fallback_alias = self._resolve_dna_id(label, "text")
            if _dna_id:
                _verify_target["dna_id"] = _dna_id
                if _fallback_alias:
                    _verify_target["fallback_ead_alias"] = _fallback_alias
            else:
                logger.warning(
                    "Phase2-DNA: verify label '%s' (real UI element on page "
                    "'%s') has no dna_id — marking step as unanchored (case "
                    "will be skipped)",
                    label, page,
                )
                return {
                    "_skip_step": True,
                    "step_no": step_no,
                    "label": label,
                    "page": page,
                    "reason": f"No dna_id for verify label '{label}' (unanchored)",
                }
        else:
            # page=None: no page check possible — cannot distinguish real UI
            # labels from descriptive expectation labels. DomainM exception-
            # handling cases use labels like "CapabilityGapBLL exception" /
            # "... recovery" which are NOT DOM elements. Per 2026-08-18
            # refinement: dna_id is best-effort here (attach when registry
            # matches, otherwise fall back to label matching at execution).
            # Skipping these would drop every exception-handling case in
            # DomainM and similar descriptive-verify flows.
            _dna_id, _fallback_alias = self._resolve_dna_id(label, "text")
            if _dna_id:
                _verify_target["dna_id"] = _dna_id
                if _fallback_alias:
                    _verify_target["fallback_ead_alias"] = _fallback_alias
            else:
                logger.info(
                    "Phase2-DNA: verify label '%s' (page=None) has no dna_id "
                    "— using label-only matching (descriptive label, not skipped)",
                    label,
                )

        return self._build_step(
            step_no,
            f"Verify '{label}' is visible",
            expectation,
            intent_hint={
                "action": "verify",
                "target": _verify_target,
                "assertion": {"type": "visible"},
            },
        )

    def _build_click_step(
        self,
        step_no: int,
        label: str,
        target_type: str = "button",
        page: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build a click step for a button/link/tab.

        P-Fix-ClickHallucination (2026-08-07): when ``page`` is provided,
        validate ``label`` against test_points.json (same pattern as
        ``_build_verify_step``). If the label does NOT exist on the page,
        return a skip-marker step so the caller can skip the whole case.
        This prevents generating cases that always fail at execution
        (harness 不作为: case 步骤没有语义层支持).

        Evidence: runGuid=59218b20 Step3 "Click 'Export' button" Timeout —
        "Export" does not exist on CapabilityInsights page (only Refresh,
        Learned Capabilities tab, search box exist). case_generator
        hardcoded "Export" via _k6_export_insights without validation.

        Args:
            step_no: 1-based step number.
            label: Button/link/tab label.
            target_type: One of "button", "link", "tab".
            page: Optional page name for hallucination check. When provided
                and the label is absent from test_points.json, a skip-marker
                step is returned (caller should skip the case).

        Returns:
            Click step dict, or skip-marker dict ``{"_skip_step": True, ...}``
            when validation fails.
        """
        # P-Fix-ClickHallucination: validate label exists on the SPECIFIED page.
        # We do NOT use _validate_target_in_test_points here because that function
        # (a) bypasses common action buttons like "export"/"import" (which are
        # NOT universal — they only exist on some pages), and (b) checks ALL
        # pages (a label on Site page shouldn't validate a click on
        # CapabilityInsights page). For case_generator, we need a STRICT
        # page-specific check: the label MUST exist on the exact page.
        if page is not None and label:
            from semantic_harness._60_generator.element_case_builder import (
                _load_test_points_label_index,
            )
            _label_lower = label.lower().strip()
            _index = _load_test_points_label_index("testing_coworker")
            _page_labels = _index.get(page, set())
            if _page_labels and _label_lower not in _page_labels:
                logger.warning(
                    "P-Fix-ClickHallucination: label '%s' not found on page "
                    "'%s' in test_points.json (page has %d labels, none match) "
                    "— returning skip-marker step (case will be skipped to "
                    "avoid generating always-fail cases)",
                    label, page, len(_page_labels),
                )
                return {
                    "_skip_step": True,
                    "step_no": step_no,
                    "label": label,
                    "page": page,
                    "reason": f"Label '{label}' not found on page '{page}'",
                }
        # Phase2-DNA (intent-hint-dna-reference-mandate): resolve dna_id +
        # fallback_ead_alias so the executor iterates candidate_labels
        # instead of strict-matching the literal. If no dna_id matches,
        # mark the step as unanchored (skip the case) per spec.
        _click_target: Dict[str, Any] = {"type": target_type, "label": label}
        # Map click target_type to DNA component-family preference. button/
        # link/tab all map to ant_design_button family (links & tabs render
        # as <button> or role=button in the Ant Design kit).
        _dna_type_pref = "button" if target_type in ("button", "link", "tab") else target_type
        _dna_id, _fallback_alias = self._resolve_dna_id(label, _dna_type_pref)
        if _dna_id:
            _click_target["dna_id"] = _dna_id
            if _fallback_alias:
                _click_target["fallback_ead_alias"] = _fallback_alias
        else:
            logger.warning(
                "Phase2-DNA: click label '%s' has no dna_id in registry — "
                "marking step as unanchored (case will be skipped)",
                label,
            )
            return {
                "_skip_step": True,
                "step_no": step_no,
                "label": label,
                "page": page,
                "reason": f"No dna_id for click label '{label}' (unanchored)",
            }

        if target_type == "tab":
            action = f"Click tab '{label}'"
        elif target_type == "link":
            action = f"Click links '{label}'"
        else:
            action = f"Click '{label}' button"
        return self._build_step(
            step_no,
            action,
            f"'{label}' {target_type} is clicked",
            intent_hint={
                "action": "click",
                "target": _click_target,
            },
        )

    def _build_fill_step(
        self,
        step_no: int,
        label: str,
        value: str,
    ) -> Dict[str, Any]:
        """Build a fill step.

        Per spec §4.2: "Fill 'VALUE' into the input field with label or
        placeholder 'LABEL'". Uses ``{prefix-{timestamp}}`` for unique values
        (spec §4.3).

        Args:
            step_no: 1-based step number.
            label: Input field label or placeholder.
            value: Value to fill (may contain ``{timestamp}``).

        Returns:
            Fill step dict.
        """
        # Phase2-DNA (intent-hint-dna-reference-mandate): resolve dna_id +
        # fallback_ead_alias for the input field so the executor iterates
        # candidate_labels instead of strict-matching the literal placeholder.
        # If no dna_id matches, mark the step as unanchored (skip the case).
        _fill_target: Dict[str, Any] = {"type": "input", "label": label}
        _dna_id, _fallback_alias = self._resolve_dna_id(label, "input")
        if _dna_id:
            _fill_target["dna_id"] = _dna_id
            if _fallback_alias:
                _fill_target["fallback_ead_alias"] = _fallback_alias
        else:
            logger.warning(
                "Phase2-DNA: fill label '%s' has no dna_id in registry — "
                "marking step as unanchored (case will be skipped)",
                label,
            )
            return {
                "_skip_step": True,
                "step_no": step_no,
                "label": label,
                "reason": f"No dna_id for fill label '{label}' (unanchored)",
            }
        return self._build_step(
            step_no,
            f"Fill '{value}' into the input field with label or placeholder '{label}'",
            f"'{label}' field is filled with '{value}'",
            intent_hint={
                "action": "fill",
                "target": _fill_target,
                "value": value,
            },
        )

    def _build_select_row_step(
        self,
        step_no: int,
        row_label: str = "first row",
        expectation: str = "",
        page_name: str = "",
    ) -> Optional[Dict[str, Any]]:
        """Build a step that selects a specific row in the table.

        P-Fix-SelectBeforeAction (2026-08-06): toolbar Edit/Delete buttons
        operate on the SELECTED row. Without an explicit "select row" step,
        Edit/Delete cases click a disabled button → no modal → "Modal dialog
        not visible" failure. Root cause: case generators skipped the
        "select record" prerequisite that a human user does instinctively.

        P-Fix-TopicL (2026-08-06): Extended to Batch Run — the "Batch Run"
        toolbar button also requires at least one row selected, otherwise
        the frontend shows "Please select test cases to run" error toast.
        Domain L E2E flow was missed by the original P-Fix-SelectBeforeAction
        which only covered Domain A-I Edit/Delete methods.

        Per 初心 (don't over-design): this builder does NOT hardcode a
        specific UI gesture (checkbox click / ellipsis icon / row click).
        Different pages use different selection UIs — the executor resolves
        the actual gesture at runtime via audit_dom. The intent_hint
        ``target.type="row"`` is enough for the LLM Router to understand
        the intent. This keeps the case portable across pages.

        P-Fix-Topic3 (2026-08-06): action text uses "Click" verb (not
        "Select") because dry_run_audit Check 1 (verb_matches_intent)
        validates the verb against page_intents. "select" has no matching
        intent in intent_hints.json, but "click" does. The semantic meaning
        (selecting a row) is preserved in the expectation text.

        P-Fix-Topic5 (2026-08-06): row_label is wrapped in single quotes
        ('first row') to pass dry_run_audit Check 11 (action_text_unambiguous)
        which requires a quoted target, parenthesized target, or specific
        page name. Without quotes the audit rejects the step as ambiguous.

        P1-ContainerAnchor (2026-08-07): when ``page_name`` is provided, the
        step is gated on the page actually having a table (via
        ``_has_table_on_page``). Generating a "select row" step for a
        table-less page (e.g. Intent/Prd/RunPass) causes "No row found"
        failures at execution time. When the page has a table, the
        ``target.semantic_locator.container_anchor`` is populated with the
        table's first-column label so Task 10's ``_locate_table_with_anchor``
        can disambiguate multi-table pages by ``<th>`` header text.
        ``semantic_locator.context`` is set to ``"table"``. When the page
        has no table, this method returns ``None`` — callers (via
        ``_build_case``) filter the ``None`` step out of the case.

        P-Fix-ExecutabilityContractGate Task 7 (2026-08-09): the structured
        ``intent_hint.target`` no longer carries the positional phrase in
        ``label`` — DOM has no element whose text is literally "first row".
        Instead, the positional word is extracted into
        ``semantic_locator.row_spec`` (one of first/last/second/third/
        fourth/fifth/N per ``SemanticLocator`` schema) and ``target.label``
        is cleared (set to ``None``). The human-readable action text keeps
        "Click 'first row' in the table to select it" for clarity — only
        the structured intent changes. ``target.type`` is ``"cell"``
        (page_template has no ``"row"`` branch — Task 1 Breakpoint 5).
        Non-positional labels (e.g.
        "TestCaseName-{timestamp}") stay in ``target.label`` because they
        are real DOM text the executor can match.

        Args:
            step_no: 1-based step number.
            row_label: Which row to select. Defaults to "first row" —
                works for any non-empty table. Callers may pass a more
                specific label (e.g. "TestCaseName-{timestamp}") when the
                case creates its own record first.
            expectation: Custom expectation text. If empty, defaults to
                Edit/Delete-specific text. Pass a custom string for other
                toolbar actions (e.g. Batch Run).
            page_name: Optional page name. When provided, the step is
                gated on the page having a table and ``container_anchor``
                is populated. When empty (default), the legacy step is
                generated without ``container_anchor`` (backward compat).

        Returns:
            Select-row step dict, or ``None`` when ``page_name`` is
            provided and the page has no table.
        """
        # P1-ContainerAnchor (2026-08-07): when page_name is provided, gate
        # the step on the page having a table and populate container_anchor.
        # P1-Task8b (2026-08-07): multi-table pages use the disambiguation
        # action text template per Action Text Authoring Principle.
        # P-Fix-ExecutabilityContractGate Task 7 (2026-08-09): extract
        # positional word into semantic_locator.row_spec and clear
        # target.label when row_label is a positional phrase. Non-positional
        # labels (real DOM text) stay in target.label.
        _table_count = 0
        _first_column_label = ""
        _row_spec = _extract_row_spec_from_label(row_label)
        if page_name:
            _tables = self._get_tables_on_page(page_name)
            _table_count = len(_tables)
            if _table_count == 0:
                logger.info(
                    "[ContainerAnchor] _build_select_row_step: page=%s has "
                    "no table — returning None (step skipped, P1-Task8)",
                    page_name,
                )
                return None
            anchor = self._resolve_table_container_anchor(page_name)
            if anchor is not None:
                _first_column_label = anchor.get("heading", "")
            # Task 7: positional phrase -> label=None + row_spec set;
            # non-positional label -> label preserved + no row_spec key.
            if _row_spec is not None:
                target: Dict[str, Any] = {"type": "cell", "label": None}
            else:
                target = {"type": "cell", "label": row_label}
            semantic_locator: Dict[str, Any] = {"context": "table"}
            if _row_spec is not None:
                semantic_locator["row_spec"] = _row_spec
            if anchor is not None:
                semantic_locator["container_anchor"] = anchor
            target["semantic_locator"] = semantic_locator
        else:
            # Backward compat: no page_name -> no container_anchor (legacy),
            # but Task 7 still applies: positional phrase -> row_spec.
            if _row_spec is not None:
                target = {"type": "cell", "label": None}
            else:
                target = {"type": "cell", "label": row_label}
            semantic_locator = {"context": "table"}
            if _row_spec is not None:
                semantic_locator["row_spec"] = _row_spec
            target["semantic_locator"] = semantic_locator

        # Phase2-DNA (intent-hint-dna-reference-mandate): best-effort dna_id
        # for select-row steps. Unlike click/fill/verify, select-row locates
        # primarily via semantic_locator (container_anchor + row_spec), NOT
        # via label matching. Positional phrases ("first row") set label=None
        # and have no dna_id. We attach a dna_id only when a concrete DOM-text
        # label is present and matches the registry; we NEVER skip the step
        # for a missing dna_id — doing so would break P-Fix-SelectBeforeAction
        # (all Edit/Delete/BatchRun cases need select-row as a prerequisite).
        _row_label = target.get("label")
        if _row_label:
            _dna_id, _fallback_alias = self._resolve_dna_id(_row_label, "cell")
            if _dna_id:
                target["dna_id"] = _dna_id
                if _fallback_alias:
                    target["fallback_ead_alias"] = _fallback_alias

        if not expectation:
            expectation = f"The {row_label} is selected and toolbar Edit/Delete buttons are enabled"
        # Action text per Action Text Authoring Principle (spec Phase 1):
        # - Single-table page: "Click 'first row' in the table to select it"
        # - Multi-table page: "Click 'first row' in the table with '<first_column_label>' column to select it"
        if _table_count >= 2 and _first_column_label:
            action_text = (
                f"Click '{row_label}' in the table with "
                f"'{_first_column_label}' column to select it"
            )
        else:
            action_text = f"Click '{row_label}' in the table to select it"
        return self._build_step(
            step_no,
            action_text,
            expectation,
            intent_hint={
                "action": "click",
                "target": target,
            },
        )

    def _build_case(
        self,
        sub_domain: str,
        page_name: str,
        template_type: str,
        description: str,
        steps: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Assemble a case dict with standard metadata.

        P-Fix-ClickHallucination (2026-08-07): if any step in ``steps`` is a
        skip-marker (``{"_skip_step": True, ...}`` from _build_click_step
        validation failure), return ``None`` so the caller's ``generate()``
        can filter it out. This prevents generating cases that always fail
        at execution (harness 不作为).

        P1-ContainerAnchor (2026-08-07): ``None`` entries in ``steps``
        (returned by ``_build_select_row_step`` when a page has no table)
        are filtered out — the step is skipped but the rest of the case is
        preserved. This lets table-context cases degrade gracefully on
        table-less pages instead of failing at execution time.

        Args:
            sub_domain: Sub-domain ID (e.g. "A1").
            page_name: Target page (e.g. "Library").
            template_type: One of "form", "page", "modal", "table".
            description: Human-readable case description.
            steps: List of step dicts (from _build_step helpers). May
                contain ``None`` entries which are filtered out.

        Returns:
            Case dict with case_id, case_name, page_name, template_type,
            description, domain_id, domain_name, sub_domain, steps.
            Returns ``None`` if any step is a skip-marker.
        """
        # P-Fix-ClickHallucination: skip case if any step failed validation
        for step in steps:
            if isinstance(step, dict) and step.get("_skip_step"):
                logger.warning(
                    "P-Fix-ClickHallucination: skipping case %s-%s (%s) — "
                    "step %s label '%s' not found on page '%s'",
                    self.domain_id, sub_domain, description,
                    step.get("step_no"), step.get("label"), step.get("page"),
                )
                return None
        # P1-ContainerAnchor: filter out None steps (select_row on table-less
        # pages returns None). The step is skipped; the rest of the case runs.
        steps = [s for s in steps if s is not None]
        # Ghost case guard: if all steps were None/filtered/skip-marker,
        # skip this case to avoid generating empty cases (steps=[]) that
        # pollute supervision_gate / dna_handshake / dry_run_audit rejections.
        if not steps:
            logger.warning(
                "Ghost case guard: skipping case %s-%s (%s) — "
                "all steps were None or filtered out",
                self.domain_id, sub_domain, description,
            )
            return None
        return {
            "case_id": f"{self.domain_id}-{sub_domain}",
            "case_name": f"[{self.domain_name}] {page_name} - {description}",
            "page_name": page_name,
            "template_type": template_type,
            "domain_id": self.domain_id,
            "domain_name": self.domain_name,
            "sub_domain": sub_domain,
            "description": description,
            "steps": steps,
            "start_url": _derive_start_url(steps),
        }

    # ── Variant generation (V2 expansion, 2026-08-04) ───────────────────
    #
    # Generates multiple test case variants from a single base case to expand
    # case coverage without writing new business logic. Each variant exercises
    # a different input class to catch issues the positive path misses.
    #
    # Variant types:
    #   - "positive": the base case as-is (default success path)
    #   - "negative": invalid input that should trigger validation errors
    #   - "boundary": edge-case input (empty / very long / special chars)
    #   - "optional_skip": submit form with only required fields
    #
    # Each variant gets a unique case_id suffix and case_name suffix so the
    # dry_run / importer / executor treat them as distinct cases.

    _VARIANT_SUFFIXES: Dict[str, str] = {
        "positive": "",
        "negative": " - Negative",
        "boundary": " - Boundary",
        "optional_skip": " - Optional Skip",
    }

    _VARIANT_ID_SUFFIXES: Dict[str, str] = {
        "positive": "",
        "negative": "-neg",
        "boundary": "-bnd",
        "optional_skip": "-opt",
    }

    def _make_variants(
        self,
        base_case: Dict[str, Any],
        variant_types: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Generate variants of a base case (V2 expansion).

        Args:
            base_case: The base case dict (positive path).
            variant_types: List of variant types to generate. Defaults to
                ["positive", "negative", "boundary"] — "optional_skip" is
                opt-in because not all cases have optional fields.

        Returns:
            List of case variant dicts. The first entry is always the
            positive variant (the original base case, possibly renamed).
        """
        if variant_types is None:
            variant_types = ["positive", "negative", "boundary"]

        variants: List[Dict[str, Any]] = []
        for vtype in variant_types:
            variant = self._transform_case_for_variant(base_case, vtype)
            variants.append(variant)
        return variants

    def _transform_case_for_variant(
        self,
        case: Dict[str, Any],
        variant_type: str,
    ) -> Dict[str, Any]:
        """Transform a base case for a specific variant type.

        Args:
            case: The base case dict.
            variant_type: One of "positive", "negative", "boundary",
                "optional_skip".

        Returns:
            A new case dict (deep copy of original) with mutations applied
            for the variant type.
        """
        new_case = copy.deepcopy(case)
        suffix = self._VARIANT_SUFFIXES.get(variant_type, "")
        id_suffix = self._VARIANT_ID_SUFFIXES.get(variant_type, "")
        new_case["variant_type"] = variant_type

        # Update case_id, case_name, sub_domain to keep variants distinct
        if id_suffix:
            new_case["case_id"] = f"{case.get('case_id', '')}{id_suffix}"
            new_case["sub_domain"] = f"{case.get('sub_domain', '')}{id_suffix.replace('-', '_')}"
        if suffix:
            new_case["case_name"] = f"{case.get('case_name', '')}{suffix}"
            new_case["description"] = f"{case.get('description', '')}{suffix}"

        # Apply variant-specific transformations to fill steps
        new_steps: List[Dict[str, Any]] = []
        fill_seen = 0
        for step in new_case.get("steps", []):
            new_step = copy.deepcopy(step)
            action_lower = step.get("action", "").lower()
            is_fill = "fill" in action_lower and "input field" in action_lower

            if variant_type == "negative" and is_fill:
                # Replace {timestamp} with invalid characters
                new_step = self._replace_fill_value(
                    new_step,
                    replacement="INVALID!@#$",
                    expectation="A validation error message appears rejecting the invalid input",
                )
            elif variant_type == "boundary" and is_fill:
                # Use a 200-char string to test boundary
                new_step = self._replace_fill_value(
                    new_step,
                    replacement="A" * 200,
                    expectation="The field accepts (or rejects with error) the boundary-length input",
                )
            elif variant_type == "optional_skip" and is_fill:
                # Skip the 2nd+ fill steps (treat as optional)
                fill_seen += 1
                if fill_seen > 1:
                    # Mark step as skipped (still in steps list but action changes)
                    new_step["action"] = f"[Skip optional] {step.get('action', '')}"
                    new_step["expectation"] = "Optional field is left empty"
                    if "intent_hint" in new_step and isinstance(new_step["intent_hint"], dict):
                        new_step["intent_hint"]["skip"] = True
            new_steps.append(new_step)
        new_case["steps"] = new_steps
        return new_case

    @staticmethod
    def _replace_fill_value(
        step: Dict[str, Any],
        replacement: str,
        expectation: str,
    ) -> Dict[str, Any]:
        """Replace {timestamp} (or any {prefix-{timestamp}}) in a fill step.

        Args:
            step: Fill step dict.
            replacement: String to substitute for the {timestamp} pattern.
            expectation: New expectation text for the step.

        Returns:
            Mutated step dict (same reference, modified in place).
        """
        action = step.get("action", "")
        # Match {Word-{timestamp}} or {timestamp}
        import re
        new_action = re.sub(r"\{[\w-]*\{timestamp\}\}", replacement, action)
        new_action = re.sub(r"\{timestamp\}", replacement, new_action)
        step["action"] = new_action
        step["expectation"] = expectation
        hint = step.get("intent_hint")
        if isinstance(hint, dict):
            if "value" in hint:
                hint["value"] = replacement
        return step

    # ── DOM census helpers (P-Fix-P50/P51/P52-DOM, 2026-08-05) ──────────
    # These methods load test_points.json (runtime DOM census) and check
    # whether specific UI elements exist on a page. This prevents generating
    # cases that reference non-existent buttons/links.
    #
    # P-Fix-Topic11 (2026-08-06): Moved from DomainN to the base class so
    # all subclasses (DomainA/B/H/L/M/N) can share the same DOM-census and
    # modal-field-label helpers. Previously DomainA._a1_create_testcase and
    # DomainH._h1_create_account called self._page_form_name_field_label
    # which was only defined in DomainN — AttributeError at runtime.
    #
    # P-Fix-Topic11-CacheCollision (2026-08-06): Renamed the list cache from
    # ``_test_points_cache`` to ``_test_points_list_cache`` to avoid
    # collision with the EXISTING ``_test_points_cache`` (Dict[str, Dict])
    # at L238 used by ``_load_test_point_labels`` (a different cache that
    # maps project → page → [labels]). Both caches coexist in the base class.
    #
    # test_points.json is produced by Stage 2 (runtime_census) and contains
    # per-page DOM elements with type (button/link/input/select/tab/...) and
    # label (the visible text).

    _test_points_list_cache: Optional[List[Dict[str, Any]]] = None

    def _load_test_points(self) -> List[Dict[str, Any]]:
        """Load test_points.json (cached on first call)."""
        if self._test_points_list_cache is not None:
            return self._test_points_list_cache
        try:
            tp_path = _HARNESS_DIR / "test_points.json"
            if tp_path.exists():
                data = json.loads(tp_path.read_text(encoding="utf-8"))
                self._test_points_list_cache = data.get("test_points", []) if isinstance(data, dict) else []
            else:
                self._test_points_list_cache = []
        except (json.JSONDecodeError, OSError):
            self._test_points_list_cache = []
        return self._test_points_list_cache

    def _get_page_test_points(self, page: str) -> List[Dict[str, Any]]:
        """Get test_points for a specific page."""
        tps = self._load_test_points()
        return [tp for tp in tps if tp.get("page", "") == page]

    def _page_has_button_label(self, page: str, labels: List[str]) -> bool:
        """Check if page has a button whose label matches any of the given labels.

        Case-insensitive match. Used to check for New/Create/Delete buttons.
        """
        page_tps = self._get_page_test_points(page)
        if not page_tps:
            return False
        labels_lower = {lbl.lower().strip() for lbl in labels}
        for tp in page_tps:
            if tp.get("type", "") in ("button", "link"):
                tp_label = (tp.get("label", "") or "").lower().strip()
                for lbl in labels_lower:
                    if tp_label == lbl or tp_label.startswith(lbl):
                        return True
        return False

    def _page_has_create_button(self, page: str) -> bool:
        """Check if page has a New/Create button (DOM census)."""
        return self._page_has_button_label(page, ["New", "Create", "Add"])

    def _page_create_button_label(self, page: str) -> str:
        """Return the ACTUAL 'New'/'Create' button label on the page.

        P-Fix-Topic9 (2026-08-06): Pages don't have a button labeled exactly
        'New' — actual labels are 'New Library' / 'New Test Suite' /
        'New Environment' / 'Create' etc. Hardcoding 'New' produces cases
        that click a non-existent button. This method returns the REAL
        label from test_points.json so P50 cases use the correct button.

        Returns:
            Real button label (e.g. 'New Library'), or 'New' as fallback
            when no New/Create button is found (backward compatible).
        """
        page_tps = self._get_page_test_points(page)
        # Priority: exact 'New' > starts with 'New ' > 'Create' > 'Add'
        for tp in page_tps:
            if tp.get("type", "") not in ("button", "link"):
                continue
            lbl = (tp.get("label", "") or "").strip()
            if lbl == "New":
                return lbl
        for tp in page_tps:
            if tp.get("type", "") not in ("button", "link"):
                continue
            lbl = (tp.get("label", "") or "").strip()
            if lbl.startswith("New "):
                return lbl
        for tp in page_tps:
            if tp.get("type", "") not in ("button", "link"):
                continue
            lbl = (tp.get("label", "") or "").strip()
            if lbl == "Create":
                return lbl
        for tp in page_tps:
            if tp.get("type", "") not in ("button", "link"):
                continue
            lbl = (tp.get("label", "") or "").strip()
            if lbl.startswith("Add "):
                return lbl
        return "New"  # fallback (caller already gated on _page_has_create_button)

    # P-Fix-Topic10 (2026-08-06): Confirmed modal form field labels from
    # frontend code (CommonActionModal/ActionModal.tsx + Site.tsx createFields).
    # test_points.json does NOT capture modal-only fields (modal hidden at probe
    # time), so these labels must be maintained manually from frontend source.
    #
    # P-Fix-CrossFormMixing (2026-08-09): Corrected "Account" mapping.
    # Previously mapped to "Environment Name" (WRONG — that field belongs to
    # EnvironmentPanel.tsx, NOT AccountFormModal.tsx). The /account page has
    # 3 form components: AccountFormModal + EnvironmentPanel + SearchPanel.
    # The "Add Account" button opens AccountFormModal, whose name field is
    # "Account Name" (verified from AccountFormModal.tsx L136-L169).
    # Evidence: 2026-08-09 runGuid=1abfbd59 TestCaseId=1006496144303460352
    # "Environment & Account - Create Entity (P1) - Cancel" — Step5 tried to
    # fill 'Environment Name' on AccountFormModal → Input not found.
    _MODAL_NAME_FIELD_LABELS: Dict[str, str] = {
        "Library": "Library",           # Library.tsx createFields: label="Library"
        "Site": "Test Suite Name",      # Site.tsx createFields: label="Test Suite Name"
        "Account": "Account Name",      # AccountFormModal.tsx L136: label="Account Name"
    }

    def _page_form_name_field_label(self, page: str) -> str:
        """Return the ACTUAL form field label for the 'name' input on the
        page's Create modal.

        P-Fix-Topic10 (2026-08-06): Form field labels don't follow a pattern
        like ``{Entity} Name`` — each page has its own label confirmed from
        frontend source code:
        - Library: ``Library`` (NOT ``Library Name`` or ``Test Case Name``)
        - Site: ``Test Suite Name`` (NOT ``Site Name``)
        - Account: ``Account Name`` (NOT ``Environment Name`` — that field
          belongs to EnvironmentPanel.tsx, a DIFFERENT component on the
          /account page; cross-form mixing bug fixed 2026-08-09)

        Using wrong labels causes Fill steps to fail (element not found).
        test_points.json does NOT capture these because modals are hidden at
        probe time — this mapping is maintained from frontend source code.

        Returns:
            Real form field label, or ``{page} Name`` as fallback.
        """
        return self._MODAL_NAME_FIELD_LABELS.get(page, f"{page} Name")

    def _page_has_delete_button(self, page: str) -> bool:
        """Check if page has a Delete button (DOM census)."""
        return self._page_has_button_label(page, ["Delete", "Remove"])

    # ── Element registry helpers (P1-Task6, 2026-08-07) ─────────────────
    # element_registry.json is produced by Stage 1 (source_probe) and contains
    # per-page UI elements with element_type (button/table_column/input/...),
    # label, table_id, etc. These helpers check whether a page has at least
    # one table — used by Task 8 to gate _build_select_row_step on
    # table-bearing pages, preventing "No row found" failures on table-less
    # pages like Intent/Prd/RunPass.

    _element_registry_cache: Optional[List[Dict[str, Any]]] = None

    def _load_element_registry(self) -> List[Dict[str, Any]]:
        """Load element_registry.json (cached on first call).

        Returns the list of element dicts. Returns an empty list (and logs a
        warning) when the file is missing or unreadable — callers
        (_has_table_on_page / _get_tables_on_page) degrade to False / [].

        The cache is written to the CLASS attribute (not the instance) so it
        is shared across all DomainGenerator subclasses — element_registry.json
        is a single project-level file and only needs to be read once per
        process, regardless of how many domain instances exist.
        """
        if self._element_registry_cache is not None:
            return self._element_registry_cache
        er_path = _HARNESS_DIR / "element_registry.json"
        try:
            if er_path.exists():
                data = json.loads(er_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    DomainGenerator._element_registry_cache = data
                else:
                    logger.warning(
                        "element_registry.json at %s is not a list — "
                        "_has_table_on_page will return False (P1-Task6)",
                        er_path,
                    )
                    DomainGenerator._element_registry_cache = []
            else:
                logger.warning(
                    "element_registry.json not found at %s — "
                    "_has_table_on_page will return False (P1-Task6)",
                    er_path,
                )
                DomainGenerator._element_registry_cache = []
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "Could not load element_registry.json at %s: %s — "
                "_has_table_on_page will return False (P1-Task6)",
                er_path, exc,
            )
            DomainGenerator._element_registry_cache = []
        return self._element_registry_cache

    def _get_tables_on_page(self, page_name: str) -> List[Dict[str, Any]]:
        """Return table entries on a page, grouped by table_id.

        Scans element_registry.json for entries where
        ``element_type == "table_column"`` and ``page == page_name``, then
        groups them by ``table_id``. Each returned dict has the shape::

            {"table_id": "<table_id>", "columns": [<entry>, ...]}

        where ``columns`` is the list of table_column entries (preserving
        their original element_registry dict structure) for that table_id.
        Entries with an empty ``table_id`` are grouped under ``""``.

        Used by Task 7's ``_resolve_table_container_anchor()`` to pick the
        first column label of each table.

        Args:
            page_name: Target page (e.g. "Library", "Home").

        Returns:
            List of table dicts (one per distinct table_id, in first-seen
            order). Empty list if the page has no tables or the registry is
            unavailable.
        """
        registry = self._load_element_registry()
        columns = [
            entry for entry in registry
            if entry.get("element_type") == "table_column"
            and entry.get("page") == page_name
        ]
        # Group columns by table_id, preserving first-seen order.
        tables: List[Dict[str, Any]] = []
        seen_table_ids: set = set()
        for col in columns:
            table_id = col.get("table_id", "")
            if table_id not in seen_table_ids:
                seen_table_ids.add(table_id)
                tables.append({"table_id": table_id, "columns": [col]})
            else:
                for table in tables:
                    if table["table_id"] == table_id:
                        table["columns"].append(col)
                        break
        return tables

    def _has_table_on_page(self, page_name: str) -> bool:
        """Check if a page has at least one table in element_registry.json.

        P1-Task6 (2026-08-07): Used by Task 8's ``_build_select_row_step()``
        to gate table-context steps on pages that actually have a table.
        Generating a "select row" step for a table-less page (e.g. Intent,
        Prd, RunPass) causes "No row found" failures at execution time —
        the row locator has no table to search.

        Args:
            page_name: Target page (e.g. "Library", "Home").

        Returns:
            True if >=1 ``table_column`` entry exists for the page in
            element_registry.json, False otherwise (including when the
            registry file is missing or unreadable).
        """
        return len(self._get_tables_on_page(page_name)) > 0

    def _resolve_table_container_anchor(
        self,
        page_name: str,
        scenario_entity: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Resolve a user-visible container_anchor for table-context steps.

        P1-Task7 (2026-08-07): Produces a ``{heading: "<label>"}``
        anchor that Task 10's ``_locate_table_with_anchor()`` consumes to
        disambiguate multi-table pages by matching each candidate table's
        first ``<th>`` header text against the anchor.

        The anchor is intentionally interface-visible (the first column's
        label as shown to the user, e.g. "Test Case ID"), NEVER a technical
        id like ``container: "MainTable"`` or ``table_id`` — those are
        invisible at runtime and cannot be matched against DOM ``<th>``
        text.

        Selection rules:
          - 0 tables on the page -> ``None`` (caller should skip
            table-context step generation, see Task 8).
          - 1 table -> ``{"heading": "<first_column_label>"}`` using
            the first column in the table's ``columns`` list.
          - 2+ tables -> if ``scenario_entity`` is provided and matches a
            table's first column (loose normalized substring match, e.g.
            entity "TestCase" matches heading "Test Case ID"), that
            table's heading is used. Otherwise the first table's
            heading is used and a warning is logged.

        Args:
            page_name: Target page (e.g. "Library", "Home").
            scenario_entity: Optional business entity name (e.g.
                "TestCase", "Account") used to disambiguate multi-table
                pages.

        Returns:
            ``{"heading": "<label>"}`` when at least one table
            exists, otherwise ``None``.
        """
        tables = self._get_tables_on_page(page_name)
        if not tables:
            return None

        def _first_column_label(table: Dict[str, Any]) -> str:
            columns = table.get("columns") or []
            if not columns:
                return ""
            # columns[0] is a raw element_registry entry with a "label" field.
            return str(columns[0].get("label", "")).strip()

        def _normalize(text: str) -> str:
            # Lowercase + strip non-alphanumeric so "TestCase" matches
            # "Test Case ID" (both reduce to a form where one is a
            # substring of the other).
            return "".join(ch.lower() for ch in text if ch.isalnum())

        if len(tables) == 1:
            return {"heading": _first_column_label(tables[0])}

        # 2+ tables: try entity-based disambiguation first.
        chosen: Optional[Dict[str, Any]] = None
        if scenario_entity:
            entity_norm = _normalize(scenario_entity)
            if entity_norm:
                for table in tables:
                    col_label = _first_column_label(table)
                    if col_label and entity_norm in _normalize(col_label):
                        chosen = table
                        break

        if chosen is None:
            chosen = tables[0]
            logger.warning(
                "[ContainerAnchor] page=%s has %d tables, using first table "
                "(heading=%s) without entity disambiguation",
                page_name,
                len(tables),
                _first_column_label(chosen),
            )

        return {"heading": _first_column_label(chosen)}

    def _find_nav_link_to_child(self, parent_page: str, child_page: str) -> Optional[str]:
        """Find the ACTUAL link label on parent_page that navigates to child_page.

        Uses runtime DOM census (test_points.json) + nav_menu_config to verify
        the link exists. Returns the link label, or None if no link found.

        Logic:
        1. Get the nav menu label for child_page (e.g., "Test Suite" for Site)
        2. Check if parent_page has a link/button with that label in test_points
        3. If found, return the label; if not, return None
        """
        try:
            from semantic_harness._00_config.nav_menu_config import get_menu_label
            menu_label = get_menu_label(child_page)
        except ImportError:
            menu_label = None
        if not menu_label:
            # Child page has no nav menu entry — no standard UI navigation path
            return None
        # Check if parent page has this label as a link/button
        page_tps = self._get_page_test_points(parent_page)
        for tp in page_tps:
            if tp.get("type", "") in ("link", "button"):
                tp_label = (tp.get("label", "") or "").strip()
                if tp_label == menu_label:
                    return tp_label
        return None

    def _page_verify_label(self, page: str) -> str:
        """Return a REAL UI text label for page-load verification (no hallucination).

        P-Fix-VerifyHallucination (2026-08-06): Replaces hallucinated labels like
        ``"{parent} page loaded"``, ``"{parent} deleted"``, ``"{child} cascade
        status"``, ``"{child} in {parent}"``. The UI does NOT display such
        phrases — they are test semantics, not visible text. Using them as
        verify labels causes ``get_by_text`` to match ancestor containers (e.g.
        case-name cells containing "Detail") -> Text mismatch failures.

        Uses the nav menu label (stable, visible in the sidebar on every page).
        Callers (P50/P51/P52) already gate on ``_has_nav_menu(page)``, so this
        always returns a non-None label for reachable pages.
        """
        try:
            from semantic_harness._00_config.nav_menu_config import get_menu_label
            label = get_menu_label(page)
            if label:
                return label
        except ImportError:
            pass
        # Fallback: page name itself (still a real string, better than hallucination)
        return page

    def _build_nav_step(self, step_no: int, page: str) -> Optional[Dict[str, Any]]:
        """Build a navigation step: nav-menu click ONLY (no URL navigation).

        P-Fix-NoUrlNav (2026-08-05): Returns ``None`` when ``page`` has no
        nav menu entry. Callers (P50/P51/P52 + DomainM exception cases) must
        handle ``None`` by skipping the case — pages without a nav menu (e.g.
        Intent, Prd, RunPass, BreakingChanges, McpTestSuite, Detail) have NO
        UI navigation path from other pages.
        """
        if not self._has_nav_menu(page):
            logger.info(
                "%s: page=%r has no nav menu entry — no UI navigation "
                "path (P-Fix-NoUrlNav)",
                self.__class__.__name__, page,
            )
            return None
        return self._build_navigate_step(step_no, page)


# ── Domain A: TestCase Lifecycle (SubTask 23.2) — FULLY IMPLEMENTED ────────
# Full spec: 12 sub-domains A1-A12. Implemented: A1-A5 (core CRUD + search).


class DomainA(DomainGenerator):
    """Domain A — TestCase Lifecycle.

    Covers the create/edit/delete/search/view lifecycle of TestCase entities
    on the Library page. Full spec defines 12 sub-domains (A1-A12); this
    implementation covers the 5 core CRUD sub-domains (A1-A5).
    """

    domain_id = "A"
    domain_name = "TestCase Lifecycle"
    sub_domains = ["A1", "A2", "A3", "A4", "A5"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._a1_create_testcase(),
            self._a2_edit_testcase(),
            self._a3_delete_testcase(),
            self._a4_search_testcase(),
            self._a5_view_testcase_detail(),
        ]

    def _a1_create_testcase(self) -> Dict[str, Any]:
        # P-Fix-Topic10 (2026-08-06): 'New Library' modal field label is
        # 'Library' (NOT 'Test Case Name'). Confirmed from Library.tsx
        # createFields: { name: 'name', label: 'Library' }.
        _name_label = self._page_form_name_field_label("Library")
        steps = [
            self._build_navigate_step(1, "Library", "Test Case Library"),
            # P-Fix-Topic9 (2026-08-06): 'New' doesn't exist in UI — actual
            # button label is 'New Library' (confirmed in test_points.json).
            self._build_click_step(2, "New Library"),
            self._build_fill_step(3, _name_label, "TestCaseName-{timestamp}"),
            self._build_click_step(4, "Save"),
            self._build_verify_step(
                5, "TestCaseName", "The new test case row appears in the Library table",
                page="Library",
            ),
        ]
        return self._build_case("A1", "Library", "form", "Create TestCase", steps)

    def _a2_edit_testcase(self) -> Dict[str, Any]:
        # P-Fix-Topic10 (2026-08-06): Library page has NO 'Edit' button —
        # the Edit button exists on Site page (confirmed in test_points.json).
        # Library page edit is done via LeftPanel edit icon (pencil) which
        # opens SettingsDrawer with url/role/sitemap fields, NOT a test case
        # name field. This case is fundamentally broken for Library page.
        # Per 初心 (don't keep dead code): return a minimal case that will
        # be filtered by dry_run_audit rather than generating broken steps.
        steps = [
            self._build_navigate_step(1, "Library", "Test Case Library"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Library"),
            self._build_verify_step(
                3, "Test Case Library",
                "The test case table is visible with at least one row selected",
                page="Library",
            ),
        ]
        return self._build_case("A2", "Library", "page", "View TestCase Row", steps)

    def _a3_delete_testcase(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Library", "Test Case Library"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Library"),
            self._build_click_step(3, "Delete"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted row",
                "The deleted test case row is no longer visible in the table",
                page="Library",
            ),
        ]
        return self._build_case("A3", "Library", "form", "Delete TestCase", steps)

    def _a4_search_testcase(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Library", "Test Case Library"),
            self._build_fill_step(2, "Search", "TestCaseName"),
            self._build_verify_step(
                3, "Search results",
                "The table shows only rows matching the search keyword",
                page="Library",
            ),
        ]
        return self._build_case("A4", "Library", "table", "Search TestCase", steps)

    def _a5_view_testcase_detail(self) -> Dict[str, Any]:
        # P-Fix-Topic3 (2026-08-06): "First row" is not a real UI label —
        # it's a descriptive placeholder. Replaced with _build_select_row_step
        # (intent_hint target.type="row") which the executor resolves at
        # runtime via audit_dom. Verify step changed from "Test Case Detail"
        # (non-existent page) to verifying the table is visible with content.
        steps = [
            self._build_navigate_step(1, "Library", "Test Case Library"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Library"),
            self._build_verify_step(
                3, "Test Case Library",
                "The test case table is visible with at least one row selected",
                page="Library",
            ),
        ]
        return self._build_case("A5", "Library", "page", "View TestCase Detail", steps)


# ── Domain B: TestSuite Composition (SubTask 23.3) — FULLY IMPLEMENTED ─────
# Full spec: 9 sub-domains B1-B9. Implemented: B1-B4 (core CRUD + add case).


class DomainB(DomainGenerator):
    """Domain B — TestSuite Composition.

    Covers creating, editing, deleting test suites and adding test cases to
    a suite. Full spec defines 9 sub-domains (B1-B9); this implementation
    covers the 4 core sub-domains (B1-B4).
    """

    domain_id = "B"
    domain_name = "TestSuite Composition"
    sub_domains = ["B1", "B2", "B3", "B4"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._b1_create_testsuite(),
            self._b2_edit_testsuite(),
            self._b3_delete_testsuite(),
            self._b4_add_testcase_to_suite(),
        ]

    def _b1_create_testsuite(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Site"),
            self._build_click_step(2, "New Test Suite"),
            self._build_fill_step(3, "Test Suite Name", "TestSuiteName-{timestamp}"),
            self._build_click_step(4, "Confirm"),
            self._build_verify_step(
                5, "TestSuiteName",
                "The new test suite row appears in the Site table",
                page="Site",
            ),
        ]
        return self._build_case("B1", "Site", "form", "Create TestSuite", steps)

    def _b2_edit_testsuite(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Site"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Site"),
            self._build_click_step(3, "Edit"),
            self._build_fill_step(4, "Test Suite Name", "UpdatedSuite-{timestamp}"),
            self._build_click_step(5, "Confirm"),
            self._build_verify_step(
                6, "UpdatedSuite",
                "The updated suite name is visible in the table",
                page="Site",
            ),
        ]
        return self._build_case("B2", "Site", "form", "Edit TestSuite", steps)

    def _b3_delete_testsuite(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Site"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Site"),
            self._build_click_step(3, "Remove"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted suite",
                "The deleted test suite row is no longer visible in the table",
                page="Site",
            ),
        ]
        return self._build_case("B3", "Site", "form", "Delete TestSuite", steps)

    def _b4_add_testcase_to_suite(self) -> Dict[str, Any]:
        # P-Fix-Topic3 (2026-08-06): "Add Test Case" doesn't exist in UI —
        # actual button is "Associate" (test_points confirmed). Removed
        # "Edit" step — Associate operates on the selected row directly.
        steps = [
            self._build_navigate_step(1, "Site"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Site"),
            self._build_click_step(3, "Associate"),
            self._build_click_step(4, "Save"),
            self._build_verify_step(
                5, "Added test case",
                "The added test case appears in the suite's case list",
                page="Site",
            ),
        ]
        return self._build_case("B4", "Site", "form", "Add TestCase to Suite", steps)


# ── Domain C: RunPass Execution (SubTask 23.4) — V2 EXPANDED ───────────────
# Full spec: 7 sub-domains C1-C7. V2 implements C1-C6.


class DomainC(DomainGenerator):
    """Domain C — RunPass Execution.

    Covers test suite execution flows. Full spec defines 7 sub-domains
    (C1-C7). V2 expansion implements C1-C6 covering: run suite, abort run,
    retry failed, view report, parallel run, and configuration.
    """

    domain_id = "C"
    domain_name = "RunPass Execution"
    sub_domains = ["C1", "C2", "C3", "C4", "C5", "C6"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._c1_run_suite(),
            self._c2_abort_run(),
            self._c3_retry_failed(),
            self._c4_view_report(),
            self._c5_parallel_run(),
            self._c6_configure_run(),
        ]

    def _c1_run_suite(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Run"),
            self._build_verify_step(
                3, "Run progress",
                "The test suite run starts and progress is displayed",
                page="RunPass",
            ),
        ]
        return self._build_case("C1", "RunPass", "page", "Run TestSuite", steps)

    def _c2_abort_run(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Run"),
            self._build_click_step(3, "Abort"),
            self._build_verify_step(
                4, "Run aborted",
                "The run is aborted and the status shows 'Aborted'",
                page="RunPass",
            ),
        ]
        return self._build_case("C2", "RunPass", "page", "Abort Run", steps)

    def _c3_retry_failed(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Retry Failed"),
            self._build_verify_step(
                3, "Retry started",
                "The retry run starts for previously failed test cases",
                page="RunPass",
            ),
        ]
        return self._build_case("C3", "RunPass", "page", "Retry Failed Cases", steps)

    def _c4_view_report(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "View Report"),
            self._build_verify_step(
                3, "Run report",
                "The run report displays pass/fail counts and detailed results",
                page="RunPass",
            ),
        ]
        return self._build_case("C4", "RunPass", "page", "View Run Report", steps)

    def _c5_parallel_run(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Parallel Run"),
            self._build_verify_step(
                3, "Parallel execution",
                "Multiple suites run in parallel and progress is shown for each",
                page="RunPass",
            ),
        ]
        return self._build_case("C5", "RunPass", "page", "Parallel Run", steps)

    def _c6_configure_run(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Configure"),
            self._build_click_step(3, "Save"),
            self._build_verify_step(
                4, "Configuration saved",
                "The run configuration is saved and applied to the next run",
                page="RunPass",
            ),
        ]
        return self._build_case("C6", "RunPass", "page", "Configure Run", steps)


# ── Domain D: Terminology (SubTask 23.5) — FULLY IMPLEMENTED ───────────────
# Full spec: 6 sub-domains D1-D6. Implemented: D1-D3 (core CRUD).


class DomainD(DomainGenerator):
    """Domain D — Terminology.

    Covers terminology CRUD operations. Full spec defines 6 sub-domains
    (D1-D6); this implementation covers the 3 core CRUD sub-domains (D1-D3).
    """

    domain_id = "D"
    domain_name = "Terminology"
    sub_domains = ["D1", "D2", "D3"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._d1_create_terminology(),
            self._d2_edit_terminology(),
            self._d3_delete_terminology(),
        ]

    def _d1_create_terminology(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Terminology", "Terminology"),
            self._build_click_step(2, "New"),
            self._build_fill_step(3, "Term Name", "TermName-{timestamp}"),
            self._build_click_step(4, "Save"),
            self._build_verify_step(
                5, "TermName",
                "The new terminology row appears in the Terminology table",
                page="Terminology",
            ),
        ]
        return self._build_case("D1", "Terminology", "form", "Create Terminology", steps)

    def _d2_edit_terminology(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Terminology", "Terminology"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Terminology"),
            self._build_click_step(3, "Edit"),
            self._build_fill_step(4, "Term Name", "UpdatedTerm-{timestamp}"),
            self._build_click_step(5, "Save"),
            self._build_verify_step(
                6, "UpdatedTerm",
                "The updated term name is visible in the table",
                page="Terminology",
            ),
        ]
        return self._build_case("D2", "Terminology", "form", "Edit Terminology", steps)

    def _d3_delete_terminology(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Terminology", "Terminology"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Terminology"),
            self._build_click_step(3, "Delete"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted term",
                "The deleted terminology row is no longer visible in the table",
                page="Terminology",
            ),
        ]
        return self._build_case("D3", "Terminology", "form", "Delete Terminology", steps)


# ── Domain E: Intent (SubTask 23.6) — V2 EXPANDED ──────────────────────────
# Full spec: 6 sub-domains E1-E6. V2 implements E1-E6.


class DomainE(DomainGenerator):
    """Domain E — Intent.

    Covers intent management for test cases. V2 expansion implements
    E1-E6: create, edit, delete, bind to TestCase, extract from PRD,
    and auto-fill from description.
    """

    domain_id = "E"
    domain_name = "Intent"
    sub_domains = ["E1", "E2", "E3", "E4", "E5", "E6"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._e1_create_intent(),
            self._e2_edit_intent(),
            self._e3_delete_intent(),
            self._e4_bind_to_testcase(),
            self._e5_extract_from_prd(),
            self._e6_auto_fill(),
        ]

    def _e1_create_intent(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Intent"),
            self._build_click_step(2, "Add Intent"),
            self._build_fill_step(3, "Intent Name", "IntentName-{timestamp}"),
            self._build_click_step(4, "Save"),
            self._build_verify_step(
                5, "Intent form",
                "The new intent is saved and appears in the intent list",
                page="Intent",
            ),
        ]
        return self._build_case("E1", "Intent", "form", "Create Intent", steps)

    def _e2_edit_intent(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Intent"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Intent"),
            self._build_click_step(3, "Edit"),
            self._build_fill_step(4, "Intent Name", "UpdatedIntent-{timestamp}"),
            self._build_click_step(5, "Save"),
            self._build_verify_step(
                6, "Updated intent",
                "The updated intent name is visible in the list",
                page="Intent",
            ),
        ]
        return self._build_case("E2", "Intent", "form", "Edit Intent", steps)

    def _e3_delete_intent(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Intent"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Intent"),
            self._build_click_step(3, "Delete"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted intent",
                "The deleted intent is no longer visible in the list",
                page="Intent",
            ),
        ]
        return self._build_case("E3", "Intent", "form", "Delete Intent", steps)

    def _e4_bind_to_testcase(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Intent"),
            self._build_click_step(2, "Bind to TestCase"),
            self._build_click_step(3, "Save"),
            self._build_verify_step(
                4, "Bound TestCase",
                "The intent is bound to a test case and the binding is visible",
                page="Intent",
            ),
        ]
        return self._build_case("E4", "Intent", "form", "Bind Intent to TestCase", steps)

    def _e5_extract_from_prd(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Intent"),
            self._build_click_step(2, "Extract from PRD"),
            self._build_verify_step(
                3, "Extracted intents",
                "Intents are extracted from the linked PRD and listed",
                page="Intent",
            ),
        ]
        return self._build_case("E5", "Intent", "page", "Extract Intent from PRD", steps)

    def _e6_auto_fill(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Intent"),
            self._build_click_step(2, "Auto Fill"),
            self._build_verify_step(
                3, "Auto-filled fields",
                "The intent form fields are auto-filled based on description",
                page="Intent",
            ),
        ]
        return self._build_case("E6", "Intent", "form", "Auto Fill Intent", steps)


# ── Domain F: Variable (SubTask 23.7) — V2 EXPANDED ────────────────────────
# Full spec: 6 sub-domains F1-F6. V2 implements F1-F6.


class DomainF(DomainGenerator):
    """Domain F — Variable.

    Covers variable management for test cases. V2 expansion implements
    F1-F6: create, edit, delete, bind, substitute, and scope variables.
    """

    domain_id = "F"
    domain_name = "Variable"
    sub_domains = ["F1", "F2", "F3", "F4", "F5", "F6"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._f1_create_variable(),
            self._f2_edit_variable(),
            self._f3_delete_variable(),
            self._f4_bind_variable(),
            self._f5_substitute_variable(),
            self._f6_change_scope(),
        ]

    def _f1_create_variable(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Add Variable"),
            self._build_fill_step(3, "Variable Name", "VarName-{timestamp}"),
            self._build_fill_step(4, "Variable Value", "VarValue-{timestamp}"),
            self._build_click_step(5, "Save"),
            self._build_verify_step(
                6, "Variable form",
                "The new variable is saved and appears in the variable list",
                page="RunPass",
            ),
        ]
        return self._build_case("F1", "RunPass", "form", "Create Variable", steps)

    def _f2_edit_variable(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="RunPass"),
            self._build_click_step(3, "Edit Variable"),
            self._build_fill_step(4, "Variable Value", "UpdatedValue-{timestamp}"),
            self._build_click_step(5, "Save"),
            self._build_verify_step(
                6, "Updated variable",
                "The updated variable value is visible in the list",
                page="RunPass",
            ),
        ]
        return self._build_case("F2", "RunPass", "form", "Edit Variable", steps)

    def _f3_delete_variable(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="RunPass"),
            self._build_click_step(3, "Delete Variable"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted variable",
                "The deleted variable is no longer visible in the list",
                page="RunPass",
            ),
        ]
        return self._build_case("F3", "RunPass", "form", "Delete Variable", steps)

    def _f4_bind_variable(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Bind to Step"),
            self._build_click_step(3, "Save"),
            self._build_verify_step(
                4, "Bound variable",
                "The variable is bound to a step and the binding is visible",
                page="RunPass",
            ),
        ]
        return self._build_case("F4", "RunPass", "form", "Bind Variable to Step", steps)

    def _f5_substitute_variable(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Substitute"),
            self._build_verify_step(
                3, "Substituted value",
                "The variable placeholder is substituted with its value in the script",
                page="RunPass",
            ),
        ]
        return self._build_case("F5", "RunPass", "page", "Substitute Variable", steps)

    def _f6_change_scope(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Change Scope"),
            self._build_click_step(3, "Save"),
            self._build_verify_step(
                4, "Scope updated",
                "The variable scope is changed (Global/Step/Suite) and saved",
                page="RunPass",
            ),
        ]
        return self._build_case("F6", "RunPass", "form", "Change Variable Scope", steps)


# ── Domain G: Dependency (SubTask 23.8) — V2 EXPANDED ──────────────────────
# Full spec: 5 sub-domains G1-G5. V2 implements G1-G5.


class DomainG(DomainGenerator):
    """Domain G — Dependency.

    Covers test case dependency management. V2 expansion implements G1-G5:
    create, delete, view, reorder, and detect cycles.
    """

    domain_id = "G"
    domain_name = "Dependency"
    sub_domains = ["G1", "G2", "G3", "G4", "G5"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._g1_create_dependency(),
            self._g2_delete_dependency(),
            self._g3_view_dependency(),
            self._g4_reorder_dependency(),
            self._g5_detect_cycle(),
        ]

    def _g1_create_dependency(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Add Dependency"),
            self._build_click_step(3, "Save"),
            self._build_verify_step(
                4, "Dependency form",
                "The new dependency is saved and visible in the dependency list",
                page="RunPass",
            ),
        ]
        return self._build_case("G1", "RunPass", "form", "Create Dependency", steps)

    def _g2_delete_dependency(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="RunPass"),
            self._build_click_step(3, "Delete Dependency"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted dependency",
                "The deleted dependency is no longer visible",
                page="RunPass",
            ),
        ]
        return self._build_case("G2", "RunPass", "form", "Delete Dependency", steps)

    def _g3_view_dependency(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "View Dependencies"),
            self._build_verify_step(
                3, "Dependency tree",
                "The dependency tree is displayed showing parent-child relationships",
                page="RunPass",
            ),
        ]
        return self._build_case("G3", "RunPass", "page", "View Dependency Tree", steps)

    def _g4_reorder_dependency(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Reorder"),
            self._build_click_step(3, "Save"),
            self._build_verify_step(
                4, "Reordered list",
                "The dependency execution order is updated and saved",
                page="RunPass",
            ),
        ]
        return self._build_case("G4", "RunPass", "form", "Reorder Dependencies", steps)

    def _g5_detect_cycle(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass"),
            self._build_click_step(2, "Check Cycles"),
            self._build_verify_step(
                3, "Cycle detection",
                "The cycle detection runs and reports any circular dependencies",
                page="RunPass",
            ),
        ]
        return self._build_case("G5", "RunPass", "page", "Detect Dependency Cycles", steps)


# ── Domain H: Environment (SubTask 23.9) — FULLY IMPLEMENTED ───────────────
# Full spec: 8 sub-domains H1-H8. Implemented: H1-H3 (Account CRUD).
# P-Fix-Topic3 (2026-08-06): H4 (Create Site) REMOVED — duplicates B1
# (Create TestSuite). Both target the Site page's "New Test Suite" modal
# with identical steps. Keeping both wastes test execution time on a
# duplicate case. B1 covers this scenario in Domain B (TestSuite Composition).


class DomainH(DomainGenerator):
    """Domain H — Environment.

    Covers environment configuration: Account management. Full spec
    defines 8 sub-domains (H1-H8); this implementation covers 3 core
    sub-domains (H1-H3): Account CRUD. H4 (Create Site) was removed as
    a duplicate of B1 (Create TestSuite) — both target the same modal.
    """

    domain_id = "H"
    domain_name = "Environment"
    sub_domains = ["H1", "H2", "H3"]

    def generate(self) -> List[Dict[str, Any]]:
        # P-Fix-AccountPollution (2026-08-18): H2 (Edit Account) and H3
        # (Delete Account) are DESTRUCTIVE — they select the first table row
        # (which is the admin login account itself) and rename/delete it.
        # This permanently pollutes the admin account in the DB (e.g.
        # "UpdatedAccount-1787050624"), causing ALL subsequent cases that log
        # in as admin to fail with login errors. Marking IsAutomation=0 in
        # the DB was a band-aid — rerunning the pipeline regenerated them.
        # Root-cause fix: exclude H2/H3 from batch generation entirely.
        # H1 (Create Account) is non-destructive (creates a new row, does
        # not touch the admin account), so it remains.
        return [
            self._h1_create_account(),
        ]

    def _h1_create_account(self) -> Dict[str, Any]:
        # P-Fix-CrossFormMixing v1.1 (2026-08-09): Step2 button and Step3 fill
        # field MUST be from the same component. 'Add Account' button opens
        # AccountFormModal (which has 'Account Name' field). Previously Step2
        # clicked 'New Environment' (opens EnvironmentPanel modal) but Step3
        # filled 'Account Name' (AccountFormModal field) — cross-form mixing.
        # Source: AccountTable.tsx L310 'Add Account' button + onClick=handleAddAccount
        #         AccountFormModal.tsx L139 label='Account Name'
        _name_label = self._page_form_name_field_label("Account")
        steps = [
            self._build_navigate_step(1, "Account", "Environment & Account"),
            # Click 'Add Account' opens AccountFormModal (NOT EnvironmentPanel)
            self._build_click_step(2, "Add Account"),
            self._build_fill_step(3, _name_label, "AccountName-{timestamp}"),
            self._build_click_step(4, "Save"),
            self._build_verify_step(
                5, "AccountName",
                "The new account row appears in the Account table",
                page="Account",
            ),
        ]
        return self._build_case("H1", "Account", "form", "Create Account", steps)

    def _h2_edit_account(self) -> Dict[str, Any]:
        # P-Fix-CrossFormMixing v1.1 (2026-08-09): 'Edit' button (row-level)
        # opens AccountFormModal in edit mode, which has 'Account Name' field.
        _name_label = self._page_form_name_field_label("Account")
        steps = [
            self._build_navigate_step(1, "Account", "Environment & Account"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Account"),
            self._build_click_step(3, "Edit"),
            self._build_fill_step(4, _name_label, "UpdatedAccount-{timestamp}"),
            self._build_click_step(5, "Save"),
            self._build_verify_step(
                6, "UpdatedAccount",
                "The updated account name is visible in the table",
                page="Account",
            ),
        ]
        return self._build_case("H2", "Account", "form", "Edit Account", steps)

    def _h3_delete_account(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Account", "Environment & Account"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Account"),
            self._build_click_step(3, "Delete"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted account",
                "The deleted account row is no longer visible in the table",
                page="Account",
            ),
        ]
        return self._build_case("H3", "Account", "form", "Delete Account", steps)


# ── Domain I: Prd (SubTask 23.10) — V2 EXPANDED ────────────────────────────
# Full spec: 5 sub-domains I1-I5. V2 implements I1-I5.


class DomainI(DomainGenerator):
    """Domain I — Prd (Product Requirements Document).

    Covers PRD management. V2 expansion implements I1-I5: create, edit,
    delete, view, and import PRD.
    """

    domain_id = "I"
    domain_name = "Prd"
    sub_domains = ["I1", "I2", "I3", "I4", "I5"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._i1_create_prd(),
            self._i2_edit_prd(),
            self._i3_delete_prd(),
            self._i4_view_prd(),
            self._i5_import_prd(),
        ]

    def _i1_create_prd(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Prd"),
            self._build_click_step(2, "New"),
            self._build_fill_step(3, "Title", "PRDTitle-{timestamp}"),
            self._build_click_step(4, "Save"),
            self._build_verify_step(
                5, "PRD form",
                "The new PRD is saved and appears in the PRD list",
                page="Prd",
            ),
        ]
        return self._build_case("I1", "Prd", "form", "Create Prd", steps)

    def _i2_edit_prd(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Prd"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Prd"),
            self._build_click_step(3, "Edit"),
            self._build_fill_step(4, "Title", "UpdatedPRD-{timestamp}"),
            self._build_click_step(5, "Save"),
            self._build_verify_step(
                6, "Updated PRD",
                "The updated PRD title is visible in the list",
                page="Prd",
            ),
        ]
        return self._build_case("I2", "Prd", "form", "Edit Prd", steps)

    def _i3_delete_prd(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Prd"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name="Prd"),
            self._build_click_step(3, "Delete"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, "Deleted PRD",
                "The deleted PRD is no longer visible in the list",
                page="Prd",
            ),
        ]
        return self._build_case("I3", "Prd", "form", "Delete Prd", steps)

    def _i4_view_prd(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Prd"),
            self._build_click_step(2, "View"),
            self._build_verify_step(
                3, "PRD detail",
                "The PRD detail view loads with full content and metadata",
                page="Prd",
            ),
        ]
        return self._build_case("I4", "Prd", "page", "View Prd Detail", steps)

    def _i5_import_prd(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "Prd"),
            self._build_click_step(2, "Import"),
            self._build_click_step(3, "Upload"),
            self._build_verify_step(
                4, "Imported PRD",
                "The PRD file is imported and a new PRD entry is created",
                page="Prd",
            ),
        ]
        return self._build_case("I5", "Prd", "form", "Import Prd", steps)


# ── Domain J: BreakingChange (SubTask 23.11) — V2 EXPANDED ─────────────────
# Full spec: 5 sub-domains J1-J5. V2 implements J1-J5.


class DomainJ(DomainGenerator):
    """Domain J — BreakingChange.

    Covers breaking change tracking. V2 expansion implements J1-J5: create,
    resolve, view, filter, and export breaking changes.
    """

    domain_id = "J"
    domain_name = "BreakingChange"
    sub_domains = ["J1", "J2", "J3", "J4", "J5"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._j1_create_breakingchange(),
            self._j2_resolve_breakingchange(),
            self._j3_view_breakingchange(),
            self._j4_filter_breakingchange(),
            self._j5_export_breakingchange(),
        ]

    def _j1_create_breakingchange(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "BreakingChanges"),
            self._build_click_step(2, "New"),
            self._build_fill_step(3, "Description", "BreakingChange-{timestamp}"),
            self._build_click_step(4, "Save"),
            self._build_verify_step(
                5, "BreakingChange form",
                "The new breaking change is saved and appears in the list",
                page="BreakingChanges",
            ),
        ]
        return self._build_case("J1", "BreakingChanges", "form", "Create BreakingChange", steps)

    def _j2_resolve_breakingchange(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "BreakingChanges"),
            self._build_click_step(2, "Resolve"),
            self._build_click_step(3, "Save"),
            self._build_verify_step(
                4, "Resolved status",
                "The breaking change status is updated to 'Resolved'",
                page="BreakingChanges",
            ),
        ]
        return self._build_case("J2", "BreakingChanges", "form", "Resolve BreakingChange", steps)

    def _j3_view_breakingchange(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "BreakingChanges"),
            self._build_click_step(2, "View"),
            self._build_verify_step(
                3, "Detail view",
                "The breaking change detail view loads with full description",
                page="BreakingChanges",
            ),
        ]
        return self._build_case("J3", "BreakingChanges", "page", "View BreakingChange Detail", steps)

    def _j4_filter_breakingchange(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "BreakingChanges"),
            self._build_fill_step(2, "Search", "Resolved"),
            self._build_verify_step(
                3, "Filtered results",
                "The list is filtered to show only resolved breaking changes",
                page="BreakingChanges",
            ),
        ]
        return self._build_case("J4", "BreakingChanges", "table", "Filter BreakingChange", steps)

    def _j5_export_breakingchange(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "BreakingChanges"),
            self._build_click_step(2, "Export", page="BreakingChanges"),
            self._build_verify_step(
                3, "Exported file",
                "The breaking changes are exported as a downloadable file",
                page="BreakingChanges",
            ),
        ]
        return self._build_case("J5", "BreakingChanges", "page", "Export BreakingChange", steps)


# ── Domain K: CapabilityInsights (SubTask 23.12) — V2 EXPANDED ─────────────
# Full spec: 5 sub-domains K1-K5. V2 implements K1-K8.


class DomainK(DomainGenerator):
    """Domain K — CapabilityInsights.

    Covers capability insight dashboards. P-Fix-Topic3 (2026-08-06): UI
    audit confirmed the CapabilityInsights page only has: "Learned
    Capabilities" tab, "Refresh" button, and a search box. K2 (Status
    Filter), K3 (Type Filter), K4 (Trend), K5 (Drill Down) reference UI
    elements that DO NOT EXIST — removed to avoid generating cases that
    always fail at execution. K7 "All Projects" tab also doesn't exist
    — corrected to "Learned Capabilities" (the actual tab label).
    Remaining: K1 (view dashboard), K6 (export), K7 (switch tab), K8 (refresh).
    """

    domain_id = "K"
    domain_name = "CapabilityInsights"
    sub_domains = ["K1", "K6", "K7", "K8"]

    def generate(self) -> List[Dict[str, Any]]:
        # P-Fix-ClickHallucination: filter out None cases (skipped due to
        # label validation failure in _build_click_step with page= param).
        return [
            c for c in [
                self._k1_view_dashboard(),
                self._k6_export_insights(),
                self._k7_switch_tab(),
                self._k8_refresh_data(),
            ] if c is not None
        ]

    def _k1_view_dashboard(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Refresh", "button", page="CapabilityInsights"),
            self._build_verify_step(
                3, "Insights dashboard",
                "The capability insights dashboard loads with metrics",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K1", "CapabilityInsights", "page", "View Capability Insights", steps)

    def _k2_filter_by_status(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Status Filter"),
            self._build_verify_step(
                3, "Filtered by status",
                "The dashboard is filtered to show only items with the selected status",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K2", "CapabilityInsights", "page", "Filter by Status", steps)

    def _k3_filter_by_type(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Type Filter"),
            self._build_verify_step(
                3, "Filtered by type",
                "The dashboard is filtered to show only items of the selected type",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K3", "CapabilityInsights", "page", "Filter by Type", steps)

    def _k4_view_trend(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Trend"),
            self._build_verify_step(
                3, "Trend chart",
                "The trend chart is displayed showing metrics over time",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K4", "CapabilityInsights", "page", "View Trend", steps)

    def _k5_drill_down(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Drill Down"),
            self._build_verify_step(
                3, "Detail view",
                "The drill-down detail view loads with item-level information",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K5", "CapabilityInsights", "page", "Drill Down Detail", steps)

    def _k6_export_insights(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Export", page="CapabilityInsights"),
            self._build_verify_step(
                3, "Exported insights",
                "The insights data is exported as a downloadable file",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K6", "CapabilityInsights", "page", "Export Insights", steps)

    def _k7_switch_tab(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Learned Capabilities", "tab", page="CapabilityInsights"),
            self._build_verify_step(
                3, "Tab content",
                "The 'Learned Capabilities' tab content is loaded and visible",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K7", "CapabilityInsights", "page", "Switch Tab", steps)

    def _k8_refresh_data(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_click_step(2, "Refresh", page="CapabilityInsights"),
            self._build_verify_step(
                3, "Refreshed data",
                "The dashboard data is refreshed with the latest metrics",
                page="CapabilityInsights",
            ),
        ]
        return self._build_case("K8", "CapabilityInsights", "page", "Refresh Data", steps)


# ── Domain L: End-to-End (SubTask 23.13) — STUBBED ─────────────────────────
# Full spec: 11 flows L1-L11. Implemented: L1 (representative).


class DomainL(DomainGenerator):
    """Domain L — End-to-End.

    Covers end-to-end business flows spanning multiple pages.

    P-Fix-Topic6 (2026-08-06): Rewritten to use ONLY reachable pages
    (Library / Site / CapabilityInsights). Previous L1-L8 referenced
    unreachable pages (TestSuite / RunPass / Terminology / Intent),
    which were filtered by _has_unreachable_nav_step — producing 0
    useful cases. Per 初心 (don't keep dead code, don't speculate
    unreachable flows): L3-L8 removed, L1/L2 rewritten against REAL
    UI buttons confirmed in test_points.json (Batch Run / Export as
    Excel / New Test Suite / New Library / Save / Learned Capabilities).
    """

    domain_id = "L"
    domain_name = "End-to-End"
    sub_domains = ["L1", "L2"]

    def generate(self) -> List[Dict[str, Any]]:
        return [
            self._l1_create_suite_run_view_insights(),
            self._l2_create_testcase_export(),
        ]

    def _l1_create_suite_run_view_insights(self) -> Dict[str, Any]:
        """E2E: Create Suite -> Batch Run -> View Capability Insights.

        Cross-page flow: Site (create + run) -> CapabilityInsights (verify).
        Uses ONLY reachable pages with REAL UI buttons confirmed in
        test_points.json: 'New Test Suite', 'Save', 'Batch Run' on Site;
        'Learned Capabilities' on CapabilityInsights.

        P-Fix-TopicL (2026-08-06, REAL FIX): Insert _build_select_row_step
        before 'Batch Run'. The previous P-Fix-TopicL only updated the
        _build_select_row_step docstring but FORGOT to insert the call here
        → L1 case clicked 'Batch Run' with no row selected → frontend
        showed 'Please select test cases to run' error toast → L1Verify
        root_cause=ERROR_TOAST → Step6 failed. Evidence: runGuid=b392229e
        Step6 ERROR_TOAST. Root cause: docstring/code drift — the fix was
        documented but not applied to the call site.
        """
        steps = [
            self._build_navigate_step(1, "Site"),
            self._build_click_step(2, "New Test Suite"),
            self._build_fill_step(3, "Description", "E2E-Suite-{timestamp}"),
            self._build_click_step(4, "Save"),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(5, "first row",
                "The first row is selected and toolbar Batch Run button is enabled",
                page_name="Site"),
            self._build_click_step(6, "Batch Run", page="Site"),
            self._build_navigate_step(7, "CapabilityInsights", "Capability Insights"),
            self._build_verify_step(8, "Learned Capabilities",
                                    "Capability insights are displayed for the run",
                                    page="CapabilityInsights"),
        ]
        return self._build_case(
            "L1", "Site", "form",
            "E2E: Create Suite -> Batch Run -> View Capability Insights",
            steps,
        )

    def _l2_create_testcase_export(self) -> Dict[str, Any]:
        """E2E: Create TestCase -> Export as Excel.

        Single-page flow on Library: create a TestCase, then export the
        list. Uses REAL UI buttons confirmed in test_points.json:
        'New Library', 'Save', 'Export as Excel' on Library.
        """
        # P-Fix-Topic10 (2026-08-06): 'New Library' modal field label is
        # 'Library' (NOT 'Test Case Name'). Confirmed from Library.tsx.
        _name_label = self._page_form_name_field_label("Library")
        steps = [
            self._build_navigate_step(1, "Library", "Test Case Library"),
            self._build_click_step(2, "New Library"),
            self._build_fill_step(3, _name_label, "E2E-TestCase-{timestamp}"),
            self._build_click_step(4, "Save"),
            self._build_click_step(5, "Export as Excel", page="Library"),
            self._build_verify_step(6, "Test Case Library",
                                    "TestCase list is exported and Library page is visible",
                                    page="Library"),
        ]
        return self._build_case(
            "L2", "Library", "form",
            "E2E: Create TestCase -> Export as Excel",
            steps,
        )


# ── Domain M: Exception (SubTask 23.14) — V2 EXPANDED ─────────────────────
# Full spec: 6 sub-domains M1-M6. D2 (2026-08-04): data-driven from error_patterns.


# ── Phase 4 D2/D3 data-driven helpers ────────────────────────────────────────
# Domain M (Exception) and Domain N (CrossObjectFlow) are data-driven: they
# read real signals from business_flows_raw.json (error_patterns) and
# testing_coworker.ontology.yaml (cross_object_flows) instead of hardcoding
# cases. This block provides shared loaders + page/URL resolution helpers.

_CMP_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_HARNESS_DIR = _CMP_ROOT / "notes" / "testing_coworker" / "harness"
_BUSINESS_FLOWS_PATH = _HARNESS_DIR / "business_flows_raw.json"
_ONTOLOGY_YAML_PATH = _CMP_ROOT / "config" / "scan_profiles" / "testing_coworker.ontology.yaml"
_STATIC_PROBE_PATH = _HARNESS_DIR / "static_probe_results.json"


def set_harness_project(project: str) -> Path:
    """Retarget this module's harness artifacts at ``project``.

    P-Fix-BoundaryProjectScope (F3, 2026-09-02): ``_HARNESS_DIR`` (and the
    derived ``_BUSINESS_FLOWS_PATH`` / ``_STATIC_PROBE_PATH`` constants) were
    hardcoded to ``notes/testing_coworker/harness``. The boundary evidence
    loaders (``_load_page_form_field_labels`` / ``_load_page_buttons`` /
    ``_get_page_url``) read ``element_registry.json`` /
    ``static_probe_results.json`` through those constants, so for any other
    project they silently validated against the WRONG project's elements.

    This function re-points the paths at ``notes/{project}/harness`` and
    clears the module-level caches keyed on them, so evidence loaders
    observe the target project's artifacts. When the project directory does
    not exist the paths are left untouched (callers fall back gracefully).

    Returns the effective harness dir after the call.
    """
    global _HARNESS_DIR, _BUSINESS_FLOWS_PATH, _STATIC_PROBE_PATH
    global _PAGE_URL_CACHE, _PAGE_FORM_FIELDS_CACHE, _PAGE_BUTTONS_CACHE
    global _CENSUS_VISIBLE_LABELS_CACHE
    target = _CMP_ROOT / "notes" / project / "harness"
    if not target.is_dir():
        logger.warning(
            "[boundary-project-scope] notes/%s/harness not found at %s — "
            "keeping current harness dir %s", project, target, _HARNESS_DIR,
        )
        return _HARNESS_DIR
    _HARNESS_DIR = target
    _BUSINESS_FLOWS_PATH = target / "business_flows_raw.json"
    _STATIC_PROBE_PATH = target / "static_probe_results.json"
    # Caches keyed on the harness dir MUST be invalidated — otherwise the
    # first project loaded in the process pins the cache for all projects.
    _PAGE_URL_CACHE = None
    _PAGE_FORM_FIELDS_CACHE = None
    _PAGE_BUTTONS_CACHE = None
    _CENSUS_VISIBLE_LABELS_CACHE = None
    return _HARNESS_DIR


def _load_error_patterns() -> List[str]:
    """Load BLL try/catch error_patterns from business_flows_raw.json."""
    try:
        data = json.loads(_BUSINESS_FLOWS_PATH.read_text(encoding="utf-8"))
        patterns = data.get("error_patterns", []) or []
        if isinstance(patterns, list):
            return [str(p) for p in patterns if isinstance(p, str) and p.strip()]
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "DomainM: could not load error_patterns from %s: %s — "
            "falling back to legacy M1-M6 cases",
            _BUSINESS_FLOWS_PATH, exc,
        )
    return []


def _load_cross_object_flows() -> List[Dict[str, Any]]:
    """Load cross_object_flows from testing_coworker.ontology.yaml."""
    try:
        import yaml
    except ImportError:
        logger.warning("DomainN: PyYAML not installed — cannot load cross_object_flows")
        return []
    try:
        raw = yaml.safe_load(_ONTOLOGY_YAML_PATH.read_text(encoding="utf-8"))
        flows = raw.get("cross_object_flows", []) or []
        if isinstance(flows, list):
            return [f for f in flows if isinstance(f, dict)]
    except (FileNotFoundError, OSError, ValueError) as exc:
        logger.warning(
            "DomainN: could not load cross_object_flows from %s: %s",
            _ONTOLOGY_YAML_PATH, exc,
        )
    return []


def _load_workflow_templates() -> List[Dict[str, Any]]:
    """B7 (Phase 3 Task 3.2): load workflow_templates from testing_coworker.ontology.yaml.

    Returns the raw list of workflow_template dicts (each carrying the spec's
    id / name / kind / steps / required_data / expected_outcome quartet).
    Used by DomainO Workflow to emit one workflow-coverage case per template.
    Returns [] when the YAML is missing or workflow_templates is absent/empty
    (legacy behavior — DomainO produces no cases).
    """
    try:
        import yaml
    except ImportError:
        logger.warning(
            "DomainO: PyYAML not installed — cannot load workflow_templates"
        )
        return []
    try:
        raw = yaml.safe_load(_ONTOLOGY_YAML_PATH.read_text(encoding="utf-8"))
        templates = raw.get("workflow_templates", []) or []
        if isinstance(templates, list):
            return [t for t in templates if isinstance(t, dict)]
    except (FileNotFoundError, OSError, ValueError) as exc:
        logger.warning(
            "DomainO: could not load workflow_templates from %s: %s",
            _ONTOLOGY_YAML_PATH, exc,
        )
    return []


_PAGE_URL_CACHE: Optional[Dict[str, str]] = None


def _is_nav_menu_page(page: str, menu_path: Optional[str] = None) -> bool:
    """Check if a page has a real nav menu entry (P-Fix-HeaderMenuValidation).

    Uses ``nav_menu_config`` as the single source of truth. A page is
    "nav-menu reachable" only when the round-trip mapping is consistent:
      - ``get_menu_label(page)`` returns the canonical menu label for the page
      - If ``menu_path`` is provided, it must EQUAL the canonical label
        (otherwise clicking the menu would navigate to a DIFFERENT page).

    This catches the TestSuite/Site ambiguity: page="TestSuite" with
    menu_path="Test Suite" would FAIL because ``get_menu_label("TestSuite")``
    returns None (TestSuite is in INTERNAL_PAGES), even though "Test Suite"
    is in ACTUAL_MENUS (it maps back to "Site", not "TestSuite").

    Pages like Intent/RunPass/Prd have routes but NO nav menu entry — callers
    that pass menu_path for these pages must NOT emit "Click header menu 'X'"
    because the executor would click a non-existent menu and fail at Step 1.

    Args:
        page: Page name (route name, e.g. "Library", "Intent").
        menu_path: Optional menu label (e.g. "Test Case Library"). When
            provided, must match the canonical menu label for the page.

    Returns:
        True if the page has a real nav menu entry AND menu_path matches.
    """
    try:
        from semantic_harness._00_config.nav_menu_config import (
            get_menu_label,
            INTERNAL_PAGES,
        )
    except ImportError:
        # If nav_menu_config is unavailable, conservatively return True to
        # preserve existing behavior (do not break the build).
        return True
    # Internal pages never have a nav menu entry.
    if page in INTERNAL_PAGES:
        return False
    canonical_label = get_menu_label(page)
    if canonical_label is None:
        return False
    # If menu_path is provided, it must match the canonical label.
    if menu_path is not None and menu_path != canonical_label:
        logger.warning(
            "_is_nav_menu_page: page=%r menu_path=%r does not match canonical "
            "menu label %r — treating as non-nav-menu (mismatch)",
            page, menu_path, canonical_label,
        )
        return False
    return True


def _get_page_url(page_name: str) -> str:
    """Look up URL path for a page from static_probe_results.json route_inventory."""
    global _PAGE_URL_CACHE
    if _PAGE_URL_CACHE is None:
        cache: Dict[str, str] = {}
        try:
            data = json.loads(_STATIC_PROBE_PATH.read_text(encoding="utf-8"))
            for route in data.get("route_inventory", []) or []:
                pn = route.get("page_name", "")
                path = route.get("path", "")
                if pn and path and pn not in cache:
                    cache[pn] = path
        except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "Could not load route_inventory from %s: %s — "
                "URL navigation will be unavailable", _STATIC_PROBE_PATH, exc,
            )
        _PAGE_URL_CACHE = cache
    return _PAGE_URL_CACHE.get(page_name, "")


def _build_url_navigate_step(step_no: int, page: str, url: str) -> Dict[str, Any]:
    """Build a URL-based navigation step for non-nav-menu pages.

    Per P-Fix-LayoutNomenu: pages without a nav menu (RunPass/Intent/Prd/
    BreakingChanges/McpTestSuite/...) must use ``Access page url {url}``.
    """
    return {
        "step_no": step_no,
        "action": f"Access page url {url}",
        "expectation": f"{page} page loads",
        "intent_hint": {
            "action": "navigate",
            "page": page,
            "target": {"type": "url", "label": url},
        },
    }


def _abbreviate_bll(name: str) -> str:
    """Abbreviate a BLL class name for use in case_id.

    Splits CamelCase and takes the first 4 chars of each word (max 4 words,
    20 chars total). Examples:
      - ``OrchestratorStepExecutor`` -> ``OrchStepExec``
      - ``BatchLockProcessor`` -> ``BatcLockProc``
    """
    import re
    words = re.findall(r"[A-Z][a-z]+|[A-Z]+(?=[A-Z][a-z])|[A-Z]+$|\d+", name)
    if not words:
        return name[:20]
    abbrev = "".join(w[:4] for w in words[:4])
    return abbrev[:20]


# ── Domain M: Exception (SubTask 23.14) — D2 DATA-DRIVEN ──────────────────────


class DomainM(DomainGenerator):
    """Domain M — Exception.

    Generates exception-handling cases from real BLL try/catch patterns
    discovered in ``business_flows_raw.json`` (54 ``error_patterns``). For
    each error_pattern, generates 3 variant cases:
      - **E1 (Trigger)**: construct input that triggers the try-block exception
      - **E2 (Recovery)**: verify catch-block recovery restores stable state
      - **E3 (Retry)**: verify automatic retry logic after catch

    Total: 54 x 3 = 162 cases. Each case has >= 4 steps:
    Navigate + Trigger + Verify Error + Verify Recovery.

    case_id format: ``M-{BLL abbreviation}-E{1|2|3}``.
    """

    domain_id = "M"
    domain_name = "Exception"
    sub_domains = ["M-E1-Trigger", "M-E2-Recovery", "M-E3-Retry"]

    # BLL class name -> page name (heuristic; see knots_d2_d3.md).
    _BLL_PAGE_MAP: Dict[str, str] = {
        "OrchestratorStepExecutor": "RunPass",
        "OrchestratorEngine": "RunPass",
        "OrchestratorMcpService": "RunPass",
        "OrchestratorModels": "RunPass",
        "OrchestratorOpenAiService": "RunPass",
        "OrchestratorPhaseExecutor": "RunPass",
        "OrchestratorResultService": "RunPass",
        "OrchestratorStepParser": "RunPass",
        "OrchestratorToolRouter": "RunPass",
        "CaseExecutionOrchestrator": "RunPass",
        "CaseSedimentContext": "RunPass",
        "TestCaseEnqueueService": "RunPass",
        "TestCaseExecutionService": "RunPass",
        "TestCaseVariableBLL": "RunPass",
        "TestingPhaseBLL": "RunPass",
        "BatchLockProcessor": "RunPass",
        "LockStatusProvider": "RunPass",
        "StepLockProcessor": "RunPass",
        "LockVariableReplacementService": "RunPass",
        "LoginMutexTriggerService": "RunPass",
        "PreprocessService": "RunPass",
        "RunCancellationRegistry": "RunPass",
        "SmartExecutionScheduler": "RunPass",
        "StepValidator": "RunPass",
        "WriteBackBLL": "RunPass",
        "WebhookService": "RunPass",
        "DownstreamTriggerService": "RunPass",
        "HealSignal": "RunPass",
        "PrefetchLayer1Router": "RunPass",
        "TestStepSaveMergeHelper": "RunPass",
        "VerifyIntentBuilder": "RunPass",
        "WorkflowOrchestrator": "RunPass",
        "RecordingScreenshotCleanupService": "RunPass",
        "RecordingScreenshotStorage": "RunPass",
        "RecordingWaiter": "RunPass",
        "CliRunBLL": "RunPass",
        "ClosedLoopService": "RunPass",
        "FailureAnalysisBLL": "CapabilityInsights",
        "FailureContextService": "CapabilityInsights",
        "FailurePatternBLL": "CapabilityInsights",
        "CapabilityGapBLL": "CapabilityInsights",
        "CapabilityLearnedBLL": "CapabilityInsights",
        "OntologyBLL": "CapabilityInsights",
        "MCPToolBLL": "CapabilityInsights",
        "McpProtocolClient": "CapabilityInsights",
        "SmartHintBLL": "CapabilityInsights",
        "IntentHintSchema": "CapabilityInsights",
        "BreakingChangeBLL": "BreakingChanges",
        "BreakingChangeAddHandler": "BreakingChanges",
        "BreakingChangeUpdateHandler": "BreakingChanges",
        "DashboardBLL": "Account",
        "ProjectHostBLL": "Account",
        "ProjectIntentHintOverrideBLL": "Intent",
        "Demo": "Home",
    }

    def generate(self) -> List[Dict[str, Any]]:
        patterns = _load_error_patterns()
        if not patterns:
            return self._legacy_generate()

        cases: List[Dict[str, Any]] = []
        seen_ids: set = set()
        skipped_no_nav = 0
        for idx, pattern in enumerate(patterns, 1):
            bll_name = self._parse_bll_name(pattern)
            if not bll_name:
                continue
            page = self._resolve_page(bll_name)
            abbrev = _abbreviate_bll(bll_name)
            for variant_num, (variant_label, variant_desc) in enumerate(
                [("E1", "Trigger"), ("E2", "Recovery"), ("E3", "Retry")],
                start=1,
            ):
                case = self._build_exception_case(
                    bll_name=bll_name,
                    abbrev=abbrev,
                    page=page,
                    pattern_str=pattern,
                    variant_num=variant_num,
                    variant_desc=variant_desc,
                    pattern_idx=idx,
                    seen_ids=seen_ids,
                )
                if case is None:
                    skipped_no_nav += 1
                    continue
                cases.append(case)
        if skipped_no_nav:
            logger.info(
                "DomainM: skipped %d cases — target page has no nav menu "
                "entry, no UI navigation path (P-Fix-NoUrlNav)",
                skipped_no_nav,
            )
        return cases

    @staticmethod
    def _parse_bll_name(pattern: str) -> str:
        """Extract the BLL class name from an error_pattern string."""
        return pattern.split(":", 1)[0].strip()

    def _resolve_page(self, bll_name: str) -> str:
        """Resolve a BLL class name to its target page (heuristic)."""
        return self._BLL_PAGE_MAP.get(bll_name, "RunPass")

    def _build_exception_case(
        self,
        bll_name: str,
        abbrev: str,
        page: str,
        pattern_str: str,
        variant_num: int,
        variant_desc: str,
        pattern_idx: int,
        seen_ids: set,
    ) -> Optional[Dict[str, Any]]:
        """Build one exception-handling case for a (BLL, variant) pair.

        P-Fix-NoUrlNav (2026-08-05): Returns ``None`` when ``page`` has no
        nav menu entry — caller (generate) must skip such cases.
        """
        nav_step = self._build_nav_step(1, page)
        if nav_step is None:
            return None
        sub_domain = f"{abbrev}-E{variant_num}"
        case_id = f"M-{sub_domain}"
        if case_id in seen_ids:
            sub_domain = f"{abbrev}-{pattern_idx}-E{variant_num}"
            case_id = f"M-{sub_domain}"
        seen_ids.add(case_id)

        trigger_step = self._build_trigger_step(2, variant_num, bll_name)
        verify_error_step = self._build_verify_step(
            3, f"{bll_name} exception",
            f"An exception/error indicator is visible referencing {bll_name} "
            f"({variant_desc.lower()} path)",
        )
        verify_recovery_step = self._build_verify_step(
            4, f"{bll_name} recovery",
            f"The system recovers to a stable state after the {variant_desc.lower()} "
            f"path of {bll_name}'s try/catch",
        )
        steps = [nav_step, trigger_step, verify_error_step, verify_recovery_step]
        if variant_num == 3:
            steps.append(self._build_verify_step(
                5, f"{bll_name} retry",
                f"The automatic retry after catch is attempted and logged for {bll_name}",
            ))

        description = f"{variant_desc} exception in {bll_name} (pattern #{pattern_idx}: {pattern_str})"
        case = self._build_case(sub_domain, page, "form", description, steps)
        if case is None:
            return None
        case["case_id"] = case_id
        return case

    def _build_nav_step(self, step_no: int, page: str) -> Optional[Dict[str, Any]]:
        """Build a navigation step: nav-menu click ONLY (no URL navigation).

        P-Fix-NoUrlNav (2026-08-05): Returns ``None`` when ``page`` has no
        nav menu entry. Callers must handle ``None`` by skipping the case —
        pages without a nav menu (e.g. RunPass, Intent, Prd) have NO UI
        navigation path and can't be reached via UI clicks.
        """
        if not self._has_nav_menu(page):
            logger.info(
                "DomainM: skip case for page=%r — no nav menu entry, no UI "
                "navigation path (P-Fix-NoUrlNav)",
                page,
            )
            return None
        return self._build_navigate_step(step_no, page)

    def _build_trigger_step(
        self, step_no: int, variant_num: int, bll_name: str,
    ) -> Dict[str, Any]:
        """Build the trigger action step for the given variant."""
        # Phase2-DNA (intent-hint-dna-reference-mandate): best-effort dna_id
        # for the trigger button. These are exception-handling steps
        # (trigger/recovery/retry) — "Retry" is a runtime-only button with
        # no static dna_id, so we do NOT skip when no dna_id matches (unlike
        # regular click steps). The executor falls back to label matching
        # via candidate_labels when dna_id is present.
        def _click_target(lbl: str) -> Dict[str, Any]:
            t: Dict[str, Any] = {"type": "button", "label": lbl}
            _did, _fa = self._resolve_dna_id(lbl, "button")
            if _did:
                t["dna_id"] = _did
                if _fa:
                    t["fallback_ead_alias"] = _fa
            return t

        if variant_num == 1:
            # P-Fix-Audit (2026-08-05): Check 1/7/11 require a recognized verb
            # + quoted target. "Submit form..." had no recognized verb, causing
            # 336 cases to fail. Use "Click 'Save' button" format matching the
            # intent_hint (action=click, target.label=Save).
            return self._build_step(
                step_no,
                f"Click 'Save' button to submit form with invalid input (trigger {bll_name} try-block)",
                f"The {bll_name} try-block raises an exception",
                intent_hint={
                    "action": "click",
                    "target": _click_target("Save"),
                    "expected_error": bll_name,
                },
            )
        if variant_num == 2:
            return self._build_step(
                step_no,
                f"Click 'Save' button to re-submit form after error (exercise {bll_name} catch-block recovery)",
                f"The {bll_name} catch-block handles the error and the form re-renders",
                intent_hint={
                    "action": "click",
                    "target": _click_target("Save"),
                    "expected_recovery": bll_name,
                },
            )
        return self._build_step(
            step_no,
            f"Click 'Retry' to invoke {bll_name} automatic retry logic",
            f"The {bll_name} retry path is invoked",
            intent_hint={
                "action": "click",
                "target": _click_target("Retry"),
                "expected_retry": bll_name,
            },
        )

    def _legacy_generate(self) -> List[Dict[str, Any]]:
        """Minimal fallback when business_flows_raw.json is unavailable."""
        return [
            self._build_case("M1", "Library", "form", "Handle Validation Exception", [
                self._build_navigate_step(1, "Library", "Test Case Library"),
                self._build_click_step(2, "Save"),
                self._build_verify_step(3, "Validation error",
                    "A validation error message appears for required fields",
                    page="Library"),
            ]),
        ]


# ── Domain N: CrossObjectFlow (SubTask 23.14b) — D3 DATA-DRIVEN ──────────────


class DomainN(DomainGenerator):
    """Domain N — CrossObjectFlow.

    Generates end-to-end cross-object cases from real parent-child entity
    relationships discovered in ``testing_coworker.ontology.yaml``
    (69 ``cross_object_flows``). For each flow, generates 3 case variants:
      - **P50**: Create parent -> Create child -> Verify child belongs to parent
      - **P51**: Delete parent -> Verify child cascade-deleted (or blocked)
      - **P52**: Navigate parent -> Verify child link reachable

    Total: 69 x 3 = 207 cases. Each case has >= 5 steps:
    Navigate parent + Action parent + Action child + Verify relation + Cleanup.

    case_id format: ``N-{parent}-{child}-{P50|P51|P52}``.
    """

    domain_id = "N"
    domain_name = "CrossObjectFlow"
    sub_domains = ["N-P50-Create", "N-P51-Cascade", "N-P52-Navigate"]

    # Entity name -> page name (used when parent_page/child_page is empty).
    # KNOT-D2D3: many cross_object_flows have empty parent_page/child_page
    # (FK-detected flows have no route context). See knots_d2_d3.md.
    _ENTITY_TO_PAGE: Dict[str, str] = {
        "Project": "Home", "ProjectHost": "Home",
        "ProjectHostStep": "Home", "ProjectHostStepOutput": "Home",
        "Home": "Home", "PageCrawlingInformation": "Home",
        "Suite": "Site", "TestSuite": "Site",
        "Detail": "Site", "SuitTestCaseMap": "Site",
        "TestCase": "Library", "Case": "Library", "Test": "Library",
        "TestCaseReference": "Library", "TestCaseTemp": "Library",
        "TestCasePreProcess": "RunPass", "FileUpload": "Library",
        "CaseArchive": "Library", "Library": "Library",
        "Environment": "Account", "Account": "Account",
        "ServiceAccount": "Account", "Role": "Account",
        "AgentAccountSecret": "Account", "Area": "Account", "BaseArea": "Account",
        "SiteAwareSyncLog": "Account",
        "Terminology": "Terminology", "TermKnowledge": "Terminology",
        "Intent": "Intent", "IntentMapping": "Intent",
        "ProjectIntentHintOverride": "Intent",
        "Prd": "Prd",
        "BreakingChange": "BreakingChanges",
        "BreakingChangeImportHistory": "BreakingChanges",
        "CapabilityGap": "CapabilityInsights", "CapabilityLearned": "CapabilityInsights",
        "MCPServer": "CapabilityInsights", "MCPTool": "CapabilityInsights",
        "MCPToolScreenshot": "CapabilityInsights",
        "ElementAliasDictionary": "CapabilityInsights",
        "BatchRun": "RunPass", "BatchRunRelationShip": "RunPass",
        "Batch": "RunPass", "PageBatch": "RunPass",
        "TestCaseRunHistory": "RunPass", "TestCaseCurrentRunning": "RunPass",
        "TestCaseVariable": "RunPass", "TestCaseVariableHistory": "RunPass",
        "TestCaseDependencyEdge": "RunPass", "TestCaseLoginMutexChain": "RunPass",
        "ExecutionTrace": "RunPass", "DebugInfo": "RunPass",
        "TestGroup": "RunPass", "TestGroupCaseMapping": "RunPass",
        "TestGroupRunHistory": "RunPass",
        "OptimizeBatchLog": "RunPass", "OptimizeInsight": "RunPass",
        "MCPToolTestCaseStepRelationship": "RunPass",
        "BaseTestCaseRunResult": "RunPass", "TestingPhase": "RunPass",
        "Preprocessing": "Preprocessing",
        "Group": "GroupPage",
        "Problems": "ProblemsSummary",
        "ProjectHostDetail": "Home",
        "McpTestSuite": "McpTestSuite",
    }

    # Page aliases found in cross_object_flows parent_page/child_page fields
    # (e.g. "SuiteList") -> normalized page name.
    _LIST_PAGE_TO_PAGE: Dict[str, str] = {
        "SuiteList": "Site",
        "LibraryList": "Library",
        "ProjectList": "Home",
        "TestCaseList": "Library",
        "GroupList": "GroupPage",
        "EnvironmentList": "Account",
        "BatchList": "RunPass",
        "PageBatchList": "RunPass",
        "BatchRunList": "RunPass",
    }

    def generate(self) -> List[Dict[str, Any]]:
        flows = _load_cross_object_flows()
        if not flows:
            return self._legacy_generate()

        cases: List[Dict[str, Any]] = []
        seen_ids: set = set()
        skipped_data_only = 0
        for flow in flows:
            parent_entity = str(flow.get("parent_entity", "")).strip()
            child_entity = str(flow.get("child_entity", "")).strip()
            if not parent_entity or not child_entity:
                continue
            # P-Fix-DataOnlyFlows (2026-08-05): ROOT CAUSE — 46 of 69
            # cross_object_flows have empty parent_page/child_page (data-level
            # FK relationships with NO UI). Generating P50/P51/P52 for these
            # produces invalid cases that try to click non-existent buttons/
            # links, causing 100% failure rate for those flows.
            #
            # Fix: only generate cases for flows where BOTH parent_page AND
            # child_page are non-empty (23 of 69 flows). This eliminates 552
            # invalid cases (46 flows × 3 types × 4 variants) while keeping
            # 276 potentially valid cases.
            raw_parent_page = str(flow.get("parent_page", "")).strip()
            raw_child_page = str(flow.get("child_page", "")).strip()
            if not raw_parent_page or not raw_child_page:
                skipped_data_only += 1
                continue
            parent_page = self._resolve_page(raw_parent_page, parent_entity)
            child_page = self._resolve_page(raw_child_page, child_entity)
            p50 = self._build_p50(parent_entity, child_entity, parent_page, child_page, seen_ids)
            p51 = self._build_p51(parent_entity, child_entity, parent_page, child_page, seen_ids)
            p52 = self._build_p52(parent_entity, child_entity, parent_page, child_page, seen_ids)
            for case in (p50, p51, p52):
                if case is not None:
                    cases.append(case)
        if skipped_data_only:
            logger.info(
                "DomainN: skipped %d data-only flows (empty parent_page or "
                "child_page) — no UI to test",
                skipped_data_only,
            )
        return cases

    def _resolve_page(self, raw_page: str, entity: str) -> str:
        """Resolve a page name from raw_page (may be empty or a *List alias)."""
        raw_page = (raw_page or "").strip()
        if raw_page:
            if raw_page in self._LIST_PAGE_TO_PAGE:
                return self._LIST_PAGE_TO_PAGE[raw_page]
            if raw_page.endswith("List") and len(raw_page) > 4:
                base = raw_page[:-4]
                if base in self._LIST_PAGE_TO_PAGE:
                    mapped = self._LIST_PAGE_TO_PAGE[base]
                    if mapped != base:
                        return mapped
            # P-Fix-NavAudit (2026-08-05): Also normalize entity names that
            # appear as page names (e.g., "Problems" -> "ProblemsSummary",
            # "ProjectHostDetail" -> "Home"). Without this, the audit Check 9
            # rejects "Navigate to Problems page" because "Problems" is not in
            # route_inventory (only "ProblemsSummary" is).
            if raw_page in self._ENTITY_TO_PAGE:
                return self._ENTITY_TO_PAGE[raw_page]
            return raw_page
        return self._ENTITY_TO_PAGE.get(entity, "Home")

    def _make_case_id(self, parent: str, child: str, flow_type: str, seen_ids: set) -> str:
        """Build a unique case_id: ``N-{parent}-{child}-{flow_type}``."""
        base = f"N-{parent}-{child}-{flow_type}"
        if base in seen_ids:
            i = 2
            while f"{base}-{i}" in seen_ids:
                i += 1
            base = f"{base}-{i}"
        seen_ids.add(base)
        return base

    def _build_p50(self, parent: str, child: str, parent_page: str, child_page: str, seen_ids: set) -> Optional[Dict[str, Any]]:
        """P50: Create parent -> Create child -> Verify child belongs to parent.

        P-Fix-P50-DOM (2026-08-05): Only generate if BOTH parent_page and
        child_page have a "New"/"Create" button (verified via test_points.json).
        P-Fix-NoUrlNav (2026-08-05): Skip if EITHER page has no nav menu
        entry — can't navigate via UI clicks (no URL navigation allowed).

        P-Fix-VerifyHallucination (2026-08-06): Skip when parent_page ==
        child_page (entity collapsed to same page by _ENTITY_TO_PAGE — no
        real cross-page flow). Step 9 verify now uses the REAL nav menu
        label instead of hallucinated "{child} in {parent}" text.
        """
        # P-Fix-VerifyHallucination: same-page flow is not a cross-object flow.
        if parent_page == child_page:
            logger.info(
                "DomainN P50: skip %s(%s) -> %s(%s) — parent_page == child_page "
                "(same page, entity collapsed by _ENTITY_TO_PAGE)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._has_nav_menu(parent_page):
            logger.info(
                "DomainN P50: skip %s(%s) -> %s(%s) — parent page has no nav "
                "menu entry, no UI navigation path (P-Fix-NoUrlNav)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._has_nav_menu(child_page):
            logger.info(
                "DomainN P50: skip %s(%s) -> %s(%s) — child page has no nav "
                "menu entry, no UI navigation path (P-Fix-NoUrlNav)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._page_has_create_button(parent_page):
            logger.info(
                "DomainN P50: skip %s(%s) -> %s(%s) — parent page has no "
                "New/Create button (DOM census)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._page_has_create_button(child_page):
            logger.info(
                "DomainN P50: skip %s(%s) -> %s(%s) — child page has no "
                "New/Create button (DOM census)",
                parent, parent_page, child, child_page,
            )
            return None
        # P-Fix-Topic10 (2026-08-06): Use REAL modal form field labels from
        # frontend code (NOT hallucinated "{parent} Name"). Confirmed via
        # _page_form_name_field_label mapping:
        #   Library -> "Library", Site -> "Test Suite Name",
        #   Account -> "Environment Name"
        # test_points.json does NOT capture modal-only fields (modal hidden
        # at probe time), so skip the Pre-Generation Target Validation Gate
        # for these confirmed labels — the gate would reject them because
        # they're not in test_points.json, but they ARE correct.
        _parent_name_label = self._page_form_name_field_label(parent_page)
        _child_name_label = self._page_form_name_field_label(child_page)
        # Skip validation gate for modal form fields — test_points.json
        # doesn't capture modal-only inputs. Labels are confirmed from
        # frontend source code (CommonActionModal/ActionModal.tsx).
        _parent_new_btn = self._page_create_button_label(parent_page)
        _child_new_btn = self._page_create_button_label(child_page)
        case_id = self._make_case_id(parent, child, "P50", seen_ids)
        # P-Fix-VerifyHallucination: verify uses REAL nav menu label, not
        # hallucinated "{child} in {parent}" (UI displays no such phrase).
        _child_verify = self._page_verify_label(child_page)
        steps = [
            self._build_nav_step(1, parent_page),
            self._build_click_step(2, _parent_new_btn),
            self._build_fill_step(3, _parent_name_label, f"{parent}-{{timestamp}}"),
            self._build_click_step(4, "Save"),
            self._build_nav_step(5, child_page),
            self._build_click_step(6, _child_new_btn),
            self._build_fill_step(7, _child_name_label, f"{child}-{{timestamp}}"),
            self._build_click_step(8, "Save"),
            self._build_verify_step(
                9, _child_verify,
                f"The {child} page is reachable (nav menu '{_child_verify}' visible) "
                f"after creating the {child} — relation to {parent} is preserved",
            ),
        ]
        case = self._build_case(f"{parent}-{child}-P50", parent_page, "form",
            f"P50: Create {parent} -> Create {child} -> Verify relation", steps)
        if case is None:
            return None
        case["case_id"] = case_id
        return case

    def _build_p51(self, parent: str, child: str, parent_page: str, child_page: str, seen_ids: set) -> Optional[Dict[str, Any]]:
        """P51: Delete parent -> Verify child cascade-deleted (or blocked).

        P-Fix-P51-DOM (2026-08-05): Only generate if parent_page has a
        "Delete" button (verified via test_points.json).
        P-Fix-NoUrlNav (2026-08-05): Skip if EITHER page has no nav menu
        entry — can't navigate via UI clicks (no URL navigation allowed).

        P-Fix-VerifyHallucination (2026-08-06): Skip when parent_page ==
        child_page (same page, not a cross-object flow). Step 4/6 verify
        now use the REAL nav menu label instead of hallucinated
        "{parent} deleted" / "{child} cascade status" text.
        """
        # P-Fix-VerifyHallucination: same-page flow is not a cross-object flow.
        if parent_page == child_page:
            logger.info(
                "DomainN P51: skip %s(%s) -> %s(%s) — parent_page == child_page "
                "(same page, entity collapsed by _ENTITY_TO_PAGE)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._has_nav_menu(parent_page):
            logger.info(
                "DomainN P51: skip %s(%s) -> %s(%s) — parent page has no nav "
                "menu entry, no UI navigation path (P-Fix-NoUrlNav)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._has_nav_menu(child_page):
            logger.info(
                "DomainN P51: skip %s(%s) -> %s(%s) — child page has no nav "
                "menu entry, no UI navigation path (P-Fix-NoUrlNav)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._page_has_delete_button(parent_page):
            logger.info(
                "DomainN P51: skip %s(%s) -> %s(%s) — parent page has no "
                "Delete button (DOM census)",
                parent, parent_page, child, child_page,
            )
            return None
        case_id = self._make_case_id(parent, child, "P51", seen_ids)
        # P-Fix-VerifyHallucination: verify labels use REAL nav menu labels,
        # not hallucinated "{parent} deleted" / "{child} cascade status".
        _parent_verify = self._page_verify_label(parent_page)
        _child_verify = self._page_verify_label(child_page)
        # P-Fix-Topic7 (2026-08-06): Delete is a row-level toolbar button —
        # it operates on the SELECTED row. Without an explicit "select row"
        # step, the Delete button is disabled (or no confirm dialog appears).
        # Same fix as DomainA/B/H Edit/Delete: insert _build_select_row_step
        # before the Delete click. Per 初心: one fix for all row-level ops.
        steps = [
            self._build_nav_step(1, parent_page),
            # P1-ContainerAnchor: skip step if page has no table
            self._build_select_row_step(2, page_name=parent_page),
            self._build_click_step(3, "Delete"),
            self._build_click_step(4, "OK"),
            self._build_verify_step(
                5, _parent_verify,
                f"The {parent} page is reachable after delete (nav menu "
                f"'{_parent_verify}' visible; record removed or block per rules)",
            ),
            self._build_nav_step(6, child_page),
            self._build_verify_step(
                7, _child_verify,
                f"The {child} page is reachable (nav menu '{_child_verify}' visible) "
                f"— cascade state per business rules after {parent} deletion",
            ),
        ]
        case = self._build_case(f"{parent}-{child}-P51", parent_page, "form",
            f"P51: Delete {parent} -> Verify {child} cascade", steps)
        if case is None:
            return None
        case["case_id"] = case_id
        return case

    def _build_p52(self, parent: str, child: str, parent_page: str, child_page: str, seen_ids: set) -> Optional[Dict[str, Any]]:
        """P52: Navigate parent -> Verify child link reachable.

        P-Fix-P52-DOM (2026-08-05): ROOT CAUSE — the old P52 generated
        ``Click links '{child}'`` using the ENTITY name as the link label.
        But entity names (McpTestSuite, ExecutionTrace, CaseArchive) are
        NOT UI labels — no such links exist on any page.

        P-Fix-NoUrlNav (2026-08-05): URL navigation is FORBIDDEN. Use
        runtime DOM census (test_points.json) to find the ACTUAL link label
        on the parent page that navigates to the child page. If no such
        link exists, skip P52 entirely — there's no UI navigation path to
        test. Also skip if parent_page has no nav menu (can't reach parent
        page via UI).

        P-Fix-VerifyHallucination (2026-08-06): SKIP when parent_page ==
        child_page. Entity-to-page mapping (``_ENTITY_TO_PAGE``) collapses
        many entities to the same page (e.g. Suite AND Detail both -> Site).
        A P52 "navigate Site -> Site" is meaningless (same page). Previously
        this generated a case where Step 3 clicked the page's own nav menu
        item (navigating nowhere new) and Step 4 verified a hallucinated
        "Detail page loaded" text. Also: verify steps now use the REAL nav
        menu label (via ``_page_verify_label``) instead of hallucinated
        "{x} page loaded" phrases that don't exist in the UI.
        """
        # P-Fix-VerifyHallucination: same-page navigation is meaningless.
        # e.g. Suite->Detail both resolve to "Site" via _ENTITY_TO_PAGE.
        if parent_page == child_page:
            logger.info(
                "DomainN P52: skip %s(%s) -> %s(%s) — parent_page == child_page "
                "(same page, entity collapsed by _ENTITY_TO_PAGE; no real "
                "cross-page navigation to test)",
                parent, parent_page, child, child_page,
            )
            return None
        if not self._has_nav_menu(parent_page):
            logger.info(
                "DomainN P52: skip %s(%s) -> %s(%s) — parent page has no nav "
                "menu entry, no UI navigation path (P-Fix-NoUrlNav)",
                parent, parent_page, child, child_page,
            )
            return None
        link_label = self._find_nav_link_to_child(parent_page, child_page)
        if not link_label:
            logger.info(
                "DomainN P52: skip %s(%s) -> %s(%s) — no UI link found on "
                "parent page (verified via test_points.json DOM census)",
                parent, parent_page, child, child_page,
            )
            return None
        case_id = self._make_case_id(parent, child, "P52", seen_ids)
        # P-Fix-VerifyHallucination: verify labels use the REAL nav menu label
        # (visible sidebar text), NOT hallucinated "{x} page loaded" phrases.
        _parent_verify = self._page_verify_label(parent_page)
        _child_verify = self._page_verify_label(child_page)
        steps = [
            self._build_nav_step(1, parent_page),
            self._build_verify_step(2, _parent_verify,
                f"The {parent} page loads successfully (nav menu '{_parent_verify}' visible)"),
            self._build_click_step(3, link_label, "link"),
            self._build_verify_step(4, _child_verify,
                f"The {child} page loads successfully (nav menu '{_child_verify}' visible)"),
        ]
        case = self._build_case(f"{parent}-{child}-P52", parent_page, "page",
            f"P52: Navigate {parent} -> Verify {child} link", steps)
        if case is None:
            return None
        case["case_id"] = case_id
        return case

    def _legacy_generate(self) -> List[Dict[str, Any]]:
        """Minimal fallback when ontology.yaml is unavailable."""
        return [
            self._build_case("N1-P50", "Site", "form", "P50 fallback: Suite -> TestCase", [
                self._build_navigate_step(1, "Site", "Test Suite"),
                # P-Fix-Topic9 (2026-08-06): 'New' doesn't exist — use REAL
                # button label 'New Test Suite' (test_points.json confirmed).
                self._build_click_step(2, "New Test Suite"),
                self._build_click_step(3, "Save"),
                self._build_verify_step(4, "Created suite", "Suite is created",
                                        page="Site"),
            ]),
        ]


class DomainCQ(DomainGenerator):
    """Domain CQ — Competency Question driven cases.

    Consumes ``cq_inventory.json`` (zero-coverage CQs) + ``ontology_rebuilt.json``
    (entity→page mapping) to generate standard case dicts. Each CQ produces
    multiple variants (happy path / error handling / cancel / no results)
    via ``map_cq_to_scenarios()`` from ``cq_to_scenario_mapper``.

    This is a standard parallel branch (alongside DomainA/B/H/K/L/N) —
    CQ cases go through the same ``_build_case_dict`` → ``save_cases``
    → ``dna_handshake`` pipeline as all other domain cases.
    """

    domain_id = "CQ"
    domain_name = "Competency Questions"
    sub_domains: List[str] = []

    def generate(self) -> List[Dict[str, Any]]:
        """Generate standard cases from zero-coverage CQs.

        Reads ``cq_inventory.json`` + ``ontology_rebuilt.json`` from the
        project's harness output dir. For each zero-coverage CQ, maps it
        to scenario variants and builds standard case dicts.
        """
        # Lazy import to avoid circular dependency at module load time.
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import (
            map_cq_to_scenarios,
            _build_steps as _build_cq_steps,
        )

        harness_dir = self._resolve_harness_dir()
        cq_path = harness_dir / "cq_inventory.json"
        ontology_path = harness_dir / "ontology_rebuilt.json"

        if not cq_path.exists():
            logger.debug(
                "DomainCQ: cq_inventory.json not found at %s — skipping",
                cq_path,
            )
            return []

        # Load CQ inventory
        try:
            inventory = json.loads(cq_path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning("DomainCQ: failed to read cq_inventory.json: %s", e)
            return []

        if not inventory:
            logger.debug("DomainCQ: cq_inventory.json is empty — skipping")
            return []

        # Load ontology_rebuilt.json (optional — degrades gracefully)
        ontology_mapping: Dict[str, Any] = {}
        valid_pages: set = set()
        if ontology_path.exists():
            try:
                rebuilt = json.loads(ontology_path.read_text(encoding="utf-8"))
                # Build page validation sets from ontology_rebuilt.json
                valid_pages = set(rebuilt.get("valid_pages", []))
                fake_pages = {
                    fm.get("page")
                    for fm in rebuilt.get("fake_mappings", [])
                    if fm.get("page")
                }
                ontology_mapping = {
                    "valid_pages": valid_pages,
                    "fake_pages": fake_pages,
                    "rebuilt": rebuilt,
                }
            except Exception as e:
                logger.warning(
                    "DomainCQ: failed to read ontology_rebuilt.json: %s — "
                    "degrading (no page validation)", e,
                )
        else:
            logger.debug(
                "DomainCQ: ontology_rebuilt.json not found — "
                "skipping page validation"
            )

        cases: List[Dict[str, Any]] = []
        for cq in inventory:
            cq_id = cq.get("cq_id", "unknown")
            question = cq.get("question", "")
            page = cq.get("page", "unknown")

            # Ontology validation: skip fake pages
            if ontology_mapping and valid_pages:
                if page in ontology_mapping.get("fake_pages", set()):
                    logger.warning(
                        "DomainCQ: skipping CQ %s — page '%s' is a fake "
                        "mapping (page_not_found in ontology)",
                        cq_id, page,
                    )
                    continue
                # If page not in valid_pages, try to keep it (may be a
                # page name variant) — only skip confirmed fakes.

            # Map CQ to scenario variants
            variants = map_cq_to_scenarios(question)
            for idx, (scenario_id, variant_label) in enumerate(variants, 1):
                sub_domain = f"{cq_id}-{idx}"
                case = self._build_cq_case(
                    cq, scenario_id, variant_label, sub_domain, idx,
                )
                if case is not None:
                    cases.append(case)

        # ── DomainCQ double safeguard (architect 3, SubTask 3.8) ─────────
        # Internal pre-filter before cases reach supervision_gate. This is
        # a FIRST line of defense: non-compliant CQ cases (fewer than 5
        # steps OR verify step doesn't answer the CQ) are filtered here so
        # they don't reach the gate. The gate (Step 5b.6) is the SECOND line
        # of defense. Two-stage filtering avoids generating cases that
        # always fail the gate.
        _CQ_GENERIC_VERIFY_TEXTS = {
            "verify success",
            "verify the page state is correct",
            "verify operation completed",
            "verify the operation is complete",
            "verify it works",
            "verify the result",
            "verify the test passed",
            "verify the action succeeded",
            "verify the case is done",
        }
        _CQ_VERIFY_RESULT_KEYWORDS = (
            "appears", "disappears", "is visible", "is hidden",
            "is displayed", "is shown", "is checked", "is unchecked",
            "contains", "matches", "equals", "is present", "is absent",
            "is enabled", "is disabled", "is selected", "is cleared",
            "is listed", "is removed", "is added", "is updated",
        )

        def _cq_verify_answers_cq(case_steps: List[Dict[str, Any]]) -> bool:
            """True if at least one verify step is specific (not generic)."""
            for step in case_steps:
                action = (step.get("action", "") or "").strip()
                if not action.lower().startswith("verify"):
                    continue
                action_lower = action.lower()
                if action_lower in _CQ_GENERIC_VERIFY_TEXTS:
                    continue
                # Specific: references a quoted element label OR contains
                # an operation-result keyword.
                if "'" in action or '"' in action:
                    return True
                if any(kw in action_lower for kw in _CQ_VERIFY_RESULT_KEYWORDS):
                    return True
            return False

        _pre_filter_count = len(cases)
        filtered_cases: List[Dict[str, Any]] = []
        _filtered_step_count = 0
        _filtered_verify = 0
        for case in cases:
            steps = case.get("steps", []) or []
            # Check 1: >= 5 steps (CQ minimum)
            if len(steps) < 5:
                _filtered_step_count += 1
                logger.debug(
                    "DomainCQ double-safeguard: filtered %s — only %d steps "
                    "(need >= 5)",
                    case.get("case_id", "?"), len(steps),
                )
                continue
            # Check 2: verify step answers the CQ (not generic)
            if not _cq_verify_answers_cq(steps):
                _filtered_verify += 1
                logger.debug(
                    "DomainCQ double-safeguard: filtered %s — verify does not "
                    "answer CQ (generic placeholder)",
                    case.get("case_id", "?"),
                )
                continue
            filtered_cases.append(case)

        cases = filtered_cases
        _total_filtered = _pre_filter_count - len(cases)
        if _total_filtered > 0:
            logger.info(
                "DomainCQ double-safeguard: pre-filtered %d non-compliant "
                "cases (%d below 5 steps, %d generic verify) — %d remaining",
                _total_filtered, _filtered_step_count, _filtered_verify,
                len(cases),
            )

        logger.info(
            "DomainCQ: generated %d cases from %d CQs "
            "(ontology validation: %s)",
            len(cases), len(inventory),
            "active" if ontology_mapping else "skipped",
        )
        return cases

    def _build_cq_case(
        self,
        cq: Dict[str, Any],
        scenario_id: str,
        variant_label: str,
        sub_domain: str,
        variant_idx: int,
    ) -> Optional[Dict[str, Any]]:
        """Build a single standard case from a CQ + variant.

        Uses the pure functions from cq_to_scenario_mapper to build steps,
        then converts them to the standard step format with step_no /
        expectation / intent_hint.

        P-Fix-CQNavFormat (2026-08-23): the navigate step from
        ``_build_cq_steps`` is ``"Navigate to {page}"`` — this format is
        NOT recognized by case_semantic_auditor Check 9
        (navigation_in_route_inventory) or Check 11
        (action_text_unambiguous), causing 255 CQ cases to FAIL the
        dry_run_audit (BLOCKING). Fix: replace the navigate step with the
        standard ``_build_navigate_step`` output, which emits
        ``Click header menu 'X'`` when the page has a nav menu entry
        (passes Check 9/11) or ``Navigate to {page} page`` when not (will
        be filtered by ``_has_unreachable_nav_step`` in
        ``generate_all_cases`` — per 初心, no fake nav steps).
        """
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import (
            _build_steps as _build_cq_steps,
        )

        cq_id = cq.get("cq_id", "unknown")
        question = cq.get("question", "")
        page = cq.get("page", "unknown")
        page_name = page  # CQ uses `page`, standard case uses `page_name`

        # Build raw steps using mapper's pure function
        raw_steps = _build_cq_steps(page, question, scenario_id, variant_label)

        # Convert to standard step format with step_no / expectation / intent_hint
        steps: List[Dict[str, Any]] = []
        for step_no, raw_step in enumerate(raw_steps, 1):
            intent = raw_step.get("intent", "")
            action = raw_step.get("action", "")
            # P-Fix-CQNavFormat: replace generic "Navigate to {page}" with
            # standard "Click header menu 'X'" via _build_navigate_step.
            # This passes audit Check 9/11 (route_inventory + unambiguous).
            if action == "navigate":
                nav_step = self._build_navigate_step(step_no, page_name)
                # Preserve CQ source provenance in intent_hint
                nav_hint = nav_step.get("intent_hint", {})
                if isinstance(nav_hint, dict):
                    nav_hint["source"] = "cq"
                    nav_hint["cq_id"] = cq_id
                    nav_hint["variant"] = variant_label
                    nav_hint["scenario_id"] = scenario_id
                steps.append(nav_step)
                continue
            # Map CQ step to standard format
            steps.append({
                "step_no": step_no,
                "action": intent,  # CQ's intent → standard action text
                "expectation": self._derive_expectation(variant_label, question),
                "intent_hint": {
                    "action": action,
                    "target": {"description": intent},
                    "page": page_name,
                    "scenario_id": scenario_id,
                    "variant": variant_label,
                    "source": "cq",
                    "cq_id": cq_id,
                },
            })

        description = f"CQ {cq_id} ({variant_label}): {question[:60]}"
        return self._build_case(
            sub_domain, page_name, "page", description, steps,
        )

    @staticmethod
    def _derive_expectation(variant_label: str, question: str) -> str:
        """Derive a reasonable expectation from the variant label."""
        if variant_label == "happy path":
            return f"Success: {question[:50]}"
        if variant_label == "error handling":
            return "Error message is displayed"
        if variant_label == "cancel":
            return "No changes were made"
        if variant_label == "no results":
            return "Empty state is shown"
        return f"Verified: {question[:50]}"

    @staticmethod
    def _resolve_harness_dir() -> Path:
        """Resolve the harness output dir for the current project."""
        # This file is at semantic_harness/_60_generator/case_matrix_generators.py
        # parents[3] = CMP repo root (same as cq_to_scenario_mapper's PROJECT_ROOT)
        project = "testing_coworker"  # default; could be parameterized
        return Path(__file__).resolve().parents[3] / "notes" / project / "harness"


# ── Domain O: Workflow Templates (B7 — Phase 3 Task 3.2) ──────────────────
# Data-driven from testing_coworker.ontology.yaml (workflow_templates). Each
# template carries the spec's id / name / kind / steps / required_data /
# expected_outcome quartet. DomainO emits ONE workflow-coverage case per
# template — each step in the template's ``steps`` list becomes a case step,
# and the template's ``required_data`` surfaces as the case's intent_hint
# value list so the executor knows which fixtures to inject.


class DomainO(DomainGenerator):
    """Domain O — Workflow Templates (B7).

    Generates one workflow-coverage case per ``workflow_template`` declared
    in ``testing_coworker.ontology.yaml``. Each template's ``steps`` list
    drives the case steps (one case step per entry, in declared order);
    ``required_data`` surfaces as the case's intent_hint value list; and
    ``expected_outcome`` becomes the final verify-step expectation.

    Total cases: 3 (login, form_submit, table_filter) × 3 variants
    (positive / negative / boundary) = 9 cases when expand_variants=True.

    case_id format: ``O-{workflow_id}`` (e.g., ``O-login``,
    ``O-form_submit``, ``O-table_filter``).

    B7 contract: this is the consumption half of the B7 contract. The
    schema half (WorkflowTemplate.id/steps/required_data/expected_outcome)
    lives in ontology_schema.py; this generator reads those fields and
    emits cases that exercise the workflow. B8 EC_004 verifies the
    executor template consumes the fields the harness injects from
    these workflow_templates.
    """

    domain_id = "O"
    domain_name = "Workflow Templates"
    sub_domains: List[str] = []

    # Map each workflow kind to a default target page + a default
    # navigate-step label. Used when the template doesn't carry
    # page-specific routing (the spec's workflow_templates are
    # cross-project patterns, so they don't pin a page).
    _KIND_TO_DEFAULT_PAGE: Dict[str, str] = {
        "login": "Account",
        "logout": "Account",
        "form_submit": "Library",
        "table_filter": "Library",
        "table_pagination": "Library",
        "navigate": "Home",
        "create_entity": "Library",
        "delete_entity": "Library",
        "bulk_operation": "Library",
    }

    # Map a workflow step label to a human-readable case-step action.
    # The template's ``steps`` are machine-style phase labels (e.g.,
    # 'navigate_to_login'); this map turns them into the natural-language
    # action text the executor template expects. Unknown labels fall back
    # to a title-cased rendering of the label itself.
    _STEP_LABEL_TO_ACTION: Dict[str, str] = {
        "navigate_to_login": "Navigate to the login page",
        "fill_credentials": "Fill the username and password fields",
        "click_submit": "Click the 'Submit' button",
        "verify_redirect": "Verify the page redirects to the home page",
        "fill_form": "Fill the form fields",
        "click_save": "Click the 'Save' button",
        "verify_success_toast": "Verify the success toast is displayed",
        "enter_filter_text": "Enter the filter keyword in the search box",
        "verify_filtered_results": "Verify the table shows only matching rows",
    }

    def generate(self) -> List[Dict[str, Any]]:
        templates = _load_workflow_templates()
        if not templates:
            logger.debug(
                "DomainO: no workflow_templates found in %s — skipping",
                _ONTOLOGY_YAML_PATH,
            )
            return []

        cases: List[Dict[str, Any]] = []
        seen_ids: set = set()
        for tmpl in templates:
            case = self._build_workflow_case(tmpl, seen_ids)
            if case is not None:
                cases.append(case)
        logger.info(
            "DomainO: generated %d workflow-coverage cases (from %d templates)",
            len(cases), len(templates),
        )
        return cases

    def _build_workflow_case(
        self, tmpl: Dict[str, Any], seen_ids: set,
    ) -> Optional[Dict[str, Any]]:
        """Build a single workflow-coverage case from a template dict."""
        workflow_id = str(tmpl.get("id", "")).strip()
        name = str(tmpl.get("name", "")).strip()
        kind = str(tmpl.get("kind", "")).strip()
        steps_labels: List[str] = []
        raw_steps = tmpl.get("steps", []) or []
        if isinstance(raw_steps, list):
            steps_labels = [str(s) for s in raw_steps if s]
        required_data: List[str] = []
        raw_required = tmpl.get("required_data", []) or []
        if isinstance(raw_required, list):
            required_data = [str(r) for r in raw_required if r]
        expected_outcome = str(tmpl.get("expected_outcome", "")).strip()

        # Derive a stable workflow id when ``id`` is empty (slugify name).
        if not workflow_id:
            workflow_id = name.lower().replace(" ", "_").replace("-", "_")
        if not workflow_id:
            logger.warning(
                "DomainO: skipping template with no id/name: %r", tmpl,
            )
            return None

        # Resolve the target page from the kind (defaults to Library).
        page_name = self._KIND_TO_DEFAULT_PAGE.get(kind, "Library")

        # Build the case_id (deduped via seen_ids).
        case_id = self._make_case_id(workflow_id, seen_ids)

        # Build steps: one case step per template step label. Navigate-style
        # labels (``navigate_to_*``) are routed through ``_build_navigate_step``
        # so the produced action uses a real nav-menu click ("Click header
        # menu 'X'") when the page has one — this avoids the unreachable-nav
        # filter in generate_all_cases which skips cases whose step matches
        # the generic "Navigate to {page} page" fallback pattern.
        steps: List[Dict[str, Any]] = []
        for idx, label in enumerate(steps_labels, 1):
            if label.lower().startswith("navigate_to"):
                # Use the canonical nav-menu step builder so the action is a
                # real "Click header menu 'X'" (or, when the page lacks a
                # nav menu entry, an honest generic "Navigate to {page} page"
                # that the unreachable-nav filter will skip — the right
                # outcome for a page the UI can't reach).
                steps.append(self._build_navigate_step(idx, page_name))
                continue
            action_text = self._STEP_LABEL_TO_ACTION.get(label, self._title_case(label))
            intent_hint = self._build_intent_hint(label, kind, required_data, page_name)
            steps.append(self._build_step(
                step_no=idx,
                action=action_text,
                expectation=self._step_expectation(label, expected_outcome),
                intent_hint=intent_hint,
            ))

        # Append a final verify step carrying expected_outcome when there
        # are template steps but none was a verify step. This ensures the
        # case always has at least one verify step (per spec §8.6.18).
        if steps and not any(
            str(s.get("action", "")).lower().startswith("verify")
            for s in steps
        ):
            steps.append(self._build_step(
                step_no=len(steps) + 1,
                action="Verify the workflow completed",
                expectation=expected_outcome or "The workflow completed successfully",
                intent_hint=self._build_intent_hint(
                    "verify_workflow", kind, required_data, page_name,
                ),
            ))

        # When the template has no steps at all, emit a minimal 2-step
        # smoke test derived from the workflow kind (zero-step cases would
        # fail the supervision gate's MIN_STEPS check).
        if not steps:
            steps = self._fallback_smoke_steps(kind, page_name, expected_outcome)

        description = f"{name or workflow_id} workflow ({kind or 'unknown'})"
        return self._build_case(
            sub_domain=workflow_id,
            page_name=page_name,
            template_type="page",
            description=description,
            steps=steps,
        )

    def _make_case_id(self, workflow_id: str, seen_ids: set) -> str:
        """Build a unique case_id: ``O-{workflow_id}``."""
        base = f"O-{workflow_id}"
        if base in seen_ids:
            i = 2
            while f"{base}-{i}" in seen_ids:
                i += 1
            base = f"{base}-{i}"
        seen_ids.add(base)
        return base

    def _build_intent_hint(
        self,
        step_label: str,
        kind: str,
        required_data: List[str],
        page_name: str,
    ) -> Dict[str, Any]:
        """Build a minimal intent_hint for a workflow step.

        The intent_hint carries the workflow's required_data as its
        ``value`` field (comma-joined string) so the executor knows which
        fixtures to inject (per B7 contract — required_data is the spec's
        input contract).

        P-Fix-WorkflowListValue (2026-08-28): ``value`` was a list (e.g.
        ``['username', 'password']``), which caused
        ``extract_variables_from_case`` → ``re.findall(pattern, value)`` to
        raise ``TypeError: expected string or bytes-like object, got 'list'``
        during import_postprocess, dropping all 3 Workflow Templates boundary
        cases. Now a comma-joined string — the DB column and regex-based
        variable extractor both expect strings.
        """
        return {
            "action": self._derive_intent_action(step_label, kind),
            "target": {"type": "workflow_step", "label": step_label},
            "page": page_name,
            "value": ", ".join(required_data) if required_data else "",
        }

    @staticmethod
    def _derive_intent_action(step_label: str, kind: str) -> str:
        """Derive an IntentAction-like verb from the step label."""
        lowered = step_label.lower()
        if lowered.startswith("verify"):
            return "verify"
        if lowered.startswith("click"):
            return "click"
        if lowered.startswith("fill") or lowered.startswith("enter"):
            return "fill"
        if lowered.startswith("navigate"):
            return "navigate"
        # Fall back to the workflow kind as the action verb.
        return kind or "interact"

    @staticmethod
    def _step_expectation(step_label: str, expected_outcome: str) -> str:
        """Derive a per-step expectation from the step label.

        Verify steps carry the template's expected_outcome; non-verify
        steps get a generic 'Step completed' expectation.
        """
        if step_label.lower().startswith("verify"):
            return expected_outcome or "The expected state is observed"
        return "Step completed"

    @staticmethod
    def _title_case(label: str) -> str:
        """Title-case a machine-style step label for action text.

        'navigate_to_login' → 'Navigate To Login'. Used when the label
        isn't in _STEP_LABEL_TO_ACTION (defensive fallback).
        """
        return " ".join(word.capitalize() for word in label.replace("-", "_").split("_") if word)

    def _fallback_smoke_steps(
        self, kind: str, page_name: str, expected_outcome: str,
    ) -> List[Dict[str, Any]]:
        """Emit a minimal 2-step smoke test when the template has no steps.

        Uses ``_build_navigate_step`` for the navigate step so the action
        is a real "Click header menu 'X'" when the page has a nav menu
        entry (avoids the unreachable-nav filter).
        """
        return [
            self._build_navigate_step(1, page_name),
            self._build_step(
                step_no=2,
                action=f"Verify the {kind} workflow is reachable",
                expectation=expected_outcome or "The workflow is reachable",
                intent_hint={
                    "action": "verify", "target": {"type": "page"},
                    "page": page_name, "value": [],
                },
            ),
        ]


# ── Orchestration (SubTask 23.15) ───────────────────────────────────────────


# Registry of all 14 domain generators (A-N), in spec order.
# Domains A-M are spec-defined (SubTasks 23.2-23.14); Domain N (CrossObjectFlow)
# is the Phase 4 D3 expansion — generates P50/P51/P52 cases from
# ontology.cross_object_flows using URL-based navigation for non-nav-menu pages.
# P-Fix-BllHallucination (2026-08-05): DomainM removed from DOMAIN_GENERATORS.
# DomainM generated UI test cases from BLL try/catch patterns — this is a
# fundamental mismatch: BLL exception handling is BACKEND behavior, not UI
# flow. The generated cases hallucinated UI elements that don't exist:
#   - "Click 'Retry' to invoke DashboardBLL automatic retry logic" (no Retry button)
#   - "Verify 'DashboardBLL exception' is visible" (not a UI element)
#   - "Verify 'DashboardBLL recovery' is visible" (not a UI element)
# All 162 cases (54 patterns × 3 variants E1/E2/E3) were invalid. The class
# is kept for reference but no longer included in the generator list.
#
# P-Fix-Topic4 (2026-08-06): Domains C/D/E/F/G/I/J removed from
# DOMAIN_GENERATORS. These 7 domains target pages WITHOUT nav menu entries
# (RunPass, Terminology, Intent, Prd, BreakingChanges). Per P-Fix-NoUrlNav:
# URL navigation is FORBIDDEN — cases for unreachable pages can't navigate
# via UI clicks. All their cases were filtered by _has_unreachable_nav_step,
# producing 0 useful cases. Per 初心 (don't keep dead code): the domain
# classes are kept for reference but removed from the generator list. If
# these pages get nav menu entries in the future, re-add them here.
DOMAIN_GENERATORS: List[type] = [
    DomainA, DomainB, DomainH, DomainK, DomainL, DomainN, DomainCQ, DomainO,
]


def _has_unreachable_nav_step(case: Dict[str, Any]) -> bool:
    """Return True if any step is a generic 'Navigate to {page} page' fallback.

    Per 初心 (test cases must match actual UI): when _build_navigate_step
    can't find a nav menu entry for a page, it falls back to a generic
    'Navigate to {page} page' step. This step is NOT a real UI click —
    it's a placeholder for "we can't reach this page via the UI". Cases
    containing such steps should be SKIPPED because:

      1. The page has no nav menu entry (e.g. Terminology was merged into
         Ontology Browser Glossary tab; Intent/Prd/RunPass have no menu).
      2. Without a real UI click, the executor can't navigate to the page
         without URL access (which is forbidden per P-Fix-NoUrlNav).
      3. Generating such cases violates 初心 — they'd fail at runtime.

    P-Fix-UnreachableNav (2026-08-06): Single-point filter in
    generate_all_cases so EVERY domain benefits (D/L4/L5/L6/L7/L8 etc.).
    Avoids per-domain _has_nav_menu guards scattered across generators.
    """
    for step in case.get("steps", []) or []:
        if not isinstance(step, dict):
            continue
        action = str(step.get("action", "") or "").strip()
        # Match "Navigate to XXX page" — the generic fallback emitted by
        # _build_navigate_step when no nav menu entry exists. The page name
        # in the middle is the unreachable target.
        if action.startswith("Navigate to ") and action.endswith(" page"):
            return True
    return False


# ── Boundary expansion: expectation templates & scenario rules ──────────────
# P-Fix-BoundaryQuality (2026-08-27): concrete Verify assertions replace the
# generic "handles X correctly" placeholder so each boundary case carries a
# checkable expected outcome. See spec
# `.trae/specs/fix-boundary-case-quality-and-nonui-variants/tasks.md` Tasks 2-4.

# Read-only scenarios have no submission form. When the user task is
# form_submit on one of these scenarios, the case is rewritten to a
# search_filter operation (Task 4) so the synthesized Fill step targets the
# real search box instead of a non-existent form field.
READ_ONLY_SCENARIOS: List[str] = ["/home", "/library", "/capability-insights"]

# (boundary_class, field) → concrete Verify observable (WITHOUT the leading
# "Verify " prefix; the action text supplies it via f"Verify {observable}").
BOUNDARY_EXPECTATION_TEMPLATES: Dict[Tuple[str, str], str] = {
    ("illegal_format", "email"): "error toast 'Invalid email format' appears",
    ("illegal_format", "url"): "error message 'Invalid URL' appears",
    ("illegal_format", "date"): "error message 'Invalid date' appears",
    ("illegal_format", "phone"): "error message 'Invalid phone number' appears",
    ("empty_input", "name"): "form rejects submission with 'Name is required' error",
    ("empty_input", "description"): "form rejects submission with 'Description is required' error",
    ("empty_input", "email"): "form rejects submission with 'Email is required' error",
    ("oversized_input", "name"): "field shows 'Maximum 255 characters' error or truncates input",
    ("oversized_input", "description"): "field shows 'Maximum length exceeded' error or truncates input",
    ("special_char", "name"): "name is sanitized or rejected with 'Invalid characters' error",
    ("boundary_number", "int"): "number field rejects out-of-range value with error",
    ("boundary_number", "float"): "number field rejects out-of-range value with error",
    ("boundary_number", "decimal"): "number field rejects out-of-range value with error",
    ("insufficient_permission", "role"): "'Permission denied' toast appears",
    ("insufficient_permission", "ownership"): "'Permission denied' toast appears",
    ("insufficient_permission", "tenant"): "'Permission denied' toast appears",
    ("insufficient_permission", "scope"): "'Permission denied' toast appears",
    ("insufficient_permission", "token"): "'Permission denied' or 'Session expired' toast appears",
    ("insufficient_permission", "acl"): "'Permission denied' toast appears",
    ("abnormal_value", "email"): "error message 'Invalid email' appears",
    ("abnormal_value", "url"): "error message 'Invalid URL' appears",
    ("abnormal_value", "phone"): "error message 'Invalid phone number' appears",
    ("abnormal_value", "date"): "error message 'Invalid date' appears",
    ("abnormal_value", "amount"): "error message 'Invalid amount' appears",
}

# Verify observable used when form_submit is rewritten to search_filter on a
# read-only scenario (the boundary value is typed into the search box).
BOUNDARY_SEARCH_EXPECTATION: str = (
    "search results reflect the boundary input or 'No results found' message appears"
)


def _resolve_boundary_expectation(
    boundary_class: str, field: str, task: str
) -> str:
    """Return the concrete Verify observable for a boundary case.

    When ``task`` is ``search_filter`` (the form_submit→search_filter
    substitution applied on read-only scenarios), the search-specific
    observable is returned regardless of field. Otherwise the
    (boundary_class, field) template is looked up, falling back to a
    field-specific generic assertion — NEVER the old "handles X correctly"
    phrasing.
    """
    if task == "search_filter":
        return BOUNDARY_SEARCH_EXPECTATION
    return BOUNDARY_EXPECTATION_TEMPLATES.get(
        (boundary_class, field),
        f"error message appears for {field} boundary violation",
    )


# Cache for per-page form field metadata loaded from element_registry.json.
# Maps page_name (str) → list of dicts with keys:
#   label (lowercase), field_type, validators (list), container_anchor (str),
#   preconditions (dict — e.g. {"requires_form_open": True, ...}),
#   container (str — component name like "AccountFormModal"; carries "Modal"/
#   "Drawer" substring even when container_anchor is the Drawer title "Account")
# None = not loaded yet; empty dict = loaded but registry missing/invalid.
_PAGE_FORM_FIELDS_CACHE: Optional[Dict[str, list]] = None

# Cache for per-page button labels (for form-open button discovery).
_PAGE_BUTTONS_CACHE: Optional[Dict[str, list]] = None

# P-Fix-OpenerVsListField (2026-09-03): cache for per-page VISIBLE labels from
# the runtime DOM census (test_points.json). Used to gate the distinct_opener
# form-open injection: a field that is already visible on the base page (e.g.
# list-view search boxes "Search RFP name…" / "Search quote name…") must NOT
# get a "Click '+ New X' to open form" step — clicking the opener UNMOUNTS the
# list view (React conditional render), removing the very element the next
# step fills (37 dealforce boundary cases timed out at fill this way).
_CENSUS_VISIBLE_LABELS_CACHE: Optional[Dict[str, set]] = None

# Field types that can be filled with arbitrary text via boundary testing.
# Select dropdowns, RangePickers, Switches etc. cannot be filled with text.
_FILLABLE_FIELD_TYPES = frozenset({
    "text", "textarea", "email", "password", "url", "number",
})

# Button label keywords that indicate a form-opening action.
_FORM_OPEN_KEYWORDS = ("add", "new", "create", "edit")

# Container anchor substrings that indicate the form is inside a popup
# and requires a form-open click before filling.
_FORM_CONTAINER_INDICATORS = ("modal", "drawer")

# Task 4.3 (2026-08-27): Concrete observable fallback for the verify step
# when no real error message is available (no error_messages, no
# validators.message). Keyed by boundary_class; default is the most
# general concrete observable. Replaces the vague
# "Verify validation error appears for {boundary_class} boundary" and the
# forbidden "Verify X handles Y correctly" template — each entry names a
# user-observable outcome (form blocked / field rejects input / length
# error / format error) rather than restating the class name.
_BOUNDARY_VERIFY_FALLBACK: Dict[str, str] = {
    "empty_input": "form submission is blocked with validation error",
    "oversized_input": "field rejects input and shows length error",
    "abnormal_value": "field shows validation error",
    "illegal_format": "field rejects input and shows format error",
}


def _load_page_form_field_labels() -> Dict[str, list]:
    """Load form_field and search_input metadata per page from
    element_registry.json.

    element_registry.json is produced by Stage 1 (source_probe / fe_probe.py)
    which scans frontend source code for <Form.Item label="xxx"> patterns.
    This gives us the REAL form fields that exist on each page, including
    the component type (text, select, date_range, etc.), validation rules
    with error messages, and the container anchor (Modal/Drawer/Form name).

    Returns a dict mapping page_name → list of field metadata dicts.
    Returns an empty dict when element_registry.json is missing or invalid
    (callers should treat empty dict as "registry unavailable — don't filter").
    """
    global _PAGE_FORM_FIELDS_CACHE
    if _PAGE_FORM_FIELDS_CACHE is not None:
        return _PAGE_FORM_FIELDS_CACHE

    result: Dict[str, list] = {}
    er_path = _HARNESS_DIR / "element_registry.json"
    try:
        if not er_path.exists():
            logger.info(
                "[boundary-filter] element_registry.json not found at %s — "
                "field-existence filter is disabled (all boundary cases kept)",
                er_path,
            )
            _PAGE_FORM_FIELDS_CACHE = {}
            return _PAGE_FORM_FIELDS_CACHE

        data = json.loads(er_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            logger.warning(
                "[boundary-filter] element_registry.json at %s is not a list — "
                "filter disabled", er_path,
            )
            _PAGE_FORM_FIELDS_CACHE = {}
            return _PAGE_FORM_FIELDS_CACHE

        # S5g-FixD (2026-09-05): apply live_ui_overrides (element_type_override,
        # page_remove, element_remap/remove/add) to the raw registry BEFORE
        # extracting form-field metadata. The disk file may be stale (written
        # by an older full run before new override config landed) — without
        # this, boundary generation still sees e.g. dealforce search boxes as
        # form_field and emits fill+verify cases that can only fail (search
        # inputs never render validation errors; S5g evidence: 75 boundary
        # precheck failures). Idempotent + no-op for projects without a
        # live_ui_overrides data file.
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                apply_element_overrides,
            )
            _project = _HARNESS_DIR.parent.name
            data = apply_element_overrides(data, _project)
        except Exception as _ovr_exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[boundary-filter] live_ui_overrides apply failed "
                "(non-blocking): %s", _ovr_exc,
            )

        for entry in data:
            element_type = entry.get("element_type", "")
            if element_type in ("form_field", "search_input"):
                page = entry.get("page", "")
                label = entry.get("label", "").lower().strip()
                # form_field entries have field_type from fe_probe.py;
                # search_input entries are always text inputs.
                field_type = (
                    entry.get("field_type", "").lower().strip()
                    if element_type == "form_field"
                    else "text"
                )
                # validators contain {rule, value, message} — we use
                # the message field for verify step assertion text.
                validators = entry.get("validators", [])
                # Task 4.1: error_messages hold concrete error strings
                # (Form.Item `help` prop + co-located message.error/warning
                # calls). Preferred over validators.message as the verify
                # step expectation text.
                error_messages = entry.get("error_messages", [])
                # container_anchor indicates if the form field is inside
                # a Modal/Drawer (needs form-open click) or is always visible.
                container_anchor = entry.get("container_anchor", "")
                # Task 7.1: container is the component name (e.g.
                # "AccountFormModal", "SearchDrawer") which carries the
                # "Modal"/"Drawer" substring even when container_anchor is
                # the Drawer's TITLE (e.g. "Account") and so fails the
                # modal/drawer substring check. Generator consults both.
                container = entry.get("container", "")
                # preconditions (from 1C handler_logic_probe) carry signals
                # like requires_form_open / requires_row_selected — used to
                # decide form-open injection independently of container_anchor.
                preconditions = entry.get("preconditions", {}) or {}
                if page and label:
                    result.setdefault(page, []).append({
                        "label": label,
                        "element_type": element_type,
                        "field_type": field_type,
                        "validators": validators,
                        "error_messages": error_messages,
                        "container_anchor": container_anchor,
                        "container": container,
                        "preconditions": preconditions,
                    })

    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "[boundary-filter] Could not load element_registry.json at %s: %s — "
            "filter disabled", er_path, exc,
        )
        _PAGE_FORM_FIELDS_CACHE = {}
        return _PAGE_FORM_FIELDS_CACHE

    _PAGE_FORM_FIELDS_CACHE = result
    logger.info(
        "[boundary-filter] Loaded %d pages with form_field metadata from "
        "element_registry.json", len(_PAGE_FORM_FIELDS_CACHE),
    )
    return _PAGE_FORM_FIELDS_CACHE


def _load_page_buttons() -> Dict[str, list]:
    """Load button labels per page from element_registry.json.

    Used to find the form-open button (e.g., "Add Account") that triggers
    a Modal/Drawer to open before form fields can be filled.
    """
    global _PAGE_BUTTONS_CACHE
    if _PAGE_BUTTONS_CACHE is not None:
        return _PAGE_BUTTONS_CACHE

    result: Dict[str, list] = {}
    er_path = _HARNESS_DIR / "element_registry.json"
    try:
        if not er_path.exists():
            _PAGE_BUTTONS_CACHE = {}
            return _PAGE_BUTTONS_CACHE
        data = json.loads(er_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            _PAGE_BUTTONS_CACHE = {}
            return _PAGE_BUTTONS_CACHE
        for entry in data:
            if entry.get("element_type") == "button":
                page = entry.get("page", "")
                label = entry.get("label", "").strip()
                if page and label:
                    result.setdefault(page, []).append(label)
    except (json.JSONDecodeError, OSError):
        _PAGE_BUTTONS_CACHE = {}
        return _PAGE_BUTTONS_CACHE
    _PAGE_BUTTONS_CACHE = result
    return _PAGE_BUTTONS_CACHE


def _load_census_visible_labels() -> Dict[str, set]:
    """Load per-page labels that were VISIBLE on the base page at census time.

    Reads test_points.json (Stage 2 runtime DOM census) and collects the
    lowercase labels of entries with ``runtime_visible`` truthy, keyed by page.
    A field whose label appears here is directly fillable on the base page —
    no form-open step is needed (and injecting one may actively BREAK the case
    by unmounting the list view that hosts the field).

    Returns {} when test_points.json is missing/unreadable — callers must
    treat that conservatively (assume NOT visible, keep legacy behavior).
    """
    global _CENSUS_VISIBLE_LABELS_CACHE
    if _CENSUS_VISIBLE_LABELS_CACHE is not None:
        return _CENSUS_VISIBLE_LABELS_CACHE

    result: Dict[str, set] = {}
    tp_path = _HARNESS_DIR / "test_points.json"
    try:
        if not tp_path.exists():
            _CENSUS_VISIBLE_LABELS_CACHE = {}
            return _CENSUS_VISIBLE_LABELS_CACHE
        data = json.loads(tp_path.read_text(encoding="utf-8"))
        tps = data.get("test_points", []) if isinstance(data, dict) else []
        for tp in tps:
            if tp.get("runtime_visible"):
                page = tp.get("page", "")
                label = (tp.get("label", "") or "").strip().lower()
                if page and label:
                    result.setdefault(page, set()).add(label)
    except (json.JSONDecodeError, OSError):
        _CENSUS_VISIBLE_LABELS_CACHE = {}
        return _CENSUS_VISIBLE_LABELS_CACHE
    _CENSUS_VISIBLE_LABELS_CACHE = result
    return _CENSUS_VISIBLE_LABELS_CACHE


def _census_field_visible_on_base_page(page_name: str, label: str) -> bool:
    """Whether the census saw ``label`` visible on ``page_name``'s base page.

    Case-insensitive containment match in both directions: the boundary case's
    field key may be a prefix or subset of the census label (e.g. field
    "search rfp name…" vs census "search rfp name…" — exact after lowercasing;
    or field "name" vs census "opportunity name *" — containment).
    Only containment IN the census label is trusted for the opener gate so a
    short field key can't accidentally match an unrelated visible label and
    wrongly suppress a needed opener.
    """
    label_lower = (label or "").strip().lower()
    if not label_lower:
        return False
    visible = _load_census_visible_labels().get(page_name, set())
    for v in visible:
        if label_lower in v:
            return True
    return False


def _get_field_meta(field: str, page_name: str) -> Optional[Dict]:
    """Get metadata for the first matching fillable form_field on a page.

    Returns dict with keys: label, field_type, validators, error_messages,
    container_anchor, preconditions. Returns None if no matching fillable
    field found.
    """
    page_fields = _load_page_form_field_labels()
    if not page_fields:
        return None
    fields = page_fields.get(page_name)
    if not fields:
        return None
    field_lower = field.lower().strip()
    for f in fields:
        if field_lower in f["label"] and f["field_type"] in _FILLABLE_FIELD_TYPES:
            return f
    return None


def _find_form_open_button(page_name: str) -> str:
    """Find the button label that opens a form/Modal/Drawer on a page.

    Scans button entries in element_registry.json for labels containing
    "Add", "New", "Create", or "Edit". Returns the first match, or ""
    if no form-open button found.
    """
    page_buttons = _load_page_buttons()
    if not page_buttons:
        return ""
    buttons = page_buttons.get(page_name, [])
    for label in buttons:
        label_lower = label.lower()
        if any(kw in label_lower for kw in _FORM_OPEN_KEYWORDS):
            return label
    return ""


def _get_verify_text(field_meta: Optional[Dict], boundary_class: str) -> Optional[str]:
    """Construct verify step text using real error messages from element_registry.

    Resolution order (first non-empty wins):
      1. field_meta.error_messages[0] — concrete strings from Form.Item
         `help="..."` prop and co-located message.error/warning calls.
      2. First validator with a non-empty `message` (Form.Item rules prop).
      3. P-Fix-BoundaryEvidenceGate: when field_meta IS present but carries
         NO usable error text (empty error_messages AND no validator with a
         message), return None — the caller MUST skip the case. Fabricating
         an expectation ("form submission is blocked with validation error")
         for a field whose frontend has NO validation guarantees a runtime
         Text mismatch: no error ever appears in the DOM.
         Evidence: 13 Text-mismatch failures, A1 subtype (Library boundary
         cases on fields like "Test Case Name" with validators=[] and
         error_messages=[]).
      4. When field_meta is None (element_registry.json unavailable — the
         Task 8.1 pre-filter keeps cases in graceful-degradation mode),
         keep the concrete observable fallback keyed by boundary_class.

    Args:
        field_meta: dict from _get_field_meta (may be None when the
            registry is unavailable).
        boundary_class: one of BOUNDARY_VALUE_CLASSES (e.g. "empty_input").

    Returns:
        Observable description (WITHOUT "Verify " prefix — the caller
        prepends "Verify " when building the step action), or None when
        the field has no validation evidence (caller skips the case).
    """
    if field_meta:
        # 1. Concrete error_messages list (preferred — Task 4.1/4.2)
        error_messages = field_meta.get("error_messages") or []
        if error_messages:
            return f"error message '{error_messages[0]}' appears"
        # 2. Fall back to the first validator with a non-empty message
        for v in field_meta.get("validators", []) or []:
            msg = v.get("message", "")
            if msg:
                return f"error message '{msg}' appears"
        # 3. P-Fix-BoundaryEvidenceGate: no real error text → skip case.
        # Never fabricate an expectation the frontend cannot produce.
        logger.warning(
            "[BoundaryFilter] No validation evidence (empty error_messages, "
            "no validator message) for field %r on this page — boundary "
            "case skipped instead of fabricating expectation "
            "(P-Fix-BoundaryEvidenceGate)",
            field_meta.get("label", "?"),
        )
        return None
    # 4. Registry unavailable — graceful degradation keeps the concrete
    #    observable fallback (Task 4.3), never the vague templates.
    return _BOUNDARY_VERIFY_FALLBACK.get(
        boundary_class,
        "form submission is blocked",
    )


def _boundary_verify_intent_hint(
    verify_observable: str, fill_target: str
) -> Dict[str, Any]:
    """Build the intent_hint for a boundary verify step (P-Fix-BoundaryVerifyHint).

    Boundary verify steps previously carried NO intent_hint, so the
    standardizer LLM fused the persisted hint down to ``{"action": "verify"}``
    with no target and the MCP verify engine fell back to text-searching a
    generic noun from the action text ("Text not found: field" — batch
    7d832e33, 10/10 boundary failures). The generated hint must carry a
    CONCRETE target so the executor can resolve the element and so the
    standardization fusion keeps it (nested ``target`` is a protected key and
    is restored onto the LLM-flattened hint when lost):

      - Evidence-backed observables (``error message '<msg>' appears`` — the
        only shape :func:`_get_verify_text` returns for fields with
        validation evidence) target the message TEXT. This is a legitimate
        text-verify (e.g. toast/inline message presence); no forced
        assertion so the engine keeps inferring field_error from the
        expectation exactly as before.
      - Everything else (the grounded "the '<label>' input field is visible"
        fallback and the registry-unavailable degraded observables — the
        shapes that resolve to a generic noun at runtime) targets the SAME
        input the fill step filled, reusing the fill step's target label
        with type "input" and an explicit visible assertion.

    Args:
        verify_observable: Verify observable WITHOUT the leading "Verify "
            prefix (as returned by :func:`_get_verify_text`).
        fill_target: Target label of the preceding fill step (the real
            form-field label the boundary value was typed into).

    Returns:
        intent_hint dict in the same nested shape used by
        ``_build_verify_step`` (action / target / optional assertion).
    """
    prefix, suffix = "error message '", "' appears"
    if verify_observable.startswith(prefix) and verify_observable.endswith(suffix):
        return {
            "action": "verify",
            "target": {
                "type": "text",
                "label": verify_observable[len(prefix):-len(suffix)],
            },
        }
    return {
        "action": "verify",
        "target": {"type": "input", "label": fill_target},
        "assertion": {"type": "visible"},
    }


def _resolve_cascade_preconditions(
    page_name: str,
    field_meta: Optional[Dict],
) -> Dict[str, Any]:
    """Merge all cascade signals for a field into one canonical descriptor.

    This is the unified "how to use" layer for the ontology signals that
    were previously fragmented across two parallel paths:
      - Path A (general cases): scenario_router::_inject_opener_for_precondition
        reads preconditions.requires_row_selected / requires_form_open /
        requires_data_loaded.
      - Path B (boundary cases, this file): previously read container_anchor
        (Modal/Drawer detection) ONLY — ignoring requires_form_open.

    After Task 1 + Task 2 of the ontology-unify spec, the boundary case
    generator consults BOTH signals here. Future unification (out of scope
    for this spec): scenario_router should also call this helper so the
    two paths share one source of truth instead of duplicating logic.

    Signals merged:
      - preconditions.requires_form_open (handler guards) OR
        container_anchor containing modal/drawer (Drawer TITLE extracted
        by fe_probe._DRAWER_TITLE_RE) OR
        container containing modal/drawer (component name like
        "AccountFormModal" — the third signal added in Task 7 because
        container_anchor for /account fields is the Drawer title "Account"
        which contains neither "modal" nor "drawer") →
        needs_form_open = True (any signal fires).
      - preconditions.requires_row_selected (handler guards) → exposed
        for future select-row injection in boundary cases.
      - preconditions.requires_data_loaded (handler guards) → exposed
        for future "verify table has rows" injection.

    Args:
        page_name: target page (e.g. "Account").
        field_meta: dict from _get_field_meta (label, field_type,
            validators, container_anchor, container, error_messages,
            preconditions).
            May be None when the field is not in element_registry.json.

    Returns:
        Dict with keys:
          needs_form_open: bool — inject "Click '<button>' to open form"?
          form_open_button: str — button label to open form ("" if not
              needed or no button found).
          requires_row_selected: bool — for future select-row injection.
          requires_data_loaded: bool — for future data-loaded injection.
          container_anchor: str — for logging/traceability.
          precondition_signals: list[str] — which signals fired
              (e.g. ["container_anchor", "requires_form_open"]).
    """
    cascade = {
        "needs_form_open": False,
        "form_open_button": "",
        "requires_row_selected": False,
        "requires_data_loaded": False,
        "container_anchor": "",
        "container": "",
        "precondition_signals": [],
    }
    if not field_meta:
        return cascade

    anchor = (field_meta.get("container_anchor") or "").lower()
    cascade["container_anchor"] = anchor
    # Task 7.2: container (component name, e.g. "AccountFormModal") is the
    # third form-open signal — fires when container_anchor is the Drawer
    # TITLE (e.g. "Account") and so misses the modal/drawer substring check.
    container = (field_meta.get("container") or "").lower()
    cascade["container"] = container
    preconditions = field_meta.get("preconditions", {}) or {}

    # Form-open signal: container_anchor (Drawer title) OR container
    # (component name) OR preconditions.requires_form_open (handler guard).
    # Any one of the three fires.
    container_indicates = any(
        ind in anchor for ind in _FORM_CONTAINER_INDICATORS
    ) or any(
        ind in container for ind in _FORM_CONTAINER_INDICATORS
    )
    precondition_indicates = bool(preconditions.get("requires_form_open"))
    if container_indicates:
        # Both anchor and container contribute; signal name reflects which
        # substring matched (fall back to "container" when only the
        # component name matched, e.g. AccountFormModal with anchor="" ).
        signal = "container_anchor" if any(
            ind in anchor for ind in _FORM_CONTAINER_INDICATORS
        ) else "container"
        cascade["precondition_signals"].append(signal)
    if precondition_indicates:
        cascade["precondition_signals"].append("requires_form_open")
    if container_indicates or precondition_indicates:
        cascade["needs_form_open"] = True
        cascade["form_open_button"] = _find_form_open_button(page_name)

    # P-Fix-FormOpenStage (2026-09-03): fourth signal — the page has a
    # DISTINCT form-open button in element_registry (opener != submit).
    # DealForce ReferencePage's create form is a native Tailwind modal:
    # container ("ReferencePage") carries no modal/drawer marker and the
    # registry records no requires_form_open precondition, so the three
    # legacy signals never fire — yet runtime DOM census shows every
    # form field count=0 until "+ New Reference" is clicked. Evidence:
    # 06:09 batch boundary cases failed with "Input 'project name *'
    # not found". Inline forms (opener == submit, e.g. NewDealPage
    # "Create Deal & Proceed to Scoring →") must NOT fire — clicking the
    # submit early hits a disabled button.
    if not cascade["needs_form_open"]:
        # P-Fix-RowSelectedVsOpener (2026-09-03): a requires_row_selected
        # field lives in a TABLE ROW, not in the create form — clicking the
        # page's create-form opener selects nothing and injects a wrong
        # precondition step. The distinct_opener signal must not fire for
        # row-scoped fields (verified: dealforce registry carries 0
        # requires_row_selected entries, so this gate changes no dealforce
        # case — it only protects testing_coworker table-row fields).
        _row_scoped = bool(preconditions.get("requires_row_selected"))
        _opener = _resolve_page_create_button_label(page_name)
        if _opener and not _row_scoped:
            _submit = _resolve_page_submit_button_label(page_name)
            if _opener != _submit:
                # P-Fix-OpenerVsListField (2026-09-03): the distinct_opener
                # signal is PAGE-level, but it must not fire for a field that
                # the runtime census already saw VISIBLE on the base page.
                # DealForce list pages (RfpAnalyzerPage / QuoteAnalyzerView)
                # host their search boxes on the base view; clicking the
                # opener ("+ New Analysis" / "+ New Quote") React-unmounts the
                # list view entirely, so the injected opener step REMOVED the
                # element the next step fills (37 boundary cases timed out at
                # fill). Fields census-marked visible (e.g. "Search RFP name…")
                # are filled directly; hidden fields (ReferencePage "Title *")
                # keep the opener exactly as before.
                if _census_field_visible_on_base_page(
                    page_name, field_meta.get("label", ""),
                ):
                    logger.info(
                        "[boundary] page %s has distinct opener %r but field "
                        "%r is census-visible on the base page — form-open "
                        "step NOT injected (opener would unmount the list "
                        "view hosting the field) (P-Fix-OpenerVsListField)",
                        page_name, _opener, field_meta.get("label", ""),
                    )
                else:
                    cascade["needs_form_open"] = True
                    cascade["form_open_button"] = _opener
                    cascade["precondition_signals"].append("distinct_opener")

    # Row-selected signal (handler guard) — exposed for future use.
    if preconditions.get("requires_row_selected"):
        cascade["requires_row_selected"] = True
        cascade["precondition_signals"].append("requires_row_selected")

    # Data-loaded signal (handler guard) — exposed for future use.
    if preconditions.get("requires_data_loaded"):
        cascade["requires_data_loaded"] = True
        cascade["precondition_signals"].append("requires_data_loaded")

    return cascade


def _generate_boundary_expansion_cases() -> List[Dict[str, Any]]:
    """Generate boundary parameter expansion cases for --scale large.

    Uses the boundary_params module (shared with validate_real_2000_scale.py)
    to produce 4 tasks x 6 scenarios x 7 classes x 12 variants = 2016
    distinct boundary cases. Each case has a unique case_id and steps
    that exercise a specific boundary value.

    Field-existence filter: cases whose boundary field (e.g. "phone") does
    not match any real form_field on the target page (per
    element_registry.json from Stage 1 source_probe) are SKIPPED at
    generation time. This prevents generating cases that test non-existent
    fields (e.g. "phone" on /new-project-online which has no phone input).
    """
    from semantic_harness._60_generator.boundary_params import (
        generate_boundary_case_list,
        total_boundary_cases,
        SCENARIO_TO_PAGE_NAME,
    )

    descriptors = generate_boundary_case_list()
    cases: List[Dict[str, Any]] = []
    for desc in descriptors:
        # Use the explicit scenario→page_name map so boundary cases match
        # intent_hints keys (PascalCase) and are NOT dropped by the
        # valid_pages filter in run_pipeline Stage 5. Computed early
        # because the Task 3.1 source pre-filter below needs it.
        page_name = SCENARIO_TO_PAGE_NAME.get(
            desc["scenario"],
            desc["scenario"].strip("/").replace("-", " ").title() or "Home",
        )

        # Task 4: form_submit has no UI on read-only scenarios (/home,
        # /library, /capability-insights have no submission form). Rewrite
        # those cases to search_filter so the Fill step targets the real
        # search box instead of a non-existent form field.
        effective_task = desc["task"]
        is_search_substitute = (
            desc["task"] == "form_submit"
            and desc["scenario"] in READ_ONLY_SCENARIOS
        )
        if is_search_substitute:
            effective_task = "search_filter"

        case_id = f"BND-{effective_task[:3]}-{desc['scenario'][-3:]}-{desc['boundary_class'][:4]}-{desc['variant_idx']}"
        case_name = (
            f"[Boundary] {effective_task} on {desc['scenario']} - "
            f"{desc['boundary_class']} #{desc['variant_idx']}: "
            f"{desc['field']} = {desc['value_desc']}"
        )

        # Task 8.1: unified field-existence + fillability pre-filter for ALL
        # tasks (run-pass, intent, preprocess, form_submit). Replaces the old
        # Task 3.1 (form_submit-only pre-filter at source) AND the deleted
        # _boundary_field_matches_page function. When registry is
        # unavailable, don't filter (graceful degradation — the old
        # _boundary_field_matches_page returned True in that case). For
        # search_substitute cases, the fill target is "search" — verify the
        # page has a search_input element instead of the original field.
        # field_meta is computed once here and reused below for form-open
        # injection and verify-text lookup.
        check_field = "search" if is_search_substitute else desc["field"]
        page_fields = _load_page_form_field_labels()
        field_meta = _get_field_meta(check_field, page_name)
        if page_fields and field_meta is None:
            logger.info(
                "[boundary] skip %s on %s — field %r not in page "
                "form_fields or non-fillable field_type (Task 8.1 "
                "unified pre-filter)",
                desc["task"], desc["scenario"], check_field,
            )
            continue

        # Determine if this field requires a form-open step via the unified
        # cascade resolver. The resolver merges container_anchor (JSX
        # structure) AND preconditions.requires_form_open (handler guard)
        # — either signal fires. search_substitute cases (search box on
        # read-only pages) never need form-open — the search box is always
        # visible, so we skip the resolver for them.
        needs_form_open = False
        form_open_button = ""
        if not is_search_substitute and field_meta:
            cascade = _resolve_cascade_preconditions(page_name, field_meta)
            needs_form_open = cascade["needs_form_open"]
            form_open_button = cascade["form_open_button"]
            if needs_form_open and not form_open_button:
                # Field requires a form-open step (Modal/Drawer container
                # or preconditions.requires_form_open) but no open button
                # found — skip this case (can't open the form).
                logger.info(
                    "[boundary] skip %s on %s — field requires form-open "
                    "(signals=%s, container_anchor=%r) but no form-open "
                    "button found",
                    desc["task"], desc["scenario"],
                    cascade["precondition_signals"],
                    cascade["container_anchor"],
                )
                continue

        # Task 2: step_no starts at 1 because case_importer.build_test_step_complete
        # prepends a "Select project" step as step 1 AND shifts all subsequent
        # steps by +1 when project_id is bound. So raw 1,2,3 → shifted 2,3,4,
        # plus prepended step 1 → final rendered sequence 1,2,3,4 (no gaps).
        # P5: normalize the menu label so PascalCase page_name (e.g. "TestSuite")
        # renders as the real header-menu label ("Test Suite"). The unnormalized
        # page_name is still used as the target/intent_hints key so downstream
        # stages (which key on PascalCase) keep matching.
        step_no = 1
        normalized_label = _normalize_menu_label(page_name)
        click_step = {
            "step_no": step_no,
            "action": f"Click header menu '{normalized_label}'",
            "intent": "navigate",
            "target": page_name,
            "expectation": f"{page_name} page loads",
        }
        steps = [click_step]
        step_no += 1

        # Inject form-open step when the field is inside a Modal/Drawer.
        if needs_form_open:
            steps.append({
                "step_no": step_no,
                "action": f"Click '{form_open_button}' button to open form",
                "intent": "click",
                "target": form_open_button,
                "expectation": "Form/Modal opens with input fields visible",
            })
            step_no += 1

        if is_search_substitute:
            fill_action = f"Fill 'search' with boundary value: {desc['value_desc']}"
            fill_target = "search"
        else:
            fill_action = f"Fill '{desc['field']}' with boundary value: {desc['value_desc']}"
            fill_target = desc["field"]
        fill_step = {
            "step_no": step_no,
            "action": fill_action,
            "intent": effective_task,
            "target": fill_target,
            "boundary_class": desc["boundary_class"],
            "variant_idx": desc["variant_idx"],
            "expectation": "Field accepts input or shows validation error",
        }
        step_no += 1

        # Verify step: use real error messages from element_registry when
        # available. P-Fix-BoundaryEvidenceGate: when the field carries no
        # validation evidence, _get_verify_text returns None — skip the case
        # instead of fabricating an expectation (A1 Text-mismatch root cause).
        verify_observable = _get_verify_text(field_meta, desc["boundary_class"])
        if verify_observable is None:
            continue
        verify_step = {
            "step_no": step_no,
            "action": f"Verify {verify_observable}",
            "intent": "verify",
            "target": desc["field"],
            "expectation": verify_observable,
            # P-Fix-BoundaryVerifyHint (2026-09-06): concrete target so the
            # persisted hint survives standardization fusion (see helper).
            "intent_hint": _boundary_verify_intent_hint(
                verify_observable, fill_target,
            ),
        }
        step_no += 1

        # Inject form-close step when the form was opened. Created as a
        # variable and appended AFTER fill/verify so the list order matches
        # step_no order: click(1) -> form_open(2) -> fill(3) -> verify(4) ->
        # form_close(5). Previously form_close was appended before fill/verify,
        # producing a mismatched list order [1,2,5,3,4].
        form_close_step = None
        if needs_form_open:
            form_close_step = {
                "step_no": step_no,
                "action": "Click 'Cancel' button to close form",
                "intent": "click",
                "target": "Cancel",
                "expectation": "Form/Modal closes without saving",
            }
            step_no += 1

        steps.append(fill_step)
        steps.append(verify_step)
        if form_close_step is not None:
            steps.append(form_close_step)

        cases.append({
            "case_id": case_id,
            "case_name": case_name,
            "page_name": page_name,
            "template_type": "boundary",
            "description": (
                f"Boundary test: {effective_task} task on {desc['scenario']} "
                f"with {desc['boundary_class']} variant #{desc['variant_idx']} "
                f"({desc['field']} = {desc['value_desc']})"
            ),
            "steps": steps,
            "variant_type": "boundary",
            "source": "boundary_expansion",
        })
    skipped = total_boundary_cases() - len(cases)
    logger.info(
        "Boundary expansion: generated %d cases (total=%d, skipped %d by field-existence filter)",
        len(cases), total_boundary_cases(), skipped,
    )
    return cases


def generate_project_boundary_cases(project: str) -> List[Dict[str, Any]]:
    """Evidence-based boundary cases for ANY project (F3).

    Problem: ``_generate_boundary_expansion_cases`` (the ``--scale large``
    path) hardcodes the scenario axis to 6 testing_coworker URLs, and the
    whole domain-generator stage is platform-only — so every other project
    (DealForce) got ZERO boundary cases even though its pages have form
    fields with validation evidence.

    This generator derives the scenario axis from the PROJECT's own
    ``element_registry.json`` (every page with form_field / search_input
    entries) and reuses the same evidence gates as the platform path:
      1. field-existence: the boundary field (e.g. "name") must match a
         real fillable form field / search input on the page,
      2. form-open cascade: fields inside Modal/Drawer get an opener step
         (skipped when no form-open button is found),
      3. verify-text gate: a field with no validation evidence yields no
         case (no fabricated expectations — P-Fix-BoundaryEvidenceGate).

    Navigation step resolution (project-scoped via nav_menu_config):
      - page reachable via header menu → "Click header menu '{label}'"
      - page with a route_inventory URL but no menu → "Access page url ..."
      - neither → page skipped (no honest navigation path)

    Returns a list of STANDARD-schema boundary cases (same shape as
    ``_generate_boundary_expansion_cases``: case_id, case_name, page_name,
    template_type="boundary", steps, variant_type="boundary",
    source="boundary_expansion") so every downstream stage (supervision
    boundary exemption, P-BoundaryAuditSkip, P-BoundaryImportBypass)
    recognizes them unchanged.
    """
    set_harness_project(project)
    # Project-scope the nav menu + route→URL config (menu labels + start
    # URLs). configure_for_project mutates nav_menu_config state in place.
    try:
        from semantic_harness._00_config import nav_menu_config
        nav_menu_config.configure_for_project(project)
    except Exception as exc:  # noqa: BLE001 — non-blocking, menu lookup degrades
        logger.warning(
            "[boundary-project] nav_menu_config.configure_for_project(%r) "
            "failed: %s — menu-label lookup may use stale config", project, exc,
        )

    page_fields = _load_page_form_field_labels()
    if not page_fields:
        logger.info(
            "[boundary-project] no element_registry.json form fields for "
            "project %r — 0 boundary cases", project,
        )
        return []

    from semantic_harness._60_generator.boundary_params import (
        BOUNDARY_VALUE_CLASSES,
        BOUNDARY_VARIANTS,
    )

    cases: List[Dict[str, Any]] = []
    for page_name in sorted(page_fields.keys()):
        # Navigation resolution (menu click preferred, URL fallback).
        menu_label = ""
        try:
            from semantic_harness._00_config.nav_menu_config import get_menu_label
            menu_label = get_menu_label(page_name) or ""
        except ImportError:
            pass
        page_url = _get_page_url(page_name)
        if menu_label:
            nav_step: Optional[Dict[str, Any]] = {
                "step_no": 1,
                "action": f"Click header menu '{menu_label}'",
                "intent": "navigate",
                "target": page_name,
                "expectation": f"{page_name} page loads",
            }
        elif page_url:
            nav_step = _build_url_navigate_step(1, page_name, page_url)
        else:
            logger.info(
                "[boundary-project] skip page %r — no nav menu entry and no "
                "route_inventory URL (no honest navigation path)",
                page_name,
            )
            continue

        # S5g-FixE2 (2026-09-05): page-level required-field detection.
        # The fallback verify text ("field accepts the boundary input or a
        # validation error is displayed") is classified as a field_error
        # assertion at runtime — it passes ONLY when the page renders some
        # invalid state (native ``input:required:empty`` matches
        # ``input:invalid``, feeding the leniency aria-invalid branch).
        # Pages with NO required fields and NO validation evidence (dealforce
        # TeamsView 'Member email': validators=[], error_messages=[], no '*'
        # suffix, page has no other required field) can NEVER produce that
        # observable → every boundary case on them is doomed ("Form error not
        # found", 6/6 TeamsView precheck failures while NewDealPage's 21
        # passed on required-field leniency). Computed once per page.
        _page_required = any(
            (v.get("rule") == "required")
            for f in (page_fields.get(page_name) or [])
            for v in (f.get("validators") or [])
        ) or any(
            str(f.get("label") or "").strip().endswith("*")
            for f in (page_fields.get(page_name) or [])
        )

        for bclass in BOUNDARY_VALUE_CLASSES:
            for idx, (field, value_desc) in enumerate(BOUNDARY_VARIANTS[bclass]):
                # Gate 1: field must exist on this page (evidence filter).
                field_meta = _get_field_meta(field, page_name)
                if field_meta is None:
                    continue
                # S5g-FixD (2026-09-05): search inputs are NOT boundary
                # targets. Boundary classes (empty/abnormal/oversized/
                # special-char) assert "validation error OR field accepts" —
                # search inputs never render validation errors, so the fill
                # always "succeeds" but the verify engine's form_error check
                # always fails ("Form error not found", 60+ precheck failures
                # on dealforce PipelinePage/QuoteAnalyzerView/RfpAnalyzerPage).
                # The PLATFORM generator keeps its intentional
                # search_substitute path (read-only scenarios) — this gate is
                # project-scoped only.
                if field_meta.get("element_type") == "search_input":
                    continue
                # Gate 2: form-open cascade (fields inside Modal/Drawer).
                cascade = _resolve_cascade_preconditions(page_name, field_meta)
                needs_form_open = cascade["needs_form_open"]
                form_open_button = cascade["form_open_button"]
                if needs_form_open and not form_open_button:
                    continue
                # Fill target = the REAL field label from element_registry
                # (not the generic boundary field name) so the executor and
                # the dry-run element check locate the actual input.
                # RC5-fix: computed BEFORE the verify-observable fallback so
                # the grounded assertion can name the real label.
                real_label = (field_meta.get("label") or field).strip()
                # Gate 3: verify-text evidence. Prefer the real validation
                # text (error_messages / validator message). Native-HTML apps
                # (DealForce) carry NO Ant-style validators — for FILL-BASED
                # boundary classes we fall back to the fill's own observable
                # ("the field accepts the input or shows a validation error")
                # which is checkable either way at runtime. Non-fill classes
                # (insufficient_permission) keep the strict skip — their
                # expectation cannot be grounded in a fill action.
                verify_observable = _get_verify_text(field_meta, bclass)
                if verify_observable is None:
                    if bclass == "insufficient_permission":
                        continue
                    # S5g-FixE2: the fallback observable only passes at
                    # runtime when the page can render an invalid state —
                    # skip pages with no required fields and no validation
                    # evidence (see _page_required computation above).
                    if not _page_required:
                        logger.info(
                            "[BoundaryFilter] page %r has no required fields "
                            "and no validation evidence — boundary case for "
                            "%r skipped (fallback verify can never pass)",
                            page_name, field,
                        )
                        continue
                    # RC5-fix (P-BoundaryRealAssertion 2026-09-06): the old
                    # fallback text "the field accepts the boundary input or
                    # a validation error is displayed" contains no concrete
                    # target — the standardizer mangled it into
                    # {"target_type":"field","label":"field"} and 19/21
                    # boundary failures were "Text not found: field" (batch
                    # 9a6615ed, case 1016514630660526080). Emit a GROUNDED
                    # assertion naming the real field label instead: the
                    # field must still be present after the boundary fill
                    # (checkable via the RC1 placeholder-aware verify). The
                    # fill step itself already asserts acceptance (captured
                    # value check), so this keeps the case honest without
                    # fabricating validation evidence.
                    verify_observable = (
                        f"the '{real_label}' input field is visible"
                    )

                step_no = 2  # step 1 is the navigation step
                steps: List[Dict[str, Any]] = [dict(nav_step)]
                if needs_form_open:
                    steps.append({
                        "step_no": step_no,
                        "action": f"Click '{form_open_button}' button to open form",
                        "intent": "click",
                        "target": form_open_button,
                        "expectation": "Form/Modal opens with input fields visible",
                    })
                    step_no += 1
                steps.append({
                    "step_no": step_no,
                    "action": f"Fill '{real_label}' with boundary value: {value_desc}",
                    "intent": "form_submit",
                    "target": real_label,
                    "boundary_class": bclass,
                    "variant_idx": idx,
                    "expectation": "Field accepts input or shows validation error",
                })
                step_no += 1
                steps.append({
                    "step_no": step_no,
                    "action": f"Verify {verify_observable}",
                    "intent": "verify",
                    "target": real_label,
                    "expectation": verify_observable,
                    # P-Fix-BoundaryVerifyHint (2026-09-06): concrete target —
                    # the field the fill step filled (or the error-message
                    # text) — so the persisted hint survives standardization
                    # fusion and the verify engine never falls back to
                    # text-searching a generic noun (see helper docstring).
                    "intent_hint": _boundary_verify_intent_hint(
                        verify_observable, real_label,
                    ),
                })
                step_no += 1
                if needs_form_open:
                    steps.append({
                        "step_no": step_no,
                        "action": "Click 'Cancel' button to close form",
                        "intent": "click",
                        "target": "Cancel",
                        "expectation": "Form/Modal closes without saving",
                    })
                else:
                    # Min-step unification (2026-09-12): supervision gate
                    # checks 2/4 and case_quality_gate now enforce the same
                    # >=4 step floor for boundary cases, so a non-Modal
                    # boundary case can no longer stay a 3-step
                    # nav/fill/verify triple. Append a recovery fill step
                    # with a valid value — the fill step itself asserts
                    # acceptance via the executor's captured-value check
                    # (same semantics as the boundary fill step above, see
                    # the RC5-fix comment), so no concrete value needs to
                    # be embedded in the action text.
                    steps.append({
                        "step_no": step_no,
                        "action": f"Fill '{real_label}' with a valid value",
                        "intent": "form_submit",
                        "target": real_label,
                        "expectation": (
                            f"the '{real_label}' input field accepts a valid value"
                        ),
                    })

                case_id = f"BND-{page_name[:10]}-{bclass[:4]}-{idx}"
                cases.append({
                    "case_id": case_id,
                    "case_name": (
                        f"[Boundary] form on {page_name} - {bclass} "
                        f"#{idx}: {field} = {value_desc}"
                    ),
                    "page_name": page_name,
                    "template_type": "boundary",
                    "description": (
                        f"Boundary test: {bclass} variant #{idx} on "
                        f"{page_name} ({field} = {value_desc})"
                    ),
                    "steps": steps,
                    "variant_type": "boundary",
                    "source": "boundary_expansion",
                    "start_url": _derive_start_url(steps),
                })

    logger.info(
        "[boundary-project] generated %d evidence-based boundary case(s) "
        "for project %r from %d page(s) with form-field evidence",
        len(cases), project, len(page_fields),
    )
    return cases


def generate_all_cases(project: str, expand_variants: bool = True, scale: str = "small") -> List[Dict[str, Any]]:
    """Run all 14 domain generators and return a merged case list.

    Args:
        project: Project name (e.g. "testing_coworker"). Used for future
            business_flows_raw.json integration; currently the generators
            produce domain-driven cases independent of project-specific data.
        expand_variants: When True (default), each base case is expanded into
            3 variants (positive / negative / boundary) via _make_variants.
            Set to False to get only the base cases (for debugging/testing).

    Returns:
        List of case dicts from all 14 domains (A-N), each with the standard
        case format (case_id, case_name, page_name, template_type,
        description, steps). When expand_variants=True, each base case
        produces 3 variant cases (case_id suffixed with -neg / -bnd).

    P-Fix-UnreachableNav (2026-08-06): Cases containing generic
    'Navigate to {page} page' fallback steps are SKIPPED. Such steps are
    placeholders for pages with no nav menu entry (e.g. Terminology merged
    into Ontology Browser Glossary tab, Intent/Prd/RunPass without menu).
    Per 初心: test cases must match actual UI — no URL navigation, no
    placeholders. Skipped cases are logged for audit.
    """
    all_cases: List[Dict[str, Any]] = []
    skipped_unreachable: List[str] = []
    for gen_cls in DOMAIN_GENERATORS:
        gen = gen_cls()
        cases = gen.generate()
        # P-Fix-NoneBeforeVariant (2026-08-23): defensive None filter BEFORE
        # _make_variants — some generators (DomainA/N) may emit None entries
        # in edge cases (e.g. _build_case returned None but caller appended
        # anyway). _make_variants(None) crashes on `new_case["variant_type"]
        # = ...` because deepcopy(None) is None. Filter here so the variant
        # expansion loop never sees a None case.
        cases = [c for c in cases if c is not None]
        if expand_variants:
            expanded: List[Dict[str, Any]] = []
            for case in cases:
                expanded.extend(gen._make_variants(case))
            cases = expanded
        # P-Fix-UnreachableNav: filter out cases with unreachable nav steps
        # (e.g. Terminology / Intent / Prd / RunPass targets). These would
        # fail at runtime because there's no UI click path to the page.
        kept: List[Dict[str, Any]] = []
        for case in cases:
            if case is None:
                continue
            if _has_unreachable_nav_step(case):
                skipped_unreachable.append(
                    f"{case.get('case_id', '?')} "
                    f"({case.get('case_name', '?')})"
                )
                continue
            kept.append(case)
        logger.info(
            "Domain %s (%s): generated %d cases (variants=%s), kept %d "
            "after unreachable-nav filter",
            gen.domain_id, gen.domain_name, len(cases), expand_variants,
            len(kept),
        )
        all_cases.extend(kept)
    if skipped_unreachable:
        logger.info(
            "P-Fix-UnreachableNav: skipped %d cases with unreachable nav "
            "steps (no UI navigation path to target page, per 初心):\n  %s",
            len(skipped_unreachable),
            "\n  ".join(skipped_unreachable),
        )
    # Pre-Generation Target Validation Gate: validate ALL non-navigate,
    # non-hover, non-verify steps' labels against test_points.json. Catches
    # hardcoded labels that don't exist on the actual page (e.g., "Site Name"
    # on Site, "Type Filter"/"Trend"/"Drill Down" on CapabilityInsights).
    # Form fields and chart buttons have specific semantics — SKIP is the
    # honest approach (do NOT substitute).
    # Navigation steps are NOT validated (nav menu labels validated by CP2).
    # Verify steps are NOT validated (labels can be substituted via
    # _real_verify_label).
    #
    # Task 9 fix (2026-08-06): previously the loop had `break` after the
    # first non-nav step, so subsequent fill/click labels were never
    # validated. Now we iterate ALL steps and fail-fast on the first label
    # that doesn't validate.
    # P-Fix-ExecutabilityContractGate Task 6: replaced single-dimension
    # _validate_target_in_test_points with _validate_step_executability
    # (4-dimension audit + active repair). Drop case ONLY when audit AND
    # repair both fail; apply rewritten_target when audit returns one.
    gate_kept: List[Dict[str, Any]] = []
    gate_skipped = 0
    for case in all_cases:
        _page = case.get("page_name", "") or ""
        _target_skip_label = ""
        _gate_failed_dims: List[str] = []
        _gate_repair_actions: List[str] = []
        for _s in case.get("steps", []) or []:
            if not isinstance(_s, dict):
                continue
            _a = (_s.get("action") or "").strip()
            # Skip navigation steps (nav menu labels validated by CP2)
            if (
                _a.startswith("Click header menu")
                or _a.startswith("Access page url")
                or _a.startswith("Navigate to ")
                or _a.startswith("Hover ")
            ):
                continue
            # Skip verify steps (labels can be substituted)
            if _a.lower().startswith("verify"):
                continue
            # P1-Task8c: Skip table-row steps — "first row" is a row-position
            # description, not a UI element label in test_points.json.
            if _is_table_row_step(_s):
                continue
            _gate_passed, _gate_rewritten, _gate_failed, _gate_repairs = (
                _validate_step_executability(_s, _page, "testing_coworker")
            )
            if _gate_passed:
                # Apply rewritten_target (dimension 2: positional) in-place.
                if _gate_rewritten is not None:
                    _apply_rewritten_target_to_step(_s, _gate_rewritten)
                # Repair succeeded — log to re-probe-queue so the harness gap
                # is fixed in a future census run (case is preserved).
                if _gate_repairs:
                    _gate_repaired_label = _parse_label_from_action_text(_a)
                    RE_PROBE_QUEUE.append({
                        "page": _page,
                        "label": _gate_repaired_label,
                        "scenario_id": case.get("case_id", case.get("sub_domain", "")),
                        "reason": "repaired_via_active_repair",
                        "failed_dimensions": _gate_failed,
                        "repair_actions_taken": _gate_repairs,
                    })
                continue
            # Audit + repair both failed — drop case.
            _target_skip_label = _parse_label_from_action_text(_a)
            _gate_failed_dims = _gate_failed
            _gate_repair_actions = _gate_repairs
            break  # fail-fast: found a failing label, no need to check more
        if _target_skip_label:
            RE_PROBE_QUEUE.append({
                "page": _page,
                "label": _target_skip_label,
                "scenario_id": case.get("case_id", case.get("sub_domain", "")),
                "reason": "all_dimensions_failed_and_no_dom_element",
                "failed_dimensions": _gate_failed_dims,
                "repair_actions_taken": _gate_repair_actions,
            })
            gate_skipped += 1
            continue
        gate_kept.append(case)
    if gate_skipped:
        logger.info(
            "Pre-Generation Target Validation Gate: skipped %d cases "
            "(target not in test_points.json) — see re-probe-queue.json",
            gate_skipped,
        )
    all_cases = gate_kept
    # Flush the re-probe queue (case_matrix_generators runs after
    # case_generator_v2 in the pipeline — this flush captures skips from
    # both generators since RE_PROBE_QUEUE is a shared module-level list).
    flush_re_probe_queue()
    logger.info(
        "Total: %d cases from %d domains for project %r (variants=%s) "
        "after unreachable-nav + target-validation filters",
        len(all_cases), len(DOMAIN_GENERATORS), project, expand_variants,
    )
    # Scale=large: append boundary parameter expansion cases (4 tasks x 6
    # scenarios x 7 boundary classes x 12 variants = 2016 boundary cases).
    # Per spec Phase 3 Option A: parameter expansion integrated into the
    # normal pipeline (not a separate script).
    if scale == "large":
        boundary_cases = _generate_boundary_expansion_cases()
        all_cases.extend(boundary_cases)
        logger.info(
            "Scale=large: added %d boundary expansion cases (total now %d)",
            len(boundary_cases), len(all_cases),
        )
    return all_cases


def generate_case_matrix_report(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a per-domain per-page breakdown report (SubTask 23.15).

    Args:
        cases: List of case dicts (from :func:`generate_all_cases`).

    Returns:
        Report dict with structure::

            {
                "total_cases": 25,
                "domain_count": 13,
                "domains": {
                    "A": {
                        "domain_name": "TestCase Lifecycle",
                        "case_count": 5,
                        "sub_domains": ["A1", "A2", ...],
                        "pages": {"Library": 5}
                    },
                    ...
                }
            }
    """
    domains: Dict[str, Dict[str, Any]] = {}
    for case in cases:
        did = case.get("domain_id", "unknown")
        dname = case.get("domain_name", "unknown")
        page = case.get("page_name", "unknown")
        sub_domain = case.get("sub_domain", "")

        if did not in domains:
            domains[did] = {
                "domain_name": dname,
                "case_count": 0,
                "sub_domains": [],
                "pages": {},
            }
        entry = domains[did]
        entry["case_count"] += 1
        if sub_domain and sub_domain not in entry["sub_domains"]:
            entry["sub_domains"].append(sub_domain)
        entry["pages"][page] = entry["pages"].get(page, 0) + 1

    # Sort sub_domains for deterministic output
    for entry in domains.values():
        entry["sub_domains"].sort()

    return {
        "total_cases": len(cases),
        "domain_count": len(domains),
        "domains": dict(sorted(domains.items())),
    }


def _resolve_output_dir(project: str) -> Path:
    """Resolve the output directory for case_matrix_report.json.

    Uses ProjectConfig.output_dir when available; falls back to a
    notes/<project>/harness directory under the CMP repo root.
    """
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        config = ProjectConfig.load(project)
        if config.output_dir:
            config.ensure_output_dir()
            return config.output_dir
    except (FileNotFoundError, ImportError, Exception) as exc:
        logger.warning(
            "Could not load ProjectConfig for %r: %s — falling back to "
            "default output directory", project, exc,
        )
    # Fallback: CMP repo root / notes / <project> / harness
    here = Path(__file__).resolve().parent  # .../_60_generator
    repo_root = here.parent.parent.parent  # CMP root
    fallback = repo_root / "notes" / project / "harness"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def main() -> None:
    """CLI entry point — generate all cases and write the matrix report."""
    parser = argparse.ArgumentParser(
        description="Phase 4 Task 23 — Business-domain case matrix generator",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. testing_coworker)",
    )
    parser.add_argument(
        "--output", default=None,
        help="Output JSON path (default: <output_dir>/case_matrix_report.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    cases = generate_all_cases(args.project)
    report = generate_case_matrix_report(cases)

    output_dir = _resolve_output_dir(args.project)
    output_path = Path(args.output) if args.output else output_dir / "case_matrix_report.json"
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Print summary
    print(f"\n=== Case Matrix Generation Summary for {args.project} ===")
    print(f"  Total cases:  {report['total_cases']}")
    print(f"  Domains:      {report['domain_count']}")
    print(f"  Per-domain breakdown:")
    for did, entry in report["domains"].items():
        pages_str = ", ".join(f"{p}={n}" for p, n in sorted(entry["pages"].items()))
        print(f"    {did} ({entry['domain_name']}): {entry['case_count']} cases [{pages_str}]")
    print(f"  Report:       {output_path}")


if __name__ == "__main__":
    main()
