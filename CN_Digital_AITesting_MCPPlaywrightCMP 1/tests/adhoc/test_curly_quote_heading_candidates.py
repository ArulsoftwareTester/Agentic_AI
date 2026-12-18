"""P-Fix-CurlyQuoteHeading: curly-quoted heading names must fall back to a
stripped variant when role/text matching on the raw name fails.

Regression evidence (batch 713f5d4b, guid 6b1fff99, 2026-09-26):
  - Case 1022378341086400512 Step11: original step text
    "click '‘Create New Project’' heading" — the case author wrapped the
    heading name in CURLY quotes, so the stored label is "‘Create New Project’".
    The real heading text has no quotes, so get_by_role(name=...) (substring)
    and get_by_text(exact=True) both miss → "Heading ... not found on page".
    (S2 had already clicked a same-name BUTTON without quotes, so the page
    was on the right screen — only the quote chars stood between hit/miss.)

Fix: in the flow heading branch, build a candidate-name list [_target_text,
_label, *stripped variants] and try each in order — raw names first, curly-
quote-stripped variant appended only when stripping actually changed the
string.

This test execs the REAL candidate-building block sliced from the flow
page_template.py.tpl.
"""
from __future__ import annotations

from pathlib import Path


PAGE_TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/projects/flow/templates/page_template.py.tpl"
)


def _read_tpl_source() -> str:
    return PAGE_TPL.read_text(encoding="utf-8")


def _candidate_block() -> str:
    """Slice the _hd_names candidate-building block, dedented for exec."""
    src = _read_tpl_source()
    marker = "P-Fix-CurlyQuoteHeading"
    assert marker in src, (
        "P-Fix-CurlyQuoteHeading marker not found in flow page_template.py.tpl"
    )
    start = src.index("_hd_names = [_target_text, _label]", src.index(marker))
    end = src.index("_hd_el = None", start)
    # slice starts mid-line (no indent) but later lines carry the template's
    # 8-space branch indent — strip exactly that prefix per line.
    lines = [
        ln[8:] if ln.startswith(" " * 8) else ln
        for ln in src[start:end].splitlines()
    ]
    return "\n".join(lines)


def _build_hd_names(target_text, label) -> list:
    ns = {"_target_text": target_text, "_label": label}
    exec(_candidate_block(), ns)
    return ns["_hd_names"]


class TestSourceContract:
    """Structural contract of the heading branch."""

    def test_marker_present(self):
        assert "P-Fix-CurlyQuoteHeading" in _read_tpl_source(), (
            "P-Fix-CurlyQuoteHeading fix comment missing from flow "
            "page_template.py.tpl"
        )

    def test_candidates_built_before_match_loop(self):
        src = _read_tpl_source()
        anchor = src.index("P-Fix-CurlyQuoteHeading")
        i_build = src.index("_hd_names = [_target_text, _label]", anchor)
        i_loop = src.index("for _name in _hd_names:", anchor)
        i_role = src.index('page.get_by_role("heading", name=_name)', anchor)
        assert i_build < i_loop < i_role, (
            "Candidate list must be built before the matching loop, and the "
            "loop must feed get_by_role(name=_name) — otherwise the stripped "
            "variant never gets tried."
        )

    def test_loop_iterates_candidate_list_not_raw_label(self):
        src = _read_tpl_source()
        anchor = src.index("P-Fix-CurlyQuoteHeading")
        loop = src[src.index("for _name in _hd_names:", anchor):]
        assert 'page.get_by_text(_name, exact=True)' in loop, (
            "The get_by_text exact fallback must use the loop variable _name "
            "(each candidate), not the raw label."
        )

    def test_strip_set_is_exactly_the_four_curly_quotes(self):
        block = _candidate_block()
        for ch in ("‘", "’", "“", "”"):
            assert ch in block, f"curly quote {ch!r} missing from strip set"
        # an escaped straight quote would mean the strip set also eats
        # legitimate apostrophes — must stay curly-only
        assert '\\"' not in block, (
            "straight double quote must NOT be in the strip set (only curly)"
        )


class TestCandidateBehavior:
    """Behavior of the real block, exec'd."""

    def test_batch_scenario_strips_curly_quotes(self):
        """The exact batch 713f5d4b payload."""
        names = _build_hd_names("‘Create New Project’", "‘Create New Project’")
        assert "‘Create New Project’" in names, "raw name must be tried first"
        assert "Create New Project" in names, (
            "curly-quote-stripped variant must be appended — without it both "
            "get_by_role and get_by_text missed (guid 6b1fff99 Step11)"
        )

    def test_raw_name_tried_before_stripped_variant(self):
        names = _build_hd_names("‘New’ Project", None)
        assert names[0] == "‘New’ Project", (
            "raw _target_text must stay first — stripped variant is a FALLBACK"
        )
        assert "New Project" in names

    def test_clean_name_gets_no_variant(self):
        names = _build_hd_names("Create New Project", None)
        assert names.count("Create New Project") == 1, (
            "stripping a clean name changes nothing — no duplicate candidate"
        )

    def test_label_variant_added_independently(self):
        """target_text clean but label curly — label still gets processed, and
        its stripped variant dedupes against the already-present raw name."""
        names = _build_hd_names("Dashboard", "‘Dashboard’")
        assert names == ["Dashboard", "‘Dashboard’"], (
            "stripped 'Dashboard' must NOT duplicate the raw _target_text "
            "(dedup via _stripped not in _hd_names)"
        )

    def test_none_values_do_not_crash(self):
        names = _build_hd_names(None, None)
        assert names == [None, None]

    def test_double_curly_quotes_fully_stripped(self):
        names = _build_hd_names("“Settings”", None)
        assert "Settings" in names
