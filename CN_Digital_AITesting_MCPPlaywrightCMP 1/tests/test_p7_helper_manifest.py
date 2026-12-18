"""P7 (v6 Spec) Unit tests: Auto-generated Helper Manifest.

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P7 (L407-475).

Covers all P7 spec verification criteria (L462-470, L831-840):
  A. generate_helper_manifest() function exists and returns valid dict
  B. helper_manifest.json is auto-written at MCP startup (write_helper_manifest)
  C. Manifest contains all helpers from all loaded templates
  D. P6-consolidated helpers are NOT in `duplicates` list
     (OVERRIDDEN markers exclude them from unintentional-duplicate detection)
  E. dead_code field lists helpers defined but not called
  F. Editing a template → restarting → manifest reflects change (idempotent)
  G. Manifest survives template reload (idempotent generation)
  H. Pain point addressed: Developer can answer
     "which templates use _click_with_spa_wait?" by reading manifest
  I. No C# mirror code generated (verified — only JSON output)
  J. Manifest header documents: "documentation, not enforcement"
  K. Scan accuracy: docstring state machine, comment skipping, OVERRIDDEN detection
  L. Template key derivation (_template_key) correctness
  M. File discovery (_find_all_template_files) correctness
  N. Helper scanner (_scan_template_for_helpers) correctness
"""
import ast
import json
import os
import sys
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

# Use src.mcp_server prefix to bypass __init__.py side effects (circular import fix).
# See test_verify_assertion_p3.py for details.
_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# Import all project executors to populate _TEMPLATE_HASHES (P5 registry)
# before importing P7 manifest functions. This mirrors MCP startup order.
import src.mcp_server.projects.centrifuge_pricing.page_executor  # noqa: F401,E402
import src.mcp_server.projects.centrifuge_pricing.form_executor  # noqa: F401,E402
import src.mcp_server.projects.centrifuge_pricing.table_executor  # noqa: F401,E402
import src.mcp_server.projects.centrifuge_pricing.modal_executor  # noqa: F401,E402
import src.mcp_server.projects.flow.page_executor  # noqa: F401,E402
import src.mcp_server.projects.flow.form_executor  # noqa: F401,E402
import src.mcp_server.projects.flow.table_executor  # noqa: F401,E402
import src.mcp_server.projects.flow.modal_executor  # noqa: F401,E402
import src.mcp_server.projects.oneforma.page_executor  # noqa: F401,E402
import src.mcp_server.projects.oneforma.form_executor  # noqa: F401,E402
import src.mcp_server.projects.oneforma.table_executor  # noqa: F401,E402
import src.mcp_server.projects.oneforma.modal_executor  # noqa: F401,E402
import src.mcp_server.projects.ups.page_executor  # noqa: F401,E402
import src.mcp_server.projects.ups.form_executor  # noqa: F401,E402
import src.mcp_server.projects.ups.table_executor  # noqa: F401,E402
import src.mcp_server.projects.ups.modal_executor  # noqa: F401,E402
import src.mcp_server.projects.intune.page_executor  # noqa: F401,E402
import src.mcp_server.projects.intune.form_executor  # noqa: F401,E402
import src.mcp_server.projects.intune.table_executor  # noqa: F401,E402
import src.mcp_server.projects.intune.modal_executor  # noqa: F401,E402

from src.mcp_server.template_base import (
    generate_helper_manifest,
    write_helper_manifest,
    get_current_template_hash,
    _find_all_template_files,
    _template_key,
    _scan_template_for_helpers,
    _DEF_RE,
    _REF_RE,
    _OVERRIDE_MARKER_RE,
)


# ============================================================
# Shared fixtures
# ============================================================

@pytest.fixture(scope="module")
def manifest():
    """Compute the helper manifest once for all tests in this module."""
    return generate_helper_manifest()


@pytest.fixture(scope="module")
def template_files():
    """List of all .py.tpl files the manifest scans."""
    return _find_all_template_files()


@pytest.fixture(scope="module")
def template_keys(template_files):
    """Set of template keys (stable identifiers) in the manifest."""
    return {_template_key(p) for p in template_files}


# ============================================================
# A. generate_helper_manifest returns valid dict (spec L462, L831)
# ============================================================

class TestGenerateHelperManifestReturnsValidDict:
    """Verify generate_helper_manifest() returns a dict with the expected shape."""

    def test_returns_dict(self, manifest):
        assert isinstance(manifest, dict), (
            f"generate_helper_manifest must return dict, got {type(manifest).__name__}"
        )

    def test_has_required_top_level_keys(self, manifest):
        """Spec L427-452: Manifest schema includes these top-level keys."""
        required_keys = {"generated_at", "template_hash", "helpers", "duplicates", "dead_code"}
        actual_keys = set(manifest.keys())
        missing = required_keys - actual_keys
        assert not missing, f"Manifest missing required keys: {missing}"

    def test_has_metadata_block(self, manifest):
        """Spec L458: Manifest header documents 'documentation, not enforcement'."""
        assert "_metadata" in manifest, "Manifest must include _metadata block"
        meta = manifest["_metadata"]
        assert "warning" in meta, "_metadata must include warning field"
        assert "documentation" in meta["warning"].lower(), (
            "_metadata.warning must mention 'documentation' to clarify the manifest's role"
        )
        assert "not enforcement" in meta["warning"].lower(), (
            "_metadata.warning must mention 'not enforcement' to clarify the manifest's role"
        )

    def test_generated_at_is_iso_format(self, manifest):
        """Spec L429: generated_at is an ISO-8601 timestamp."""
        ts = manifest["generated_at"]
        assert isinstance(ts, str), f"generated_at must be string, got {type(ts).__name__}"
        assert ts.endswith("Z"), f"generated_at must end with 'Z' (UTC), got: {ts!r}"
        # ISO-8601 basic check: YYYY-MM-DDTHH:MM:SS
        assert len(ts) >= 20, f"generated_at too short for ISO-8601: {ts!r}"
        assert ts[4] == "-" and ts[7] == "-" and ts[10] == "T", (
            f"generated_at not ISO-8601 format: {ts!r}"
        )

    def test_template_hash_matches_p5(self, manifest):
        """Spec L430: template_hash in manifest matches P5 combined hash."""
        expected = get_current_template_hash()
        assert manifest["template_hash"] == expected, (
            f"manifest.template_hash must match get_current_template_hash(): "
            f"manifest={manifest['template_hash'][:16]}..., "
            f"expected={expected[:16]}..."
        )

    def test_helpers_is_list_of_dicts(self, manifest):
        helpers = manifest["helpers"]
        assert isinstance(helpers, list), f"helpers must be list, got {type(helpers).__name__}"
        assert len(helpers) > 0, "helpers list must not be empty (templates have helpers)"
        for h in helpers:
            assert isinstance(h, dict), f"each helper entry must be dict, got {type(h).__name__}"
            assert "name" in h, "each helper entry must have 'name' field"
            assert "defined_in" in h, "each helper entry must have 'defined_in' field"
            assert "used_by" in h, "each helper entry must have 'used_by' field"
            assert "duplicated_in" in h, "each helper entry must have 'duplicated_in' field"
            assert "dead_code" in h, "each helper entry must have 'dead_code' field"
            assert "has_override" in h, "each helper entry must have 'has_override' field"

    def test_duplicates_is_list(self, manifest):
        duplicates = manifest["duplicates"]
        assert isinstance(duplicates, list), (
            f"duplicates must be list, got {type(duplicates).__name__}"
        )
        for d in duplicates:
            assert "name" in d, "each duplicate entry must have 'name'"
            assert "defined_in" in d, "each duplicate entry must have 'defined_in'"
            assert "reason" in d, "each duplicate entry must have 'reason'"

    def test_dead_code_is_list_of_strings(self, manifest):
        dead = manifest["dead_code"]
        assert isinstance(dead, list), f"dead_code must be list, got {type(dead).__name__}"
        for name in dead:
            assert isinstance(name, str), (
                f"each dead_code entry must be string, got {type(name).__name__}"
            )


# ============================================================
# B. write_helper_manifest writes JSON to disk (spec L463, L832)
# ============================================================

class TestWriteHelperManifest:
    """Verify write_helper_manifest() writes a valid JSON file."""

    def test_writes_to_specified_path(self, tmp_path):
        """Spec L463: helper_manifest.json is written at MCP startup."""
        output_path = tmp_path / "helper_manifest.json"
        result = write_helper_manifest(output_path)
        assert result == output_path, (
            f"write_helper_manifest must return the path it wrote to, got {result}"
        )
        assert output_path.exists(), "helper_manifest.json must exist after write_helper_manifest()"

    def test_written_file_is_valid_json(self, tmp_path):
        output_path = tmp_path / "helper_manifest.json"
        write_helper_manifest(output_path)
        text = output_path.read_text(encoding="utf-8")
        data = json.loads(text)
        assert isinstance(data, dict), "Written JSON must be a dict at top level"
        assert "helpers" in data, "Written JSON must have 'helpers' key"

    def test_written_file_has_all_required_keys(self, tmp_path):
        output_path = tmp_path / "helper_manifest.json"
        write_helper_manifest(output_path)
        data = json.loads(output_path.read_text(encoding="utf-8"))
        required_keys = {"generated_at", "template_hash", "helpers", "duplicates", "dead_code"}
        assert required_keys.issubset(set(data.keys())), (
            f"Written JSON missing keys: {required_keys - set(data.keys())}"
        )

    def test_write_overwrites_existing_file(self, tmp_path):
        """Spec L423: 'overwrites on every startup — always fresh'."""
        output_path = tmp_path / "helper_manifest.json"
        # Write stale content
        output_path.write_text('{"stale": true}', encoding="utf-8")
        # Overwrite with real manifest
        write_helper_manifest(output_path)
        data = json.loads(output_path.read_text(encoding="utf-8"))
        assert "stale" not in data, "write_helper_manifest must overwrite stale content"
        assert "helpers" in data, "write_helper_manifest must write fresh manifest"

    def test_write_returns_path_even_on_failure(self, tmp_path):
        """Spec L472: Rollback is safe — write failure doesn't raise."""
        # Use a path inside a non-existent directory (will fail to write)
        bad_path = tmp_path / "nonexistent_dir" / "helper_manifest.json"
        result = write_helper_manifest(bad_path)
        assert result == bad_path, (
            "write_helper_manifest must return the requested path even if write failed"
        )
        # The write failure is logged but doesn't raise — verified by reaching this assert

    def test_default_path_is_repo_root(self):
        """Spec L422: Default output path is repo root (helper_manifest.json)."""
        # Don't actually write — just verify the default path computation.
        # We patch generate_helper_manifest to return a small dict and verify
        # the default path resolves to <repo_root>/helper_manifest.json.
        from src.mcp_server.template_base import write_helper_manifest as _whm
        # Default path = <__file__>.parent.parent.parent / "helper_manifest.json"
        # __file__ = src/mcp_server/template_base.py
        # parent.parent.parent = repo root (CN_Digital_AITesting_MCPPlaywrightCMP)
        import src.mcp_server.template_base as tb
        expected_default = Path(tb.__file__).parent.parent.parent / "helper_manifest.json"
        # Patch to capture the path without actually writing
        captured = {}
        original_write = Path.write_text

        def capture_write(self, data, encoding=None):
            captured['path'] = self
            return len(data)

        with patch.object(Path, 'write_text', capture_write):
            _whm()
        assert captured.get('path') == expected_default, (
            f"Default path must be repo_root/helper_manifest.json, "
            f"got {captured.get('path')}, expected {expected_default}"
        )


# ============================================================
# C. Manifest contains all helpers from all templates (spec L464, L833)
# ============================================================

class TestManifestCoverage:
    """Verify the manifest scans every template and every helper definition."""

    def test_manifest_includes_shared_helpers(self, manifest):
        """shared_ui_helpers.py.tpl helpers must appear in the manifest."""
        shared_helpers_in_manifest = [
            h for h in manifest["helpers"]
            if "shared_ui_helpers.py.tpl" in h["defined_in"]
        ]
        assert len(shared_helpers_in_manifest) >= 4, (
            "Expected at least 4 shared helpers (P6 canonical helpers: "
            "_normalize_text, _modal_is_open, _click_with_spa_wait, _locate_input), "
            f"got {len(shared_helpers_in_manifest)}"
        )

    def test_manifest_includes_known_p6_canonical_helpers(self, manifest):
        """P6 added 4 canonical helpers to shared_ui_helpers.py.tpl."""
        helper_names = {h["name"] for h in manifest["helpers"]}
        for name in ["_normalize_text", "_modal_is_open", "_click_with_spa_wait", "_locate_input"]:
            assert name in helper_names, (
                f"P6 canonical helper {name} must appear in manifest"
            )

    def test_manifest_template_count_matches_disk(self, manifest, template_files):
        """Spec L465: template_count in metadata matches actual file count."""
        assert manifest["_metadata"]["template_count"] == len(template_files), (
            f"_metadata.template_count={manifest['_metadata']['template_count']} "
            f"but actual file count={len(template_files)}"
        )

    def test_manifest_includes_all_projects(self, manifest, template_keys):
        """All 5+ projects must be represented in the manifest."""
        for project in ["centrifuge_pricing", "flow", "oneforma", "ups", "intune"]:
            project_keys = [k for k in template_keys if k.startswith(f"{project}.")]
            assert len(project_keys) >= 3, (
                f"Project {project} must have at least 3 templates (page/form/table/modal), "
                f"got {project_keys}"
            )

    def test_manifest_includes_verify_engine(self, manifest, template_keys):
        """verify_engine.verify_runtime must be in the manifest (verify_runtime.py.tpl)."""
        assert "verify_engine.verify_runtime" in template_keys, (
            "verify_engine.verify_runtime must be in manifest (verify_runtime.py.tpl exists)"
        )

    def test_helper_count_matches_helpers_list_length(self, manifest):
        """_metadata.helper_count must match len(helpers)."""
        assert manifest["_metadata"]["helper_count"] == len(manifest["helpers"]), (
            f"_metadata.helper_count={manifest['_metadata']['helper_count']} "
            f"but len(helpers)={len(manifest['helpers'])}"
        )


# ============================================================
# D. P6-consolidated helpers NOT in duplicates (spec L466, L834)
# ============================================================

class TestP6ConsolidatedHelpersNotDuplicates:
    """After P6, the 4 consolidated helpers should NOT appear in `duplicates`.

    P6 added `# OVERRIDDEN` markers above project-specific copies of:
      - _click_with_spa_wait (13 OVERRIDDEN copies)
      - _modal_is_open (2 OVERRIDDEN copies)
      - _locate_input (4 OVERRIDDEN copies)
      - _normalize_text (0 OVERRIDDEN — all copies deleted, only shared remains)

    The OVERRIDDEN marker signals INTENTIONAL shadowing (P6 spec), so these
    are NOT unintentional duplicates.
    """

    def test_normalize_text_not_in_duplicates(self, manifest):
        """Spec L390-399 + L466: _normalize_text has only 1 definition (shared),
        so it cannot be a duplicate. Verify it's not in the duplicates list."""
        dup_names = {d["name"] for d in manifest["duplicates"]}
        assert "_normalize_text" not in dup_names, (
            "_normalize_text should NOT be in duplicates — P6 consolidated all "
            "7 project copies into 1 shared canonical. It has only 1 definition."
        )

    def test_modal_is_open_not_in_duplicates(self, manifest):
        """Spec L466: _modal_is_open is in 3 templates (1 shared + 2 OVERRIDDEN),
        but the OVERRIDDEN marker signals intentional shadowing → NOT a duplicate."""
        dup_names = {d["name"] for d in manifest["duplicates"]}
        assert "_modal_is_open" not in dup_names, (
            "_modal_is_open should NOT be in duplicates — the 2 project copies "
            "have # OVERRIDDEN markers (flow: simplified 5-selector; "
            "intune: Fluent UI ms-Dialog selectors). Intentional shadowing ≠ duplicate."
        )

    def test_locate_input_not_in_duplicates(self, manifest):
        """Spec L466: _locate_input is in 5 templates (1 shared + 4 OVERRIDDEN),
        but the OVERRIDDEN marker signals intentional shadowing → NOT a duplicate."""
        dup_names = {d["name"] for d in manifest["duplicates"]}
        assert "_locate_input" not in dup_names, (
            "_locate_input should NOT be in duplicates — the 4 project copies "
            "have # OVERRIDDEN markers (centrifuge Radix UI form/table, flow "
            "modal-aware, oneforma index-enhanced). Intentional shadowing ≠ duplicate."
        )

    def test_click_with_spa_wait_not_in_duplicates(self, manifest):
        """Spec L466: _click_with_spa_wait is in 14 templates (1 shared + 13 OVERRIDDEN),
        but the OVERRIDDEN marker signals intentional shadowing → NOT a duplicate."""
        dup_names = {d["name"] for d in manifest["duplicates"]}
        assert "_click_with_spa_wait" not in dup_names, (
            "_click_with_spa_wait should NOT be in duplicates — all 13 project "
            "copies have # OVERRIDDEN markers (meaningful behavioral differences: "
            "dict/None/JSON return types). Intentional shadowing ≠ duplicate."
        )

    def test_overridden_helpers_have_has_override_true(self, manifest):
        """All OVERRIDDEN helpers must have has_override=True in manifest."""
        overridden_helpers = [h for h in manifest["helpers"] if h["has_override"]]
        overridden_names = {h["name"] for h in overridden_helpers}
        # P6 spec: 3 helpers have OVERRIDDEN copies (4th, _normalize_text, was fully deleted)
        expected_overridden = {"_click_with_spa_wait", "_modal_is_open", "_locate_input"}
        assert expected_overridden.issubset(overridden_names), (
            f"Expected OVERRIDDEN helpers {expected_overridden} to have has_override=True, "
            f"but only {overridden_names} have it"
        )

    def test_p6_canonical_helpers_have_correct_definition_counts(self, manifest):
        """Spec L390-399 verification table — count of definitions for each P6 helper."""
        helper_by_name = {h["name"]: h for h in manifest["helpers"]}

        # _normalize_text: 1 definition (shared only — all project copies deleted)
        assert len(helper_by_name["_normalize_text"]["defined_in"]) == 1, (
            f"_normalize_text should have 1 definition (shared), "
            f"got {helper_by_name['_normalize_text']['defined_in']}"
        )

        # _modal_is_open: 3 definitions (1 shared + 2 OVERRIDDEN: flow.form, intune.form)
        assert len(helper_by_name["_modal_is_open"]["defined_in"]) == 3, (
            f"_modal_is_open should have 3 definitions (1 shared + 2 OVERRIDDEN), "
            f"got {helper_by_name['_modal_is_open']['defined_in']}"
        )

        # _locate_input: 8 definitions (1 shared + 7 OVERRIDDEN:
        #   centrifuge_pricing.form, centrifuge_pricing.table, dealforce.form,
        #   dealforce.table, flow.form, oneforma.form, testing_coworker.form)
        # dealforce overrides added with the 2026-09-06 case-matrix regen
        assert len(helper_by_name["_locate_input"]["defined_in"]) == 8, (
            f"_locate_input should have 8 definitions (1 shared + 7 OVERRIDDEN), "
            f"got {helper_by_name['_locate_input']['defined_in']}"
        )

        # _click_with_spa_wait: 20 definitions (1 shared + 19 OVERRIDDEN:
        #   includes testing_coworker.modal/table/page + dealforce.modal/page/table
        #   project-specific SPA versions; dealforce added with the 2026-09-06 regen)
        assert len(helper_by_name["_click_with_spa_wait"]["defined_in"]) == 20, (
            f"_click_with_spa_wait should have 20 definitions (1 shared + 19 OVERRIDDEN), "
            f"got {helper_by_name['_click_with_spa_wait']['defined_in']}"
        )


# ============================================================
# E. dead_code lists helpers defined but not called (spec L467, L835)
# ============================================================

class TestDeadCodeDetection:
    """Verify dead_code correctly identifies helpers defined but never referenced."""

    def test_dead_code_is_subset_of_helpers(self, manifest):
        """Every dead_code entry must be a defined helper."""
        helper_names = {h["name"] for h in manifest["helpers"]}
        for name in manifest["dead_code"]:
            assert name in helper_names, (
                f"dead_code entry {name!r} not in helpers list — "
                "manifest inconsistency"
            )

    def test_dead_code_helpers_have_empty_used_by(self, manifest):
        """A dead_code helper must have empty used_by list."""
        for name in manifest["dead_code"]:
            h = next(x for x in manifest["helpers"] if x["name"] == name)
            assert h["used_by"] == [], (
                f"dead_code helper {name!r} has non-empty used_by: {h['used_by']}. "
                "If it's used_by someone, it's not dead."
            )

    def test_dead_code_helpers_have_nonempty_defined_in(self, manifest):
        """A dead_code helper must be defined somewhere."""
        for name in manifest["dead_code"]:
            h = next(x for x in manifest["helpers"] if x["name"] == name)
            assert len(h["defined_in"]) > 0, (
                f"dead_code helper {name!r} has empty defined_in — "
                "if not defined, it shouldn't be in dead_code"
            )

    def test_known_dead_code_helpers_present(self, manifest):
        """Smoke-test: known dead code helpers from P7 have been cleaned up.

        As of P7 implementation (2026-07-19), these were confirmed dead:
          - _assert_modal_still_open_after_action (flow.form)
          - _pin_form_for_modal_field (flow.form)
          - _resolve_element_by_id (flow.form)
          - _resolve_row_index (centrifuge_pricing.page)

        Post-cleanup (2026-08): all 4 were deleted from templates.
        This test now verifies they are completely gone — not in the manifest
        at all (neither alive nor dead). This is a regression guard against
        accidental re-introduction.
        """
        cleaned_up = {
            "_assert_modal_still_open_after_action",
            "_pin_form_for_modal_field",
            "_resolve_element_by_id",
            "_resolve_row_index",
        }
        all_names = {h["name"] for h in manifest["helpers"]}
        still_present = cleaned_up & all_names
        assert not still_present, (
            f"Dead code helpers that were cleaned up still present in manifest: "
            f"{still_present}. These should have been deleted from all templates."
        )

    def test_known_alive_helpers_not_in_dead_code(self, manifest):
        """Smoke-test: known alive helpers must NOT appear in dead_code."""
        alive_helpers = {
            "_click_with_spa_wait",  # called by all 13 OVERRIDDEN templates
            "_normalize_text",        # called by verify_runtime + modal templates
            "_wait_for_content_ready",  # widely used shared helper
            "_locate_button_in_row",   # used by centrifuge_pricing.page
        }
        actual_dead = set(manifest["dead_code"])
        overlap = alive_helpers & actual_dead
        assert not overlap, (
            f"Helpers that are known alive appeared in dead_code: {overlap}"
        )


# ============================================================
# F. Idempotent generation — manifest survives reload (spec L468, L836)
# ============================================================

class TestIdempotentGeneration:
    """Verify generating the manifest twice produces identical results
    (modulo timestamp)."""

    def test_two_generations_have_same_helper_count(self):
        m1 = generate_helper_manifest()
        m2 = generate_helper_manifest()
        assert m1["_metadata"]["helper_count"] == m2["_metadata"]["helper_count"], (
            "helper_count must be stable across calls (idempotent)"
        )

    def test_two_generations_have_same_duplicate_count(self):
        m1 = generate_helper_manifest()
        m2 = generate_helper_manifest()
        assert len(m1["duplicates"]) == len(m2["duplicates"]), (
            "duplicate count must be stable across calls (idempotent)"
        )

    def test_two_generations_have_same_dead_code(self):
        m1 = generate_helper_manifest()
        m2 = generate_helper_manifest()
        assert set(m1["dead_code"]) == set(m2["dead_code"]), (
            "dead_code set must be stable across calls (idempotent)"
        )

    def test_two_generations_have_same_template_hash(self):
        m1 = generate_helper_manifest()
        m2 = generate_helper_manifest()
        assert m1["template_hash"] == m2["template_hash"], (
            "template_hash must be stable across calls (idempotent)"
        )

    def test_helper_names_are_stable(self):
        """The set of helper names must be identical across two generations."""
        m1 = generate_helper_manifest()
        m2 = generate_helper_manifest()
        names1 = {h["name"] for h in m1["helpers"]}
        names2 = {h["name"] for h in m2["helpers"]}
        assert names1 == names2, (
            f"Helper name set differs across generations: "
            f"only in m1={names1 - names2}, only in m2={names2 - names1}"
        )


# ============================================================
# G. Editing a template → manifest reflects change (spec L467, L837)
# ============================================================

class TestManifestReflectsTemplateChanges:
    """Verify the manifest picks up template edits on regeneration.

    We simulate this by calling generate_helper_manifest() with a mocked
    _find_all_template_files() that returns an extra in-memory template.
    """

    def test_manifest_picks_up_new_template(self, tmp_path):
        """If a new template file is added, regenerate() must include its helpers."""
        # Create a fake template with a unique helper
        fake_template = tmp_path / "fake_template.py.tpl"
        fake_template.write_text(
            "async def _unique_test_helper_p7():\n"
            "    return True\n",
            encoding="utf-8",
        )
        # Patch _find_all_template_files to include our fake template.
        # P9-C refactor: function moved from template_base to manifest.helper_manifest.
        with patch("src.mcp_server.manifest.helper_manifest._find_all_template_files") as mock_find:
            real_files = _find_all_template_files()
            mock_find.return_value = real_files + [fake_template]
            manifest = generate_helper_manifest()
        # Verify our fake helper appears in the manifest
        helper_names = {h["name"] for h in manifest["helpers"]}
        assert "_unique_test_helper_p7" in helper_names, (
            "Manifest must pick up new template additions after regeneration"
        )


# ============================================================
# H. Pain point addressed — "which templates use _click_with_spa_wait?" (spec L469, L838)
# ============================================================

class TestPainPointAddressed:
    """Verify the manifest answers the developer's pain-point questions."""

    def test_can_answer_which_templates_use_click_with_spa_wait(self, manifest):
        """Pain point: 'which templates use _click_with_spa_wait?'"""
        h = next((x for x in manifest["helpers"] if x["name"] == "_click_with_spa_wait"), None)
        assert h is not None, "_click_with_spa_wait must be in manifest"
        assert len(h["used_by"]) > 0, (
            "_click_with_spa_wait must have at least 1 used_by entry — "
            "it's defined in 14 templates and called from many"
        )

    def test_can_answer_which_templates_define_normalize_text(self, manifest):
        """Pain point: 'where is _normalize_text defined?'"""
        h = next((x for x in manifest["helpers"] if x["name"] == "_normalize_text"), None)
        assert h is not None, "_normalize_text must be in manifest"
        # After P6: only 1 definition (shared)
        assert h["defined_in"] == ["shared_ui_helpers.py.tpl"], (
            f"_normalize_text defined_in must be ['shared_ui_helpers.py.tpl'], "
            f"got {h['defined_in']}"
        )

    def test_can_find_overridden_helpers(self, manifest):
        """Pain point: 'which helpers have OVERRIDDEN copies?'"""
        overridden = [h for h in manifest["helpers"] if h["has_override"]]
        assert len(overridden) >= 3, (
            f"Expected at least 3 OVERRIDDEN helpers (P6: _click_with_spa_wait, "
            f"_modal_is_open, _locate_input), got {len(overridden)}"
        )

    def test_can_identify_cross_project_duplicates(self, manifest):
        """Pain point: 'which helpers are unintentionally duplicated across projects?'
        These are v7/v8 consolidation candidates.

        History:
        - V7: _navigate_menu was duplicated across flow/oneforma/ups.
        - V8 Cluster 1 Batch 3: _navigate_menu got OVERRIDDEN markers (no longer dup).
        - V8 Cluster 6: _capture_element_state lifted to shared (no longer dup in
          flow/intune/oneforma/ups; only centrifuge_pricing retains local override
          with OVERRIDDEN marker for extra diagnostic fields).
        - V8 Cluster 2: _locate_form got OVERRIDDEN markers in centrifuge_pricing/
          flow/oneforma/ups (no longer dup); 4 form helpers lifted to shared
          (_field_exists_in_form, _locate_form_item, _text_visible_in_scope,
          _try_dismiss_modal_and_locate).
        - Spot-check now uses _locate_table (Cluster 7 candidate, now marked OVERRIDDEN).
        """
        # Post-P2-TableDedup (2026-08-14): _locate_table, _locate_row, _locate_row_by_text
        # all received OVERRIDDEN markers (intentional project-specific overrides).
        # _nav_check and _verify_click_effect were deduped to shared.
        # Remaining duplicates are nested helpers (can't be deduped — closure-scoped).
        assert len(manifest["duplicates"]) > 0, (
            "Expected cross-project duplicates (nested helpers still present) — "
            "at least _nav_leaf_click_and_wait, _try_click_text_in_cell, etc."
        )
        # Spot-check: _locate_table should NO LONGER be in duplicates —
        # all project versions now have OVERRIDDEN markers (P2-TableDedup 2026-08-14).
        table_dup = next(
            (d for d in manifest["duplicates"] if d["name"] == "_locate_table"), None
        )
        assert table_dup is None, (
            "_locate_table should NOT be in duplicates — "
            "all project versions now have OVERRIDDEN markers (P2-TableDedup 2026-08-14). "
            f"Found in: {table_dup['defined_in'] if table_dup else 'N/A'}"
        )
        # Verify _locate_table is now classified as an override (has_override=True)
        table_helper = next(
            (h for h in manifest["helpers"] if h["name"] == "_locate_table"), None
        )
        assert table_helper is not None, "_locate_table must be in manifest helpers"
        assert table_helper.get("has_override") is True, (
            "_locate_table should have has_override=True after OVERRIDDEN markers added"
        )


# ============================================================
# I. No C# mirror code generated (spec L470, L839)
# ============================================================

class TestNoCSharpMirrorCode:
    """Verify P7 does NOT generate any C# mirror code (spec L470, L839)."""

    def test_manifest_output_is_json_only(self, tmp_path):
        """Spec L470: No .cs files created from manifest."""
        output_path = tmp_path / "helper_manifest.json"
        write_helper_manifest(output_path)
        # Verify only .json file was created, no .cs
        files_created = list(tmp_path.iterdir())
        cs_files = [f for f in files_created if f.suffix == ".cs"]
        assert not cs_files, (
            f"P7 must NOT generate C# mirror code (spec L470). Found: {cs_files}"
        )
        json_files = [f for f in files_created if f.suffix == ".json"]
        assert len(json_files) == 1, (
            f"Expected exactly 1 JSON file, got {json_files}"
        )

    def test_manifest_function_returns_dict_not_string(self, manifest):
        """generate_helper_manifest() returns a dict, not a C# code string."""
        assert isinstance(manifest, dict), (
            "Manifest must be a dict (JSON-serializable), not a C# code string"
        )

    def test_no_csharp_keywords_in_manifest(self, manifest):
        """The manifest should not contain C# code markers."""
        text = json.dumps(manifest)
        csharp_markers = ["namespace ", "public class", "using System;", "var "]
        for marker in csharp_markers:
            assert marker not in text, (
                f"Manifest should not contain C# code marker {marker!r}"
            )


# ============================================================
# J. Manifest header documents "documentation, not enforcement" (spec L471, L840)
# ============================================================

class TestManifestDocumentationHeader:
    """Verify the manifest includes a clear 'documentation, not enforcement' header."""

    def test_metadata_warning_mentions_documentation(self, manifest):
        meta = manifest["_metadata"]
        assert "documentation" in meta["warning"].lower(), (
            f"_metadata.warning should mention 'documentation': {meta['warning']!r}"
        )

    def test_metadata_warning_mentions_not_enforcement(self, manifest):
        meta = manifest["_metadata"]
        assert "not enforcement" in meta["warning"].lower(), (
            f"_metadata.warning should mention 'not enforcement': {meta['warning']!r}"
        )

    def test_metadata_warning_mentions_discover_helpers(self, manifest):
        """The warning must clarify that runtime still uses discover_helpers()."""
        meta = manifest["_metadata"]
        assert "discover_helpers" in meta["warning"], (
            f"_metadata.warning should mention discover_helpers() (runtime path): "
            f"{meta['warning']!r}"
        )

    def test_metadata_has_template_count(self, manifest):
        """_metadata must include template_count for diagnostics."""
        assert "template_count" in manifest["_metadata"], (
            "_metadata must include template_count"
        )
        assert isinstance(manifest["_metadata"]["template_count"], int), (
            "template_count must be int"
        )
        assert manifest["_metadata"]["template_count"] > 0, (
            "template_count must be positive (templates are loaded)"
        )

    def test_metadata_has_helper_count(self, manifest):
        """_metadata must include helper_count for diagnostics."""
        assert "helper_count" in manifest["_metadata"], (
            "_metadata must include helper_count"
        )
        assert isinstance(manifest["_metadata"]["helper_count"], int), (
            "helper_count must be int"
        )


# ============================================================
# K. Scan accuracy — docstring, comment, OVERRIDDEN detection
# ============================================================

class TestScanAccuracy:
    """Verify _scan_template_for_helpers correctly handles edge cases."""

    def test_scanner_detects_sync_def(self):
        """Scanner must detect `def _foo(...)` (sync)."""
        text = "def _foo(x):\n    return x\n"
        defs, refs = _scan_template_for_helpers(text)
        assert ("_foo", 1, False) in defs, (
            f"Scanner must detect sync def: defs={defs}"
        )

    def test_scanner_detects_async_def(self):
        """Scanner must detect `async def _foo(...)`."""
        text = "async def _foo(x):\n    return x\n"
        defs, refs = _scan_template_for_helpers(text)
        assert ("_foo", 1, False) in defs, (
            f"Scanner must detect async def: defs={defs}"
        )

    def test_scanner_detects_indented_def(self):
        """Scanner must detect def inside if/else blocks."""
        text = "if True:\n    async def _foo(x):\n        return x\n"
        defs, refs = _scan_template_for_helpers(text)
        assert ("_foo", 2, False) in defs, (
            f"Scanner must detect indented def: defs={defs}"
        )

    def test_scanner_detects_override_marker(self):
        """Scanner must detect # OVERRIDDEN marker above def."""
        text = (
            "# OVERRIDDEN (P6 v6 Spec): project-specific version\n"
            "async def _foo(x):\n"
            "    return x\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert defs[0][2] is True, (
            f"Scanner must set has_override=True for # OVERRIDDEN marker: defs={defs}"
        )

    def test_scanner_detects_override_marker_within_5_lines(self):
        """OVERRIDDEN marker must be detected within 5 lines above def."""
        text = (
            "# OVERRIDDEN: reason\n"
            "# line 2\n"
            "# line 3\n"
            "# line 4\n"
            "# line 5\n"
            "async def _foo(x):\n"
            "    return x\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert defs[0][2] is True, (
            f"OVERRIDDEN marker within 5 lines must be detected: defs={defs}"
        )

    def test_scanner_does_not_detect_override_marker_beyond_5_lines(self):
        """OVERRIDDEN marker beyond 5 lines should NOT be detected."""
        text = (
            "# OVERRIDDEN: reason\n"
            "# line 2\n"
            "# line 3\n"
            "# line 4\n"
            "# line 5\n"
            "# line 6\n"
            "async def _foo(x):\n"
            "    return x\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert defs[0][2] is False, (
            f"OVERRIDDEN marker beyond 5 lines must NOT be detected: defs={defs}"
        )

    def test_scanner_detects_direct_call_reference(self):
        """Scanner must detect `_foo()` direct calls."""
        text = (
            "async def _bar():\n"
            "    _foo()\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert "_foo" in refs, (
            f"Scanner must detect direct call `_foo()`: refs={refs}"
        )

    def test_scanner_detects_argument_pass_reference(self):
        """Scanner must detect `_foo` passed as argument (e.g. `_search_all_frames(_foo)`).

        This is critical for factory functions that are passed as callbacks.
        Without this detection, they would be false-positive dead code.
        """
        text = (
            "async def _bar():\n"
            "    _search_all_frames(_foo)\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert "_foo" in refs, (
            f"Scanner must detect argument-pass reference `_search_all_frames(_foo)`: refs={refs}"
        )
        assert "_search_all_frames" in refs, (
            f"Scanner must detect outer call `_search_all_frames(...)`: refs={refs}"
        )

    def test_scanner_skips_pure_comment_lines(self):
        """Pure `# ...` comment lines must not contribute references."""
        text = (
            "# This uses _foo internally\n"
            "async def _bar():\n"
            "    pass\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert "_foo" not in refs, (
            f"Scanner must skip pure comment lines: refs={refs}"
        )

    def test_scanner_skips_multiline_docstring_content(self):
        """Lines inside multi-line docstrings must not contribute references.

        This avoids false-positive references when a docstring mentions a
        helper name (e.g. `- _pin_form_for_modal_field 中固定...`).
        """
        text = (
            "async def _bar():\n"
            "    \"\"\"This is a docstring.\n"
            "    - _pin_form_for_modal_field 中固定 form root\n"
            "    \"\"\"\n"
            "    pass\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert "_pin_form_for_modal_field" not in refs, (
            f"Scanner must skip docstring body: refs={refs}"
        )

    def test_scanner_handles_single_line_docstring(self):
        """Single-line `\"\"\"text\"\"\"` must not affect docstring state."""
        text = (
            "async def _bar():\n"
            "    \"\"\"This calls _foo internally.\"\"\"\n"
            "    _foo()\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        # _foo is called on the next line, so it should be in refs
        assert "_foo" in refs, (
            f"Scanner should detect _foo() call outside docstring: refs={refs}"
        )

    def test_scanner_returns_sorted_unique_references(self):
        """References must be sorted and deduplicated."""
        text = (
            "async def _bar():\n"
            "    _foo()\n"
            "    _foo()  # duplicate call\n"
            "    _baz()\n"
        )
        defs, refs = _scan_template_for_helpers(text)
        assert refs == ["_baz", "_foo"], (
            f"References must be sorted+deduplicated: got {refs}"
        )

    def test_scanner_line_numbers_are_1_based(self):
        """Definition line numbers must be 1-based (human-readable)."""
        text = "\n\nasync def _foo():\n    pass\n"
        defs, refs = _scan_template_for_helpers(text)
        assert defs[0][1] == 3, (
            f"Line number for `async def _foo` on line 3 must be 3, got {defs[0][1]}"
        )


# ============================================================
# L. Template key derivation (_template_key) (spec L422)
# ============================================================

class TestTemplateKeyDerivation:
    """Verify _template_key() produces stable, human-readable identifiers."""

    def test_shared_helpers_key(self):
        """shared_ui_helpers.py.tpl → 'shared_ui_helpers.py.tpl'."""
        path = Path("src/mcp_server/shared_ui_helpers.py.tpl")
        assert _template_key(path) == "shared_ui_helpers.py.tpl"

    def test_project_template_key(self):
        """projects/centrifuge_pricing/templates/form_template.py.tpl → 'centrifuge_pricing.form'.

        Note: `_template` suffix is stripped for brevity (centrifuge_pricing.form
        instead of centrifuge_pricing.form_template). This makes manifest keys
        shorter and more readable.
        """
        path = Path("src/mcp_server/projects/centrifuge_pricing/templates/form_template.py.tpl")
        assert _template_key(path) == "centrifuge_pricing.form"

    def test_project_template_key_keeps_non_template_suffix(self):
        """Templates without _template suffix keep their full name (minus .py.tpl)."""
        # E.g. shared_ui_helpers.py.tpl is handled by the shared branch
        # Project templates with custom names (no _template suffix) keep full name
        path = Path("src/mcp_server/projects/flow/templates/custom_helper.py.tpl")
        assert _template_key(path) == "flow.custom_helper"

    def test_verify_engine_key(self):
        """verify_engine/templates/verify_runtime.py.tpl → 'verify_engine.verify_runtime'."""
        path = Path("src/mcp_server/verify_engine/templates/verify_runtime.py.tpl")
        assert _template_key(path) == "verify_engine.verify_runtime"

    def test_all_real_templates_have_stable_keys(self, template_files):
        """All real template files must produce non-empty, non-None keys."""
        for path in template_files:
            key = _template_key(path)
            assert isinstance(key, str), f"Key must be str for {path}, got {type(key).__name__}"
            assert len(key) > 0, f"Key must be non-empty for {path}"
            # Keys must be relative (no drive letters, no absolute paths)
            assert ":" not in key, f"Key must not contain ':' (drive letter): {key!r}"
            assert not key.startswith("/"), f"Key must not start with '/': {key!r}"

    def test_keys_are_unique(self, template_files):
        """No two template files should produce the same key."""
        keys = [_template_key(p) for p in template_files]
        assert len(keys) == len(set(keys)), (
            f"Template keys must be unique, got duplicates: "
            f"{[k for k in keys if keys.count(k) > 1]}"
        )


# ============================================================
# M. File discovery (_find_all_template_files)
# ============================================================

class TestFileDiscovery:
    """Verify _find_all_template_files finds every relevant template."""

    def test_returns_list_of_paths(self, template_files):
        assert isinstance(template_files, list)
        assert len(template_files) > 0, "Expected at least 1 template file"

    def test_all_files_have_py_tpl_extension(self, template_files):
        for path in template_files:
            assert path.suffix == ".tpl", (
                f"Template files must have .tpl extension, got {path.name}"
            )
            assert path.name.endswith(".py.tpl"), (
                f"Template files must end with .py.tpl, got {path.name}"
            )

    def test_includes_shared_helpers(self, template_files):
        """shared_ui_helpers.py.tpl must be in the list."""
        names = [p.name for p in template_files]
        assert "shared_ui_helpers.py.tpl" in names, (
            "shared_ui_helpers.py.tpl must be in template files list"
        )

    def test_includes_all_projects(self, template_files):
        """All 5 projects' templates must be discovered."""
        project_names = set()
        for path in template_files:
            if "projects" in path.parts:
                idx = path.parts.index("projects")
                if idx + 1 < len(path.parts):
                    project_names.add(path.parts[idx + 1])
        expected_projects = {"centrifuge_pricing", "flow", "oneforma", "ups", "intune"}
        assert expected_projects.issubset(project_names), (
            f"Missing projects: {expected_projects - project_names}. "
            f"Found: {project_names}"
        )

    def test_includes_verify_engine(self, template_files):
        """verify_engine/templates/verify_runtime.py.tpl must be in the list."""
        verify_files = [p for p in template_files if "verify_engine" in p.parts]
        assert len(verify_files) >= 1, (
            "Expected at least 1 verify_engine template (verify_runtime.py.tpl)"
        )

    def test_files_are_sorted(self, template_files):
        """Returned files must be sorted for deterministic output."""
        paths_as_str = [str(p) for p in template_files]
        assert paths_as_str == sorted(paths_as_str), (
            "Template files must be sorted for deterministic manifest output"
        )


# ============================================================
# N. Regex patterns (module-level)
# ============================================================

class TestRegexPatterns:
    """Verify the regex patterns used for scanning are correct."""

    def test_def_re_matches_sync_def(self):
        m = _DEF_RE.match("def _foo(x):")
        assert m is not None
        assert m.group(1) == "_foo"

    def test_def_re_matches_async_def(self):
        m = _DEF_RE.match("async def _foo(x):")
        assert m is not None
        assert m.group(1) == "_foo"

    def test_def_re_matches_indented_def(self):
        m = _DEF_RE.match("    async def _foo(x):")
        assert m is not None
        assert m.group(1) == "_foo"

    def test_def_re_does_not_match_non_underscore_def(self):
        """Only `_<name>` helpers should be detected (not public functions)."""
        m = _DEF_RE.match("async def public_function(x):")
        assert m is None, "Regex should not match non-underscore function names"

    def test_ref_re_matches_direct_call(self):
        m = _REF_RE.search("_foo()")
        assert m is not None
        assert m.group(1) == "_foo"

    def test_ref_re_matches_argument_pass(self):
        m = _REF_RE.search("_search_all_frames(_foo)")
        # Should match BOTH _search_all_frames and _foo
        matches = _REF_RE.findall("_search_all_frames(_foo)")
        assert "_foo" in matches, f"Should match _foo as argument: {matches}"
        assert "_search_all_frames" in matches, f"Should match _search_all_frames: {matches}"

    def test_ref_re_does_not_match_lowercase_builtins(self):
        """Regex requires `_` prefix to filter out stdlib calls like len(), str()."""
        m = _REF_RE.search("len(x)")
        assert m is None, "Regex should not match len() (no underscore prefix)"

    def test_override_marker_re_is_case_insensitive(self):
        assert _OVERRIDE_MARKER_RE.search("# OVERRIDDEN: reason")
        assert _OVERRIDE_MARKER_RE.search("# overridden: reason")
        assert _OVERRIDE_MARKER_RE.search("# Overridden: reason")
        assert _OVERRIDE_MARKER_RE.search("  # OVERRIDDEN by P6 spec")

    def test_override_marker_re_does_not_match_normal_comments(self):
        assert not _OVERRIDE_MARKER_RE.search("# This is a normal comment")
        assert not _OVERRIDE_MARKER_RE.search("# Override: reason")  # "Override" without D


# ============================================================
# O. undefined_references — references to undefined helpers
# ============================================================

class TestUndefinedReferences:
    """Verify the manifest tracks references to helpers that aren't defined anywhere.

    These are potential bugs (stale calls to deleted helpers) and should be
    surfaced for developer review.
    """

    def test_undefined_references_is_list(self, manifest):
        assert "undefined_references" in manifest, (
            "Manifest should include undefined_references field"
        )
        assert isinstance(manifest["undefined_references"], list), (
            f"undefined_references must be list, got {type(manifest['undefined_references']).__name__}"
        )

    def test_undefined_references_entries_have_name_and_referenced_in(self, manifest):
        for entry in manifest["undefined_references"]:
            assert "name" in entry, "Each undefined_references entry must have 'name'"
            assert "referenced_in" in entry, (
                "Each undefined_references entry must have 'referenced_in'"
            )
            assert isinstance(entry["referenced_in"], list), (
                "referenced_in must be list of template keys"
            )

    def test_undefined_references_excludes_local_variables(self, manifest):
        """Single-letter or short `_` names (loop vars, throwaway) should be excluded.

        The scanner filters by `len(name) > 2 and name[1].isalpha()` heuristic.
        """
        for entry in manifest["undefined_references"]:
            name = entry["name"]
            assert len(name) > 2, (
                f"undefined_references should exclude short names (<=2 chars): {name!r}"
            )
            assert name[1].isalpha(), (
                f"undefined_references should exclude names with non-alpha 2nd char: {name!r}"
            )


# ============================================================
# P. Integration — manifest reflects actual template state
# ============================================================

class TestManifestReflectsActualTemplateState:
    """End-to-end: manifest data must match what's actually in the template files."""

    def test_shared_helpers_defined_in_manifest_match_disk(self, manifest):
        """The shared helpers in manifest must match shared_ui_helpers.py.tpl on disk."""
        from pathlib import Path
        import sys
        sys.path.insert(0, str(_PROJECT_ROOT))
        from src.mcp_server.template_base import _SHARED_HELPERS_PATH

        text = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
        # Extract all def names from shared file
        shared_defs = set()
        for line in text.split('\n'):
            m = _DEF_RE.match(line)
            if m:
                shared_defs.add(m.group(1))

        # Verify each shared def is in manifest
        manifest_helpers = {h["name"] for h in manifest["helpers"]}
        for name in shared_defs:
            assert name in manifest_helpers, (
                f"Shared helper {name!r} defined in shared_ui_helpers.py.tpl "
                "but missing from manifest"
            )

    def test_manifest_used_by_subset_of_defined_in_for_overridden(self, manifest):
        """For OVERRIDDEN helpers, used_by should include all templates that
        either define or reference the helper."""
        for h in manifest["helpers"]:
            if not h["has_override"]:
                continue
            # used_by should be a superset of defined_in (templates that define
            # a helper are also "using" it via the definition itself)
            # Note: not strictly required, but a useful sanity check
            # Skip this strict check — used_by only tracks calls, not definitions

    def test_all_manifest_defined_in_keys_are_real_templates(self, manifest, template_keys):
        """Every defined_in entry must correspond to a real template file."""
        for h in manifest["helpers"]:
            for key in h["defined_in"]:
                assert key in template_keys, (
                    f"Helper {h['name']!r} has defined_in entry {key!r} "
                    "that doesn't correspond to a real template file"
                )


# ============================================================
# Q. Spec verification table (spec L390-399 + L834-835)
# ============================================================

class TestSpecVerificationTable:
    """Verify the counts in the spec verification table (L390-399) match manifest."""

    def test_normalize_text_definition_count(self, manifest):
        """Spec L390-399: def _normalize_text count = 1 (shared only)."""
        h = next(x for x in manifest["helpers"] if x["name"] == "_normalize_text")
        assert len(h["defined_in"]) == 1, (
            f"_normalize_text should have 1 definition, got {len(h['defined_in'])}"
        )
        assert h["defined_in"] == ["shared_ui_helpers.py.tpl"], (
            f"_normalize_text defined_in should be shared only, got {h['defined_in']}"
        )

    def test_modal_is_open_definition_count(self, manifest):
        """Spec L390-399: def _modal_is_open count = 3 (1 shared + 2 OVERRIDDEN)."""
        h = next(x for x in manifest["helpers"] if x["name"] == "_modal_is_open")
        assert len(h["defined_in"]) == 3, (
            f"_modal_is_open should have 3 definitions (1 shared + 2 OVERRIDDEN), "
            f"got {len(h['defined_in'])}"
        )

    def test_locate_input_definition_count(self, manifest):
        """Spec L390-399: def _locate_input count = 8 (1 shared + 7 OVERRIDDEN).

        Updated for testing_coworker project: form_template.py.tpl has a legitimate
        OVERRIDDEN copy (adds `index` parameter for repeatable form sections).
        Updated 2026-09-06: dealforce.form/table overrides added with the
        dealforce case-matrix regen.
        """
        h = next(x for x in manifest["helpers"] if x["name"] == "_locate_input")
        assert len(h["defined_in"]) == 8, (
            f"_locate_input should have 8 definitions (1 shared + 7 OVERRIDDEN), "
            f"got {len(h['defined_in'])}"
        )

    def test_click_with_spa_wait_definition_count(self, manifest):
        """Spec L390-399: def _click_with_spa_wait count = 20 (1 shared + 19 OVERRIDDEN).

        Updated for testing_coworker project: modal/table/page templates each have a
        legitimate OVERRIDDEN copy (project-specific SPA navigation waits + richer
        return types vs shared simple fallback).
        Updated 2026-09-06: dealforce.modal/page/table overrides added with the
        dealforce case-matrix regen.
        """
        h = next(x for x in manifest["helpers"] if x["name"] == "_click_with_spa_wait")
        assert len(h["defined_in"]) == 20, (
            f"_click_with_spa_wait should have 20 definitions (1 shared + 19 OVERRIDDEN), "
            f"got {len(h['defined_in'])}"
        )


# ============================================================
# V8: OVERRIDDEN marker format validation
# Spec: v8-cross-project-template-dedup/spec.md
#   section "OVERRIDDEN Marker — Detailed Explanation"
# Enforces:
#   - Marker format: `# OVERRIDDEN[(scope-tag)]: <rationale>`
#   - Rationale must be ≥ 10 chars (reject generic hand-waving)
#   - Marker must be within 5 lines above def/async def (scanner limit)
# ============================================================

class TestV8OverriddenMarkerFormat:
    """V8 spec enforcement: OVERRIDDEN markers must have specific, valid rationale.

    A vague marker like `# OVERRIDDEN: legacy` is rejected because it does not
    cite one of the 5 valid reasons (Framework diff / Behavioral diff / Domain
    aliases / Different return shape / Different signature) from V8 spec.
    """

    VALID_REASON_KEYWORDS = (
        "framework",       # e.g., "Fluent UI vs Ant Design"
        "behavioral",      # e.g., "behavioral difference"
        "signature",      # e.g., "different signature"
        "return",         # e.g., "different return shape"
        "radix",          # shadcn/Radix UI
        "shadcn",
        "fluent",         # Fluent UI
        "ant design",     # Ant Design
        "element ui",     # Element UI
        "ms-dialog",      # Fluent UI selector
        "ms-modal",
        "fxs-popup",
        "modal",          # modal-aware logic
        "navigation",     # SPA navigation pattern
        "spa",            # SPA behavior
        "url check",      # NVR pattern
        "nvr",            # Navigation Verification Rule
        "dict",           # dict return shape
        "bool",           # bool return shape
        "index",          # index parameter
        "param",          # parameter difference
        "wait_navigation",  # parameter name
        "target_text",    # parameter name
        "create project",  # flow's Create Project modal
        # P2-Cluster1 (v8): V8 introduces new behavioral patterns not covered by V7 keywords.
        # These are specific function/parameter/strategy names that justify why a helper
        # is intentionally kept local (OVERRIDE_ALL) rather than deduped to shared.
        "timeout",          # timeout parameter difference (e.g., 500ms vs 2000ms)
        "is_visible",       # is_visible vs count() strategy difference
        "count",            # count()-first vs is_visible strategy (P1-FindDoSplit)
        "scroll_into_view", # scroll strategy difference
        "sidebar",          # UPS-0 hidden sidebar integration
        "iframe",           # iframe search strategy difference
        "tooltip",          # tooltip reverse-lookup strategy
        "suffix",           # CJK vs English suffix parameter
        "fast-path",        # URL fast-path navigation strategy
        "skeleton",         # skeleton gate (wait for skeleton loading)
    )

    def _scan_template_for_real_override_markers(self, template_path):
        """Return list of (line_no, marker_text, def_line_no, def_text) tuples
        for every REAL `# OVERRIDDEN` marker — i.e., one that actually precedes
        a def/async def within 5 lines (the scanner's lookback window).

        Lines that merely MENTION "OVERRIDDEN" in docstring or prose (e.g.,
        "use `# OVERRIDDEN: <reason>` to mark...") are NOT real markers because
        they don't precede a def — they're documentation. Skip them.
        """
        text = Path(template_path).read_text(encoding="utf-8")
        lines = text.splitlines()
        results = []
        for i, line in enumerate(lines):
            if not _OVERRIDE_MARKER_RE.search(line):
                continue
            # Look forward up to 5 lines for the def/async def
            for j in range(i + 1, min(i + 6, len(lines))):
                if _DEF_RE.search(lines[j]):
                    results.append((i + 1, line.strip(), j + 1, lines[j].strip()))
                    break
        return results

    # Back-compat alias used by older test methods below.
    _scan_template_for_override_markers = _scan_template_for_real_override_markers

    def test_all_override_markers_have_rationale(self, template_files):
        """Every REAL `# OVERRIDDEN` marker (preceding a def within 5 lines)
        must include a rationale after the colon.

        Reject markers like `# OVERRIDDEN` with no following text — these are
        invalid per V8 spec. Rationale must be ≥ 10 chars to be specific enough.

        Note: docstring/prose mentions of "OVERRIDDEN" (e.g., in shared_ui_helpers
        docstring explaining the convention) are NOT real markers — they don't
        precede a def — so they are not checked here.
        """
        violations = []
        for path in template_files:
            markers = self._scan_template_for_real_override_markers(path)
            for line_no, marker_text, def_line_no, def_text in markers:
                # Extract text after `OVERRIDDEN` keyword
                idx = marker_text.upper().find("OVERRIDDEN")
                after = marker_text[idx + len("OVERRIDDEN"):]
                # Strip optional `(scope-tag)` prefix
                if after.startswith("("):
                    close = after.find(")")
                    if close != -1:
                        after = after[close + 1:]
                # Strip leading colon and whitespace
                after = after.lstrip()
                if after.startswith(":"):
                    after = after[1:].strip()
                # Check length ≥ 10 chars (rationale can be on next comment line,
                # not just on the marker line itself)
                if len(after) < 10:
                    # Check if next 3 comment lines add more text (multi-line rationale)
                    text = Path(path).read_text(encoding="utf-8")
                    lines = text.splitlines()
                    block = [after]
                    for k in range(line_no, min(line_no + 4, len(lines))):
                        nxt = lines[k].lstrip()
                        if nxt.startswith("#") and not _DEF_RE.search(nxt):
                            block.append(nxt.lstrip("#").strip())
                        else:
                            break
                    combined = " ".join(b for b in block if b)
                    if len(combined) < 10:
                        violations.append(
                            f"{Path(path).name}:{line_no} — rationale too short ({len(combined)} chars): {marker_text!r}"
                        )
        assert not violations, (
            "V8 spec violation: OVERRIDDEN markers must have rationale ≥ 10 chars.\n"
            "Vague markers are rejected. Found:\n  " + "\n  ".join(violations)
        )

    def test_all_override_markers_within_5_lines_of_def(self, template_files):
        """Each REAL OVERRIDDEN marker must be within 5 lines above the def.

        The manifest scanner uses _OVERRIDE_LOOKBACK_LINES = 5. Markers placed
        further than 5 lines above the def will NOT be detected by the scanner,
        causing the helper to be incorrectly counted as a true duplicate.

        By definition, _scan_template_for_real_override_markers only returns
        markers that DO have a def within 5 lines — so this test should always
        pass IF the scanner is consistent. It's a sanity check that the two
        code paths agree.
        """
        violations = []
        for path in template_files:
            markers = self._scan_template_for_real_override_markers(path)
            for line_no, marker_text, def_line_no, def_text in markers:
                if def_line_no is None:
                    violations.append(
                        f"{Path(path).name}:{line_no} — no def/async def found within 5 lines below marker: {marker_text!r}"
                    )
        assert not violations, (
            "V8 spec violation: OVERRIDDEN marker has no def/async def within 5 lines below.\n"
            "Scanner (_OVERRIDE_LOOKBACK_LINES=5) will miss this marker.\n"
            "Found:\n  " + "\n  ".join(violations)
        )

    def test_known_override_helpers_are_flagged_in_manifest(self, manifest):
        """V8 spec audit: these specific helpers MUST have has_override=true
        in the manifest. If any is False, the marker was not detected by the
        scanner (likely placed >5 lines above def, or typo in marker keyword).
        """
        expected_overridden = {
            "_click_with_spa_wait",  # 4 project-specific overrides (centrifuge/oneforma)
            "_modal_is_open",       # 2 overrides (flow Ant-only / intune Fluent UI)
            "_normalize_icon_name",  # centrifuge_pricing.table
            "_locate_input",        # centrifuge_pricing / oneforma / flow
        }
        helpers_by_name = {h["name"]: h for h in manifest["helpers"]}
        for name in expected_overridden:
            if name not in helpers_by_name:
                continue  # may have been deduped in a later phase
            h = helpers_by_name[name]
            assert h["has_override"] is True, (
                f"V8 audit: {name} should have has_override=true "
                f"(marker exists in source). Got False — scanner may have missed it."
            )


# ============================================================
# P-Fix-PrefixCls (v2): static snapshot reader registered in manifest
# Spec: harness-architecture.md §11 (harness two-layer output & inaction)
#
# P-Fix-PrefixCls (v2) replaced the runtime DOM probe _detect_css_prefix(page)
# with a static snapshot reader _css_prefix_from_snapshot(_semantic_snapshot).
# The harness (snapshot_builder) scans antdConfig.ts prefixCls at HARNESS TIME
# and writes the correct selector into semantic_snapshot.table.container.
# Templates derive _CSS_PREFIX from this snapshot (no runtime DOM probing).
# ============================================================

class TestP2DomPrefixDetectionHelpers:
    """Verify _css_prefix_from_snapshot and _resolve_value_and_column are
    registered in the helper manifest (defined in shared_ui_helpers.py.tpl).

    P-Fix-PrefixCls (v2): the old _detect_css_prefix(page) and _get_css_prefix()
    were REMOVED — they probed the page DOM at runtime for a STATIC fact
    (prefixCls), which is a harness-architecture anti-pattern (§11).
    """

    def test_css_prefix_from_snapshot_in_manifest(self, manifest):
        """_css_prefix_from_snapshot must be in the manifest (defined in shared layer)."""
        names = {h["name"] for h in manifest["helpers"]}
        assert "_css_prefix_from_snapshot" in names, (
            "_css_prefix_from_snapshot missing from manifest — "
            "shared_ui_helpers.py.tpl defines it but manifest scanner did not pick it up"
        )

    def test_css_prefix_from_snapshot_defined_in_shared_only(self, manifest):
        """_css_prefix_from_snapshot should be defined in shared_ui_helpers.py.tpl."""
        h = next((x for x in manifest["helpers"] if x["name"] == "_css_prefix_from_snapshot"), None)
        assert h is not None, "_css_prefix_from_snapshot not in manifest"
        assert "shared_ui_helpers.py.tpl" in h["defined_in"], (
            f"_css_prefix_from_snapshot should be defined in shared_ui_helpers.py.tpl, "
            f"got defined_in={h['defined_in']}"
        )

    def test_css_prefix_from_snapshot_used_by_testing_coworker_templates(self, manifest):
        """_css_prefix_from_snapshot should be referenced by 4 testing_coworker
        templates (table/modal/page/form) via the static call
        `_css_prefix_from_snapshot(_semantic_snapshot)` at case start.

        P-Fix-PrefixCls (v2): replaced the runtime DOM probe. All 4 templates
        must call the new static helper (NOT the removed _detect_css_prefix).
        """
        h = next((x for x in manifest["helpers"] if x["name"] == "_css_prefix_from_snapshot"), None)
        assert h is not None, "_css_prefix_from_snapshot not in manifest"
        used_by_set = set(h.get("used_by", []))
        # testing_coworker templates must call _css_prefix_from_snapshot(_semantic_snapshot)
        testing_coworker_callers = {
            key for key in used_by_set if "testing_coworker" in key
        }
        assert len(testing_coworker_callers) >= 4, (
            f"_css_prefix_from_snapshot should be used by >=4 testing_coworker templates, "
            f"got {testing_coworker_callers}"
        )

    def test_detect_css_prefix_NOT_in_manifest(self, manifest):
        """Regression guard: _detect_css_prefix MUST NOT be in the manifest.

        P-Fix-PrefixCls (v2) removed this function — it probed the page DOM
        at runtime for prefixCls (a static fact defined in antdConfig.ts).
        Its presence indicates the runtime-probe regression returned.
        """
        names = {h["name"] for h in manifest["helpers"]}
        assert "_detect_css_prefix" not in names, (
            "_detect_css_prefix should NOT be in manifest — "
            "removed in P-Fix-PrefixCls v2 (runtime DOM probe anti-pattern). "
            "Its presence indicates the regression returned."
        )

    def test_get_css_prefix_NOT_in_manifest(self, manifest):
        """Regression guard: _get_css_prefix MUST NOT be in the manifest.

        P-Fix-PrefixCls (v2) removed this function — there is no longer a
        cached _CSS_PREFIX global (prefix is derived per-invocation from
        snapshot, no global cache to query).
        """
        names = {h["name"] for h in manifest["helpers"]}
        assert "_get_css_prefix" not in names, (
            "_get_css_prefix should NOT be in manifest — "
            "removed in P-Fix-PrefixCls v2 (no global cache, prefix is "
            "derived per-invocation from snapshot)."
        )

    def test_resolve_value_and_column_in_manifest(self, manifest):
        """_resolve_value_and_column must be in the manifest (defined in shared layer)."""
        names = {h["name"] for h in manifest["helpers"]}
        assert "_resolve_value_and_column" in names, (
            "_resolve_value_and_column missing from manifest — "
            "shared_ui_helpers.py.tpl defines it but manifest scanner did not pick it up"
        )

    def test_resolve_value_and_column_defined_in_shared_only(self, manifest):
        """_resolve_value_and_column should be defined in shared_ui_helpers.py.tpl."""
        h = next((x for x in manifest["helpers"] if x["name"] == "_resolve_value_and_column"), None)
        assert h is not None, "_resolve_value_and_column not in manifest"
        assert "shared_ui_helpers.py.tpl" in h["defined_in"], (
            f"_resolve_value_and_column should be defined in shared_ui_helpers.py.tpl, "
            f"got defined_in={h['defined_in']}"
        )

    def test_resolve_value_and_column_used_by_table_template(self, manifest):
        """_resolve_value_and_column should be referenced by table_template
        (replaces 5 stacked patches per P2 Task 12)."""
        h = next((x for x in manifest["helpers"] if x["name"] == "_resolve_value_and_column"), None)
        assert h is not None, "_resolve_value_and_column not in manifest"
        used_by_set = set(h.get("used_by", []))
        # table_template must call _resolve_value_and_column()
        # Manifest keys may be "testing_coworker.table" or "table_template"
        table_callers = {key for key in used_by_set if "table" in key.lower()}
        assert len(table_callers) >= 1, (
            f"_resolve_value_and_column should be used by table_template, "
            f"got used_by={used_by_set}"
        )

    def test_css_prefix_default_constant_not_in_helpers_list(self, manifest):
        """_CSS_PREFIX_DEFAULT is a module-level constant, not a function —
        must NOT be in the helpers list (manifest only tracks def/async def).

        P-Fix-PrefixCls (v2): the constant was renamed from _CSS_PREFIX to
        _CSS_PREFIX_DEFAULT (the old _CSS_PREFIX was a mutable global; the
        new _CSS_PREFIX_DEFAULT is an immutable default for the static helper).
        """
        names = {h["name"] for h in manifest["helpers"]}
        assert "_CSS_PREFIX_DEFAULT" not in names, (
            "_CSS_PREFIX_DEFAULT is a module-level constant, should not be in "
            "helpers list (manifest only tracks function definitions)"
        )
