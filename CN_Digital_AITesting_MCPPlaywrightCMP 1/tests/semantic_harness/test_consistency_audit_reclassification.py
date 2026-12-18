"""Unit tests for consistency audit artifact reclassification.

Validates that the 3 artifacts previously labeled "partial" are now
correctly classified as "aligned" (2) or "harness-internal" (1), and
that each carries a `rationale` field explaining the reclassification
criterion.

Reclassification criterion (per user mandate 2026-08-09):
    "判断 partial 的标准应该是生成逻辑是不是一致，如果一致就不能算 partial"
    ("If generation logic is consistent, it should NOT be classified as
    partial"). The 3 artifacts all share the same schema (intent_models.py
    IntentHint) and the same generation conventions (Standardize prompt).
    Apparent "field under-consumption" is actually correct division of
    labor (harness static fields + runtime dynamic context fields).

Without these tests, future commits could revert the status back to
"partial" based on field-consumption metrics, missing the user-mandated
"generation-logic consistency" criterion.

Covers:
  1. The 3 specific artifacts have correct new status (not partial)
  2. Each reclassified artifact carries a rationale
  3. The rationale mentions the key consistency argument (shared schema
     / division of labor / harness-internal)
  4. No artifact is left as "partial" (the user criterion)
  5. rationale is surfaced in the audit entry output
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pytest

from semantic_harness._90_pipeline.pipeline_run_report import (
    CONSISTENCY_AUDIT_ARTIFACTS,
    PipelineRunReport,
)


class TestReclassifiedArtifactsStatus:
    """Test that the 3 formerly-partial artifacts have correct new status."""

    def _find_artifact(self, name: str) -> Dict[str, str]:
        for a in CONSISTENCY_AUDIT_ARTIFACTS:
            if a["name"] == name:
                return a
        pytest.fail(f"Artifact not found in CONSISTENCY_AUDIT_ARTIFACTS: {name}")

    def test_intent_hints_json_is_aligned_not_partial(self):
        """intent_hints.json should be 'aligned' (shared schema + division of labor).

        Bug context: was 'partial' based on field-under-consumption. Per user
        mandate: generation logic is consistent (same intent_models.py schema)
        → should not be partial. The wait_navigation/value/expected/assertion
        fields not emitted by harness are RUNTIME-CONTEXT fields (LLM-only
        knows them), not harness-inconsistency.
        """
        a = self._find_artifact("intent_hints.json")
        assert a["status"] == "aligned", (
            f"intent_hints.json should be 'aligned' (shared schema + division "
            f"of labor), got '{a['status']}'"
        )

    def test_generated_cases_v2_json_is_aligned_not_partial(self):
        """generated_cases_v2.json should be 'aligned' (core exec fields consumed).

        Bug context: was 'partial' because scenario_id/covers_rules are not
        written to TestCaseEntity. But these are coverage-tracking metadata
        for harness validation stage, NOT runtime execution fields. Runtime
        only needs case_name/steps/module/page_name — all consumed.
        """
        a = self._find_artifact("generated_cases_v2.json")
        assert a["status"] == "aligned", (
            f"generated_cases_v2.json should be 'aligned' (core exec fields "
            f"consumed; scenario metadata is harness-internal), got '{a['status']}'"
        )

    def test_pre_sediment_report_json_is_harness_internal_not_partial(self):
        """pre_sediment_report.json should be 'harness-internal' (audit trail).

        Bug context: was 'partial' because the report contains sediment
        path/dedup records not in CapabilityLearnedEntity. But the report is
        an OUTPUT of import_pre_sediment.py (save_pre_sediment_report), not
        an INPUT consumed by runtime. CapabilityLearnedEntity already has
        the runtime-needed fields (IntentHintJson/Confidence/Source).
        """
        a = self._find_artifact("pre_sediment_report.json")
        assert a["status"] == "harness-internal", (
            f"pre_sediment_report.json should be 'harness-internal' (audit "
            f"trail, not runtime input), got '{a['status']}'"
        )

    def test_no_artifact_is_partial(self):
        """Per user criterion: no artifact should be 'partial'.

        If generation logic is consistent → aligned.
        If runtime has independent source → aligned-via-alternate.
        If harness-internal (audit/report) → harness-internal.
        'partial' is reserved for true inconsistency (should be 0).
        """
        partials = [a for a in CONSISTENCY_AUDIT_ARTIFACTS if a["status"] == "partial"]
        assert not partials, (
            f"Found {len(partials)} artifacts still labeled 'partial' — "
            f"per user criterion, if generation logic is consistent they "
            f"should be 'aligned' or 'harness-internal'. "
            f"Partial artifacts: {[a['name'] for a in partials]}"
        )


class TestReclassifiedArtifactsRationale:
    """Test that each reclassified artifact carries a rationale explaining why."""

    def _find_artifact(self, name: str) -> Dict[str, str]:
        for a in CONSISTENCY_AUDIT_ARTIFACTS:
            if a["name"] == name:
                return a
        pytest.fail(f"Artifact not found: {name}")

    def test_intent_hints_json_has_rationale(self):
        a = self._find_artifact("intent_hints.json")
        assert "rationale" in a, "intent_hints.json must carry a rationale"
        rat = a["rationale"]
        # Mentions shared schema (consistency argument)
        assert "intent_models.py" in rat or "schema" in rat.lower(), (
            "rationale must mention shared schema as the consistency argument"
        )
        # Mentions division of labor (harness static + LLM dynamic)
        assert "DIVISION OF LABOR" in rat or "division of labor" in rat.lower(), (
            "rationale must mention division of labor (harness static fields + "
            "runtime LLM dynamic-context fields)"
        )

    def test_generated_cases_v2_json_has_rationale(self):
        a = self._find_artifact("generated_cases_v2.json")
        assert "rationale" in a, "generated_cases_v2.json must carry a rationale"
        rat = a["rationale"]
        # Mentions core execution fields consumed
        assert "case_name" in rat and "steps" in rat, (
            "rationale must enumerate the core execution fields consumed"
        )
        # Mentions scenario metadata is harness-internal (not runtime-needed)
        assert "scenario" in rat.lower() or "coverage" in rat.lower(), (
            "rationale must explain that scenario/covers_rules are coverage "
            "metadata, not runtime-needed fields"
        )

    def test_pre_sediment_report_json_has_rationale(self):
        a = self._find_artifact("pre_sediment_report.json")
        assert "rationale" in a, "pre_sediment_report.json must carry a rationale"
        rat = a["rationale"]
        # Mentions it's an audit trail / output (not input)
        assert "audit" in rat.lower() or "output" in rat.lower() or "generated" in rat.lower(), (
            "rationale must explain this is an audit trail / output, not a runtime input"
        )
        # Mentions CapabilityLearnedEntity already has runtime-needed fields
        assert "CapabilityLearnedEntity" in rat, (
            "rationale must mention that CapabilityLearnedEntity already "
            "stores the runtime-needed fields"
        )


class TestRationaleSurfacedInAuditEntry:
    """Test that rationale is surfaced in the audit entry output (record_consistency_audit)."""

    def test_record_consistency_audit_includes_rationale_in_entries(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """record_consistency_audit must surface rationale in each artifact entry.

        Without this, the reclassification looks arbitrary in the JSON output.
        Per user mandate: "log 的目的是为了反应哪里有差距，一定要详细".
        """
        # Create a minimal fake repo structure so _resolve_artifact_path works
        repo_root = tmp_path
        (repo_root / "notes" / "test_proj" / "harness").mkdir(parents=True)
        (repo_root / "notes" / "test_proj" / "harness" / "intent_hints.json").touch()
        (repo_root / "notes" / "test_proj" / "harness" / "generated_cases_v2.json").touch()
        (repo_root / "notes" / "test_proj" / "harness" / "pre_sediment_report.json").touch()
        (repo_root / "config" / "scan_profiles").mkdir(parents=True)

        report = PipelineRunReport()
        # Reset singleton state
        report._consistency_audit = {}
        # Patch repo root resolution — _resolve uses __file__ to find repo_root,
        # so we monkeypatch the module's os.path.exists to point at tmp_path.
        # Simpler: just call record_consistency_audit with our notes_dir.
        report.record_consistency_audit(
            project="test_proj",
            notes_dir=str(repo_root / "notes" / "test_proj" / "harness"),
        )

        audit = report._consistency_audit
        artifacts: List[Dict[str, Any]] = audit.get("artifacts", [])
        # Find our 3 reclassified artifacts in the audit
        by_name = {a["name"]: a for a in artifacts}
        for name in ("intent_hints.json", "generated_cases_v2.json", "pre_sediment_report.json"):
            assert name in by_name, f"{name} missing from audit artifacts"
            entry = by_name[name]
            # rationale must be present in the entry (not just the registry)
            assert "rationale" in entry, (
                f"{name} audit entry must surface rationale (per user mandate "
                f"'log must reflect where gaps are, in detail')"
            )
            assert isinstance(entry["rationale"], str)
            assert len(entry["rationale"]) > 50, (
                f"{name} rationale too short ({len(entry['rationale'])} chars) — "
                f"must explain the reclassification reasoning in detail"
            )

    def test_audit_summary_partial_count_is_zero(
        self, tmp_path: Path
    ):
        """Summary 'partial' count must be 0 after reclassification.

        Validates that the summary statistics reflect the reclassification —
        no artifact should be counted as 'partial' in the summary tiles.
        """
        repo_root = tmp_path
        (repo_root / "notes" / "test_proj" / "harness").mkdir(parents=True)

        report = PipelineRunReport()
        report._consistency_audit = {}
        report.record_consistency_audit(
            project="test_proj",
            notes_dir=str(repo_root / "notes" / "test_proj" / "harness"),
        )

        summary = report._consistency_audit.get("summary", {})
        assert summary.get("partial", -1) == 0, (
            f"Expected partial=0 after reclassification, got "
            f"partial={summary.get('partial')}. Per user criterion, no "
            f"artifact should be partial if generation logic is consistent."
        )
        # Aligned count should include the 2 reclassified (intent_hints + generated_cases)
        assert summary.get("aligned", 0) >= 2, (
            f"Expected aligned>=2 (intent_hints + generated_cases), got "
            f"aligned={summary.get('aligned')}"
        )
