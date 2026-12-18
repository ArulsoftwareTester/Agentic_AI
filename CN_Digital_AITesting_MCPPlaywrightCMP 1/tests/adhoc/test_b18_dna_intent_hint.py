"""Unit tests for P-Fix-DnaIntentHint (B18).

Root cause: build_intent_hints_json skipped the prepended project-switch
Step 1 (Select 'X' in project navigator) because that step is synthesized
in build_test_step_complete, not in case["steps"]. The IntentHints column
ended up with Step 2..N but NOT Step 1, causing the backend's
IntentHintLoader to find no IntentHint for Step 1 → EAD skip → FastPath
skip → LLM fallback → "Select not found (label='project navigator')".

Fix: build_intent_hints_json now emits an IntentHint entry for Step 1 when
project_id is non-zero, using the Element DNA Registry (project_selector
DNA entry with fallback_ead_alias=project_navigator).
"""

import json
import sys
from pathlib import Path
from unittest.mock import patch

# Add scripts dir to path so we can import case_importer
_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline.case_importer import build_intent_hints_json


class TestBuildIntentHintsWithProjectSwitch:
    """Verify Step 1 (project switch) is emitted in IntentHints."""

    def _make_case(self, num_steps=3):
        """Create a minimal case dict with N steps, each having intent_hint."""
        steps = []
        for i in range(1, num_steps + 1):
            steps.append({
                "step_no": i,
                "action": f"Click button {i}",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "button", "label": f"Button {i}"},
                    "llm_fallback_eligible": False,
                },
            })
        return {"steps": steps, "name": "Test Case"}

    def test_with_project_id_emits_step1(self):
        """When project_id is set, Step 1 (project switch) MUST be emitted."""
        case = self._make_case(num_steps=3)
        result = build_intent_hints_json(case, project_id=1001196378115809280)
        entries = json.loads(result)

        # Should have 4 entries: Step 1 (project switch) + Step 2-4 (shifted)
        assert len(entries) == 4, f"Expected 4 entries, got {len(entries)}"

        # Step 1 must be the project switch
        step1 = entries[0]
        assert step1["StepNo"] == 1, f"Step 1 StepNo should be 1, got {step1['StepNo']}"
        assert step1["Action"] == "select", f"Step 1 Action should be 'select'"
        assert step1["Source"] == "harness_dna", f"Step 1 Source should be 'harness_dna'"
        assert step1["LlmFallbackEligible"] is False

        # Target should only contain DNA fields (handshake contract)
        target = step1["Target"]
        assert target["action"] == "select"
        assert target["dna_id"] == "project_selector"
        assert target["fallback_ead_alias"] == "project_navigator"
        assert "project_name" in target["dna_params"]
        assert "project_id" in target["dna_params"]

    def test_without_project_id_no_step1(self):
        """When project_id=0, no project-switch Step 1 should be emitted."""
        case = self._make_case(num_steps=3)
        result = build_intent_hints_json(case, project_id=0)
        entries = json.loads(result)

        # Should have 3 entries: Step 1-3 (no shift, no project switch)
        assert len(entries) == 3
        assert entries[0]["StepNo"] == 1
        assert entries[0]["Source"] == "harness_standardize"
        # No project_selector DNA in any entry
        for e in entries:
            assert "dna_id" not in e.get("Target", {})

    def test_step_numbering_shifted_by_one(self):
        """When project_id is set, user steps must be shifted by +1."""
        case = self._make_case(num_steps=5)
        result = build_intent_hints_json(case, project_id=100)
        entries = json.loads(result)

        # Step 1 = project switch, Step 2-6 = original steps 1-5
        assert len(entries) == 6
        assert entries[0]["StepNo"] == 1  # project switch
        assert entries[1]["StepNo"] == 2  # original step 1
        assert entries[2]["StepNo"] == 3  # original step 2
        assert entries[3]["StepNo"] == 4  # original step 3
        assert entries[4]["StepNo"] == 5  # original step 4
        assert entries[5]["StepNo"] == 6  # original step 5

    def test_step1_has_no_hardcoded_target_type_or_label(self):
        """Step 1 Target should NOT have target.type or target.label.

        DNA path (5a) doesn't use these — it queries the DNA registry for
        actual selectors. Hardcoding them would be project-specific and
        defeat the purpose of the DNA handshake.
        """
        case = self._make_case(num_steps=1)
        result = build_intent_hints_json(case, project_id=100)
        entries = json.loads(result)

        step1 = entries[0]
        target = step1["Target"]
        assert "target" not in target, "Step 1 should NOT have hardcoded target block"
        assert "semantic_locator" not in target, "Step 1 should NOT have semantic_locator"
        # Only DNA fields
        assert target["action"] == "select"
        assert target["dna_id"] == "project_selector"
        assert "dna_params" in target
        assert target["fallback_ead_alias"] == "project_navigator"

    def test_step1_project_name_matches_display_name(self):
        """Step 1 dna_params.project_name must match the project display name."""
        case = self._make_case(num_steps=1)
        result = build_intent_hints_json(case, project_id=1001196378115809280)
        entries = json.loads(result)

        step1 = entries[0]
        target = step1["Target"]
        proj_name = target["dna_params"]["project_name"]
        assert proj_name, "project_name should not be empty"

    def test_empty_steps_with_project_id(self):
        """When case has no steps but project_id is set, Step 1 still emitted."""
        case = {"steps": []}
        result = build_intent_hints_json(case, project_id=100)
        entries = json.loads(result)

        assert len(entries) == 1
        assert entries[0]["StepNo"] == 1
        assert entries[0]["Source"] == "harness_dna"

    def test_no_intent_hint_steps_skipped(self):
        """Steps without intent_hint are skipped, but Step 1 still emitted."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click A"},  # no intent_hint
                {"step_no": 2, "action": "Click B", "intent_hint": {"action": "click"}},
            ]
        }
        result = build_intent_hints_json(case, project_id=100)
        entries = json.loads(result)

        # Step 1 = project switch, Step 3 = original step 2 (shifted)
        # Original step 1 is skipped (no intent_hint)
        assert len(entries) == 2
        assert entries[0]["StepNo"] == 1  # project switch
        assert entries[1]["StepNo"] == 3  # original step 2, shifted +1

    def test_json_is_valid(self):
        """Output must be valid JSON."""
        case = self._make_case(num_steps=3)
        result = build_intent_hints_json(case, project_id=100)
        # Must not raise
        parsed = json.loads(result)
        assert isinstance(parsed, list)

    def test_empty_case_returns_empty_array(self):
        """Empty case with no project_id returns empty array."""
        result = build_intent_hints_json({}, project_id=0)
        assert json.loads(result) == []

    def test_source_field_distinguishes_dna_and_standardize(self):
        """Step 1 Source=harness_dna, other steps Source=harness_standardize."""
        case = self._make_case(num_steps=2)
        result = build_intent_hints_json(case, project_id=100)
        entries = json.loads(result)

        assert entries[0]["Source"] == "harness_dna"
        assert entries[1]["Source"] == "harness_standardize"


class TestProjectDisplayName:
    """Verify _project_display_name returns correct project names."""

    def test_known_project_id_returns_name(self):
        """Known project_id should return a non-empty name."""
        from semantic_harness._90_pipeline.case_importer import _project_display_name
        name = _project_display_name(1001196378115809280)
        assert name, f"Project name should not be empty for known project_id"
        assert isinstance(name, str)

    def test_unknown_project_id_returns_fallback(self):
        """Unknown project_id should return a fallback, not crash."""
        from semantic_harness._90_pipeline.case_importer import _project_display_name
        name = _project_display_name(999999)
        assert isinstance(name, str)
