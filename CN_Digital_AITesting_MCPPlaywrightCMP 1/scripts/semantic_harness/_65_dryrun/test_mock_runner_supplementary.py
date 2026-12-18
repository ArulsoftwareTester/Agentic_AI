"""Unit tests for mock_runner supplementary element loading (P-Fix-F4).

Covers the 2026-09-02 run7 failure: ``_supplementary_elements_cache`` was
declared ``Optional[List] = None`` but used as a dict
(``.get(project)`` / ``[project] = ...``), so the FIRST call to
``_load_supplementary_elements`` raised AttributeError — supplementary
labels (nav menu / test_points / pagination) NEVER loaded, and cases
with runtime-probed labels ('configure', 'Deal List', '+ New Quote')
were wrongly dropped by dry-run with "click target 'X' not in
element_registry" (5 cases dropped).

Tests:
  1. First call does NOT raise (the None-cache regression).
  2. Labels load per project from notes/<project>/harness/test_points.json
     + nav_menu_inventory.json + pagination buttons.
  3. Project scoping: two projects get their OWN label sets.
  4. Dry-run click check accepts a test_points-only label
     ('+ New Quote') that is absent from element_registry.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._65_dryrun.test_mock_runner_supplementary -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import semantic_harness._65_dryrun.mock_runner as mr


def _make_project(root: Path, project: str, labels: list, nav: list) -> None:
    """Create notes/<project>/harness with test_points + nav inventory."""
    harness = root / "notes" / project / "harness"
    harness.mkdir(parents=True)
    (harness / "test_points.json").write_text(
        json.dumps({"test_points": [
            {"label": lbl, "type": "button"} for lbl in labels
        ]}),
        encoding="utf-8",
    )
    (harness / "nav_menu_inventory.json").write_text(
        json.dumps([{"label": lbl} for lbl in nav]),
        encoding="utf-8",
    )


class TestSupplementaryElements(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="f4_supp_")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _make_project(
            self.root, "f4_proj_a",
            labels=["Deal List", "+ New Quote", "configure"],
            nav=["Dashboard", "RFP Analyzer"],
        )
        _make_project(
            self.root, "f4_proj_b",
            labels=["Site List"],
            nav=["Home"],
        )
        # Reset the module-level cache between tests + restore after.
        self._orig_cache = dict(mr._supplementary_elements_cache)
        mr._supplementary_elements_cache = {}
        self.addCleanup(
            lambda: setattr(
                mr, "_supplementary_elements_cache", self._orig_cache,
            ),
        )
        # _load_supplementary_elements derives the notes dir from
        # Path(__file__).resolve().parents[3] — point __file__ inside the
        # fixture root so it resolves notes/<project>/harness there.
        self._fake_file = str(
            self.root / "scripts" / "semantic_harness" / "_65_dryrun"
            / "mock_runner.py",
        )
        (self.root / "scripts" / "semantic_harness" / "_65_dryrun").mkdir(
            parents=True, exist_ok=True,
        )
        Path(self._fake_file).write_text("# fixture stub\n", encoding="utf-8")

    def _load_for(self, project: str):
        with patch.object(
            mr, "_resolve_current_project", lambda: project,
        ), patch.object(mr, "__file__", self._fake_file):
            return mr._load_supplementary_elements()

    def test_first_call_does_not_raise(self):
        # The None-cache regression: previously raised AttributeError on
        # the very first call (cache declared Optional[List]=None but
        # used as a dict).
        elements = self._load_for("f4_proj_a")
        self.assertIsInstance(elements, list)
        self.assertGreater(len(elements), 0)

    def test_labels_loaded_from_test_points_and_nav(self):
        elements = self._load_for("f4_proj_a")
        labels = {e["label"] for e in elements}
        # From test_points.json
        self.assertIn("Deal List", labels)
        self.assertIn("+ New Quote", labels)
        self.assertIn("configure", labels)
        # From nav_menu_inventory.json
        self.assertIn("Dashboard", labels)
        self.assertIn("RFP Analyzer", labels)
        # Pagination buttons (universal)
        self.assertIn("Next", labels)

    def test_project_scoping(self):
        a = {e["label"] for e in self._load_for("f4_proj_a")}
        b = {e["label"] for e in self._load_for("f4_proj_b")}
        self.assertIn("+ New Quote", a)
        self.assertNotIn("+ New Quote", b)
        self.assertIn("Site List", b)
        self.assertNotIn("Site List", a)

    def test_click_check_accepts_test_point_label(self):
        # End-to-end: '+ New Quote' exists ONLY in test_points.json (the
        # element_registry passed to run_case is empty) — the dry-run
        # click check must pass via the supplementary element set.
        mr._supplementary_elements_cache = {}  # ensure fresh load
        with patch.object(
            mr, "_resolve_current_project", lambda: "f4_proj_a",
        ), patch.object(mr, "__file__", self._fake_file):
            result = mr.run_case(
                {
                    "case_id": "F4-1",
                    "case_name": "F4 click + New Quote",
                    "start_url": "?view=quotes",
                    "page_name": "QuotesPage",
                    "steps": [
                        {
                            "step_no": 1,
                            "action": "Click '+ New Quote' button",
                            "intent": "click",
                        },
                    ],
                },
                element_registry=[],
                project="f4_proj_a",
            )
        self.assertTrue(
            result.passed,
            f"click check failed at step {result.failed_step}: "
            f"{result.root_cause}",
        )


if __name__ == "__main__":
    unittest.main()
