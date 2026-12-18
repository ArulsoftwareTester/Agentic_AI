"""Unit tests for P-Fix-TemplateSlugAlias (helper_bundle PhaseG slug mapping).

Root cause under test: plan/manifest "used_by"/"defined_in" entries use the
TEMPLATE slug ("flow.form", from src/mcp_server/projects/flow/), while the
intent JSON's "project" field carries the DB/case-data name ("flow_tms").
PhaseG's strict ``ub.startswith(project + ".")`` filter therefore never
matched for flow, so every project_specific helper defined in flow templates
was skipped → NameError at runtime (precheck evidence: "name '_trim_quotes'
is not defined" on the flow form select action).

Tests:
  1. _resolve_template_slug maps "flow_tms" → "flow" (suffix extension rule)
  2. Exact-slug projects and unknown names pass through unchanged
  3. flow_tms namespace contains ALL flow-form project_specific helpers
     (incl. the header-level _trim_quotes)
  4. Project-first version selection: flow namespace gets the flow.form
     version of _fill_ant_date_picker (defined in 3 templates)
  5. Negative control: testing_coworker namespace does NOT gain flow-only
     helpers (no cross-project leakage)
"""
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.helper_bundle import (
    _PROJECTS_DIR,
    _extract_helper_source,
    _order_project_first,
    _resolve_template_slug,
    build_helper_namespace,
    clear_cache,
)

#: project_specific helpers defined in flow templates that must reach the
#: "flow_tms" namespace (9 action helpers + the header-level _trim_quotes).
FLOW_FORM_PROJECT_SPECIFIC = [
    "_trim_quotes",
    "_compose_flow_datetime_value",
    "_dismiss_open_dropdown",
    "_fill_ant_date_picker",
    "_guard_modal_form_field",
    "_label_requires_create_project_modal",
    "_parse_ant_month_abbr",
    "_read_picker_month_year",
    "_set_ant_picker_input_native",
]


@pytest.fixture(autouse=True)
def _clear_ns_cache():
    clear_cache()
    yield
    clear_cache()


class TestResolveTemplateSlug:
    """Slug resolution: DB/case-data name → template directory slug."""

    def test_flow_tms_maps_to_flow(self):
        assert _resolve_template_slug("flow_tms") == "flow"

    def test_exact_slug_passthrough(self):
        for slug in ("flow", "testing_coworker", "oneforma", "ups"):
            if (_PROJECTS_DIR / slug).is_dir():
                assert _resolve_template_slug(slug) == slug

    def test_unknown_project_passthrough(self):
        assert _resolve_template_slug("no_such_project") == "no_such_project"

    def test_empty_project_passthrough(self):
        assert _resolve_template_slug("") == ""


class TestFlowTmsNamespace:
    """The flow_tms namespace must carry flow-form project_specific helpers."""

    def test_flow_form_helpers_present(self):
        ns = build_helper_namespace("flow_tms")
        missing = [n for n in FLOW_FORM_PROJECT_SPECIFIC if n not in ns]
        assert not missing, (
            f"flow_tms namespace missing flow-form project_specific helpers: "
            f"{missing} — PhaseG slug mapping failed"
        )

    def test_trim_quotes_is_callable(self):
        ns = build_helper_namespace("flow_tms")
        fn = ns["_trim_quotes"]
        assert callable(fn)
        # Behavior spot-check: strips paired quotes (form header calls it on
        # LLM-extracted labels).
        assert fn("'Search by Project Name'") == "Search by Project Name"
        assert fn("no quotes") == "no quotes"
        assert fn(42) == 42  # non-str passthrough

    def test_shared_sweep_helper_still_present(self):
        # _locate_switch_by_container_anchor is defined in shared_ui_helpers
        # and used by flow form toggle — compiled by PhaseG2 shared sweep.
        ns = build_helper_namespace("flow_tms")
        assert "_locate_switch_by_container_anchor" in ns


class TestProjectFirstVersionSelection:
    """_fill_ant_date_picker is defined in flow/oneforma/testing_coworker form
    templates — the flow_tms namespace must compile the FLOW version."""

    def test_flow_version_compiled_for_flow_tms(self):
        ns = build_helper_namespace("flow_tms")
        flow_tpl = _PROJECTS_DIR / "flow" / "templates" / "form_template.py.tpl"
        other_tpl = (
            _PROJECTS_DIR / "oneforma" / "templates" / "form_template.py.tpl"
        )
        flow_src = _extract_helper_source("_fill_ant_date_picker", flow_tpl)
        other_src = _extract_helper_source("_fill_ant_date_picker", other_tpl)
        if not flow_src or not other_src or flow_src == other_src:
            pytest.skip("template versions identical or missing — vacuous test")
        expected = {}
        exec(
            compile(
                flow_src,
                "<helper_bundle_proj:_fill_ant_date_picker>",
                "exec",
            ),
            expected,
        )
        # Compare bytecode (co_code), NOT full code objects: helper_bundle
        # compiles with its module-level `from __future__ import annotations`
        # inherited as CO_FUTURE_ANNOTATIONS (compile dont_inherit=False),
        # while this test module does not — co_flags differs by design.
        assert (
            ns["_fill_ant_date_picker"].__code__.co_code
            == expected["_fill_ant_date_picker"].__code__.co_code
        ), "flow_tms namespace must carry the flow.form version (bytecode)"


class TestNoCrossProjectLeakage:
    """Other projects' namespaces must not gain flow-only helpers.

    NOTE: _fill_ant_date_picker is deliberately NOT asserted here — shared
    helpers call it, so the dependency-closure pass legitimately resolves it
    into other projects' namespaces from their own templates.
    """

    FLOW_ONLY = [
        "_trim_quotes",
        "_compose_flow_datetime_value",
        "_dismiss_open_dropdown",
        "_guard_modal_form_field",
        "_label_requires_create_project_modal",
        "_parse_ant_month_abbr",
        "_read_picker_month_year",
        "_set_ant_picker_input_native",
    ]

    def test_testing_coworker_unchanged(self):
        ns = build_helper_namespace("testing_coworker")
        leaked = [n for n in self.FLOW_ONLY if n in ns]
        assert not leaked, (
            f"testing_coworker namespace must not gain flow-only helpers: {leaked}"
        )


def _compile_from_tpl(name: str, project: str, template: str) -> dict:
    """Compile a helper from a project template into a fresh dict."""
    tpl = _PROJECTS_DIR / project / "templates" / template
    src = _extract_helper_source(name, tpl)
    out: dict = {}
    exec(compile(src, f"<helper_bundle_proj:{name}>", "exec"), out)
    return out


class TestDirectParameterizeProjectFirst:
    """P-Fix-DirectProjectFirst / P-Fix-TemplateSlugAlias: direct AND
    parameterize buckets must compile the CURRENT project's version of
    cross-project helpers — not whichever project sorts first alphabetically.

    Runtime evidence (precheck 2026-09-23): _locate_form is parameterize
    (override=True, defined_in 6 project form templates). The old
    project_prefix = f"{project}." never matched "flow.form" for project
    "flow_tms", so ordering degenerated to manifest order and the
    centrifuge_pricing version (fallback returns a bare Locator) was
    compiled → flow form header raised
    "cannot unpack non-iterable Locator object" at
    `_form_type, _form = await _locate_form()`.
    """

    def test_locate_form_fallback_returns_tuple_for_flow_tms(self):
        import asyncio
        import logging
        from unittest.mock import AsyncMock, MagicMock

        ns = build_helper_namespace("flow_tms")
        # Mirror P-Fix-LocToNsBridge: in production the script header defines
        # `logger` into loc and inject copies loc→ns before any helper runs;
        # inject also binds page (as a session proxy) into ns.
        ns["logger"] = logging.getLogger("test_locate_form")
        page = MagicMock()
        loc = MagicMock()
        loc.count = AsyncMock(return_value=0)
        loc.first = loc  # every priority uses page.locator(...).first
        page.locator = MagicMock(return_value=loc)
        ns["page"] = page
        result = asyncio.run(ns["_locate_form"]())
        # flow.form version fallback: ("page", page); centrifuge_pricing /
        # dealforce versions return a bare Locator here — the exact bug.
        assert isinstance(result, tuple) and result[0] == "page" and result[1] is page, (
            "_locate_form in flow_tms namespace must be the flow.form version "
            "(2-tuple), got a bare locator — wrong project version compiled"
        )

    def test_locate_form_matches_flow_source_for_flow_tms(self):
        ns = build_helper_namespace("flow_tms")
        expected = _compile_from_tpl("_locate_form", "flow", "form_template.py.tpl")
        assert (
            ns["_locate_form"].__code__.co_code
            == expected["_locate_form"].__code__.co_code
        ), "flow_tms namespace _locate_form must be the flow.form version (bytecode)"

    def test_direct_bucket_ordering(self):
        """_order_project_first applied to the direct bucket: the CURRENT
        project's entry (matched via DB name AND template slug) must sort
        before shared and other projects.

        Note: no live plan-data assertion here — in the current plan the only
        direct-bucket cross-project helpers either have a single resolvable
        source (first-resolvable fallback already yields the right version)
        or drifted out of their templates, so a namespace-level test would be
        vacuous. The ordering itself is covered deterministically below.
        """
        defined_in = [
            "centrifuge_pricing.form", "dealforce.form", "flow.form",
            "oneforma.form", "shared_ui_helpers.py.tpl", "ups.form",
        ]
        ordered = _order_project_first(defined_in, "flow_tms", "flow")
        assert ordered == [
            "flow.form", "shared_ui_helpers.py.tpl", "centrifuge_pricing.form",
            "dealforce.form", "oneforma.form", "ups.form",
        ], f"unexpected ordering: {ordered}"

    def test_order_project_first_exact_db_name(self):
        defined_in = ["flow.form", "oneforma.form"]
        assert _order_project_first(defined_in, "oneforma", "oneforma") == [
            "oneforma.form", "flow.form",
        ]

    def test_order_project_first_unknown_project_keeps_order(self):
        defined_in = ["centrifuge_pricing.form", "dealforce.form"]
        assert _order_project_first(defined_in, "ups", "ups") == defined_in

    def test_order_project_first_db_name_and_slug_both_match(self):
        """A DB name that extends the slug ("flow_tms") must match entries
        under BOTH prefixes; shared stays second."""
        defined_in = ["ups.form", "flow.form", "shared_ui_helpers.py.tpl"]
        assert _order_project_first(defined_in, "flow_tms", "flow") == [
            "flow.form", "shared_ui_helpers.py.tpl", "ups.form",
        ]

    def test_locate_form_matches_oneforma_source(self):
        """Exact-slug projects keep project-first resolution (regression guard
        for the parameterize bucket's original P-Fix-ProjectOverrideFirst)."""
        ns = build_helper_namespace("oneforma")
        expected = _compile_from_tpl("_locate_form", "oneforma", "form_template.py.tpl")
        assert (
            ns["_locate_form"].__code__.co_code
            == expected["_locate_form"].__code__.co_code
        ), "oneforma namespace _locate_form must be the oneforma.form version (bytecode)"
