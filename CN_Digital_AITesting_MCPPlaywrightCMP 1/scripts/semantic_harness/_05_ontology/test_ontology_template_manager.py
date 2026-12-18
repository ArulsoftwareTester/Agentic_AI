"""Unit tests for ontology_template_manager — spec
`ontology-llm-augmentation-and-scale` Phase 4 SubTask 4.2.

Verifies the template library management contract:
  - Versioning: each template carries a ``major.minor`` version;
    ``update_template`` bumps the version and archives the previous
    under ``versions/<template_id>/<old_version>.yaml``.
  - Diff comparison: structured (not text) diffs between two versions
    of a template AND between two project template libraries.
  - Library operations: ``list_templates``, ``get_template``
    (latest + specific version), ``update_template`` (version bump),
    ``diff_templates``, ``diff_projects``.

Coverage:
  1. ``list_templates`` reads the index (or scans the dir as fallback).
  2. ``get_template`` returns the latest version by default and an
     archived version when an explicit ``version`` is given.
  3. ``update_template`` bumps the version (minor for added / modified
     fields, major for removed fields) and archives the previous.
  4. ``diff_templates`` reports added / removed / modified fields
     between two versions, with structured (dict) output.
  5. ``diff_projects`` reports templates only in A, only in B, and
     per-template version + content diffs for templates in both.
  6. Version history is preserved: archived versions are readable and
     ``list_versions`` returns every version sorted ascending.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_ontology_template_manager.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_ontology_template_manager -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from
# the scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_template_extractor import (  # noqa: E402
    write_template_library,
)
from semantic_harness._05_ontology.ontology_template_manager import (  # noqa: E402
    TemplateLibraryManager,
    _bump_version,
    _diff_values,
    _is_breaking_change,
)


# ── Cached mock template fixtures ────────────────────────────────────────
#
# Per the cached-MockLocator guidance: build ONCE at module load, reuse
# across tests so instance state persists. Each test writes these to a
# fresh temp dir for filesystem isolation (file operations never share
# state across tests).


def _make_entity_template() -> dict:
    """A canonical entity template (named_entity pattern)."""
    return {
        "template_id": "named_entity",
        "version": "1.0",
        "source_project": "testing_coworker",
        "kind": "entity",
        "pattern_kind": "named_entity",
        "occurrence_count": 8,
        "entity_properties": [
            {
                "name": "{entity_name}",
                "id_field": "Id",
                "label_field": "{entity_name}Name",
                "dom_selector_hint": "input[name='{field}']",
            },
        ],
        "variables": ["entity_name", "field"],
        "description": "Entity with Id primary key + display label.",
    }


def _make_scenario_template() -> dict:
    """A canonical scenario template (list_page_create action)."""
    return {
        "template_id": "list_page_create",
        "version": "1.0",
        "source_project": "testing_coworker",
        "kind": "scenario",
        "action": "create",
        "page_structure": ["list_table", "add_button", "create_form", "submit"],
        "assertion": "list_contains",
        "variables": ["entity", "page", "ui_selector", "form_field"],
        "occurrence_count": 4,
        "example_flows": ["Create TestSuite", "Create Site"],
        "description": "List page with an add button that opens a create form.",
    }


def _make_workflow_template() -> dict:
    """A canonical workflow template (login)."""
    return {
        "template_id": "workflow_login",
        "version": "1.0",
        "source_project": "testing_coworker",
        "kind": "workflow",
        "workflow_kind": "login",
        "steps": ["navigate_to_login", "fill_credentials", "click_submit", "verify_redirect"],
        "required_data": ["username", "password"],
        "expected_outcome": "redirected to home page",
        "variables": ["username", "password"],
        "description": "Authentication workflow: navigate, fill, submit, verify.",
    }


# Cached at module load (built once, reused across tests).
_ENTITY_TMPL = _make_entity_template()
_SCENARIO_TMPL = _make_scenario_template()
_WORKFLOW_TMPL = _make_workflow_template()
_ALL_TMPLS = [_ENTITY_TMPL, _SCENARIO_TMPL, _WORKFLOW_TMPL]


def _write_library(tmpdir: str, templates=None) -> Path:
    """Write ``templates`` (default: all 3 cached) to ``tmpdir``.

    Thin wrapper around ``write_template_library`` so each test can
    bootstrap a fresh library with one call.
    """
    if templates is None:
        templates = _ALL_TMPLS
    # write_template_library returns list of paths; we only need the dir.
    write_template_library(templates, output_dir=tmpdir)
    return Path(tmpdir)


# ── Part 1: list_templates ───────────────────────────────────────────────


class TestListTemplates(unittest.TestCase):
    """``list_templates`` reads the index (or scans as fallback)."""

    def test_list_from_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            entries = mgr.list_templates()
            ids = {e["template_id"] for e in entries}
            self.assertEqual(ids, {
                "named_entity", "list_page_create", "workflow_login",
            })
            for e in entries:
                self.assertEqual(e["version"], "1.0")
                self.assertIn("kind", e)
                self.assertIn("source_project", e)
                self.assertIn("file", e)
                self.assertEqual(e["source_project"], "testing_coworker")

    def test_list_includes_kind_per_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            kinds = {e["template_id"]: e["kind"] for e in mgr.list_templates()}
            self.assertEqual(kinds["named_entity"], "entity")
            self.assertEqual(kinds["list_page_create"], "scenario")
            self.assertEqual(kinds["workflow_login"], "workflow")

    def test_list_empty_library_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = TemplateLibraryManager(tmp)
            self.assertEqual(mgr.list_templates(), [])

    def test_list_fallback_when_no_index(self):
        # Drop the index → list_templates must scan the dir instead.
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            (lib / "index.yaml").unlink()
            mgr = TemplateLibraryManager(lib)
            entries = mgr.list_templates()
            ids = {e["template_id"] for e in entries}
            self.assertEqual(ids, {
                "named_entity", "list_page_create", "workflow_login",
            })


# ── Part 2: get_template (latest + specific version) ────────────────────


class TestGetTemplate(unittest.TestCase):
    """``get_template`` returns latest / archived versions."""

    def test_get_latest_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            tmpl = mgr.get_template("named_entity")
            self.assertIsNotNone(tmpl)
            self.assertEqual(tmpl["template_id"], "named_entity")
            self.assertEqual(tmpl["version"], "1.0")
            self.assertEqual(tmpl["kind"], "entity")
            self.assertIn("variables", tmpl)
            self.assertGreater(len(tmpl["variables"]), 0)

    def test_get_missing_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            self.assertIsNone(mgr.get_template("does_not_exist"))

    def test_get_specific_version_returns_none_when_not_archived(self):
        # Before any update, only version 1.0 exists (the latest);
        # no archived versions yet.
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            self.assertIsNone(mgr.get_template("named_entity", "1.1"))

    def test_get_archived_version_after_update(self):
        # Update once → archive 1.0 → fetch it explicitly.
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": 9})
            archived = mgr.get_template("named_entity", "1.0")
            self.assertIsNotNone(archived)
            self.assertEqual(archived["version"], "1.0")
            self.assertEqual(archived["occurrence_count"], 8)  # original
            latest = mgr.get_template("named_entity")
            self.assertEqual(latest["version"], "1.1")
            self.assertEqual(latest["occurrence_count"], 9)  # updated


# ── Part 3: update_template → version bump ──────────────────────────────


class TestUpdateTemplate(unittest.TestCase):
    """``update_template`` bumps version + archives the previous."""

    def test_minor_bump_for_added_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            new = mgr.update_template(
                "named_entity", {"notes": "added by manager"},
            )
            self.assertEqual(new["version"], "1.1")  # minor bump
            self.assertEqual(new["notes"], "added by manager")
            self.assertEqual(
                mgr.get_template("named_entity")["version"], "1.1"
            )

    def test_minor_bump_for_modified_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            new = mgr.update_template(
                "named_entity", {"occurrence_count": 12},
            )
            self.assertEqual(new["version"], "1.1")
            self.assertEqual(new["occurrence_count"], 12)

    def test_major_bump_for_removed_field(self):
        # Removing a field via None sentinel → major bump (breaking).
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            new = mgr.update_template(
                "named_entity", {"occurrence_count": None},
            )
            self.assertEqual(new["version"], "2.0")  # major bump
            self.assertNotIn("occurrence_count", new)

    def test_major_bump_then_minor_bump(self):
        # Removing a field (1.0 → 2.0), then adding one (2.0 → 2.1).
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": None})
            mgr.update_template("named_entity", {"notes": "second edit"})
            self.assertEqual(
                mgr.get_template("named_entity")["version"], "2.1"
            )
            self.assertEqual(
                mgr.get_template("named_entity")["notes"], "second edit"
            )

    def test_update_archives_previous_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": 99})
            archive = lib / "versions" / "named_entity" / "1.0.yaml"
            self.assertTrue(archive.exists())
            # Archive holds the original version (1.0, occurrence 8).
            import yaml
            archived_data = yaml.safe_load(archive.read_text(encoding="utf-8"))
            self.assertEqual(archived_data["version"], "1.0")
            self.assertEqual(archived_data["occurrence_count"], 8)

    def test_update_missing_template_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            with self.assertRaises(KeyError):
                mgr.update_template("no_such_template", {"x": 1})

    def test_update_refreshes_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": 50})
            import yaml
            index_data = yaml.safe_load(
                (lib / "index.yaml").read_text(encoding="utf-8")
            )
            entry = next(
                (e for e in index_data["templates"]
                 if e["template_id"] == "named_entity"),
                None,
            )
            self.assertIsNotNone(entry)
            self.assertEqual(entry["version"], "1.1")

    def test_update_preserves_extracted_at(self):
        # The extracted_at timestamp (added by write_template_library)
        # is preserved across updates (deep merge does not overwrite it).
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            new = mgr.update_template("named_entity", {"notes": "x"})
            self.assertIn("extracted_at", new)


# ── Part 4: diff_templates (added / removed / modified) ──────────────────


class TestDiffTemplates(unittest.TestCase):
    """``diff_templates`` returns structured (dict) output."""

    def test_diff_reports_modified_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": 99})
            diff = mgr.diff_templates("named_entity", "1.0", "1.1")
            self.assertEqual(diff["template_id"], "named_entity")
            self.assertEqual(diff["version_a"], "1.0")
            self.assertEqual(diff["version_b"], "1.1")
            self.assertTrue(diff["has_changes"])
            self.assertIn("occurrence_count", diff["modified"])
            self.assertEqual(
                diff["modified"]["occurrence_count"],
                {"from": 8, "to": 99},
            )

    def test_diff_reports_added_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"notes": "new note"})
            diff = mgr.diff_templates("named_entity", "1.0", "1.1")
            self.assertIn("notes", diff["added"])
            self.assertEqual(diff["added"]["notes"], "new note")
            self.assertNotIn("notes", diff["modified"])
            self.assertNotIn("notes", diff["removed"])

    def test_diff_reports_removed_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": None})
            diff = mgr.diff_templates("named_entity", "1.0", "2.0")
            self.assertIn("occurrence_count", diff["removed"])
            self.assertEqual(diff["removed"]["occurrence_count"], 8)

    def test_diff_no_changes_when_identical(self):
        # Update with a no-op change (replace value with itself).
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template(
                "named_entity", {"occurrence_count": 8},  # same value
            )
            diff = mgr.diff_templates("named_entity", "1.0", "1.1")
            # Version bumped but content identical → has_changes False.
            self.assertFalse(diff["has_changes"])
            self.assertEqual(diff["added"], {})
            self.assertEqual(diff["removed"], {})
            self.assertEqual(diff["modified"], {})

    def test_diff_reports_list_modification(self):
        # Modify a list field (variables) → list diff reported.
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template(
                "named_entity",
                {"variables": ["entity_name", "field", "extra_var"]},
            )
            diff = mgr.diff_templates("named_entity", "1.0", "1.1")
            # "extra_var" was added to the list.
            self.assertTrue(diff["has_changes"])
            self.assertIn("variables[]", diff["added"])
            self.assertEqual(diff["added"]["variables[]"], ["extra_var"])

    def test_diff_missing_version_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            with self.assertRaises(KeyError):
                mgr.diff_templates("named_entity", "1.0", "9.9")


# ── Part 5: diff_projects (two project libraries) ───────────────────────


class TestDiffProjects(unittest.TestCase):
    """``diff_projects`` compares two project template libraries."""

    def test_diff_reports_only_in_a_and_only_in_b(self):
        with tempfile.TemporaryDirectory() as tmp_a, \
                tempfile.TemporaryDirectory() as tmp_b:
            lib_a = _write_library(tmp_a, [_ENTITY_TMPL, _SCENARIO_TMPL])
            lib_b = _write_library(tmp_b, [_SCENARIO_TMPL, _WORKFLOW_TMPL])
            result = TemplateLibraryManager.diff_projects(lib_a, lib_b)
            only_a_ids = {e["template_id"] for e in result["only_in_a"]}
            only_b_ids = {e["template_id"] for e in result["only_in_b"]}
            self.assertEqual(only_a_ids, {"named_entity"})
            self.assertEqual(only_b_ids, {"workflow_login"})

    def test_diff_reports_in_both_with_version_diff(self):
        # Same template in both, but different versions.
        with tempfile.TemporaryDirectory() as tmp_a, \
                tempfile.TemporaryDirectory() as tmp_b:
            lib_a = _write_library(tmp_a, [_ENTITY_TMPL])
            lib_b = _write_library(tmp_b, [_ENTITY_TMPL])
            # Bump version in library B only.
            mgr_b = TemplateLibraryManager(lib_b)
            mgr_b.update_template("named_entity", {"occurrence_count": 99})
            result = TemplateLibraryManager.diff_projects(lib_a, lib_b)
            entry = result["in_both"]["named_entity"]
            self.assertEqual(entry["version_a"], "1.0")
            self.assertEqual(entry["version_b"], "1.1")
            self.assertTrue(entry["has_version_diff"])
            self.assertTrue(entry["diff"]["has_changes"])

    def test_diff_reports_in_both_with_content_diff_same_version(self):
        # Same version string in both, but different content (rare but
        # possible if libraries diverged without version bumps).
        entity_a = _make_entity_template()
        entity_b = _make_entity_template()
        entity_b["occurrence_count"] = 50  # content diverges, same version
        with tempfile.TemporaryDirectory() as tmp_a, \
                tempfile.TemporaryDirectory() as tmp_b:
            lib_a = _write_library(tmp_a, [entity_a])
            lib_b = _write_library(tmp_b, [entity_b])
            result = TemplateLibraryManager.diff_projects(lib_a, lib_b)
            entry = result["in_both"]["named_entity"]
            self.assertFalse(entry["has_version_diff"])  # both 1.0
            self.assertTrue(entry["diff"]["has_changes"])  # content differs
            self.assertIn("occurrence_count", entry["diff"]["modified"])

    def test_diff_no_changes_when_libraries_identical(self):
        with tempfile.TemporaryDirectory() as tmp_a, \
                tempfile.TemporaryDirectory() as tmp_b:
            lib_a = _write_library(tmp_a)
            lib_b = _write_library(tmp_b)
            result = TemplateLibraryManager.diff_projects(lib_a, lib_b)
            self.assertEqual(result["only_in_a"], [])
            self.assertEqual(result["only_in_b"], [])
            for entry in result["in_both"].values():
                self.assertFalse(entry["has_version_diff"])
                self.assertFalse(entry["diff"]["has_changes"])

    def test_diff_returns_library_paths(self):
        with tempfile.TemporaryDirectory() as tmp_a, \
                tempfile.TemporaryDirectory() as tmp_b:
            lib_a = _write_library(tmp_a, [_ENTITY_TMPL])
            lib_b = _write_library(tmp_b, [_ENTITY_TMPL])
            result = TemplateLibraryManager.diff_projects(lib_a, lib_b)
            self.assertEqual(result["library_a"], str(lib_a))
            self.assertEqual(result["library_b"], str(lib_b))


# ── Part 6: version history preserved ───────────────────────────────────


class TestVersionHistory(unittest.TestCase):
    """Archived versions are readable; ``list_versions`` returns all."""

    def test_list_versions_includes_latest_and_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            # Initial: only the latest (1.0), no archives yet.
            self.assertEqual(mgr.list_versions("named_entity"), ["1.0"])
            # Update once → archive 1.0, write 1.1.
            mgr.update_template("named_entity", {"occurrence_count": 9})
            # Update again → archive 1.1, write 1.2.
            mgr.update_template("named_entity", {"occurrence_count": 10})
            versions = mgr.list_versions("named_entity")
            self.assertEqual(versions, ["1.0", "1.1", "1.2"])

    def test_archived_versions_individually_retrievable(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": 9})
            mgr.update_template("named_entity", {"occurrence_count": 10})
            v10 = mgr.get_template("named_entity", "1.0")
            v11 = mgr.get_template("named_entity", "1.1")
            v12 = mgr.get_template("named_entity", "1.2")
            self.assertEqual(v10["occurrence_count"], 8)   # original
            self.assertEqual(v11["occurrence_count"], 9)   # first edit
            self.assertEqual(v12["occurrence_count"], 10)  # second edit

    def test_version_history_survives_major_bump(self):
        # Removing a field archives 1.0, writes 2.0 — both readable.
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": None})
            versions = mgr.list_versions("named_entity")
            self.assertEqual(versions, ["1.0", "2.0"])
            v10 = mgr.get_template("named_entity", "1.0")
            v20 = mgr.get_template("named_entity", "2.0")
            self.assertIn("occurrence_count", v10)
            self.assertNotIn("occurrence_count", v20)

    def test_archived_file_layout(self):
        # Verify the on-disk layout matches the documented structure.
        with tempfile.TemporaryDirectory() as tmp:
            lib = _write_library(tmp)
            mgr = TemplateLibraryManager(lib)
            mgr.update_template("named_entity", {"occurrence_count": 9})
            archive = lib / "versions" / "named_entity" / "1.0.yaml"
            self.assertTrue(archive.exists())
            self.assertEqual(archive.parent.name, "named_entity")
            self.assertEqual(archive.parent.parent.name, "versions")
            self.assertEqual(archive.name, "1.0.yaml")


# ── Part 7: helper unit tests ────────────────────────────────────────────


class TestHelpers(unittest.TestCase):
    """Unit tests for the internal helper functions."""

    def test_bump_version_minor(self):
        self.assertEqual(_bump_version("1.0", breaking=False), "1.1")
        self.assertEqual(_bump_version("1.9", breaking=False), "1.10")
        self.assertEqual(_bump_version("2.3", breaking=False), "2.4")

    def test_bump_version_major(self):
        self.assertEqual(_bump_version("1.0", breaking=True), "2.0")
        self.assertEqual(_bump_version("2.5", breaking=True), "3.0")

    def test_bump_version_handles_unparseable(self):
        # Non-numeric / missing minor → treats as 0.0.
        self.assertEqual(_bump_version("x", breaking=False), "0.1")
        self.assertEqual(_bump_version("1", breaking=False), "1.1")

    def test_is_breaking_change_true_when_field_removed(self):
        current = {"a": 1, "b": 2}
        changes = {"b": None}  # remove b
        self.assertTrue(_is_breaking_change(current, changes))

    def test_is_breaking_change_false_when_field_added(self):
        current = {"a": 1}
        changes = {"b": 2}  # add b
        self.assertFalse(_is_breaking_change(current, changes))

    def test_is_breaking_change_false_when_field_modified(self):
        current = {"a": 1}
        changes = {"a": 2}  # modify a
        self.assertFalse(_is_breaking_change(current, changes))

    def test_is_breaking_change_false_when_removing_absent_field(self):
        # None for a non-existent field → no-op, not breaking.
        current = {"a": 1}
        changes = {"b": None}
        self.assertFalse(_is_breaking_change(current, changes))

    def test_diff_values_identical_returns_empty(self):
        result = _diff_values({"a": 1}, {"a": 1})
        self.assertEqual(result, {"added": {}, "removed": {}, "modified": {}})

    def test_diff_values_nested_paths(self):
        a = {"entity_properties": [{"name": "{entity_name}", "id_field": "Id"}]}
        b = {"entity_properties": [{"name": "{entity_name}", "id_field": "Guid"}]}
        result = _diff_values(a, b)
        # The two dicts differ in id_field, so old dict removed, new added.
        self.assertTrue(result["removed"] or result["added"])


if __name__ == "__main__":
    unittest.main()
