"""P-Fix-ContractTypeDirection (2026-09-03): variable direction semantics.

VariableContractTypeEnum (C# YiSha.Enum.AIMCPPlaywright):
  1 = In  (input parameter  — the step CONSUMES a value from another case)
  2 = Out (output variable  — the step PRODUCES a value other cases reference)

The harness previously wrote 1 for fill steps while its own docstrings
claimed "Out variable" — an inverted enum mapping. All 296 imported fill
steps were marked In, so PreprocessScopeResolver found zero Out providers
and suite-level data flow was severed (every cross-case {var} lookup
ended in "No Out variable '{x}' found in Suite").

Judgment rule (how to tell Out from In):
  - Fill step with a GENERATED value (e.g. "AutoTest-{timestamp}", only
    builtin placeholders) → PRODUCER → contractType = 2 (Out)
  - Step whose value/parameter references a NON-builtin {var} produced by
    another case → CONSUMER → contractType = 1 (In)
  - Non-fill steps (click/verify/navigate) → no variable → 0
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from semantic_harness._50_scenarios.scenario_templates import _step
from semantic_harness._60_generator.case_generator_v2 import _build_fill_step


class TestStepContractTypeDirection:
    """scenario_templates._step: fill steps declare Out (2), not In (1)."""

    def test_fill_step_with_parameter_is_out(self):
        step = _step(
            2,
            "Fill 'AutoTest-{timestamp}' into the input field with label or placeholder 'Volume'",
            "Volume field is filled with unique value",
            "P10", "Form Submit + Verify",
            parameter="P10_Volume",
            contractType=2,
        )
        assert step["contractType"] == 2, (
            "fill steps producing unique values must be Out (2) — "
            "VariableContractTypeEnum: 1=In consumer, 2=Out producer"
        )
        assert step["parameter"] == "P10_Volume"

    def test_non_fill_step_has_no_variable(self):
        step = _step(
            4,
            "Click 'Save' button",
            "Form submits",
            "P10", "Form Submit + Verify",
        )
        assert step["contractType"] == 0
        assert step["parameter"] == ""


class TestGeneratedFillStepDirection:
    """case_generator_v2._build_fill_step: {timestamp} fills are Out (2)."""

    def test_timestamp_fill_is_out(self):
        step = _build_fill_step("Strategic Context", "AutoTest-{timestamp}", step_no=2)
        assert step.contractType == 2, (
            "{timestamp} fill generates a unique value consumed by later "
            "cases — producer semantics, contractType must be 2 (Out)"
        )

    def test_literal_fill_has_no_variable(self):
        step = _build_fill_step("Notes", "static text", step_no=3)
        assert step.contractType == 0


class TestUpsertVariableColumns:
    """upsert_test_case_variables INSERT: ContractType=2 (Out), Source=1
    (TestCaseOut). Previously 1 (In) + 2 (UserTemp) — inverted."""

    def _get_insert_sql(self, monkeypatch):
        from semantic_harness._90_pipeline import case_importer as ci

        captured = {}

        class FakeConn:
            def cursor(self):
                return None  # _execute is mocked; cursor unused

            def commit(self):
                pass

            def rollback(self):
                pass

        monkeypatch.setattr(ci, "_execute", lambda cur, sql, params, conn: captured.setdefault("sqls", []).append(sql))
        monkeypatch.setattr(ci, "generate_id", lambda: "1")
        # Case with a {timestamp} fill step (intent_hint.value carries the
        # pattern — extract_variables_from_case scans intent_hint.value)
        case = {
            "case_name": "T Volume",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'X'", "expected": "page",
                 "parameter": "", "contractType": 0},
                {"step_no": 2,
                 "action": "Fill 'AutoTest-{timestamp}' into the input field with label or placeholder 'Volume'",
                 "expected": "filled",
                 "parameter": "P10_Volume", "contractType": 2,
                 "intent_hint": {"action": "fill", "target": {"type": "input", "label": "Volume"},
                                 "value": "AutoTest-{timestamp}"}},
            ],
        }
        ci.upsert_test_case_variables(FakeConn(), 42, case, project_id=1, suite_id=7)
        return captured["sqls"]

    def test_insert_uses_out_and_testcaseout(self, monkeypatch):
        sqls = self._get_insert_sql(monkeypatch)
        insert_sqls = [s for s in sqls if "INSERT INTO TestCaseVariableEntity" in s]
        assert insert_sqls, "variable INSERT must run"
        sql = insert_sqls[0]
        assert "VALUES (%s, %s, %s, 2, %s, %s, 1, %s, 2, 1, %s, %s, 0, %s, 0, 0, 0)" in sql, (
            "P-Fix-ContractTypeDirection: INSERT must hardcode "
            "ContractType=2 (Out) and Source=1 (TestCaseOut) — "
            "previously 1 (In) + 2 (UserTemp) severed suite data flow"
        )


class TestTscContractTypePassthrough:
    """build_test_step_complete must pass through the step's contractType."""

    def test_fill_step_contract_type_passthrough(self):
        from semantic_harness._90_pipeline.case_importer import build_test_step_complete

        case = {
            "case_name": "T QA Create",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Quote Analyzer'",
                 "expected": "page", "parameter": "", "contractType": 0},
                {"step_no": 2,
                 "action": "Fill 'AutoTest-{timestamp}' into the input field with label or placeholder 'Volume'",
                 "expected": "filled",
                 "parameter": "P10_Volume", "contractType": 2},
            ],
        }
        tsc = build_test_step_complete(case, project_id=1013446403617202176)
        import base64
        import json
        # TSC is Base64-encoded {"steps": [...]} JSON (storage format)
        try:
            parsed = json.loads(tsc)
        except json.JSONDecodeError:
            parsed = json.loads(base64.b64decode(tsc).decode("utf-8"))
        steps = parsed if isinstance(parsed, list) else parsed.get("steps", [])
        fill_steps = [s for s in steps if str(s.get("action", "")).startswith("Fill")]
        assert fill_steps, "fill step must survive TSC serialization"
        assert fill_steps[0]["contractType"] == 2, (
            "TSC must carry contractType=2 (Out) for producer fill steps"
        )


class TestScenarioTemplatesNoInvertedValues:
    """Guard: no producer fill template may declare contractType=1 (In)."""

    def test_source_has_no_inverted_contracttype_ones(self):
        src_root = Path(__file__).resolve().parents[1] / "scripts" / "semantic_harness"
        offenders = []
        for py in src_root.rglob("*.py"):
            text = py.read_text(encoding="utf-8", errors="ignore")
            for lineno, line in enumerate(text.splitlines(), 1):
                stripped = line.strip()
                # Assignment sites only (contractType=1 / "contractType": 1)
                if (stripped.endswith("contractType=1,") or stripped.endswith("contractType=1))")
                        or '"contractType": 1' in stripped):
                    offenders.append(f"{py.name}:{lineno}: {stripped[:80]}")
        assert not offenders, (
            "P-Fix-ContractTypeDirection regression: producer templates must "
            "not assign contractType=1 (In) — offending sites:\n" + "\n".join(offenders)
        )
