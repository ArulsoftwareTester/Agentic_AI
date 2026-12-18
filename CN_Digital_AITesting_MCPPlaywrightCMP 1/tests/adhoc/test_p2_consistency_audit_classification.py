"""Unit tests for P2 consistency audit classification logic.

Verifies that the 31 former "generated-not-consumed" artifacts are correctly
reclassified per the "执行过程不一定先执行 harness" independence principle:

  - 6 audit-strategy → 5 aligned-via-alternate (runtime has independent source)
                     + 1 removed (locator_assignments.json — file doesn't exist)
  - 25 defer-strategy → 25 harness-internal (intermediate products)
  - True gaps (generated_not_consumed) = 0

Also verifies:
  - Schema drift detection uses export_json_schema() (not model_json_schema())
  - Overall status is "ok" when true gaps = 0
  - runtime_source field is populated for aligned-via-alternate entries
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure the scripts directory is on the path
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))


from semantic_harness._90_pipeline.pipeline_run_report import (
    CONSISTENCY_AUDIT_ARTIFACTS,
    PipelineRunReport,
)


# ── Artifact registry structure tests ───────────────────────────────────────


class TestArtifactRegistryStructure:
    """Verify the CONSISTENCY_AUDIT_ARTIFACTS list is well-formed."""

    def test_total_artifact_count_is_37(self):
        """After removing locator_assignments.json, total should be 37."""
        assert len(CONSISTENCY_AUDIT_ARTIFACTS) == 37

    def test_no_old_strategy_fields_remain(self):
        """Old 'strategy' field (audit/defer) should be removed from all entries."""
        for a in CONSISTENCY_AUDIT_ARTIFACTS:
            assert "strategy" not in a, f"{a['name']} still has 'strategy' field"

    def test_all_entries_have_required_fields(self):
        """Each entry must have name, stage, consumer, status."""
        for a in CONSISTENCY_AUDIT_ARTIFACTS:
            assert "name" in a, f"Missing 'name' in entry"
            assert "stage" in a, f"Missing 'stage' in {a.get('name', '?')}"
            assert "consumer" in a, f"Missing 'consumer' in {a.get('name', '?')}"
            assert "status" in a, f"Missing 'status' in {a.get('name', '?')}"

    def test_status_values_are_valid(self):
        """All status values must be from the allowed set."""
        valid = {
            "aligned",
            "partial",
            "aligned-via-alternate",
            "harness-internal",
            "generated-not-consumed",
            "consumed-not-generated",
        }
        for a in CONSISTENCY_AUDIT_ARTIFACTS:
            assert a["status"] in valid, (
                f"{a['name']} has invalid status '{a['status']}'. "
                f"Valid: {valid}"
            )

    def test_locator_assignments_removed(self):
        """locator_assignments.json was removed (file doesn't exist)."""
        names = [a["name"] for a in CONSISTENCY_AUDIT_ARTIFACTS]
        assert "locator_assignments.json" not in names


# ── Classification count tests ──────────────────────────────────────────────


class TestClassificationCounts:
    """Verify the reclassification counts match expectations."""

    def test_aligned_count_is_4(self):
        aligned = [a for a in CONSISTENCY_AUDIT_ARTIFACTS if a["status"] == "aligned"]
        assert len(aligned) == 4

    def test_partial_count_is_3(self):
        partial = [a for a in CONSISTENCY_AUDIT_ARTIFACTS if a["status"] == "partial"]
        assert len(partial) == 3

    def test_aligned_via_alternate_count_is_5(self):
        """The 6 former audit-strategy artifacts became 5 (1 removed)."""
        alt = [
            a for a in CONSISTENCY_AUDIT_ARTIFACTS
            if a["status"] == "aligned-via-alternate"
        ]
        assert len(alt) == 5

    def test_harness_internal_count_is_25(self):
        """The 25 former defer-strategy artifacts became harness-internal."""
        internal = [
            a for a in CONSISTENCY_AUDIT_ARTIFACTS
            if a["status"] == "harness-internal"
        ]
        assert len(internal) == 25

    def test_true_gaps_count_is_0(self):
        """No artifact should be 'generated-not-consumed' (true gap)."""
        gaps = [
            a for a in CONSISTENCY_AUDIT_ARTIFACTS
            if a["status"] == "generated-not-consumed"
        ]
        assert len(gaps) == 0, f"True gaps found: {[g['name'] for g in gaps]}"

    def test_consumed_not_generated_is_0(self):
        cng = [
            a for a in CONSISTENCY_AUDIT_ARTIFACTS
            if a["status"] == "consumed-not-generated"
        ]
        assert len(cng) == 0


# ── Aligned-via-alternate entries have runtime_source ──────────────────────


class TestAlignedViaAlternateHasRuntimeSource:
    """Each aligned-via-alternate entry must document runtime's independent source."""

    EXPECTED_ALT_NAMES = {
        "element_registry.json",
        "operation_registry.json",
        "business_rules.json",
        "constraint_registry.json",
        "template_extensions/manifest.json",
    }

    def test_all_5_expected_names_present(self):
        alt_names = {
            a["name"]
            for a in CONSISTENCY_AUDIT_ARTIFACTS
            if a["status"] == "aligned-via-alternate"
        }
        assert alt_names == self.EXPECTED_ALT_NAMES

    def test_each_has_runtime_source_field(self):
        for a in CONSISTENCY_AUDIT_ARTIFACTS:
            if a["status"] == "aligned-via-alternate":
                assert "runtime_source" in a, (
                    f"{a['name']} (aligned-via-alternate) missing 'runtime_source'"
                )
                assert a["runtime_source"], (
                    f"{a['name']} has empty 'runtime_source'"
                )

    def test_runtime_source_mentions_independent(self):
        """runtime_source should mention 'independent' or reference runtime's source."""
        for a in CONSISTENCY_AUDIT_ARTIFACTS:
            if a["status"] == "aligned-via-alternate":
                src = a.get("runtime_source", "").lower()
                # Must reference a concrete runtime source (not just "not consumed")
                assert any(kw in src for kw in [
                    "config_loader", "semantic_snapshot", "intent_hint",
                    "template", "verify_runtime", "stepvalidator", "executor",
                ]), (
                    f"{a['name']} runtime_source doesn't reference concrete "
                    f"runtime source: {a.get('runtime_source', '')}"
                )


# ── Audit execution tests ───────────────────────────────────────────────────


class TestAuditExecution:
    """Verify record_consistency_audit produces correct summary."""

    def test_audit_summary_counts(self, tmp_path):
        """Run the audit and verify summary counts."""
        # Create a minimal notes dir structure
        notes_dir = tmp_path / "notes" / "test_proj" / "harness"
        notes_dir.mkdir(parents=True)

        report = PipelineRunReport.instance()
        report.reset()
        report.record_consistency_audit("test_proj", str(notes_dir))

        audit = report._consistency_audit
        s = audit["summary"]

        assert s["aligned"] == 4
        assert s["partial"] == 3
        assert s["aligned_via_alternate"] == 5
        assert s["harness_internal"] == 25
        assert s["generated_not_consumed"] == 0
        assert s["consumed_not_generated"] == 0
        assert s["total"] == 37

    def test_overall_status_is_ok_when_no_gaps(self, tmp_path):
        """Overall status should be 'ok' when true gaps = 0."""
        notes_dir = tmp_path / "notes" / "test_proj" / "harness"
        notes_dir.mkdir(parents=True)

        report = PipelineRunReport.instance()
        report.reset()
        report.record_consistency_audit("test_proj", str(notes_dir))

        assert report._consistency_audit["overall_status"] == "ok"

    def test_artifacts_have_runtime_source_field(self, tmp_path):
        """Artifacts with status 'aligned-via-alternate' should have runtime_source."""
        notes_dir = tmp_path / "notes" / "test_proj" / "harness"
        notes_dir.mkdir(parents=True)

        report = PipelineRunReport.instance()
        report.reset()
        report.record_consistency_audit("test_proj", str(notes_dir))

        artifacts = report._consistency_audit["artifacts"]
        alt_artifacts = [a for a in artifacts if a["status"] == "aligned-via-alternate"]
        assert len(alt_artifacts) == 5
        for a in alt_artifacts:
            assert "runtime_source" in a
            assert a["runtime_source"]


# ── Schema drift detection tests ────────────────────────────────────────────


class TestSchemaDriftDetection:
    """Verify schema drift uses export_json_schema() not model_json_schema()."""

    def test_schema_drift_is_low_after_regeneration(self):
        """After running generate_schema_artifacts.py, drift should be 'low'.

        This test validates that the drift detection correctly compares
        export_json_schema() output against the file (both should match
        after regeneration).
        """
        report = PipelineRunReport.instance()
        report.reset()
        # Use the real repo root
        report.record_consistency_audit("testing_coworker", str(_REPO_ROOT / "notes" / "testing_coworker" / "harness"))

        drift = report._consistency_audit["schema_alignment"]["drift_risk"]
        # After regeneration, drift should be low
        assert drift == "low", (
            f"Schema drift should be 'low' after regeneration, got '{drift}'. "
            f"Run: python scripts/generate_schema_artifacts.py"
        )

    def test_drift_detection_uses_export_json_schema(self, tmp_path):
        """Verify the drift detection imports export_json_schema (not model_json_schema).

        The source may mention model_json_schema in comments/docstrings (explaining
        WHY we don't use it), but the actual import should be export_json_schema.
        """
        source_file = _REPO_ROOT / "scripts" / "semantic_harness" / "_90_pipeline" / "pipeline_run_report.py"
        source = source_file.read_text(encoding="utf-8")

        # Must import and call export_json_schema
        assert "from intent_models import export_json_schema" in source, (
            "Drift detection should import export_json_schema from intent_models"
        )
        assert "export_json_schema()" in source, (
            "Drift detection should call export_json_schema()"
        )

        # Must NOT have an active call to model_json_schema (in code, not comments)
        # Check for the import line — it should import export_json_schema, not IntentHint
        # (IntentHint.model_json_schema was the old approach)
        lines = source.split("\n")
        import_lines = [
            l.strip() for l in lines
            if l.strip().startswith("from intent_models import")
        ]
        for il in import_lines:
            assert "export_json_schema" in il, (
                f"intent_models import should be export_json_schema, got: {il}"
            )
            assert "IntentHint" not in il or "export_json_schema" in il, (
                f"Should not import IntentHint for drift detection (use export_json_schema), got: {il}"
            )


# ── Text summary tests ─────────────────────────────────────────────────────


class TestTextSummary:
    """Verify the [6] section of the text summary reflects new classification."""

    def test_summary_contains_independence_principle(self, tmp_path):
        """Section 6 should mention the independence principle."""
        notes_dir = tmp_path / "notes" / "test_proj" / "harness"
        notes_dir.mkdir(parents=True)

        report = PipelineRunReport.instance()
        report.reset()
        report.project = "test_proj"
        report.start_time = "2026-01-01 00:00:00"
        report.record_consistency_audit("test_proj", str(notes_dir))

        # Build the summary text
        from datetime import datetime
        summary = report._build_summary_text(datetime.now())

        # Should mention independence principle
        assert "INDEPENDENTLY" in summary.upper() or "independently" in summary
        # Should show the new categories
        assert "Aligned-via-alternate" in summary or "aligned-via-alternate" in summary.lower()
        assert "Harness-internal" in summary or "harness-internal" in summary.lower()
        assert "True gaps" in summary or "true gap" in summary.lower()

    def test_summary_shows_zero_true_gaps(self, tmp_path):
        """Section 6 should show 0 true gaps."""
        notes_dir = tmp_path / "notes" / "test_proj" / "harness"
        notes_dir.mkdir(parents=True)

        report = PipelineRunReport.instance()
        report.reset()
        report.project = "test_proj"
        report.start_time = "2026-01-01 00:00:00"
        report.record_consistency_audit("test_proj", str(notes_dir))

        from datetime import datetime
        summary = report._build_summary_text(datetime.now())

        # Find the True gaps line
        assert "True gaps" in summary
        # Should show 0 for true gaps
        lines = summary.split("\n")
        gap_line = [l for l in lines if "True gaps" in l]
        assert len(gap_line) == 1
        assert "0" in gap_line[0], f"Expected 0 true gaps, got: {gap_line[0]}"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
