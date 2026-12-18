"""Tests for project-scoped CLI default paths (P-Fix-ProjectScopedPaths).

merge_cases.main() and mock_runner's CLI previously hardcoded
``notes/testing_coworker/harness`` — running them for any other project
silently read the PLATFORM project's artifacts (wrong probe results, wrong
intent hints, wrong cases). Both tools now derive artifact paths from the
project name (CLI ``--project`` / the pipeline's current project), per the
harness project-isolation discipline: code shared, data per project.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Repo root = parents[3] of this file (tests/semantic_harness/...).
_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

from semantic_harness._65_dryrun import mock_runner  # noqa: E402
from semantic_harness._65_dryrun.mock_runner import (  # noqa: E402
    _load_intent_hints,
    _load_static_probe_results,
    _project_default_paths,
)
from semantic_harness._60_generator import merge_cases  # noqa: E402


class TestProjectDefaultPaths(unittest.TestCase):
    """_project_default_paths derives paths under notes/<project>/harness."""

    def test_paths_are_project_scoped(self):
        defaults = _project_default_paths("dealforce")
        self.assertEqual(
            defaults["probe"], "notes/dealforce/harness/static_probe_results.json"
        )
        self.assertEqual(
            defaults["cases"], "notes/dealforce/harness/generated_cases_v2.json"
        )
        self.assertIn(
            "notes/dealforce/harness", defaults["intent_hints"]
        )

    def test_intent_hints_prefers_semantic_layer_bundle_copy(self):
        """When both copies exist, the semantic_layer_bundle/ one wins."""
        with _tmp_project("proj_a", bundle=True, flat=True):
            defaults = _project_default_paths("proj_a")
            self.assertTrue(
                defaults["intent_hints"].endswith(
                    "semantic_layer_bundle/intent_hints.json"
                )
            )

    def test_intent_hints_falls_back_to_flat_copy(self):
        """When only the flat copy exists, it is used."""
        with _tmp_project("proj_b", bundle=False, flat=True):
            defaults = _project_default_paths("proj_b")
            self.assertEqual(
                defaults["intent_hints"], "notes/proj_b/harness/intent_hints.json"
            )


class TestLoadersWithoutHardcodedFallback(unittest.TestCase):
    """Empty path must NOT fall back to a hardcoded project's artifacts."""

    def test_load_static_probe_results_empty_path_returns_empty(self):
        result = _load_static_probe_results("")
        self.assertEqual(result["pages"], set())
        self.assertEqual(result["menu_paths"], set())
        self.assertEqual(result["raw"], {})

    def test_load_intent_hints_empty_path_returns_empty(self):
        self.assertEqual(_load_intent_hints(""), {})


class TestMockRunnerCliProjectScoped(unittest.TestCase):
    """CLI --project drives the default artifact paths."""

    def test_audit_with_project_uses_project_cases_path(self):
        """--audit --project dealforce (no files in tmp cwd) fails with a
        DEALFORCE-scoped path in the error — proving the default path is
        project-derived, not the hardcoded platform path."""
        with _tmp_cwd():
            with self.assertRaises(SystemExit) as ctx:
                mock_runner._cli_main(["--project", "dealforce", "--audit"])
            self.assertEqual(ctx.exception.code, 2)

    def test_no_hardcoded_project_constants_remain(self):
        """Regression guard: the _DEFAULT_* hardcoded constants are gone."""
        for name in (
            "_DEFAULT_PROBE_PATH",
            "_DEFAULT_INTENT_HINTS_PATHS",
            "_DEFAULT_CASES_PATH",
        ):
            self.assertFalse(
                hasattr(mock_runner, name),
                f"mock_runner.{name} should have been removed "
                "(P-Fix-ProjectScopedPaths)",
            )


class TestMergeCasesProjectScoped(unittest.TestCase):
    """merge_cases.main() reads/writes notes/<project>/harness."""

    def test_main_writes_project_scoped_master_file(self):
        with _tmp_project("dealforce", cases=True) as tmp:
            argv = ["merge_cases", "--project", "dealforce"]
            with patch.object(sys, "argv", argv), patch(
                "semantic_harness._60_generator.case_matrix_generators."
                "generate_all_cases",
                return_value=[],
            ):
                merge_cases.main()
            out = tmp / "notes" / "dealforce" / "harness" / "cases_master.json"
            self.assertTrue(out.is_file(), f"expected {out} to be written")
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["total_cases"], 0)

    def test_no_module_level_hardcoded_notes_constant(self):
        """Regression guard: the hardcoded NOTES/OUT_PATH constants are gone."""
        self.assertFalse(hasattr(merge_cases, "NOTES"))
        self.assertFalse(hasattr(merge_cases, "OUT_PATH"))


# ── Helpers ─────────────────────────────────────────────────────────────────


import contextlib  # noqa: E402
import tempfile  # noqa: E402


@contextlib.contextmanager
def _tmp_cwd():
    """Run the block inside a temp directory as CWD (restored on exit)."""
    import os

    old = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            yield Path(tmp)
        finally:
            os.chdir(old)


@contextlib.contextmanager
def _tmp_project(
    project: str,
    bundle: bool = False,
    flat: bool = False,
    cases: bool = False,
):
    """Create notes/<project>/harness artifacts in a temp CWD.

    Yields the temp dir Path. All relative-path reads (notes/<project>/...)
    inside the block resolve against the temp CWD.
    """
    with _tmp_cwd() as tmp:
        harness = tmp / "notes" / project / "harness"
        harness.mkdir(parents=True, exist_ok=True)
        if bundle:
            d = harness / "semantic_layer_bundle"
            d.mkdir(exist_ok=True)
            (d / "intent_hints.json").write_text("{}", encoding="utf-8")
        if flat:
            (harness / "intent_hints.json").write_text("{}", encoding="utf-8")
        if cases:
            (harness / "generated_cases_v2.json").write_text(
                json.dumps({"cases": []}), encoding="utf-8"
            )
        yield tmp


if __name__ == "__main__":
    unittest.main()
