"""Unit tests for case-generation quality fixes B1-B4 (DealForce, 2026-09-02).

B1 (P-Fix-EmojiLabelStrip + census global-element dedup):
  - emoji / non-ASCII label prefixes are STRIPPED, not whole-discarded
    ('📊\\nIntelligence Hub' → 'Intelligence Hub')
  - _is_valid_label behavior for pure-ASCII labels is unchanged (no
    regression for testing_coworker, whose labels are mostly ASCII)
  - census _dedup_global_elements removes sidebar chrome that appears on
    >= 80% of pages, keeps genuinely page-local elements

B2 (P-Fix-LabelSymmetry):
  - the test_points label index and step labels share the same whitespace
    cleaning (newline → space + collapse), so a raw tp label
    'Docs & Tutorials\\nGUIDE' matches a step label 'Docs & Tutorials GUIDE'
    in the Executability Gate

B3 (P-Fix-SingleFormOpener):
  - a single-page form (form fields, NO table/list container — e.g.
    dealforce NewDealPage) gets NO form-opener injection (the form is
    already open on page load; the injected opener clicked the SUBMIT
    button with an empty form)
  - regular list pages still get a real-label opener

B4 (P-Fix-P4SearchGate + P-Fix-FormFieldRegistryGate):
  - P4 (Search/Filter) evidence requires a real search input test_point
    (type=input/filter AND a search keyword in the label)
  - P10/P19 form-field fill labels are validated against the page's
    element_registry records with fuzzy matching; phantom fields drop

Plus a regression test for the P1 prefill '{timestamp}' NameError
(scenario_templates.py P-Fix-RequiredFieldsPrefill).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._60_generator.test_case_quality_fixes
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._00_config import nav_menu_config
from semantic_harness._00_config.live_ui_overrides import get_form_open_pages
from semantic_harness._60_generator.case_generator_v2 import (
    _filter_fields_by_registry,
    _is_valid_label,
    _page_has_search_input_evidence,
    _strip_non_ascii_label,
)
from semantic_harness._60_generator.element_case_builder import (
    _CREATE_BUTTON_PAGE_CACHE,
    _NAV_MENU_LABELS_CACHE,
    _PAGE_KNOWN_CACHE,
    _SINGLE_FORM_PAGE_CACHE,
    _TEST_POINTS_LABEL_INDEX_CACHE,
    _build_opener_step,
    _clean_label_whitespace,
    _index_label_variants,
    _page_is_single_form,
    _strip_symbols_for_match,
    _validate_target_in_test_points,
    audit_and_inject_preconditions,
)
from semantic_harness._12_runtime_probe.census_probe import (
    GLOBAL_ELEMENT_MIN_PAGES,
    GLOBAL_ELEMENT_PAGE_RATIO,
    _dedup_global_elements,
)
from semantic_harness._50_scenarios.scenario_templates import (
    scenario_p1_create_entity,
)


# ─── Shared helpers ─────────────────────────────────────────────────────────

def _cleanup_caches(*keys: str) -> None:
    """Remove seeded cache entries so tests stay hermetic."""
    for cache in (
        _SINGLE_FORM_PAGE_CACHE,
        _CREATE_BUTTON_PAGE_CACHE,
        _PAGE_KNOWN_CACHE,
        _TEST_POINTS_LABEL_INDEX_CACHE,
    ):
        for key in keys:
            cache.pop(key, None)


def _make_step(step_no: int, action: str, intent_hint: Dict = None) -> Dict:
    step: Dict = {
        "step_no": step_no,
        "action": action,
        "expected": "Step executes",
        "scenario_id": "P10",
        "scenario_name": "Form Submit",
        "covers_rules": [],
    }
    if intent_hint is not None:
        step["intent_hint"] = intent_hint
    return step


def _fill_step(step_no: int, label: str) -> Dict:
    return _make_step(
        step_no,
        f"Fill 'AutoTest-{{timestamp}}' into the input field with label or placeholder '{label}'",
        intent_hint={"action": "fill", "target": {"type": "input", "label": label}},
    )


# ─── B1: emoji / non-ASCII label stripping ─────────────────────────────────

def test_b1_strip_emoji_prefix() -> None:
    """'📊\\nIntelligence Hub' must survive as 'Intelligence Hub', not be discarded."""
    assert _strip_non_ascii_label("📊\nIntelligence Hub") == "Intelligence Hub"


def test_b1_strip_emoji_inline() -> None:
    """Emoji between ASCII words collapse to a single space."""
    assert _strip_non_ascii_label("🔑 Key Results 📈") == "Key Results"


def test_b1_pure_emoji_returns_empty() -> None:
    """A label with no ASCII remainder is empty (caller discards it)."""
    assert _strip_non_ascii_label("📊") == ""
    assert _strip_non_ascii_label("🔑 📈") == ""


def test_b1_ascii_label_unchanged() -> None:
    """Pure-ASCII labels pass through with whitespace normalization only."""
    assert _strip_non_ascii_label("Search") == "Search"
    assert _strip_non_ascii_label("Docs & Tutorials") == "Docs & Tutorials"
    assert _strip_non_ascii_label("a  b\n c") == "a b c"


def test_b1_preserves_non_ascii_punctuation() -> None:
    """R5 root fix (bf9481e4): '·' is punctuation rendered verbatim by the
    live DOM and supervision Check 7 only rejects non-ASCII LETTERS — the
    strip must keep it (stripping it baked 'TCV (restricted L2)' into cases
    while the census/live label is 'TCV (restricted · L2)')."""
    assert _strip_non_ascii_label("TCV (restricted · L2)") == "TCV (restricted · L2)"
    assert _strip_non_ascii_label("A · B") == "A · B"


def test_b1_still_strips_emoji_and_arrows() -> None:
    """Emoji (So) and arrows (Sm) are NOT punctuation — still stripped."""
    assert _strip_non_ascii_label("✅TaskBoard") == "TaskBoard"
    assert _strip_non_ascii_label("Next →") == "Next"
    assert _strip_non_ascii_label("技术分享") == ""


def test_b1_is_valid_label_ascii_regressions() -> None:
    """_is_valid_label keeps its pure-ASCII behavior (no testing_coworker regression)."""
    assert _is_valid_label("Search") is True
    assert _is_valid_label("Docs & Tutorials") is True
    assert _is_valid_label("Intelligence Hub") is True
    # Code identifiers still rejected (supervision Check 19).
    assert _is_valid_label("CertificationManagement") is False
    assert _is_valid_label("smoke_superadmin") is False


def test_b1_is_valid_label_rejects_raw_non_ascii() -> None:
    """P-Fix-EmojiMenuLabels (2026-09-04): emoji/symbols are VALID verbatim UI
    labels (only non-English LETTERS are rejected — supervision Check 7 is
    letter-based). Raw emoji labels must pass; non-English letters must not."""
    assert _is_valid_label("📊\nIntelligence Hub") is True
    assert _is_valid_label("工作原理") is False


# ─── B1: census global-element dedup ────────────────────────────────────────

def _tp(page: str, label: str, tp_type: str = "button") -> Dict[str, Any]:
    return {"page": page, "label": label, "type": tp_type, "action_verb": "Click"}


def test_b1_global_element_removed_on_all_pages() -> None:
    """Sidebar chrome present on 100% of pages is removed entirely."""
    pages = ["RolesView", "UsersView", "ScorecardPage", "CopilotPage", "HistoricalPage"]
    tps = []
    for page in pages:
        tps.append(_tp(page, "📊\nIntelligence Hub"))
        tps.append(_tp(page, f"{page} Action"))  # page-local element
    result = _dedup_global_elements(tps)
    hub = [tp for tp in result if tp["label"] == "📊\nIntelligence Hub"]
    assert hub == [], f"global chrome should be removed, got {len(hub)} entries"
    assert len(result) == len(pages), "each page keeps its page-local element"


def test_b1_partial_presence_kept() -> None:
    """An element on 60% of pages (below the 80% threshold) is page-local — kept."""
    pages = ["P1", "P2", "P3", "P4", "P5"]
    tps = [_tp(p, "Shared Column", "table_column") for p in pages[:3]]
    tps += [_tp(p, "Local Button") for p in pages]
    result = _dedup_global_elements(tps)
    kept = [tp for tp in result if tp["label"] == "Shared Column"]
    assert len(kept) == 3, "element below GLOBAL_ELEMENT_PAGE_RATIO must be kept"


def test_b1_below_min_pages_no_dedup() -> None:
    """With fewer than GLOBAL_ELEMENT_MIN_PAGES pages, presence everywhere is coincidence."""
    assert GLOBAL_ELEMENT_MIN_PAGES >= 2
    tps = [_tp("A", "Nav"), _tp("B", "Nav")]
    assert _dedup_global_elements(tps) == tps, "no dedup below the min-page threshold"


def test_b1_label_type_pair_keyed() -> None:
    """Global judgment is keyed on (label, type): same label, different type is NOT global."""
    assert GLOBAL_ELEMENT_PAGE_RATIO > 0
    pages = ["A", "B", "C", "D"]
    tps = [_tp(p, "Search", "button") for p in pages]
    tps += [_tp(p, "Search", "input") for p in pages[:2]]  # input variant on 50%
    result = _dedup_global_elements(tps)
    buttons = [tp for tp in result if tp["type"] == "button"]
    inputs = [tp for tp in result if tp["type"] == "input"]
    assert buttons == [], "button variant on all pages is global chrome"
    assert len(inputs) == 2, "input variant on half the pages must be kept"


def test_b1_unlabeled_test_point_kept() -> None:
    """Empty-label test_points never participate in the dedup key — always kept."""
    pages = ["A", "B", "C", "D"]
    tps = [_tp(p, "") for p in pages]
    assert _dedup_global_elements(tps) == tps


# ─── B2: label cleaning symmetry ────────────────────────────────────────────

def test_b2_clean_label_whitespace() -> None:
    """Newline → space + whitespace collapse, matching the generator-side cleaning."""
    assert _clean_label_whitespace("Docs & Tutorials\nGUIDE") == "Docs & Tutorials GUIDE"
    assert _clean_label_whitespace("Docs & Tutorials\r\nGUIDE") == "Docs & Tutorials GUIDE"
    assert _clean_label_whitespace(" a  b   c ") == "a b c"
    assert _clean_label_whitespace("") == ""
    assert _clean_label_whitespace(None) == ""


def test_b2_symmetry_with_generator_cleaning() -> None:
    """Index-side cleaning must equal the generator-side whitespace normalization.

    The generator cleans step labels with newline → space + collapse (see the
    tp_label sanitization in case_generator_v2), and _strip_non_ascii_label
    implements exactly that for ASCII input (the non-ASCII strip is a no-op).
    """
    labels = [
        "Docs & Tutorials\nGUIDE",
        "Deal Name *",
        "Multi  space   label",
        "Trailing \n whitespace \t tab",
    ]
    for label in labels:
        assert _clean_label_whitespace(label) == _strip_non_ascii_label(label), \
            f"cleaning asymmetry for {label!r}"


def test_b2_validate_matches_cleaned_label() -> None:
    """Step label 'B2 Symmetry Label GUIDE' must match an index built from raw
    tp label 'B2 Symmetry Label\\nGUIDE' (the DealForce P8 link-case killer)."""
    project = "b2_fake_project"
    raw_tp_label = "B2 Symmetry Label\nGUIDE"
    # Seed the cache exactly the way _load_test_points_label_index builds it.
    _TEST_POINTS_LABEL_INDEX_CACHE[project] = {
        "B2DocsPage": {_clean_label_whitespace(raw_tp_label).lower()},
    }
    try:
        assert _validate_target_in_test_points(
            "B2DocsPage", "B2 Symmetry Label GUIDE", project=project,
        ) is True
    finally:
        _cleanup_caches(project)


def test_b2_validate_rejects_absent_label() -> None:
    """Negative control: a label genuinely absent from the page's index fails."""
    project = "b2_fake_project"
    _TEST_POINTS_LABEL_INDEX_CACHE[project] = {
        "B2DocsPage": {"totally different label"},
    }
    try:
        assert _validate_target_in_test_points(
            "B2DocsPage", "B2 Symmetry Label GUIDE", project=project,
        ) is False
    finally:
        _cleanup_caches(project)


def test_b2_raw_index_would_not_match() -> None:
    """Documents the pre-fix bug: an index built with lower().strip() ONLY
    (raw newline kept) does NOT match the cleaned step label — this is the
    asymmetry the fix removes."""
    project = "b2_fake_project"
    raw_tp_label = "B2 Symmetry Label\nGUIDE"
    _TEST_POINTS_LABEL_INDEX_CACHE[project] = {
        "B2DocsPage": {raw_tp_label.lower()},  # OLD behavior: raw newline kept
    }
    try:
        assert _validate_target_in_test_points(
            "B2DocsPage", "B2 Symmetry Label GUIDE", project=project,
        ) is False
    finally:
        _cleanup_caches(project)


# ─── B4: live-label index (P-Fix-LiveLabelIndex) ────────────────────────────

def test_b4_strip_symbols_for_match() -> None:
    """Decorative symbols (glyphs, plus, ellipsis, middle dot, arrows) drop;
    letters/digits/space stay; a symbols-only label yields '' (no match key)."""
    assert _strip_symbols_for_match("⟳ Update Tracker") == "update tracker"
    assert _strip_symbols_for_match("＋ New Deal") == "new deal"
    assert _strip_symbols_for_match("+ New Deal") == "new deal"
    assert _strip_symbols_for_match("Search tasks or assignees…") == \
        "search tasks or assignees"
    assert _strip_symbols_for_match("TCV (restricted · L2)") == "tcv restricted l2"
    assert _strip_symbols_for_match("Open in new tab ↗") == "open in new tab"
    assert _strip_symbols_for_match("＋") == ""


def test_b4_index_label_variants() -> None:
    """A label indexes under BOTH its cleaned form and its stripped form."""
    variants = _index_label_variants("New client option…")
    assert variants == {"new client option…", "new client option"}


def test_b4_validate_matches_live_decorated_labels() -> None:
    """The 148-case DealForce executability-gate killer: step labels parsed
    WITHOUT decorations must match index labels WITH them (and vice versa)."""
    project = "b4_fake_project"
    _TEST_POINTS_LABEL_INDEX_CACHE[project] = {
        "TaskBoardPage": _index_label_variants("Search tasks or assignees…"),
        "PipelinePage": _index_label_variants("New Deal"),
        "HistoricalPage": _index_label_variants("⟳ Update Tracker"),
        "ReferencePage": _index_label_variants("TCV (restricted · L2)"),
        "PipelineDashboardPage": _index_label_variants("Open in new tab ↗"),
    }
    try:
        assert _validate_target_in_test_points(
            "TaskBoardPage", "Search tasks or assignees", project=project,
        ) is True
        assert _validate_target_in_test_points(
            "HistoricalPage", "＋ New Deal", project=project,
        ) is True
        assert _validate_target_in_test_points(
            "HistoricalPage", "+ New Deal", project=project,
        ) is True
        assert _validate_target_in_test_points(
            "HistoricalPage", "Update Tracker", project=project,
        ) is True
        assert _validate_target_in_test_points(
            "ReferencePage", "TCV (restricted L2)", project=project,
        ) is True
        assert _validate_target_in_test_points(
            "PipelineDashboardPage", "Open in new tab", project=project,
        ) is True
        # Decorated lookup against a PLAIN index entry also matches.
        assert _validate_target_in_test_points(
            "TaskBoardPage", "Search tasks or assignees…", project=project,
        ) is True
    finally:
        _cleanup_caches(project)


def test_b4_validate_still_rejects_absent_label() -> None:
    """Negative control: symbol stripping must not make absent labels pass."""
    project = "b4_fake_project"
    _TEST_POINTS_LABEL_INDEX_CACHE[project] = {
        "TaskBoardPage": _index_label_variants("Search tasks or assignees…"),
    }
    try:
        assert _validate_target_in_test_points(
            "TaskBoardPage", "Completely Different Label", project=project,
        ) is False
    finally:
        _cleanup_caches(project)


# ─── B3: single-page form opener skip ──────────────────────────────────────

_SINGLE_FORM_PAGE = "NewDealPageFake"
_LIST_PAGE = "RfpAnalyzerFakePage"
_REAL_CREATE_BUTTON = "+ New Analysis"


def _seed_b3_caches() -> None:
    """Seed the registry-derived caches so tests stay hermetic (no file I/O).

    _SINGLE_FORM_PAGE models a single-page form (form fields, no list
    container — the NewDealPage verdict); _LIST_PAGE models a regular list
    page whose create button resolves from the registry cache.
    """
    _SINGLE_FORM_PAGE_CACHE[_SINGLE_FORM_PAGE] = True
    _SINGLE_FORM_PAGE_CACHE[_LIST_PAGE] = False
    _CREATE_BUTTON_PAGE_CACHE[_LIST_PAGE] = _REAL_CREATE_BUTTON
    _CREATE_BUTTON_PAGE_CACHE[_SINGLE_FORM_PAGE] = None
    _PAGE_KNOWN_CACHE[_LIST_PAGE] = True
    _PAGE_KNOWN_CACHE[_SINGLE_FORM_PAGE] = True


def test_b3_build_opener_skips_single_form() -> None:
    """_build_opener_step returns None (skip injection) for a single-page form."""
    _seed_b3_caches()
    try:
        opener = _build_opener_step(
            step_no=0,
            missing_state="form_open",
            suggested_action="Click 'Add' button (open create form)",
            scenario_id="P10",
            scenario_name="Form Submit",
            page=_SINGLE_FORM_PAGE,
        )
        assert opener is None, "single-page form must NOT get a form opener"
    finally:
        _cleanup_caches(_SINGLE_FORM_PAGE, _LIST_PAGE)


def test_b3_build_opener_uses_real_label_on_regular_page() -> None:
    """A regular list page gets an opener carrying the page's REAL create button."""
    _seed_b3_caches()
    try:
        opener = _build_opener_step(
            step_no=0,
            missing_state="form_open",
            suggested_action="Click 'Add' button (open create form)",
            scenario_id="P10",
            scenario_name="Form Submit",
            page=_LIST_PAGE,
        )
        assert opener is not None
        assert opener["action"] == \
            f"Click '{_REAL_CREATE_BUTTON}' button (open create form)"
        assert opener["_injected_by_precondition_audit"] is True
    finally:
        _cleanup_caches(_SINGLE_FORM_PAGE, _LIST_PAGE)


def _single_form_case(page: str) -> Dict[str, Any]:
    """Model of the failing DealForce NewDealPage P10 case: navigate → fills → submit."""
    return {
        "case_name": f"{page} - Form Submit",
        "page": page,
        "scenario_id": "P10",
        "scenario_name": "Form Submit",
        "steps": [
            _make_step(1, "Navigate to the page"),
            _fill_step(2, "Deal Name *"),
            _fill_step(3, "Deal Type *"),
            _make_step(
                4,
                "Click 'Create Deal & Proceed to Scoring' button",
                intent_hint={
                    "action": "click",
                    "target": {"type": "button", "label": "Create Deal & Proceed to Scoring"},
                },
            ),
        ],
    }


def test_b3_audit_inject_no_opener_for_single_form() -> None:
    """End-to-end: NO opener is injected for a single-page form (B3 fix).

    Pre-fix, the injected 'Click <create-word button> (open create form)' step
    clicked the form's SUBMIT button with an EMPTY form — 9 DealForce failures.
    """
    _seed_b3_caches()
    try:
        case = _single_form_case(_SINGLE_FORM_PAGE)
        before = [s["action"] for s in case["steps"]]
        injected = audit_and_inject_preconditions(case)
        assert injected == 0, f"expected 0 openers on a single-page form, got {injected}"
        assert [s["action"] for s in case["steps"]] == before, \
            "step list must be unchanged when the opener is skipped"
        assert len(case["steps"]) == 4
    finally:
        _cleanup_caches(_SINGLE_FORM_PAGE, _LIST_PAGE)


def test_b3_audit_inject_opener_for_regular_page() -> None:
    """End-to-end: a regular list page still gets exactly one real-label opener."""
    _seed_b3_caches()
    try:
        case = _single_form_case(_LIST_PAGE)
        injected = audit_and_inject_preconditions(case)
        assert injected == 1, f"expected 1 opener on a regular page, got {injected}"
        assert len(case["steps"]) == 5
        opener = case["steps"][1]  # inserted before the first fill (step 2)
        assert opener["action"] == \
            f"Click '{_REAL_CREATE_BUTTON}' button (open create form)"
        assert opener.get("_injected_by_precondition_audit") is True
        for i, step in enumerate(case["steps"], 1):
            assert step["step_no"] == i, "step numbers must be sequential after injection"
    finally:
        _cleanup_caches(_SINGLE_FORM_PAGE, _LIST_PAGE)


# ─── P-Fix-FormOpenPages: explicit form_open_pages override ────────────────

_FORM_OPEN_PAGE = "ReferencePageFake"


def test_pfix_form_open_pages_override_forces_opener() -> None:
    """A form_open_pages page gets a real-label opener despite single-form shape.

    dealforce ReferencePage (2026-09-19): its registry shape looks
    single-form (form fields present, table columns removed because they
    live inside the create modal), so B3 skipped opener injection — the 4
    field-behavior cases ran fills with the modal closed and failed with
    "Input not found". The explicit ``form_open_pages`` override must flip
    the verdict and let the audit inject the opener resolved from the
    registry cache ('＋ New Case').
    """
    _cleanup_caches(_FORM_OPEN_PAGE)
    _CREATE_BUTTON_PAGE_CACHE[_FORM_OPEN_PAGE] = "＋ New Case"
    _PAGE_KNOWN_CACHE[_FORM_OPEN_PAGE] = True
    try:
        with mock.patch.object(
            nav_menu_config, "get_current_project",
            return_value="fakeproj",
        ), mock.patch(
            "semantic_harness._00_config.live_ui_overrides."
            "get_form_open_pages",
            return_value={_FORM_OPEN_PAGE: "＋ New Case"},
        ):
            assert _page_is_single_form(_FORM_OPEN_PAGE) is False, \
                "form_open_pages override must beat the single-form heuristic"
            case = _single_form_case(_FORM_OPEN_PAGE)
            injected = audit_and_inject_preconditions(case)
        assert injected == 1, f"expected 1 opener, got {injected}"
        opener = case["steps"][1]  # inserted before the first fill (step 2)
        assert opener["action"] == "Click '＋ New Case' button (open create form)"
        for i, step in enumerate(case["steps"], 1):
            assert step["step_no"] == i, \
                "step numbers must be sequential after injection"
    finally:
        _cleanup_caches(_FORM_OPEN_PAGE)


def test_pfix_form_open_pages_getter_shapes() -> None:
    """get_form_open_pages parses the section; missing/malformed → {}."""
    with mock.patch(
        "semantic_harness._00_config.live_ui_overrides.load_overrides",
        return_value={"form_open_pages": {"ReferencePage": "＋ New Case"}},
    ):
        assert get_form_open_pages("demo") == {"ReferencePage": "＋ New Case"}
    with mock.patch(
        "semantic_harness._00_config.live_ui_overrides.load_overrides",
        return_value={},
    ):
        assert get_form_open_pages("demo") == {}
    with mock.patch(
        "semantic_harness._00_config.live_ui_overrides.load_overrides",
        return_value={"form_open_pages": ["ReferencePage"]},
    ):
        assert get_form_open_pages("demo") == {}


def test_pfix_form_open_pages_dealforce_config() -> None:
    """The shipped dealforce.json carries the ReferencePage opener entry."""
    pages = get_form_open_pages("dealforce")
    assert pages.get("ReferencePage") == "＋ New Case"


# ─── B4: P4 search-input evidence gate ──────────────────────────────────────

def test_b4_search_input_evidence() -> None:
    assert _page_has_search_input_evidence(
        [{"type": "input", "label": "Search"}]
    ) is True


def test_b4_filter_type_with_keyword() -> None:
    assert _page_has_search_input_evidence(
        [{"type": "filter", "label": "Filter by name"}]
    ) is True


def test_b4_keyword_variants() -> None:
    for label in ("search deals", "Find User", "Query Box", "Filter"):
        assert _page_has_search_input_evidence(
            [{"type": "input", "label": label}]
        ) is True, f"label {label!r} must count as search evidence"


def test_b4_no_search_input() -> None:
    """HistoricalPage case: inputs without search keywords are NOT evidence."""
    assert _page_has_search_input_evidence(
        [{"type": "input", "label": "Name"}, {"type": "select", "label": "Status"}]
    ) is False


def test_b4_wrong_type_not_evidence() -> None:
    """A button labeled 'Search' or a select labeled 'Filter' is not an input —
    census assigns verb='Filter' to selects/table_columns, which routed phantom
    P4 cases (the exact bug the gate closes)."""
    assert _page_has_search_input_evidence(
        [{"type": "button", "label": "Search"}]
    ) is False
    assert _page_has_search_input_evidence(
        [{"type": "select", "label": "Filter Type"}]
    ) is False
    assert _page_has_search_input_evidence(
        [{"type": "table_column", "label": "Search Count"}]
    ) is False


def test_b4_empty_test_points() -> None:
    assert _page_has_search_input_evidence([]) is False
    assert _page_has_search_input_evidence(None) is False


# ─── B4: P10/P19 form-field registry gate ──────────────────────────────────

_NEW_DEAL_REGISTRY: List[Dict[str, Any]] = [
    {"page": "NewDealPage", "element_type": "form_field", "label": "Deal Name *"},
    {"page": "NewDealPage", "element_type": "form_field", "label": "target gm"},
    {"page": "NewDealPage", "element_type": "form_field", "label": "Strategic Context *"},
    {"page": "OtherPage", "element_type": "form_field", "label": "Deliverable Type"},
    {"page": "NewDealPage", "element_type": "button", "label": "Create Deal"},
]


def test_b4_filter_fields_exact_match() -> None:
    fields = ["Deal Name *", "Deliverable Type"]
    kept = _filter_fields_by_registry("NewDealPage", fields, _NEW_DEAL_REGISTRY)
    assert kept == ["Deal Name *"], \
        "exact registry match kept; 'Deliverable Type' only exists on OtherPage"


def test_b4_filter_fields_normalized_match() -> None:
    """'Target GM %' ≡ registry 'target gm' after alphanumeric normalization."""
    kept = _filter_fields_by_registry("NewDealPage", ["Target GM %"], _NEW_DEAL_REGISTRY)
    assert kept == ["Target GM %"]


def test_b4_filter_fields_containment_match() -> None:
    """'Strategic Context' matches registry 'Strategic Context *' (required suffix)."""
    kept = _filter_fields_by_registry(
        "NewDealPage", ["Strategic Context"], _NEW_DEAL_REGISTRY,
    )
    assert kept == ["Strategic Context"]


def test_b4_filter_fields_phantom_dropped() -> None:
    """The RFP Analyzer case: fill 'Deliverable Type' on a form that lacks it."""
    kept = _filter_fields_by_registry(
        "NewDealPage", ["Deliverable Type"], _NEW_DEAL_REGISTRY,
    )
    assert kept == [], "phantom field must be dropped"


def test_b4_filter_fields_all_phantom_returns_empty() -> None:
    """When NONE of the fields is registry-backed the assignment must drop
    (a form-fill case with only phantom fields is a guaranteed failure)."""
    kept = _filter_fields_by_registry(
        "NewDealPage", ["Phantom A", "Phantom B"], _NEW_DEAL_REGISTRY,
    )
    assert kept == []


def test_b4_filter_fields_failopen_empty_registry() -> None:
    fields = ["Anything", "At All"]
    assert _filter_fields_by_registry("NewDealPage", fields, []) == fields
    assert _filter_fields_by_registry("NewDealPage", fields, None) == fields


def test_b4_filter_fields_failopen_unknown_page() -> None:
    """A page with no registry entries cannot be validated — fail-open."""
    fields = ["Anything"]
    kept = _filter_fields_by_registry("UnknownPage", fields, _NEW_DEAL_REGISTRY)
    assert kept == fields


def test_b4_filter_fields_page_scoped() -> None:
    """Fields validate against the SAME page's registry records only."""
    kept = _filter_fields_by_registry(
        "NewDealPage", ["Deliverable Type"], _NEW_DEAL_REGISTRY,
    )
    assert kept == [], "OtherPage's field must not validate for NewDealPage"


def test_b4_filter_fields_display_name_containment() -> None:
    """Display name 'New Deal' resolves to component page 'NewDealPage'."""
    kept = _filter_fields_by_registry("New Deal", ["Deal Name *"], _NEW_DEAL_REGISTRY)
    assert kept == ["Deal Name *"]


# ─── scenario_templates: P1 prefill {timestamp} regression ───────────────────

def test_p1_prefill_timestamp_literal() -> None:
    """P-Fix-RequiredFieldsPrefill must emit a LITERAL '{timestamp}' placeholder.

    Pre-fix, the f-string carried a raw '{timestamp}' (single braces) which
    raised NameError whenever a form had extra required fields.
    """
    params = {
        "add_button": "Add Deal",
        "form_fields": ["Deal Name *", "Deal Type *", "Region *", "Notes"],
        "submit_button": "Save",
    }
    steps = scenario_p1_create_entity("NewDealPage", [], params=params)
    assert steps, "P1 must generate steps for this params set"
    prefill = [
        s for s in steps
        if "Region *" in (s.get("action") or "")
    ]
    assert prefill, "expected a prefill step for the extra required field 'Region *'"
    action = prefill[0]["action"]
    assert "AutoTest-{timestamp}" in action, \
        f"literal placeholder missing: {action!r}"
    assert "{{timestamp}}" not in action, "double braces must not leak into the text"
    # Out-variable contract must be declared explicitly (spec §4.3).
    assert prefill[0].get("parameter") == "P1_Region *"


# ─── Main ───────────────────────────────────────────────────────────────────

def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
