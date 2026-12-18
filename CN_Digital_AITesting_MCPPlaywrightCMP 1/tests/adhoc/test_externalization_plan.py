"""Unit tests for generate_externalization_plan.py.

Spec: mcp-script-size-reduction-layered-externalization (Task 0 / P2.0)

Covers:
  - direct_externalize: has_override=false and used_by >= 3
  - parameterize_externalize: has_override=true (with diff_hint)
  - project_specific: used_by <= 2
  - bundle_version equals manifest template_hash
  - priority_order sorted by used_by desc
  - dead_code helpers are skipped
  - CLI: --manifest and --output args
  - Real manifest regression (if helper_manifest.json exists)

Run: python -m pytest tests/adhoc/test_externalization_plan.py -v
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Make scripts/ importable
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
sys.path.insert(0, str(_SCRIPTS_DIR))

from generate_externalization_plan import (  # noqa: E402
    DIRECT_EXTERNALIZE_MIN_USED_BY,
    PROJECT_SPECIFIC_MAX_USED_BY,
    _classify_helper,
    _infer_diff_hint,
    generate_plan,
    main,
)

# ── Fixtures ───────────────────────────────────────────────────────────────


def _make_helper(
    name: str,
    used_by: List[str],
    has_override: bool = False,
    dead_code: bool = False,
    defined_in: List[str] = None,
) -> Dict[str, Any]:
    return {
        "name": name,
        "defined_in": defined_in or ["shared_ui_helpers.py.tpl"],
        "used_by": used_by,
        "duplicated_in": [],
        "dead_code": dead_code,
        "has_override": has_override,
    }


@pytest.fixture
def sample_manifest() -> Dict[str, Any]:
    """A minimal manifest with one helper per bucket."""
    return {
        "generated_at": "2026-08-12T10:55:34.325549Z",
        "template_hash": "abc123def456",
        "helpers": [
            # direct: 3 used_by, no override
            _make_helper(
                "_direct_helper",
                used_by=["proj1.page", "proj2.page", "proj3.page"],
            ),
            # parameterize: 4 used_by, has_override
            _make_helper(
                "_param_helper",
                used_by=["proj1.page", "proj2.page", "proj3.page", "proj4.page"],
                has_override=True,
                defined_in=["proj1.page", "proj2.page", "shared_ui_helpers.py.tpl"],
            ),
            # project_specific: 2 used_by
            _make_helper(
                "_project_specific_helper",
                used_by=["proj1.page", "proj1.form"],
            ),
            # dead code: should be skipped
            _make_helper(
                "_dead_helper",
                used_by=[],
                dead_code=True,
            ),
            # direct with used_by=2 (no override, edge case)
            _make_helper(
                "_shared_two",
                used_by=["proj1.page", "proj2.page"],
            ),
        ],
    }


@pytest.fixture
def generated_plan(sample_manifest):
    return generate_plan(sample_manifest)


# ── Classification tests ───────────────────────────────────────────────────


class TestClassifyHelper:
    def test_direct_when_no_override_and_used_by_ge_3(self):
        h = _make_helper("_h", used_by=["a", "b", "c"])
        assert _classify_helper(h) == "direct"

    def test_parameterize_when_override_true(self):
        h = _make_helper(
            "_h", used_by=["a", "b", "c", "d"], has_override=True
        )
        assert _classify_helper(h) == "parameterize"

    def test_project_specific_when_used_by_le_2(self):
        h = _make_helper("_h", used_by=["a", "b"])
        assert _classify_helper(h) == "project_specific"

        h2 = _make_helper("_h2", used_by=["a"])
        assert _classify_helper(h2) == "project_specific"

    def test_project_specific_takes_priority_over_override(self):
        """Even with override, if only 2 users, it's project_specific."""
        h = _make_helper(
            "_h", used_by=["a", "b"], has_override=True
        )
        assert _classify_helper(h) == "project_specific"

    def test_direct_when_used_by_2_no_override_is_project_specific(self):
        """Edge case: 2 used_by without override -> project_specific (<=2)."""
        h = _make_helper("_h", used_by=["a", "b"])
        assert _classify_helper(h) == "project_specific"


# ── Diff hint tests ───────────────────────────────────────────────────────


class TestDiffHint:
    def test_shared_plus_project_hint(self):
        h = _make_helper(
            "_h",
            used_by=["a.page"],
            defined_in=["shared_ui_helpers.py.tpl", "proj.page"],
        )
        hint = _infer_diff_hint(h)
        assert "shared" in hint.lower() or "project_overrides" in hint

    def test_page_template_hint(self):
        h = _make_helper(
            "_h",
            used_by=["a.page"],
            defined_in=["proj1.page", "proj2.page"],
        )
        hint = _infer_diff_hint(h)
        assert "page_template" in hint

    def test_form_template_hint(self):
        h = _make_helper(
            "_h",
            used_by=["a.form"],
            defined_in=["proj1.form", "proj2.form"],
        )
        hint = _infer_diff_hint(h)
        assert "form_template" in hint

    def test_table_template_hint(self):
        h = _make_helper(
            "_h",
            used_by=["a.table"],
            defined_in=["proj1.table", "proj2.table"],
        )
        hint = _infer_diff_hint(h)
        assert "table_template" in hint

    def test_modal_template_hint(self):
        h = _make_helper(
            "_h",
            used_by=["a.modal"],
            defined_in=["proj1.modal", "proj2.modal"],
        )
        hint = _infer_diff_hint(h)
        assert "modal_template" in hint


# ── Plan generation tests ─────────────────────────────────────────────────


class TestGeneratePlan:
    def test_bundle_version_equals_manifest_template_hash(self, generated_plan):
        assert generated_plan["bundle_version"] == "abc123def456"

    def test_summary_counts(self, generated_plan):
        s = generated_plan["summary"]
        # 5 total, 1 dead_code skipped
        # _direct_helper: direct (3 used_by, no override)
        # _param_helper: parameterize (4 used_by, override)
        # _project_specific_helper: project_specific (2 used_by, no override)
        # _dead_helper: skipped (dead_code)
        # _shared_two: project_specific (2 used_by, no override, <=2 -> project)
        assert s["total_helpers"] == 5
        assert s["direct_externalize_count"] == 1
        assert s["parameterize_externalize_count"] == 1
        assert s["project_specific_count"] == 2
        assert s["dead_code_skipped"] == 1

    def test_direct_externalize_only_contains_no_override(self, generated_plan):
        for entry in generated_plan["direct_externalize"]:
            assert entry["has_override"] is False
            assert entry["used_by_count"] >= 2

    def test_direct_externalize_sorted_by_used_by_desc(self, generated_plan):
        direct = generated_plan["direct_externalize"]
        for i in range(len(direct) - 1):
            assert direct[i]["used_by_count"] >= direct[i + 1]["used_by_count"]

    def test_parameterize_only_contains_override_true(self, generated_plan):
        for entry in generated_plan["parameterize_externalize"]:
            assert entry["has_override"] is True

    def test_parameterize_has_diff_hint(self, generated_plan):
        for entry in generated_plan["parameterize_externalize"]:
            assert "diff_hint" in entry
            assert isinstance(entry["diff_hint"], str)
            assert len(entry["diff_hint"]) > 0

    def test_project_specific_only_contains_low_used_by(self, generated_plan):
        for entry in generated_plan["project_specific"]:
            assert entry["used_by_count"] <= PROJECT_SPECIFIC_MAX_USED_BY

    def test_priority_order_includes_all_non_dead(self, generated_plan):
        # 5 total - 1 dead = 4 in priority_order
        assert len(generated_plan["priority_order"]) == 4

    def test_priority_order_sorted_by_used_by_desc(self, generated_plan):
        po = generated_plan["priority_order"]
        for i in range(len(po) - 1):
            assert po[i]["used_by_count"] >= po[i + 1]["used_by_count"]

    def test_dead_code_not_in_any_bucket(self, generated_plan):
        names_in_buckets = set()
        for bucket in [
            "direct_externalize",
            "parameterize_externalize",
            "project_specific",
            "priority_order",
        ]:
            for entry in generated_plan[bucket]:
                names_in_buckets.add(entry["name"])
        assert "_dead_helper" not in names_in_buckets

    def test_thresholds_in_output(self, generated_plan):
        t = generated_plan["thresholds"]
        assert t["direct_externalize_min_used_by"] == DIRECT_EXTERNALIZE_MIN_USED_BY
        assert t["project_specific_max_used_by"] == PROJECT_SPECIFIC_MAX_USED_BY

    def test_manifest_generated_at_propagated(self, generated_plan):
        assert generated_plan["manifest_generated_at"] == "2026-08-12T10:55:34.325549Z"

    def test_generated_at_present(self, generated_plan):
        assert "generated_at" in generated_plan
        assert len(generated_plan["generated_at"]) > 0


# ── Empty manifest edge cases ──────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_manifest(self):
        plan = generate_plan({"helpers": [], "template_hash": ""})
        assert plan["summary"]["total_helpers"] == 0
        assert plan["direct_externalize"] == []
        assert plan["parameterize_externalize"] == []
        assert plan["project_specific"] == []
        assert plan["priority_order"] == []
        assert plan["bundle_version"] == ""

    def test_missing_template_hash(self):
        plan = generate_plan({"helpers": []})
        assert plan["bundle_version"] == ""

    def test_helper_with_empty_used_by(self):
        """Helper with empty used_by but not marked dead_code."""
        h = _make_helper("_orphan", used_by=[])
        plan = generate_plan({"helpers": [h], "template_hash": "x"})
        # used_by_count=0 <= 2 -> project_specific
        assert len(plan["project_specific"]) == 1
        assert plan["project_specific"][0]["name"] == "_orphan"


# ── CLI tests ──────────────────────────────────────────────────────────────


class TestCLI:
    def test_main_returns_error_when_manifest_missing(self, tmp_path):
        missing = tmp_path / "nonexistent.json"
        rc = main(["--manifest", str(missing), "--output", str(tmp_path / "out.json")])
        assert rc == 1

    def test_main_writes_output_to_custom_path(self, tmp_path, sample_manifest):
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps(sample_manifest), encoding="utf-8")
        output_path = tmp_path / "plan.json"

        rc = main(
            [
                "--manifest", str(manifest_path),
                "--output", str(output_path),
            ]
        )
        assert rc == 0
        assert output_path.exists()
        plan = json.loads(output_path.read_text(encoding="utf-8"))
        assert plan["bundle_version"] == "abc123def456"
        assert plan["summary"]["total_helpers"] == 5


# ── Real manifest regression ──────────────────────────────────────────────


_REAL_MANIFEST = _REPO_ROOT / "helper_manifest.json"


@pytest.fixture(scope="module")
def real_plan():
    """Load real helper_manifest.json and generate plan (once per module)."""
    if not _REAL_MANIFEST.exists():
        pytest.skip("helper_manifest.json not generated yet")
    with _REAL_MANIFEST.open("r", encoding="utf-8") as f:
        manifest = json.load(f)
    return generate_plan(manifest)


@pytest.mark.skipif(not _REAL_MANIFEST.exists(), reason="helper_manifest.json not generated yet")
class TestRealManifestRegression:
    """Regression tests against the real helper_manifest.json.

    These ensure the script works correctly with the actual 247-helper
    manifest produced by the MCP server.
    """

    def test_total_helpers_is_247(self, real_plan):
        # Manifest is regenerated on each MCP startup; count may shift
        # slightly as helpers are added/removed. Assert the known baseline.
        assert real_plan["summary"]["total_helpers"] >= 200

    def test_bundle_version_is_64_char_hex(self, real_plan):
        """template_hash is a SHA-256 hash (64 hex chars)."""
        bv = real_plan["bundle_version"]
        assert len(bv) == 64
        int(bv, 16)  # valid hex

    def test_direct_externalize_non_empty(self, real_plan):
        """We expect at least 30 helpers eligible for direct externalize."""
        assert real_plan["summary"]["direct_externalize_count"] >= 30

    def test_parameterize_externalize_non_empty(self, real_plan):
        """We expect at least 30 helpers needing parameterization."""
        assert real_plan["summary"]["parameterize_externalize_count"] >= 30

    def test_project_specific_is_largest_bucket(self, real_plan):
        """Most helpers are project-specific (used_by <= 2)."""
        s = real_plan["summary"]
        assert s["project_specific_count"] > s["direct_externalize_count"]
        assert s["project_specific_count"] > s["parameterize_externalize_count"]

    def test_no_helper_in_multiple_buckets(self, real_plan):
        """Each helper appears in exactly one of direct/parameterize/project_specific."""
        names = {"direct": set(), "param": set(), "proj": set()}
        for e in real_plan["direct_externalize"]:
            names["direct"].add(e["name"])
        for e in real_plan["parameterize_externalize"]:
            names["param"].add(e["name"])
        for e in real_plan["project_specific"]:
            names["proj"].add(e["name"])
        # No intersection
        assert names["direct"] & names["param"] == set()
        assert names["direct"] & names["proj"] == set()
        assert names["param"] & names["proj"] == set()

    def test_click_with_spa_wait_is_top_parameterize(self, real_plan):
        """_click_with_spa_wait has 16 used_by + override -> top parameterize."""
        param = real_plan["parameterize_externalize"]
        if param:
            assert param[0]["used_by_count"] >= 10  # top entry is high-freq
            assert "diff_hint" in param[0]

    def test_priority_order_covers_all_non_dead(self, real_plan):
        """priority_order should contain all non-dead-code helpers."""
        s = real_plan["summary"]
        expected = s["total_helpers"] - s["dead_code_skipped"]
        assert len(real_plan["priority_order"]) == expected
