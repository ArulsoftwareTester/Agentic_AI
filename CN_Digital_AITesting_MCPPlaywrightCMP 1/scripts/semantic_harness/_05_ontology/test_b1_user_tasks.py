"""B1 — Task-Driven Page Modeling: UserTask schema + phantom marking tests.

Verifies (spec §2.2):
  1. UserTask schema defaults (task_id/task_type/entry_page/steps/exit_states/phantom).
  2. Ontology.user_tasks defaults to empty list (zero regression).
  3. EntityPage.phantom + EntityDef.pages defaults (phantom = False, pages = []).
  4. mark_phantom_pages flips phantom=True on entity pages whose page_name
     appears in rebuilder_projection.fake_mappings (missing_pages key).
  5. fe_probe _TASK_TYPE_PATTERNS classify routes by task type, and
     parse_routes_config populates RouteEntry.task_type.
"""
import sys
from pathlib import Path

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_schema import (
    EntityDef,
    EntityHierarchy,
    EntityPage,
    Ontology,
    UserTask,
)


# ── Schema tests ────────────────────────────────────────────────────────────


class TestUserTaskSchema:
    """UserTask model field defaults + types."""

    def test_default_empty_user_task(self):
        ut = UserTask()
        assert ut.task_id == ""
        assert ut.task_type == ""
        assert ut.entry_page == ""
        assert ut.steps == []
        assert ut.exit_states == []
        assert ut.phantom is False

    def test_user_task_full_construction(self):
        ut = UserTask(
            task_id="run-pass-001",
            task_type="run-pass",
            entry_page="/run-pass",
            steps=["select_suite", "select_cases", "start_run"],
            exit_states=["run_completed", "run_failed", "run_aborted"],
            phantom=False,
        )
        assert ut.task_type == "run-pass"
        assert ut.entry_page == "/run-pass"
        assert ut.steps == ["select_suite", "select_cases", "start_run"]
        assert ut.exit_states == ["run_completed", "run_failed", "run_aborted"]
        assert ut.phantom is False

    def test_user_task_phantom_flag(self):
        ut = UserTask(task_type="form_submit", phantom=True)
        assert ut.phantom is True


class TestOntologyUserTasks:
    """Ontology.user_tasks default + assignment."""

    def test_default_empty(self):
        o = Ontology(project="test")
        assert o.user_tasks == []

    def test_assign_user_tasks(self):
        o = Ontology(project="test")
        o.user_tasks = [
            UserTask(task_type="run-pass", entry_page="/run-pass"),
            UserTask(task_type="intent", entry_page="/intent"),
        ]
        assert len(o.user_tasks) == 2
        assert o.user_tasks[0].task_type == "run-pass"
        assert o.user_tasks[1].entry_page == "/intent"


class TestEntityPagePhantom:
    """EntityPage.phantom + EntityDef.pages defaults (B1 phantom carrier)."""

    def test_entity_page_default_phantom_false(self):
        ep = EntityPage(page_name="CasePage")
        assert ep.page_name == "CasePage"
        assert ep.phantom is False

    def test_entity_def_default_pages_empty(self):
        ed = EntityDef(name="TestCase")
        assert ed.pages == []

    def test_entity_def_with_pages(self):
        ed = EntityDef(
            name="TestCase",
            pages=[
                EntityPage(page_name="RealPage"),
                EntityPage(page_name="FakePage", phantom=True),
            ],
        )
        assert len(ed.pages) == 2
        assert ed.pages[0].phantom is False
        assert ed.pages[1].phantom is True


# ── Phantom marking tests (spec §2.2.3) ─────────────────────────────────────


class TestMarkPhantomPages:
    """mark_phantom_pages: flip phantom on entity pages in fake_mappings."""

    def test_marks_phantom_on_matching_pages(self):
        from semantic_harness._05_ontology.ontology_manager import mark_phantom_pages

        real_page = EntityPage(page_name="RealPage")
        fake_page = EntityPage(page_name="FakePage")
        entity = EntityDef(name="TestCase", pages=[real_page, fake_page])
        o = Ontology(project="test")
        o.entity_hierarchy = EntityHierarchy(entities=[entity])
        # fake_mappings use the real 'missing_pages' key (rebuilder output).
        o.rebuilder_projection.fake_mappings = [
            {"entity": "TestCase", "reason": "page_not_found", "missing_pages": ["FakePage"]},
        ]

        marked = mark_phantom_pages(o)

        assert marked == 1
        assert real_page.phantom is False
        assert fake_page.phantom is True

    def test_no_phantom_when_no_fake_mappings(self):
        from semantic_harness._05_ontology.ontology_manager import mark_phantom_pages

        page = EntityPage(page_name="RealPage")
        entity = EntityDef(name="TestCase", pages=[page])
        o = Ontology(project="test")
        o.entity_hierarchy = EntityHierarchy(entities=[entity])

        marked = mark_phantom_pages(o)

        assert marked == 0
        assert page.phantom is False

    def test_no_op_when_entity_pages_empty(self):
        """Legacy entities (no pages field populated) → zero-regression no-op."""
        from semantic_harness._05_ontology.ontology_manager import mark_phantom_pages

        entity = EntityDef(name="TestCase")  # pages defaults to []
        o = Ontology(project="test")
        o.entity_hierarchy = EntityHierarchy(entities=[entity])
        o.rebuilder_projection.fake_mappings = [
            {"entity": "TestCase", "missing_pages": ["GhostPage"]},
        ]

        marked = mark_phantom_pages(o)

        assert marked == 0
        assert entity.pages == []

    def test_supports_legacy_pages_key(self):
        """fake_mappings entries with 'pages' key (spec-compat) are also honored."""
        from semantic_harness._05_ontology.ontology_manager import mark_phantom_pages

        page = EntityPage(page_name="LegacyFake")
        entity = EntityDef(name="TestCase", pages=[page])
        o = Ontology(project="test")
        o.entity_hierarchy = EntityHierarchy(entities=[entity])
        o.rebuilder_projection.fake_mappings = [
            {"entity": "TestCase", "pages": ["LegacyFake"]},
        ]

        marked = mark_phantom_pages(o)

        assert marked == 1
        assert page.phantom is True


# ── fe_probe task_type tests (spec §2.2.1) ──────────────────────────────────


class TestFeProbeTaskType:
    """fe_probe _TASK_TYPE_PATTERNS + parse_routes_config task_type population."""

    def test_task_type_patterns_classify_paths(self):
        from semantic_harness._10_source_probe.fe_probe import _TASK_TYPE_PATTERNS

        def classify(path):
            return next(
                (t for t, pat in _TASK_TYPE_PATTERNS.items() if pat.match(path)),
                "",
            )

        assert classify("/run-pass") == "run-pass"
        assert classify("/run-pass/123") == "run-pass"
        assert classify("/intent") == "intent"
        assert classify("/preprocess") == "preprocess"
        assert classify("/home") == ""
        assert classify("/") == ""

    def test_route_entry_has_task_type_field(self):
        from semantic_harness._10_source_probe.static_probe import RouteEntry

        re_run = RouteEntry(path="/run-pass", page_name="RunPass",
                            component_import="../pages/RunPass/RunPass", task_type="run-pass")
        re_home = RouteEntry(path="/home", page_name="Home", component_import="../pages/Home/Home")
        assert re_run.task_type == "run-pass"
        # default task_type is empty string
        assert re_home.task_type == ""

    def test_parse_routes_config_populates_task_type(self, tmp_path):
        from semantic_harness._10_source_probe.fe_probe import parse_routes_config

        # routes.config.tsx uses the useRoutes object-literal form:
        #   { path: 'xxx', element: <Component /> }
        # (the _ROUTE_RE regex matches this form, not JSX <Route path=.../>).
        content = (
            "const Home = lazy(() => import('../pages/Home/Home'));\n"
            "const RunPass = lazy(() => import('../pages/RunPass/RunPass'));\n"
            "const Intent = lazy(() => import('../pages/Intent/Intent'));\n"
            "const Preprocess = lazy(() => import('../pages/Preprocess/Preprocess'));\n"
            "const routes = [\n"
            "  { path: 'home', element: <Home /> },\n"
            "  { path: 'run-pass', element: <RunPass /> },\n"
            "  { path: 'intent', element: <Intent /> },\n"
            "  { path: 'preprocess', element: <Preprocess /> },\n"
            "];\n"
        )
        rc = tmp_path / "routes.config.tsx"
        rc.write_text(content, encoding="utf-8")

        routes, _imports = parse_routes_config(rc)

        # Build a page_name → task_type map for assertion.
        by_name = {r.page_name: r.task_type for r in routes}
        assert by_name.get("RunPass") == "run-pass"
        assert by_name.get("Intent") == "intent"
        assert by_name.get("Preprocess") == "preprocess"
        assert by_name.get("Home") == ""

    def test_parse_routes_config_empty_file(self, tmp_path):
        from semantic_harness._10_source_probe.fe_probe import parse_routes_config

        rc = tmp_path / "routes.config.tsx"
        rc.write_text("", encoding="utf-8")

        routes, imports = parse_routes_config(rc)

        assert routes == []
        assert imports == {}


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
