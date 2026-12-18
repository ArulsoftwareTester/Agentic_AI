"""Unit tests for case_importer.py.

Per spec §8.5 bug fix #2: TestId must be set (not NULL) to avoid Library page
500 error (DeduplicateByTestId ArgumentNullException).

Per spec §8.6.19: Snowflake ID generation mirrors C# Snowflake.cs algorithm.
"""
from __future__ import annotations

import json
import time

import pytest

from semantic_harness._90_pipeline.case_importer import (
    Snowflake,
    generate_id,
    build_test_step_complete,
    _escape_sql_string,
    _resolve_default_account_id,
)


# ── Snowflake ID generator ───────────────────────────────────────────────────

class TestSnowflake:
    def test_generates_unique_ids(self):
        ids = [generate_id() for _ in range(100)]
        assert len(set(ids)) == 100, "Snowflake IDs should be unique"

    def test_generates_positive_ids(self):
        ids = [generate_id() for _ in range(10)]
        assert all(i > 0 for i in ids), "All IDs must be positive"

    def test_generates_64bit_ids(self):
        """Snowflake IDs are 64-bit longs (max ~9.2e18)."""
        i = generate_id()
        assert i < 2**63, "ID exceeds 64-bit signed range"

    def test_ids_are_monotonically_increasing(self):
        """Within a single millisecond, IDs should increase (sequence increments)."""
        ids = [generate_id() for _ in range(20)]
        for i in range(1, len(ids)):
            assert ids[i] > ids[i-1], \
                f"ID {i} ({ids[i]}) should be > ID {i-1} ({ids[i-1]})"

    def test_worker_id_validation(self):
        with pytest.raises(ValueError):
            Snowflake(worker_id=-1)
        with pytest.raises(ValueError):
            Snowflake(worker_id=32)

    def test_datacenter_id_validation(self):
        with pytest.raises(ValueError):
            Snowflake(datacenter_id=-1)
        with pytest.raises(ValueError):
            Snowflake(datacenter_id=32)

    def test_twepoch_matches_csharp(self):
        """Per spec §8.6.19: TwEpoch must match C# Snowflake.cs = 1546272000000."""
        assert Snowflake.TwEpoch == 1546272000000, \
            f"TwEpoch mismatch: {Snowflake.TwEpoch} (expected 1546272000000)"

    def test_id_format_matches_csharp_pattern(self):
        """ID format: (timestamp - TwEpoch) << 22 | datacenterId << 17 | workerId << 12 | sequence."""
        sf = Snowflake(worker_id=1, datacenter_id=1)
        # Force a known timestamp by mocking _now_ms
        sf._now_ms = lambda: 1700000000000  # 2023-11-14
        id1 = sf.next_id()
        # Reverse-engineer the parts
        timestamp_part = (id1 >> 22) & ((1 << 41) - 1)
        datacenter_part = (id1 >> 17) & 0x1F
        worker_part = (id1 >> 12) & 0x1F
        sequence_part = id1 & 0xFFF
        assert timestamp_part == 1700000000000 - 1546272000000
        assert datacenter_part == 1
        assert worker_part == 1
        assert sequence_part == 0  # first ID in this ms

    def test_sequence_increments_within_same_ms(self):
        """Within same millisecond, sequence should increment."""
        sf = Snowflake(worker_id=1, datacenter_id=1)
        sf._now_ms = lambda: 1700000000000  # Fixed time
        id1 = sf.next_id()
        id2 = sf.next_id()
        id3 = sf.next_id()
        assert (id1 & 0xFFF) == 0
        assert (id2 & 0xFFF) == 1
        assert (id3 & 0xFFF) == 2

    def test_clock_going_backward_raises(self):
        """Per C# Snowflake.cs, clock going backward should raise."""
        sf = Snowflake(worker_id=1, datacenter_id=1)
        sf._now_ms = lambda: 1700000000000
        sf.next_id()
        sf._now_ms = lambda: 1700000000000 - 1  # Backwards
        with pytest.raises(RuntimeError, match="Clock moved backwards"):
            sf.next_id()


# ── build_test_step_complete ─────────────────────────────────────────────────

def _decode_b64_json(b64_str: str) -> dict:
    """Decode Base64-encoded JSON returned by build_test_step_complete."""
    import base64
    raw = base64.b64decode(b64_str).decode("utf-8")
    return json.loads(raw)


class TestBuildTestStepComplete:
    def test_basic_case(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "Click X", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
                {"step_no": 2, "action": "Verify Y", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case)
        # build_test_step_complete returns Base64-encoded JSON of {"steps": [...]}
        decoded = _decode_b64_json(result)
        assert "steps" in decoded
        parsed = decoded["steps"]
        assert len(parsed) == 2
        assert parsed[0]["step_no"] == 1
        assert parsed[0]["action"] == "Click X"
        assert parsed[1]["step_no"] == 2

    def test_empty_steps(self):
        case = {"steps": []}
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        assert decoded["steps"] == []

    def test_missing_steps_key(self):
        case = {}
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        assert decoded["steps"] == []

    def test_missing_fields_use_defaults(self):
        case = {"steps": [{"step_no": 1}]}  # missing action, expectation, etc.
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        parsed = decoded["steps"]
        assert parsed[0]["action"] == ""
        assert parsed[0]["expectation"] == ""
        assert parsed[0]["parameter"] == ""
        assert parsed[0]["contractType"] == 0
        assert parsed[0]["originalValue"] == ""
        assert parsed[0]["lockedStepScript"] is None

    def test_unicode_preserved(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "点击 '保存' 按钮", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        assert "点击" in decoded["steps"][0]["action"]
        assert "保存" in decoded["steps"][0]["action"]

    def test_locked_step_script_preserved(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "X", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": "base64encodedscript"},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        assert decoded["steps"][0]["lockedStepScript"] == "base64encodedscript"


# ── _escape_sql_string ───────────────────────────────────────────────────────

class TestEscapeSqlString:
    def test_no_quotes(self):
        assert _escape_sql_string("hello") == "hello"

    def test_single_quote(self):
        assert _escape_sql_string("it's") == "it''s"

    def test_multiple_single_quotes(self):
        assert _escape_sql_string("'a'b'") == "''a''b''"

    def test_empty(self):
        assert _escape_sql_string("") == ""

    def test_double_quotes_not_escaped(self):
        # SQL Server uses '' for single quotes; double quotes are different
        assert _escape_sql_string('say "hi"') == 'say "hi"'


# ── TestId bug fix (regression) ──────────────────────────────────────────────

class TestTestIdBugFix:
    """Per spec §8.5 bug fix #2: TestId must be set (not NULL).

    Bug: TestId NULL caused Library page 500 error (DeduplicateByTestId
    ArgumentNullException).

    Fix: case_importer sets TestId = str(Id) when inserting.

    This test verifies the INSERT SQL template includes TestId.
    """

    def test_insert_sql_includes_test_id(self):
        """Verify that the insert_case function would set TestId.

        We can't test DB interaction without a real DB, but we can verify
        the SQL template via source inspection.
        """
        import inspect
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.insert_case)
        assert "TestId" in source, \
            "insert_case SQL must include TestId column (bug fix #2)"
        assert "str(new_id)" in source, \
            "insert_case must set TestId = str(Id) (bug fix #2)"


# ── Project switch step (spec v1.3 — DNA reference) ─────────────────────────

class TestProjectSwitchStep:
    """Tests for the project switch step prepended when project_id is set.

    Per spec v1.3: When project_id is provided, a Step 1 is prepended that
    switches the frontend's project selector to this project before any other
    step runs. The step references the project_selector DNA record via
    intent_hint.dna_id (no lockedStepScript / mcpToolCallName preset — the
    harness is declarative, the execution layer resolves the DNA).
    """

    def test_project_switch_step_prepended(self):
        """When project_id is set, a step 1 (project switch) is prepended."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case, project_id=1001196378115809280)
        decoded = _decode_b64_json(result)
        steps = decoded["steps"]
        # 2 steps: project switch + original step
        assert len(steps) == 2
        # Step 1 is the project switch ("Select '...' in project navigator")
        assert steps[0]["step_no"] == 1
        assert "Select" in steps[0]["action"]
        assert "project navigator" in steps[0]["action"]
        # Spec v1.3: no lockedStepScript / mcpToolCallName / useMcpToolCall /
        # mcpToolCallInput preset (DNA reference replaces them)
        assert "lockedStepScript" not in steps[0]
        assert "mcpToolCallName" not in steps[0]
        assert "useMcpToolCall" not in steps[0]
        assert "mcpToolCallInput" not in steps[0]

    def test_project_switch_step_renumbers_subsequent_steps(self):
        """When project_id is set, original step_no values are shifted by 1."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
                {"step_no": 2, "action": "Verify X", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case, project_id=100)
        decoded = _decode_b64_json(result)
        steps = decoded["steps"]
        # 3 steps: project switch + 2 original steps (renumbered)
        assert len(steps) == 3
        assert steps[0]["step_no"] == 1  # project switch
        assert steps[1]["step_no"] == 2  # original step 1 → 2
        assert steps[2]["step_no"] == 3  # original step 2 → 3
        assert steps[1]["action"] == "Click 'Save'"
        assert steps[2]["action"] == "Verify X"

    def test_no_project_switch_when_project_id_is_zero(self):
        """When project_id=0, no project switch step is prepended."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        steps = decoded["steps"]
        # Only 1 step, no project switch
        assert len(steps) == 1
        assert steps[0]["step_no"] == 1
        assert steps[0]["action"] == "Click 'Save'"

    def test_project_switch_step_has_dna_intent_hint(self):
        """The project switch step references project_selector via dna_id."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case, project_id=100)
        decoded = _decode_b64_json(result)
        steps = decoded["steps"]
        # Step 1 (project switch) has intent_hint with dna_id reference
        assert "intent_hint" in steps[0]
        hint = steps[0]["intent_hint"]
        assert hint["action"] == "select"
        assert hint["dna_id"] == "project_selector"
        assert hint["dna_params"]["project_id"] == "100"
        assert "project_name" in hint["dna_params"]
        assert hint["fallback_ead_alias"] == "project_navigator"


# ── Meta field preservation (spec §6.5) ─────────────────────────────────────

class TestMetaFieldPreservation:
    """Tests for preserving the meta field in search-aware verify steps.

    Per spec §6.5: Steps with a ``meta`` field (search-aware verify steps)
    must preserve it through build_test_step_complete so the supervision gate
    can validate search step metadata.
    """

    def test_meta_field_preserved(self):
        """Steps with meta field have it preserved in output."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Fill 'X' into search", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None,
                 "meta": {
                     "is_search_step": True,
                     "search_field": "testCaseId",
                     "search_inventory_ref": "sb_1",
                     "search_action_type": "fill",
                 }},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        assert "meta" in step
        assert step["meta"]["is_search_step"] is True
        assert step["meta"]["search_field"] == "testCaseId"
        assert step["meta"]["search_inventory_ref"] == "sb_1"
        assert step["meta"]["search_action_type"] == "fill"

    def test_meta_field_omitted_when_not_present(self):
        """Steps without meta field don't have it added."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        assert "meta" not in step

    def test_meta_field_preserved_with_project_switch(self):
        """Meta field is preserved even when project switch step is prepended."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Fill 'X' into search", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None,
                 "meta": {"is_search_step": True, "search_action_type": "fill"}},
            ]
        }
        result = build_test_step_complete(case, project_id=100)
        decoded = _decode_b64_json(result)
        steps = decoded["steps"]
        # Step 1 = project switch (no meta), Step 2 = original (has meta)
        assert "meta" not in steps[0]
        assert "meta" in steps[1]
        assert steps[1]["meta"]["is_search_step"] is True


# ── intent_hint preservation (Phase 5E — pre-sediment IntentHint merge) ──────

class TestIntentHintPreservation:
    """Tests for preserving the intent_hint field in build_test_step_complete.

    Per Phase 5E: merge_intent_hints_into_cases adds an ``intent_hint`` dict
    to each step. build_test_step_complete MUST carry it through to
    TestStepComplete so the LLM Router / FastPath can consume it at runtime.

    Without this preservation, the pre-sediment stage would write
    CapabilityLearned records whose IntentHintJson wouldn't match the
    TestStepComplete steps → FastPath hits but the intent is lost →
    LLM re-routes from scratch (defeats the purpose of pre-sediment).
    """

    def test_intent_hint_preserved(self):
        """Steps with intent_hint have it preserved in output."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None,
                 "intent_hint": {
                     "action": "click",
                     "target": {
                         "type": "button",
                         "semantic_locator": {
                             "context": "page",
                             "label": "Save",
                         },
                     },
                 }},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        assert "intent_hint" in step
        assert step["intent_hint"]["action"] == "click"
        assert step["intent_hint"]["target"]["type"] == "button"
        assert step["intent_hint"]["target"]["semantic_locator"]["label"] == "Save"

    def test_intent_hint_omitted_when_not_present(self):
        """Steps without intent_hint don't have it added."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        assert "intent_hint" not in step

    def test_intent_hint_preserved_with_project_switch(self):
        """intent_hint is preserved on original steps even when project switch
        step is prepended.
        """
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None,
                 "intent_hint": {
                     "action": "click",
                     "target": {"type": "button",
                                "semantic_locator": {"context": "page", "label": "Save"}},
                 }},
            ]
        }
        result = build_test_step_complete(case, project_id=100)
        decoded = _decode_b64_json(result)
        steps = decoded["steps"]
        # Step 1 = project switch (has its own intent_hint, line 324-336)
        # Step 2 = original step (must preserve its intent_hint)
        assert len(steps) == 2
        assert "intent_hint" in steps[0]  # project switch
        assert "intent_hint" in steps[1]  # original
        assert steps[1]["intent_hint"]["action"] == "click"
        assert steps[1]["intent_hint"]["target"]["semantic_locator"]["label"] == "Save"

    def test_intent_hint_non_dict_not_preserved(self):
        """If intent_hint is not a dict (e.g. string), it is not preserved.
        This guards against malformed input — only proper dict intent_hints
        are carried through.
        """
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None,
                 "intent_hint": "not a dict"},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        assert "intent_hint" not in step

    def test_meta_and_intent_hint_both_preserved(self):
        """Both meta and intent_hint can coexist on the same step."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Fill 'X' into search", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None,
                 "meta": {"is_search_step": True},
                 "intent_hint": {
                     "action": "fill",
                     "target": {"type": "input",
                                "semantic_locator": {"context": "form", "label": "search"}},
                 }},
            ]
        }
        result = build_test_step_complete(case)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        assert "meta" in step
        assert "intent_hint" in step
        assert step["meta"]["is_search_step"] is True
        assert step["intent_hint"]["action"] == "fill"


# ── SQL column/value count match (regression guard) ─────────────────────────
# Bug: case_importer.py INSERT SQL had 27 columns but 28 values
# (one extra hardcoded 0 in the VALUES tail). This caused
# "There are fewer columns in the INSERT statement than values specified"
# error and all 300 case imports failed.
# Fix: removed one redundant 0 from the VALUES tail.

import re as _re


class TestInsertSqlColumnValueCount:
    """Regression guard: INSERT SQL column count MUST equal VALUES count.

    Bug (2026-08-10): case_importer.py INSERT INTO TestCaseEntity had
    27 columns but 28 values (an extra hardcoded 0 in the VALUES tail).
    All 300 case imports failed with SQL error.

    Fix: removed the redundant 0 so VALUES has exactly 27 items matching
    the 27 columns. The mapping is:
      - 18 %s for columns 1-18 (Id through Priority)
      - 0, 0, %s, 0, 0, %s, %s, %s, %s for columns 19-27
        (IsLockQuery=0, AccountId=0, LibraryId=%s, FileUploadId=0,
         RunResult=0, RunStatus=%s, PrecheckResult=%s,
         PrecheckFailedStep=%s, PrecheckFailedReason=%s)
      - Total: 23 %s + 4 hardcoded 0 = 27 values
      - Params tuple has 23 items matching 23 %s placeholders.
    """

    @staticmethod
    def _extract_insert_sql(func_source: str):
        """Extract the INSERT SQL string from a function's source code.

        The SQL is built by concatenating multiple Python string literals:
            sql = (
                "INSERT INTO TestCaseEntity "
                "(Id, ProjectId, ...) "
                "VALUES (%s, %s, ...)"
            )

        This helper first finds "INSERT INTO TestCaseEntity" in the source,
        then concatenates subsequent quoted string literals until the closing
        paren of the tuple, producing a single SQL string. From that, it
        extracts (columns_str, values_str).

        Returns a tuple of (columns_str, values_str), or (None, None) when
        the INSERT SQL cannot be located.
        """
        # Find "INSERT INTO TestCaseEntity" in the source.
        insert_idx = func_source.find("INSERT INTO TestCaseEntity")
        if insert_idx == -1:
            return None, None
        # Walk backward to find the opening quote of the string literal that
        # contains "INSERT INTO TestCaseEntity". The SQL string starts there.
        i = insert_idx
        while i > 0 and func_source[i - 1] not in ('"', "'"):
            i -= 1
        # i now points to the first char INSIDE the string literal (after the
        # opening quote). We need to find the opening quote itself.
        opening_quote = func_source[i - 1] if i > 0 else None
        if opening_quote not in ('"', "'"):
            return None, None
        # Start scanning from the opening quote so the state machine enters
        # string mode on the first iteration.
        i -= 1  # now points at the opening quote
        sql_chars = []
        in_string = False
        string_quote = None
        n = len(func_source)
        while i < n:
            ch = func_source[i]
            if not in_string:
                if ch in ('"', "'"):
                    in_string = True
                    string_quote = ch
                elif ch == ')':
                    # End of the tuple expression that builds sql
                    break
                # Ignore other chars (whitespace, +, etc.) outside strings
            else:
                if ch == '\\' and i + 1 < n:
                    sql_chars.append(func_source[i + 1])
                    i += 2
                    continue
                if ch == string_quote:
                    in_string = False
                    string_quote = None
                else:
                    sql_chars.append(ch)
            i += 1
        sql = ''.join(sql_chars)
        # Now parse: "INSERT INTO TestCaseEntity (col1, col2, ...) VALUES (val1, val2, ...)"
        m = _re.search(
            r'INSERT INTO TestCaseEntity\s*\(([^)]+)\)\s*VALUES\s*\((.+)\)',
            sql,
            _re.DOTALL,
        )
        if not m:
            return None, None
        return m.group(1), m.group(2)

    @staticmethod
    def _count_csv_items(s: str) -> int:
        """Count comma-separated items in a string (handles whitespace)."""
        # Split on commas, filter out empty strings (e.g. trailing comma)
        items = [x.strip() for x in s.split(',') if x.strip()]
        return len(items)

    @staticmethod
    def _count_placeholders(s: str) -> int:
        """Count %s placeholders in a VALUES string."""
        return len(_re.findall(r'%s', s))

    def test_insert_case_sql_column_count_matches_values(self):
        """insert_case: INSERT column count == VALUES item count."""
        import inspect
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.insert_case)
        cols, vals = self._extract_insert_sql(source)
        assert cols is not None, "INSERT SQL not found in insert_case source"
        col_count = self._count_csv_items(cols)
        val_count = self._count_csv_items(vals)
        assert col_count == val_count, (
            f"insert_case SQL column/value mismatch: {col_count} columns vs "
            f"{val_count} values. Columns: {cols!r} Values: {vals!r}"
        )

    def test_upsert_case_sql_column_count_matches_values(self):
        """upsert_case: INSERT column count == VALUES item count (insert branch)."""
        import inspect
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.upsert_case)
        cols, vals = self._extract_insert_sql(source)
        assert cols is not None, "INSERT SQL not found in upsert_case source"
        col_count = self._count_csv_items(cols)
        val_count = self._count_csv_items(vals)
        assert col_count == val_count, (
            f"upsert_case SQL column/value mismatch: {col_count} columns vs "
            f"{val_count} values. Columns: {cols!r} Values: {vals!r}"
        )

    def test_insert_case_has_35_columns(self):
        """insert_case: INSERT must have exactly 35 columns (regression guard).

        Columns: Id..PrecheckFailedReason (27) + Task 7/8 fields
        (IntentHints, IntentHintObtainedAt, LlmFallbackEligible) = 30 +
        StartUrl (P-Fix-StartUrlAbsolute, orchestrator pre-step-1 goto) = 31 +
        RunStatus/PrecheckResult/PrecheckFailedStep precheck marking (P1-Precheck) = 32 +
        RoleId (multi-user role chain: account resolution by TestCaseEntity role) = 33 +
        RoleHandleStatus + RoleHandleDetail (role-aware-case-execution-matrix-v2
        Task 6 dualization markers).
        """
        import inspect
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.insert_case)
        cols, _ = self._extract_insert_sql(source)
        assert cols is not None
        col_count = self._count_csv_items(cols)
        assert col_count == 35, (
            f"Expected 35 columns in INSERT (Id..StartUrl + RoleId + "
            f"RoleHandleStatus + RoleHandleDetail), "
            f"got {col_count}. Columns: {cols!r}"
        )

    def test_insert_case_has_35_values(self):
        """insert_case: VALUES must have exactly 35 items (regression guard).

        Was 27 before Task 7/8 added IntentHints/IntentHintObtainedAt/
        LlmFallbackEligible; 30 after Task 7/8; 31 after P-Fix-StartUrl
        added StartUrl; 32 after P1-Precheck added the precheck marking
        columns; 33 after the multi-user RoleId column; 35 after the v2
        RoleHandleStatus/RoleHandleDetail dualization markers. Column/value
        counts stay matched.
        """
        import inspect
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.insert_case)
        _, vals = self._extract_insert_sql(source)
        assert vals is not None
        val_count = self._count_csv_items(vals)
        assert val_count == 35, (
            f"Expected 35 values in VALUES (30 after Task 7/8, 31 after "
            f"P-Fix-StartUrl, 32 after P1-Precheck, 33 after RoleId, 35 after "
            f"v2 RoleHandleStatus/RoleHandleDetail), "
            f"got {val_count}. Values: {vals!r}"
        )

    def test_insert_case_no_extra_hardcoded_zero(self):
        """insert_case: VALUES tail must NOT have 6 hardcoded zeros (was the bug).

        The bug was '0, 0, %s, 0, 0, 0, %s, %s, %s, %s' (6 zeros).
        The fix is '0, 0, %s, 0, 0, %s, %s, %s, %s' (4 zeros).
        4 zeros = IsLockQuery, AccountId, FileUploadId, RunResult.
        """
        import inspect
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.insert_case)
        # The buggy pattern: 6 zeros in the VALUES tail
        buggy_pattern = r'0,\s*0,\s*%s,\s*0,\s*0,\s*0,\s*%s'
        assert not _re.search(buggy_pattern, source), (
            "Found buggy VALUES tail with 6 zeros (was the column/value "
            "mismatch bug). Expected 4 zeros: '0, 0, %s, 0, 0, %s, ...'"
        )


# ── Task 7/8: IntentHints DB column (build_intent_hints_json) ──────────────

class TestBuildIntentHintsJson:
    """Verify build_intent_hints_json produces IntentHintLoader-compatible JSON.

    Contract (IntentHintLoader.cs + OrchestratorModels.cs IntentHintEntry):
        [
          {
            "StepNo": 1,
            "Action": "click",
            "Target": { ... full intent_hint object ... },
            "LlmFallbackEligible": true,
            "Source": "harness_standardize"
          },
          ...
        ]

    Without this column being populated, IntentHintLoader falls back to
    legacy_file (TestStepComplete JSON's intent_hint) or legacy_llm
    (re-invokes LLM standardize at runtime).
    """

    def test_case_with_intent_hints_produces_entries(self):
        """Case with intent_hint on every step → JSON array with entries."""
        from semantic_harness._90_pipeline.case_importer import (
            build_intent_hints_json,
        )
        case = {
            "case_name": "Test",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click header menu 'Library'",
                    "intent_hint": {
                        "action": "click",
                        "target": {"type": "menu", "label": "Library"},
                    },
                },
                {
                    "step_no": 2,
                    "action": "Verify the table loads",
                    "intent_hint": {
                        "action": "verify",
                        "target": {"type": "table", "label": "items"},
                        "llm_fallback_eligible": True,
                    },
                },
            ],
        }
        result = json.loads(build_intent_hints_json(case, project_id=0))
        assert len(result) == 2
        # Step 1: no llm_fallback_eligible → default False
        assert result[0]["StepNo"] == 1
        assert result[0]["Action"] == "click"
        assert result[0]["Target"]["target"]["label"] == "Library"
        assert result[0]["LlmFallbackEligible"] is False
        assert result[0]["Source"] == "harness_standardize"
        # Step 2: llm_fallback_eligible=True → True
        assert result[1]["StepNo"] == 2
        assert result[1]["LlmFallbackEligible"] is True

    def test_project_id_shifts_step_numbers(self):
        """When project_id is set, StepNo is shifted +1 to match the
        prepended project-switch step in TestStepComplete.

        IntentHintLoader joins by StepNo, so mismatched numbers would
        cause entries to be silently dropped (step never gets DB data).
        """
        from semantic_harness._90_pipeline.case_importer import (
            build_intent_hints_json,
        )
        case = {
            "case_name": "Test",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Save'",
                    "intent_hint": {"action": "click"},
                },
            ],
        }
        # Without project_id: step_no=1
        result_no_proj = json.loads(build_intent_hints_json(case, project_id=0))
        assert result_no_proj[0]["StepNo"] == 1
        # With project_id=42: Step 1 is the prepended project-switch entry
        # (dna_id=project_selector), and user steps are shifted +1.
        result_with_proj = json.loads(build_intent_hints_json(case, project_id=42))
        assert len(result_with_proj) == 2
        assert result_with_proj[0]["StepNo"] == 1
        assert result_with_proj[0]["Target"].get("dna_id") == "project_selector"
        assert result_with_proj[1]["StepNo"] == 2

    def test_case_without_intent_hints_returns_empty_array(self):
        """Case with steps but no intent_hint → empty JSON array.

        This is the legacy case (cases without harness standardize).
        IntentHintLoader will see empty IntentHints and fall back to
        legacy_file (reads intent_hint from TestStepComplete JSON).
        """
        from semantic_harness._90_pipeline.case_importer import (
            build_intent_hints_json,
        )
        case = {
            "case_name": "Legacy",
            "steps": [
                {"step_no": 1, "action": "Click 'Save'"},  # no intent_hint
                {"step_no": 2, "action": "Verify saved", "intent_hint": None},
            ],
        }
        result = build_intent_hints_json(case, project_id=0)
        assert json.loads(result) == []

    def test_case_with_no_steps_returns_empty_array(self):
        """Case with no steps → empty JSON array."""
        from semantic_harness._90_pipeline.case_importer import (
            build_intent_hints_json,
        )
        case = {"case_name": "Empty", "steps": []}
        result = build_intent_hints_json(case, project_id=0)
        assert json.loads(result) == []

    def test_coverage_check_case_injects_llm_fallback_eligible(self):
        """CoverageCheck case step.intent_hint.llm_fallback_eligible=True
        must propagate to IntentHints JSON.

        This is the critical link: scenario_coverage_generator injects
        llm_fallback_eligible=True on each step's intent_hint. case_importer
        must serialize it into the IntentHints column so IntentHintLoader
        can read it and set TestStep.LlmFallbackEligible at runtime.
        Without this, the orchestrator would route to IntentDirect (which
        has no builder for drag/iframe/etc.) and fail without LLM fallback.
        """
        from semantic_harness._90_pipeline.case_importer import (
            build_intent_hints_json,
        )
        case = {
            "case_name": "[CoverageCheck] template_not_implemented",
            "is_coverage_check": True,
            "steps": [
                {
                    "step_no": 1,
                    "action": "Drag the row to position 5",
                    "intent_hint": {
                        "action": "drag",
                        "target": {"type": "row", "label": "data row"},
                        "llm_fallback_eligible": True,
                    },
                },
            ],
        }
        result = json.loads(build_intent_hints_json(case, project_id=0))
        assert len(result) == 1
        assert result[0]["LlmFallbackEligible"] is True
        assert result[0]["Target"]["action"] == "drag"


# ── Task 7/8: case-level LlmFallbackEligible ──────────────────────────────

class TestComputeCaseLevelLlmEligible:
    """Verify compute_case_level_llm_eligible aggregates step-level flags.

    Per spec: "case_level_llm_eligible = ANY(step.intent_hint.llm_fallback_eligible)".
    When ANY step is eligible, the whole case is marked eligible so the
    orchestrator can route the failed step to LLM fallback.
    """

    def test_all_steps_false_returns_false(self):
        from semantic_harness._90_pipeline.case_importer import (
            compute_case_level_llm_eligible,
        )
        case = {
            "steps": [
                {"step_no": 1, "intent_hint": {"action": "click"}},
                {"step_no": 2, "intent_hint": {"action": "verify", "llm_fallback_eligible": False}},
            ],
        }
        assert compute_case_level_llm_eligible(case) is False

    def test_any_step_true_returns_true(self):
        from semantic_harness._90_pipeline.case_importer import (
            compute_case_level_llm_eligible,
        )
        case = {
            "steps": [
                {"step_no": 1, "intent_hint": {"action": "click"}},
                {"step_no": 2, "intent_hint": {"action": "drag", "llm_fallback_eligible": True}},
            ],
        }
        assert compute_case_level_llm_eligible(case) is True

    def test_no_intent_hints_returns_false(self):
        from semantic_harness._90_pipeline.case_importer import (
            compute_case_level_llm_eligible,
        )
        case = {"steps": [{"step_no": 1, "action": "Click"}]}
        assert compute_case_level_llm_eligible(case) is False

    def test_empty_steps_returns_false(self):
        from semantic_harness._90_pipeline.case_importer import (
            compute_case_level_llm_eligible,
        )
        case = {"steps": []}
        assert compute_case_level_llm_eligible(case) is False

    def test_coverage_check_case_returns_true(self):
        """CoverageCheck case has llm_fallback_eligible=True on its single
        step → case-level must be True."""
        from semantic_harness._90_pipeline.case_importer import (
            compute_case_level_llm_eligible,
        )
        case = {
            "is_coverage_check": True,
            "steps": [
                {
                    "step_no": 1,
                    "intent_hint": {
                        "action": "drag",
                        "llm_fallback_eligible": True,
                    },
                },
            ],
        }
        assert compute_case_level_llm_eligible(case) is True


# ── clean_stale_capabilities ─────────────────────────────────────────────────

class _FakeCursor:
    """Minimal fake cursor for clean_stale_capabilities unit tests.

    Records executed SQL + params, and returns rowcounts from a sequence
    (one per execute() call) so the test can assert how many rows each
    DELETE "deleted".

    ``_call_count`` increments on EVERY execute() call — even when the
    subclass raises — so rowcount indexing stays aligned with the
    rowcount_sequence.
    """

    def __init__(self, rowcount_sequence: list = None, fetch_rows: list = None):
        self._rowcount_seq = rowcount_sequence or []
        self._call_count = 0  # increments even if execute() raises
        self.executed = []  # list of (sql, params) — all attempted SQLs
        self._fetch_rows = list(fetch_rows or [])  # FIFO queue for fetchone()

    def execute(self, sql, params):
        self._call_count += 1
        self.executed.append((sql, params))

    def fetchone(self):
        """Replay queued rows (one per SELECT). Empty queue → None."""
        return self._fetch_rows.pop(0) if self._fetch_rows else None

    def fetchall(self):
        """No queued results → empty result set (SELECTs return no rows)."""
        return []

    @property
    def rowcount(self):
        if not self._rowcount_seq:
            return 0
        idx = self._call_count - 1
        return self._rowcount_seq[idx] if 0 <= idx < len(self._rowcount_seq) else 0


class _FakeConn:
    """Fake DB connection: returns a shared _FakeCursor, tracks commit/rollback."""

    def __init__(self, rowcount_sequence: list = None, fetch_rows: list = None):
        self._cursor = _FakeCursor(rowcount_sequence, fetch_rows)
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


class TestCleanStaleCapabilities:
    """Verify clean_stale_capabilities deletes the right rows and is non-fatal."""

    def test_deletes_stale_learned_and_open_gaps(self):
        from semantic_harness._90_pipeline.case_importer import (
            clean_stale_capabilities,
        )
        # rowcount_sequence: [learned, named_gaps, orphan_gaps]
        conn = _FakeConn(rowcount_sequence=[5, 3, 580])
        result = clean_stale_capabilities(conn, "testing_coworker")

        assert result["stale_learned_deleted"] == 5
        assert result["open_gaps_deleted"] == 3
        assert result["orphan_gaps_deleted"] == 580
        # Three DELETE statements executed
        assert len(conn._cursor.executed) == 3
        # First DELETE targets stale CapabilityLearned
        sql1, params1 = conn._cursor.executed[0]
        assert "CapabilityLearnedEntity" in sql1
        assert "Status = 'stale'" in sql1
        assert params1 == ("testing_coworker",)
        # Second DELETE targets open CapabilityGap by project name
        sql2, params2 = conn._cursor.executed[1]
        assert "CapabilityGapEntity" in sql2
        assert "Status = 'open'" in sql2
        assert "Project = ?" in sql2  # _execute converts %s → ? for pyodbc
        assert params2 == ("testing_coworker",)
        # Third DELETE targets orphaned gaps (unknown/empty project)
        sql3, params3 = conn._cursor.executed[2]
        assert "CapabilityGapEntity" in sql3
        assert "Project = 'unknown'" in sql3
        assert params3 == ()
        # Three commits (one per DELETE)
        assert conn.commits == 3

    def test_empty_project_name_skips_cleanup(self):
        from semantic_harness._90_pipeline.case_importer import (
            clean_stale_capabilities,
        )
        conn = _FakeConn()
        result = clean_stale_capabilities(conn, "")

        assert result["stale_learned_deleted"] == 0
        assert result["open_gaps_deleted"] == 0
        assert result["orphan_gaps_deleted"] == 0
        assert len(conn._cursor.executed) == 0
        assert conn.commits == 0

    def test_none_project_name_skips_cleanup(self):
        from semantic_harness._90_pipeline.case_importer import (
            clean_stale_capabilities,
        )
        conn = _FakeConn()
        result = clean_stale_capabilities(conn, None)

        assert result["stale_learned_deleted"] == 0
        assert result["open_gaps_deleted"] == 0
        assert result["orphan_gaps_deleted"] == 0
        assert len(conn._cursor.executed) == 0

    def test_learned_delete_error_is_non_fatal(self):
        """If the first DELETE raises, the second + third DELETEs must still run."""
        from semantic_harness._90_pipeline.case_importer import (
            clean_stale_capabilities,
        )

        class _ErrorCursor(_FakeCursor):
            def execute(self, sql, params):
                self._call_count += 1
                self.executed.append((sql, params))
                if "CapabilityLearnedEntity" in sql:
                    raise RuntimeError("connection broken")

        # rowcounts for: [learned(raises→0), named_gaps=2, orphan_gaps=10]
        conn = _FakeConn(rowcount_sequence=[0, 2, 10])
        conn._cursor = _ErrorCursor(rowcount_sequence=[0, 2, 10])
        result = clean_stale_capabilities(conn, "flow")

        # First DELETE failed → 0
        assert result["stale_learned_deleted"] == 0
        # Second DELETE succeeded → 2
        assert result["open_gaps_deleted"] == 2
        # Third DELETE succeeded → 10
        assert result["orphan_gaps_deleted"] == 10
        # Rollback called for the failed DELETE
        assert conn.rollbacks == 1
        # Commits called for the 2 successful DELETEs
        assert conn.commits == 2

    def test_gap_delete_error_is_non_fatal(self):
        """If the second DELETE raises, return partial result + still run 3rd."""
        from semantic_harness._90_pipeline.case_importer import (
            clean_stale_capabilities,
        )

        class _ErrorCursor(_FakeCursor):
            def execute(self, sql, params):
                self._call_count += 1
                self.executed.append((sql, params))
                # Raise only for the named-project gap DELETE (has "Project = ?")
                # The 3rd orphan DELETE has "Project = 'unknown'" so it won't match.
                if "CapabilityGapEntity" in sql and "Project = ?" in sql:
                    raise OSError("timeout")

        # rowcounts: [learned=7, named_gaps(raises→0), orphan_gaps=15]
        conn = _FakeConn(rowcount_sequence=[7, 0, 15])
        conn._cursor = _ErrorCursor(rowcount_sequence=[7, 0, 15])
        result = clean_stale_capabilities(conn, "ups")

        assert result["stale_learned_deleted"] == 7
        assert result["open_gaps_deleted"] == 0
        assert result["orphan_gaps_deleted"] == 15
        assert conn.commits == 2  # learned + orphan committed
        assert conn.rollbacks == 1  # named gap rolled back

    def test_zero_rows_deleted_returns_zero_counts(self):
        from semantic_harness._90_pipeline.case_importer import (
            clean_stale_capabilities,
        )
        conn = _FakeConn(rowcount_sequence=[0, 0, 0])
        result = clean_stale_capabilities(conn, "oneforma")

        assert result["stale_learned_deleted"] == 0
        assert result["open_gaps_deleted"] == 0
        assert result["orphan_gaps_deleted"] == 0
        # All 3 DELETEs still executed (just deleted 0 rows)
        assert len(conn._cursor.executed) == 3
        assert conn.commits == 3

    def test_only_stale_and_open_filtered(self):
        """Verify WHERE clauses don't touch active/resolved records."""
        from semantic_harness._90_pipeline.case_importer import (
            clean_stale_capabilities,
        )
        conn = _FakeConn(rowcount_sequence=[1, 1, 1])
        clean_stale_capabilities(conn, "wcx")

        sql1, _ = conn._cursor.executed[0]
        sql2, _ = conn._cursor.executed[1]
        sql3, _ = conn._cursor.executed[2]
        # CapabilityLearned: only Status='stale' (NOT active)
        assert "Status = 'stale'" in sql1
        assert "active" not in sql1.lower()
        # CapabilityGap (named): only Status='open' (NOT resolved)
        assert "Status = 'open'" in sql2
        assert "resolved" not in sql2.lower()
        # CapabilityGap (orphan): also only Status='open'
        assert "Status = 'open'" in sql3


# ── Task 5.5: TestCaseVariable extraction + upsert tests ────────────────────

class TestSanitizeVarName:
    """Test _sanitize_var_name label-to-variable-name conversion."""

    def test_normal_label(self):
        from semantic_harness._90_pipeline.case_importer import _sanitize_var_name
        assert _sanitize_var_name("Test Case ID") == "test_case_id"

    def test_special_characters(self):
        from semantic_harness._90_pipeline.case_importer import _sanitize_var_name
        assert _sanitize_var_name("User Name (Email)") == "user_name_email"

    def test_empty_string(self):
        from semantic_harness._90_pipeline.case_importer import _sanitize_var_name
        assert _sanitize_var_name("") == "var"

    def test_only_special_chars(self):
        from semantic_harness._90_pipeline.case_importer import _sanitize_var_name
        assert _sanitize_var_name("---") == "var"

    def test_already_snake_case(self):
        from semantic_harness._90_pipeline.case_importer import _sanitize_var_name
        assert _sanitize_var_name("description") == "description"


class TestExtractVariablesFromCase:
    """Test extract_variables_from_case builtin variable detection.

    P-Fix-VerifyStepVariables (2026-09-03): only PRODUCER steps (a
    ``parameter`` declared, contractType == 2, or action startswith "Fill")
    may define variables — verify (consumer) steps must not. Fixtures below
    carry the Fill action marker, the realistic generated-case shape.
    """

    _FILL = "Fill 'x' into the input field"

    def test_extracts_timestamp_variable(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 3,
                    "action": self._FILL,
                    "intent_hint": {
                        "value": "AutoTest-{timestamp}",
                        "label": "Test Case ID",
                    },
                }
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 1
        assert vars[0]["step_no"] == 3
        assert vars[0]["user_var_name"] == "test_case_id"
        assert vars[0]["original_value"] == "AutoTest-{timestamp}"
        assert vars[0]["builtin_expr"] == "{timestamp}"

    def test_extracts_guid_variable(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": self._FILL,
                    "intent_hint": {
                        "value": "item-{guid}",
                        "label": "Reference",
                    },
                }
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 1
        assert vars[0]["builtin_expr"] == "{guid}"

    def test_skips_non_builtin_placeholder(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": self._FILL,
                    "intent_hint": {
                        "value": "{not_a_builtin}",
                        "label": "Field",
                    },
                }
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 0

    def test_verify_step_not_producer(self):
        """P-Fix-VerifyStepVariables: a verify (consumer) step whose
        intent_hint.value repeats the fill literal must NOT define a
        variable — verify steps carry no parameter/contractType/Fill
        action."""
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 2,
                    "action": "Verify the input contains 'AutoTest-{timestamp}'",
                    "intent_hint": {
                        "action": "verify",
                        "value": "AutoTest-{timestamp}",
                        "label": "Test Case ID",
                    },
                }
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 0

    def test_skips_steps_without_value(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {"step_no": 1, "intent_hint": {"action": "click", "label": "Button"}},
                {"step_no": 2, "intent_hint": {"value": "", "label": "Empty"}},
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 0

    def test_skips_steps_without_intent_hint(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {"steps": [{"step_no": 1}]}
        vars = extract_variables_from_case(case)
        assert len(vars) == 0

    def test_multiple_steps_different_builtins(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": self._FILL,
                    "intent_hint": {"value": "AutoTest-{timestamp}", "label": "ID"},
                },
                {
                    "step_no": 3,
                    "action": self._FILL,
                    "intent_hint": {"value": "ref-{guid}", "label": "Ref"},
                },
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 2
        assert vars[0]["step_no"] == 1
        assert vars[0]["builtin_expr"] == "{timestamp}"
        assert vars[1]["step_no"] == 3
        assert vars[1]["builtin_expr"] == "{guid}"

    def test_deduplicates_same_step_and_value(self):
        """Same value in same step should only produce one entry."""
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": self._FILL,
                    "intent_hint": {"value": "AutoTest-{timestamp}", "label": "ID"},
                },
                {
                    "step_no": 1,
                    "action": self._FILL,
                    "intent_hint": {"value": "AutoTest-{timestamp}", "label": "ID"},
                },
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 1

    def test_derives_var_name_from_target_type_when_no_label(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 2,
                    "action": self._FILL,
                    "intent_hint": {"value": "val-{timestamp}", "target_type": "textarea"},
                },
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 1
        assert vars[0]["user_var_name"] == "textarea"

    def test_falls_back_to_var_step_no_when_no_label_or_target_type(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "steps": [
                {
                    "step_no": 5,
                    "action": self._FILL,
                    "intent_hint": {"value": "val-{timestamp}"},
                },
            ]
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 1
        assert vars[0]["user_var_name"] == "var_5"

    def test_empty_steps(self):
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        assert extract_variables_from_case({"steps": []}) == []

    def test_real_case_with_timestamp(self):
        """Verify extraction works on real generated case data shape."""
        from semantic_harness._90_pipeline.case_importer import extract_variables_from_case
        case = {
            "case_name": "Test Case Library - Create Entity (P1) - Test Case ID",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Navigate to Test Case Library page",
                    "intent_hint": {"context": "page", "action": "navigate"},
                },
                {
                    "step_no": 3,
                    "action": "Fill 'AutoTest-{timestamp}' into the input field",
                    "intent_hint": {
                        "context": "form",
                        "action": "fill",
                        "target_type": "input",
                        "label": "Test Case ID",
                        "value": "AutoTest-{timestamp}",
                    },
                },
            ],
        }
        vars = extract_variables_from_case(case)
        assert len(vars) == 1
        assert vars[0]["step_no"] == 3
        assert vars[0]["original_value"] == "AutoTest-{timestamp}"


class TestUpsertTestCaseVariables:
    """Test upsert_test_case_variables DELETE + INSERT logic."""

    def test_returns_zero_for_case_without_variables(self):
        from semantic_harness._90_pipeline.case_importer import upsert_test_case_variables
        conn = _FakeConn()
        case = {"steps": [{"step_no": 1, "intent_hint": {"value": "no_builtins_here"}}]}
        result = upsert_test_case_variables(conn, 12345, case, project_id=1)
        assert result == 0
        # P-Fix-VerifyStepVariables: even with 0 variables the DELETE must
        # run (stale consumer-step rows must not survive). suite_id=0 +
        # project_id>0 also runs the suite-resolution SELECTs first:
        # 2 SELECTs (membership miss + default-suite miss) + 1 DELETE.
        assert len(conn._cursor.executed) == 3

    def test_delete_then_insert(self):
        from semantic_harness._90_pipeline.case_importer import upsert_test_case_variables
        # suite_id passed explicitly → no suite-resolution SELECTs run
        conn = _FakeConn()
        case = {
            "steps": [
                {
                    "step_no": 3,
                    "action": "Fill 'AutoTest-{timestamp}' into the input field",
                    "intent_hint": {"value": "AutoTest-{timestamp}", "label": "ID"},
                }
            ]
        }
        result = upsert_test_case_variables(
            conn, 99999, case, project_id=1, suite_id=55)
        assert result == 1
        # First SQL should be DELETE, second should be INSERT
        sqls = [s for s, _ in conn._cursor.executed]
        assert "DELETE" in sqls[0].upper()
        assert "TestCaseVariableEntity" in sqls[0]
        assert "TestCaseId" in sqls[0]
        assert "INSERT" in sqls[1].upper()
        assert "TestCaseVariableEntity" in sqls[1]

    def test_insert_contains_correct_columns(self):
        from semantic_harness._90_pipeline.case_importer import upsert_test_case_variables
        conn = _FakeConn()
        case = {
            "steps": [
                {
                    "step_no": 2,
                    "action": "Fill 'data-{timestamp}' into the input field",
                    "intent_hint": {"value": "data-{timestamp}", "label": "Name"},
                }
            ]
        }
        upsert_test_case_variables(conn, 88888, case, project_id=1, suite_id=55)
        insert_sql, insert_params = conn._cursor.executed[1]
        assert "ContainsBuiltin" in insert_sql
        assert "BuiltinExpression" in insert_sql
        assert "ContractType" in insert_sql
        assert "VariableState" in insert_sql
        assert "OriginalValue" in insert_sql
        assert "UserVarName" in insert_sql
        # Verify params contain the variable data
        # Params: (var_id, test_case_id, suite_id, user_var_name,
        #           original_value, builtin_expr, step_no, now, now)
        assert insert_params[1] == 88888  # test_case_id
        assert insert_params[2] == 55  # suite_id (P-Fix-VariableSuiteId)
        assert insert_params[3] == "name"  # user_var_name (sanitized)
        assert insert_params[4] == "data-{timestamp}"  # original_value
        assert insert_params[5] == "{timestamp}"  # builtin_expr

    def test_commits_after_insert(self):
        from semantic_harness._90_pipeline.case_importer import upsert_test_case_variables
        conn = _FakeConn()
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Fill 'x-{timestamp}' into the input field",
                    "intent_hint": {"value": "x-{timestamp}", "label": "L"},
                }
            ]
        }
        upsert_test_case_variables(conn, 77777, case, project_id=1, suite_id=55)
        assert conn.commits == 1

    def test_multiple_variables_inserted(self):
        from semantic_harness._90_pipeline.case_importer import upsert_test_case_variables
        conn = _FakeConn()
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Fill 'a-{timestamp}' into the input field",
                    "intent_hint": {"value": "a-{timestamp}", "label": "A"},
                },
                {
                    "step_no": 3,
                    "action": "Fill 'b-{guid}' into the input field",
                    "intent_hint": {"value": "b-{guid}", "label": "B"},
                },
                {
                    "step_no": 5,
                    "action": "Fill 'c-{date}' into the input field",
                    "intent_hint": {"value": "c-{date}", "label": "C"},
                },
            ]
        }
        result = upsert_test_case_variables(
            conn, 66666, case, project_id=1, suite_id=55)
        assert result == 3
        # 1 DELETE + 3 INSERTs = 4 SQLs
        assert len(conn._cursor.executed) == 4


class TestUpsertTestCaseVariablesSuiteResolution:
    """P-Fix-VariableSuiteId (2026-09-02): variable rows must carry the REAL
    SuiteId. GetContracts filters by the real suite id, so SuiteId=0 rows are
    invisible on the suite detail page's variable table."""

    def _case(self):
        return {
            "steps": [
                {
                    "step_no": 2,
                    "action": "Fill 'AutoTest-{timestamp}' into the input field",
                    "intent_hint": {
                        "value": "AutoTest-{timestamp}", "label": "Name",
                    },
                }
            ]
        }

    def test_suite_id_zero_auto_resolves_via_suite_membership(self):
        """suite_id=0 + project_id>0 → resolve_case_suite_id runs a membership
        SELECT; the found suite id lands in the INSERT params."""
        from semantic_harness._90_pipeline.case_importer import (
            upsert_test_case_variables,
        )
        # fetch_rows[0] answers the membership SELECT → suite 2222
        conn = _FakeConn(fetch_rows=[(2222,)])
        result = upsert_test_case_variables(conn, 11111, self._case(), project_id=1001)
        assert result == 1
        sqls = [s for s, _ in conn._cursor.executed]
        # Resolution SELECT runs first, then DELETE, then INSERT
        assert "SELECT" in sqls[0].upper()
        assert "SuiteEntity" in sqls[0]
        assert "TestCaseIds LIKE" in sqls[0]
        assert "DELETE" in sqls[1].upper()
        insert_sql, insert_params = conn._cursor.executed[2]
        assert "INSERT" in insert_sql.upper()
        assert insert_params[2] == 2222  # resolved suite_id

    def test_suite_id_zero_falls_back_to_default_suite(self):
        """Membership miss (fetchone=None) → default-suite SELECT fallback."""
        from semantic_harness._90_pipeline.case_importer import (
            upsert_test_case_variables,
        )
        # 1st fetchone: membership miss (None); 2nd: default suite → 3333
        conn = _FakeConn(fetch_rows=[None, (3333,)])
        result = upsert_test_case_variables(conn, 11112, self._case(), project_id=1001)
        assert result == 1
        _, insert_params = conn._cursor.executed[3]
        assert insert_params[2] == 3333

    def test_suite_id_zero_and_no_suite_stays_zero(self):
        """No suite at all → legacy SuiteId=0 (rows unscoped)."""
        from semantic_harness._90_pipeline.case_importer import (
            upsert_test_case_variables,
        )
        conn = _FakeConn(fetch_rows=[None, None])
        result = upsert_test_case_variables(conn, 11113, self._case(), project_id=1001)
        assert result == 1
        _, insert_params = conn._cursor.executed[3]
        assert insert_params[2] == 0

    def test_project_id_zero_skips_resolution(self):
        """project_id=0 (legacy caller) + suite_id=0 → no SELECTs, SuiteId=0."""
        from semantic_harness._90_pipeline.case_importer import (
            upsert_test_case_variables,
        )
        conn = _FakeConn()
        result = upsert_test_case_variables(conn, 11114, self._case())
        assert result == 1
        sqls = [s for s, _ in conn._cursor.executed]
        # No resolution SELECT — straight to DELETE + INSERT
        assert "DELETE" in sqls[0].upper()
        assert len(conn._cursor.executed) == 2


# ── delete_cases_by_ids (incremental mode) ──────────────────────────────────

class _FakeCursorWithFetch(_FakeCursor):
    """Extended _FakeCursor that supports fetchone() for COUNT queries.

    delete_cases_by_ids uses a SELECT COUNT(*) after DELETE to verify
    how many rows were actually deleted. This fake returns a configurable
    ``remaining_count`` from fetchone().
    """

    def __init__(self, rowcount_sequence: list = None, remaining_count: int = 0):
        super().__init__(rowcount_sequence)
        self._remaining_count = remaining_count

    def fetchone(self):
        return (self._remaining_count,)


class _FakeConnWithFetch(_FakeConn):
    """Fake DB connection using _FakeCursorWithFetch."""

    def __init__(self, rowcount_sequence: list = None, remaining_count: int = 0):
        super().__init__(rowcount_sequence)
        self._cursor = _FakeCursorWithFetch(rowcount_sequence, remaining_count)


class TestDeleteCasesByIds:
    """Verify delete_cases_by_ids deletes the right rows by ID (spec §10)."""

    def test_empty_list_returns_zero(self):
        from semantic_harness._90_pipeline.case_importer import delete_cases_by_ids
        conn = _FakeConnWithFetch()
        result = delete_cases_by_ids(conn, [])
        assert result == 0
        assert len(conn._cursor.executed) == 0
        assert conn.commits == 0

    def test_none_list_returns_zero(self):
        from semantic_harness._90_pipeline.case_importer import delete_cases_by_ids
        conn = _FakeConnWithFetch()
        result = delete_cases_by_ids(conn, None)  # type: ignore[arg-type]
        assert result == 0

    def test_deletes_specified_ids(self):
        """Verify DELETE FROM TestCaseVariableEntity + TestCaseEntity by IDs."""
        from semantic_harness._90_pipeline.case_importer import delete_cases_by_ids
        # 3 IDs, 1 remaining after delete → deleted = 2
        conn = _FakeConnWithFetch(remaining_count=1)
        result = delete_cases_by_ids(conn, [101, 102, 103])
        assert result == 2  # 3 - 1 = 2 deleted
        # 3 SQLs: DELETE variables, DELETE cases, SELECT COUNT
        assert len(conn._cursor.executed) == 3
        # First SQL: delete TestCaseVariableEntity by TestCaseId IN (...)
        sql1, params1 = conn._cursor.executed[0]
        assert "TestCaseVariableEntity" in sql1
        assert "TestCaseId IN" in sql1
        assert params1 == (101, 102, 103)
        # Second SQL: delete TestCaseEntity by Id IN (...)
        sql2, params2 = conn._cursor.executed[1]
        assert "TestCaseEntity" in sql2
        assert "Id IN" in sql2
        assert params2 == (101, 102, 103)
        # Third SQL: SELECT COUNT(*) to verify remaining
        sql3, params3 = conn._cursor.executed[2]
        assert "COUNT" in sql3
        assert params3 == (101, 102, 103)
        # One commit (after both DELETEs)
        assert conn.commits == 1

    def test_string_ids_normalized_to_int(self):
        """change_impact_report may carry string IDs — normalize to int."""
        from semantic_harness._90_pipeline.case_importer import delete_cases_by_ids
        conn = _FakeConnWithFetch(remaining_count=0)
        result = delete_cases_by_ids(conn, ["201", "202"])
        assert result == 2
        # params should be ints, not strings
        _, params1 = conn._cursor.executed[0]
        assert params1 == (201, 202)

    def test_non_numeric_ids_skipped(self):
        """Non-numeric IDs are skipped with a warning, not crash."""
        from semantic_harness._90_pipeline.case_importer import delete_cases_by_ids
        conn = _FakeConnWithFetch(remaining_count=0)
        result = delete_cases_by_ids(conn, [301, "invalid", 302])
        assert result == 2  # only 2 valid IDs
        _, params1 = conn._cursor.executed[0]
        assert params1 == (301, 302)

    def test_all_non_numeric_returns_zero(self):
        from semantic_harness._90_pipeline.case_importer import delete_cases_by_ids
        conn = _FakeConnWithFetch()
        result = delete_cases_by_ids(conn, ["abc", None, "xyz"])  # type: ignore[list-item]
        assert result == 0
        assert len(conn._cursor.executed) == 0


class TestIncrementalModeRouting:
    """Verify import_cases incremental mode routes correctly (spec §10).

    Uses monkeypatching to isolate the incremental branch without requiring
    a real DB connection or full import pipeline.
    """

    def test_incremental_mode_in_choices(self):
        """CLI --mode should accept 'incremental'."""
        import sys
        from semantic_harness._90_pipeline import case_importer
        # Verify the function signature includes change_impact_report
        import inspect
        sig = inspect.signature(case_importer.import_cases)
        assert "change_impact_report" in sig.parameters

    def test_incremental_with_empty_report_upserts_without_delete(self):
        """When affected_case_ids is empty, no delete occurs — just upsert."""
        from semantic_harness._90_pipeline.case_importer import import_cases
        from unittest.mock import patch, MagicMock

        mock_conn = MagicMock()
        # _get_connection returns our mock
        with patch("semantic_harness._90_pipeline.case_importer._get_connection",
                   return_value=mock_conn):
            # _resolve_default_library_id returns 1
            with patch("semantic_harness._90_pipeline.case_importer._resolve_default_library_id",
                       return_value=1):
                with patch("semantic_harness._90_pipeline.case_importer._resolve_default_account_id",
                           return_value=1):
                    # upsert_case returns a fake result
                    with patch("semantic_harness._90_pipeline.case_importer.upsert_case") as mock_upsert:
                        mock_upsert.return_value = MagicMock(
                            case_name="test", case_id="999", action="inserted", reason=""
                        )
                        # _record_db_comparison_safe and _project_display_name
                        with patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe"):
                            with patch("semantic_harness._90_pipeline.case_importer._project_display_name",
                                       return_value="test_project"):
                                results = import_cases(
                                    cases=[{"case_name": "test_case"}],
                                    project_id=1,
                                    mode="incremental",
                                    conn_str="fake",
                                    change_impact_report={"affected_case_ids": []},
                                )
        # No delete_all_cases or delete_cases_by_ids called (affected_ids empty)
        # upsert_case called once for the single case
        mock_upsert.assert_called_once()
        # Result should be the upsert result
        assert len(results) == 1
        assert results[0].action == "inserted"

    def test_incremental_with_affected_ids_deletes_then_upserts(self):
        """When affected_case_ids present, delete them then upsert new cases."""
        from semantic_harness._90_pipeline.case_importer import import_cases
        from unittest.mock import patch, MagicMock

        mock_conn = MagicMock()
        with patch("semantic_harness._90_pipeline.case_importer._get_connection",
                   return_value=mock_conn):
            with patch("semantic_harness._90_pipeline.case_importer._resolve_default_library_id",
                       return_value=1):
                with patch("semantic_harness._90_pipeline.case_importer._resolve_default_account_id",
                           return_value=1):
                    with patch("semantic_harness._90_pipeline.case_importer.delete_cases_by_ids",
                               return_value=2) as mock_delete:
                        with patch("semantic_harness._90_pipeline.case_importer.upsert_case") as mock_upsert:
                            mock_upsert.return_value = MagicMock(
                                case_name="new_case", case_id="888", action="inserted", reason=""
                            )
                            with patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe"):
                                with patch("semantic_harness._90_pipeline.case_importer._project_display_name",
                                           return_value="test_project"):
                                    results = import_cases(
                                        cases=[{"case_name": "new_case"}],
                                        project_id=1,
                                        mode="incremental",
                                        conn_str="fake",
                                        change_impact_report={
                                            "affected_case_ids": [101, 102],
                                        },
                                    )
        # delete_cases_by_ids called with the affected IDs
        mock_delete.assert_called_once_with(mock_conn, [101, 102])
        # upsert_case called once for the new case
        mock_upsert.assert_called_once()
        # Results: 1 delete result + 1 upsert result
        assert len(results) == 2
        assert results[0].action == "deleted"  # affected cases deleted
        assert results[1].action == "inserted"  # new case upserted

    def test_incremental_delete_failure_aborts(self):
        """If delete_cases_by_ids raises, abort without upserting."""
        from semantic_harness._90_pipeline.case_importer import import_cases
        from unittest.mock import patch, MagicMock

        mock_conn = MagicMock()
        with patch("semantic_harness._90_pipeline.case_importer._get_connection",
                   return_value=mock_conn):
            with patch("semantic_harness._90_pipeline.case_importer._resolve_default_library_id",
                       return_value=1):
                with patch("semantic_harness._90_pipeline.case_importer._resolve_default_account_id",
                           return_value=1):
                    with patch("semantic_harness._90_pipeline.case_importer.delete_cases_by_ids",
                               side_effect=RuntimeError("DB error")):
                        with patch("semantic_harness._90_pipeline.case_importer.upsert_case") as mock_upsert:
                            with patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe"):
                                with patch("semantic_harness._90_pipeline.case_importer._project_display_name",
                                           return_value="test_project"):
                                    results = import_cases(
                                        cases=[{"case_name": "new_case"}],
                                        project_id=1,
                                        mode="incremental",
                                        conn_str="fake",
                                        change_impact_report={
                                            "affected_case_ids": [101],
                                        },
                                    )
        # upsert_case should NOT be called (aborted after delete failure)
        mock_upsert.assert_not_called()
        # Should return a single error result
        assert len(results) == 1
        assert results[0].action == "error"
        assert "Incremental delete failed" in results[0].reason

    def test_incremental_without_report_upserts_without_delete(self):
        """When change_impact_report is None, incremental still works (no delete)."""
        from semantic_harness._90_pipeline.case_importer import import_cases
        from unittest.mock import patch, MagicMock

        mock_conn = MagicMock()
        with patch("semantic_harness._90_pipeline.case_importer._get_connection",
                   return_value=mock_conn):
            with patch("semantic_harness._90_pipeline.case_importer._resolve_default_library_id",
                       return_value=1):
                with patch("semantic_harness._90_pipeline.case_importer._resolve_default_account_id",
                           return_value=1):
                    with patch("semantic_harness._90_pipeline.case_importer.delete_cases_by_ids") as mock_delete:
                        with patch("semantic_harness._90_pipeline.case_importer.upsert_case") as mock_upsert:
                            mock_upsert.return_value = MagicMock(
                                case_name="test", case_id="777", action="inserted", reason=""
                            )
                            with patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe"):
                                with patch("semantic_harness._90_pipeline.case_importer._project_display_name",
                                           return_value="test_project"):
                                    results = import_cases(
                                        cases=[{"case_name": "test_case"}],
                                        project_id=1,
                                        mode="incremental",
                                        conn_str="fake",
                                        change_impact_report=None,
                                    )
        # delete_cases_by_ids NOT called (no report)
        mock_delete.assert_not_called()
        # upsert_case called once
        mock_upsert.assert_called_once()
        assert len(results) == 1
        assert results[0].action == "inserted"


# ── Per-module library import (user mandate: "library 的导入要按模块导入") ────


class _FakeCursorFetchLib:
    """Fake cursor for per-module library tests.

    Returns a configurable row from ``fetchone()`` to simulate existing
    library lookup. Tracks executed SQL + params so tests can assert INSERT
    was/wasn't issued.
    """

    def __init__(self, fetch_row=None, rowcount: int = 0):
        self._fetch_row = fetch_row  # tuple or None
        self._rowcount = rowcount
        self.executed = []  # list of (sql, params)
        self._fetch_calls = 0

    def execute(self, sql, params):
        self.executed.append((sql, params))

    @property
    def rowcount(self):
        return self._rowcount

    def fetchone(self):
        self._fetch_calls += 1
        return self._fetch_row


class _FakeConnFetchLib:
    """Fake connection for per-module library tests."""

    def __init__(self, fetch_row=None):
        self._cursor = _FakeCursorFetchLib(fetch_row=fetch_row)
        self.commits = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def close(self):
        pass


class TestPerModuleLibraryResolve:
    """Per-module library lookup-or-create behavior."""

    def test_empty_module_returns_zero(self):
        """Empty module_name should return 0 (caller falls back to default)."""
        from semantic_harness._90_pipeline.case_importer import (
            _resolve_or_create_module_library_id,
        )
        conn = _FakeConnFetchLib(fetch_row=None)
        result = _resolve_or_create_module_library_id(conn, 1, "", account_id=0)
        assert result == 0
        assert len(conn._cursor.executed) == 0  # no DB calls for empty module

    def test_returns_existing_library_id_without_insert(self):
        """When a library with the module name exists, return its Id (no INSERT)."""
        from semantic_harness._90_pipeline.case_importer import (
            _resolve_or_create_module_library_id,
        )
        # fetchone returns (999,) = existing library Id
        conn = _FakeConnFetchLib(fetch_row=(999,))
        cache = {}
        result = _resolve_or_create_module_library_id(
            conn, 100, "Home", account_id=0, cache=cache,
        )
        assert result == 999
        # Only SELECT issued, no INSERT
        assert len(conn._cursor.executed) == 1
        sql, params = conn._cursor.executed[0]
        # _execute adapts %s → ? for pyodbc, so check the SQL structure
        assert "SELECT TOP 1 Id FROM LibraryEntity" in sql
        assert "WHERE ProjectId" in sql
        assert "Name =" in sql
        # Params are positional regardless of placeholder
        assert params == (100, "Home")
        assert conn.commits == 0  # no commit when no INSERT
        # Cache populated
        assert cache["100:Home"] == 999

    def test_creates_new_library_when_not_found(self):
        """When no library matches the module name, INSERT a new LibraryEntity."""
        from semantic_harness._90_pipeline.case_importer import (
            _resolve_or_create_module_library_id,
        )
        # fetchone returns None = no existing library
        conn = _FakeConnFetchLib(fetch_row=None)
        cache = {}
        result = _resolve_or_create_module_library_id(
            conn, 200, "Account", account_id=42, cache=cache,
        )
        # Result is a Snowflake ID (> 0)
        assert isinstance(result, int)
        assert result > 0
        # SELECT + INSERT issued
        assert len(conn._cursor.executed) == 2
        sql_select, _ = conn._cursor.executed[0]
        sql_insert, params_insert = conn._cursor.executed[1]
        assert "SELECT TOP 1 Id FROM LibraryEntity" in sql_select
        assert "INSERT INTO LibraryEntity" in sql_insert
        # INSERT params: (Id, ProjectId, AccountId, Name, Description, now, now)
        assert params_insert[1] == 200  # ProjectId
        assert params_insert[2] == 42   # AccountId
        assert params_insert[3] == "Account"  # Name
        assert "Module: Account" in params_insert[4]  # Description
        assert conn.commits == 1  # commit after INSERT
        # Cache populated
        assert cache["200:Account"] == result

    def test_cache_avoids_repeated_lookups(self):
        """Second call with same module returns from cache (no DB hit)."""
        from semantic_harness._90_pipeline.case_importer import (
            _resolve_or_create_module_library_id,
        )
        conn = _FakeConnFetchLib(fetch_row=(555,))
        cache = {}
        r1 = _resolve_or_create_module_library_id(
            conn, 1, "Library", account_id=0, cache=cache,
        )
        r2 = _resolve_or_create_module_library_id(
            conn, 1, "Library", account_id=0, cache=cache,
        )
        assert r1 == 555 == r2
        # Only ONE SELECT issued (cached for second call)
        assert len(conn._cursor.executed) == 1


class TestBuildModuleLibraryMap:
    """Verify _build_module_library_map aggregates per-module library IDs."""

    def test_empty_cases_returns_default_only(self):
        """No cases → map only contains '' → default_library_id."""
        from semantic_harness._90_pipeline.case_importer import (
            _build_module_library_map,
        )
        conn = _FakeConnFetchLib(fetch_row=None)
        result = _build_module_library_map(conn, 1, [], default_library_id=10)
        assert result == {"": 10}

    def test_case_without_module_falls_back_to_default(self):
        """Cases without module field fall back to default_library_id."""
        from semantic_harness._90_pipeline.case_importer import (
            _build_module_library_map,
        )
        conn = _FakeConnFetchLib(fetch_row=None)
        cases = [{"case_name": "case_a"}, {"case_name": "case_b"}]
        result = _build_module_library_map(
            conn, 1, cases, default_library_id=99,
        )
        # No modules → only default entry
        assert result == {"": 99}
        # No DB lookups (no modules to resolve)
        assert len(conn._cursor.executed) == 0

    def test_distinct_modules_get_separate_library_ids(self):
        """Each unique module resolves to its own library_id."""
        from semantic_harness._90_pipeline.case_importer import (
            _build_module_library_map,
        )
        # fetchone returns None → all modules INSERT new libraries
        conn = _FakeConnFetchLib(fetch_row=None)
        cases = [
            {"case_name": "a", "module": "Home"},
            {"case_name": "b", "module": "Account"},
            {"case_name": "c", "module": "Home"},  # duplicate module
        ]
        result = _build_module_library_map(
            conn, 1, cases, default_library_id=0, account_id=7,
        )
        # Two unique modules resolved + default key
        assert "" in result
        assert "Home" in result
        assert "Account" in result
        assert result["Home"] != result["Account"]
        assert result["Home"] > 0
        assert result["Account"] > 0
        # 2 modules × (1 SELECT + 1 INSERT) = 4 SQLs
        assert len(conn._cursor.executed) == 4

    def test_create_failure_falls_back_to_default(self):
        """If _resolve_or_create_module_library_id raises, fall back to default."""
        from semantic_harness._90_pipeline.case_importer import (
            _build_module_library_map,
        )
        from unittest.mock import patch

        conn = _FakeConnFetchLib(fetch_row=None)
        cases = [{"case_name": "a", "module": "Home"}]
        with patch(
            "semantic_harness._90_pipeline.case_importer._resolve_or_create_module_library_id",
            side_effect=RuntimeError("DB error"),
        ):
            result = _build_module_library_map(
                conn, 1, cases, default_library_id=42,
            )
        # Failed module falls back to default
        assert result["Home"] == 42


# ── P-Fix-UpsertKeepIds (2026-09-02): upsert mode must NOT blanket-delete ────


class TestUpsertKeepsCaseIds:
    """Upsert mode: no delete-all before import; stale cleanup AFTER upsert.

    Root cause (2026-09-02 DealForce): upsert mode ran delete_all_cases
    BEFORE upserting, so every case became a fresh INSERT with a new
    snowflake Id — orphaning all 251 run-history rows of the 13:47 batch.
    """

    def _run_import(self, monkeypatch, mode, cases, stale_deleted=0,
                    upsert_actions=None):
        """Run import_cases with all DB-touching helpers patched out."""
        import semantic_harness._90_pipeline.case_importer as ci

        calls = {"delete_all": 0, "delete_stale": [], "reconcile": 0,
                 "upsert": [], "insert": []}

        monkeypatch.setattr(ci, "_get_connection", lambda cs: _FakeConn())
        monkeypatch.setattr(ci, "_resolve_default_library_id",
                            lambda conn, pid: 0)
        monkeypatch.setattr(ci, "_resolve_default_account_id",
                            lambda conn, project_id=0: 0)
        monkeypatch.setattr(ci, "_build_module_library_map",
                            lambda conn, pid, cs, default_library_id=0,
                            account_id=0: {"": default_library_id})
        monkeypatch.setattr(ci, "_record_db_comparison_safe",
                            lambda *a, **k: None)

        def _fake_delete_all(conn, pid):
            calls["delete_all"] += 1
            return 999

        def _fake_delete_stale(conn, pid, keep_names):
            calls["delete_stale"].append(keep_names)
            return stale_deleted

        def _fake_reconcile(conn, pid, **kwargs):
            calls["reconcile"] += 1
            return {"new_case_count": 0, "suites_updated": 0,
                    "runhistory_invalidated": 0}

        def _fake_upsert(conn, case, pid, library_id=0, account_id=0,
                         precheck_map=None):
            action = (upsert_actions or {}).get(case["case_name"], "updated")
            calls["upsert"].append(case["case_name"])
            return ci.ImportResult(case_name=case["case_name"],
                                   case_id="1", action=action)

        def _fake_insert(conn, case, pid, library_id=0, account_id=0,
                         precheck_map=None):
            calls["insert"].append(case["case_name"])
            return ci.ImportResult(case_name=case["case_name"],
                                   case_id="2", action="inserted")

        monkeypatch.setattr(ci, "delete_all_cases", _fake_delete_all)
        monkeypatch.setattr(ci, "delete_stale_cases", _fake_delete_stale)
        monkeypatch.setattr(ci, "reconcile_suite_and_runhistory",
                            _fake_reconcile)
        monkeypatch.setattr(ci, "upsert_case", _fake_upsert)
        monkeypatch.setattr(ci, "insert_case", _fake_insert)
        monkeypatch.setattr(ci, "clean_stale_capabilities",
                            lambda conn, pn: {
                                "stale_learned_deleted": 0,
                                "open_gaps_deleted": 0})

        results = ci.import_cases(cases, 1, mode, "fake_conn_str",
                                  project_name="proj")
        return calls, results

    def test_upsert_mode_no_blanket_delete(self, monkeypatch):
        """Upsert mode: delete_all_cases must NOT run before import."""
        cases = [{"case_name": "Case A"}, {"case_name": "Case B"}]
        calls, results = self._run_import(monkeypatch, "upsert", cases)
        assert calls["delete_all"] == 0, (
            "upsert mode must not blanket-delete (P-Fix-UpsertKeepIds)"
        )
        assert calls["upsert"] == ["Case A", "Case B"]
        # All upserted by name (would be UPDATEs against a real DB)
        assert all(r.action == "updated" for r in results)

    def test_upsert_mode_stale_cleanup_after_upsert(self, monkeypatch):
        """Upsert mode: delete_stale_cases runs AFTER, with incoming names."""
        cases = [{"case_name": "Case A"}, {"case_name": "Case B"}]
        calls, _ = self._run_import(monkeypatch, "upsert", cases,
                                    stale_deleted=3)
        assert len(calls["delete_stale"]) == 1
        assert calls["delete_stale"][0] == {"Case A", "Case B"}
        # Stale cleanup result recorded
        # (reconcile triggered by stale_deleted > 0)
        assert calls["reconcile"] == 1

    def test_insert_mode_still_cleans_slate(self, monkeypatch):
        """Insert mode keeps legacy behavior: delete-all before import."""
        cases = [{"case_name": "Case A"}]
        calls, results = self._run_import(monkeypatch, "insert", cases)
        assert calls["delete_all"] == 1
        assert calls["insert"] == ["Case A"]
        # insert mode: no stale-name cleanup (everything was already deleted)
        assert calls["delete_stale"] == []

    def test_upsert_all_updated_skips_reconcile(self, monkeypatch):
        """0 inserts + 0 stale deleted → reconcile skipped (no stale refs)."""
        cases = [{"case_name": "Case A"}]
        calls, _ = self._run_import(monkeypatch, "upsert", cases,
                                    stale_deleted=0,
                                    upsert_actions={"Case A": "updated"})
        assert calls["reconcile"] == 0

    def test_upsert_new_inserts_trigger_reconcile(self, monkeypatch):
        """Genuinely new cases (INSERT) still trigger suite reconciliation."""
        cases = [{"case_name": "Brand New Case"}]
        calls, _ = self._run_import(monkeypatch, "upsert", cases,
                                    stale_deleted=0,
                                    upsert_actions={"Brand New Case": "inserted"})
        assert calls["reconcile"] == 1


class TestStaleCleanupBlockedByProfile:
    """stale_cleanup_blocked_by_profile: only partial profiles block cleanup.

    P-Fix-ProfileAwareStaleGuard (2026-09-12): debug/standard profiles
    generate a SUBSET of the full families, so their batch is NOT
    authoritative for "this case no longer exists".
    """

    @pytest.mark.parametrize("profile,blocked", [
        (None, False),        # legacy caller — authoritative (fail-open)
        ("full", False),      # authoritative profile
        ("Full", False),      # case-insensitive
        ("debug", True),
        ("standard", True),
        (" DEBUG ", True),    # whitespace-tolerant
        ("Standard", True),
        ("", False),          # unknown/empty → fail-open (cleanup allowed)
        ("bogus", False),     # unknown value → fail-open (cleanup allowed)
    ])
    def test_decision_table(self, profile, blocked):
        import semantic_harness._90_pipeline.case_importer as ci
        assert ci.stale_cleanup_blocked_by_profile(profile) is blocked


class TestListStaleCaseNames:
    """_list_stale_case_names: read-only report of DB names NOT in keep set."""

    def test_returns_only_names_absent_from_keep_set(self):
        import semantic_harness._90_pipeline.case_importer as ci

        rows = [("Case A",), ("Old LLM Case",), ("P56 Fault",)]

        class _Conn:
            def cursor(self):
                class _C:
                    def execute(self, sql, params):
                        assert "BaseIsDelete = 0" in sql  # read-only SELECT

                    def fetchall(self):
                        return rows
                return _C()

        stale = ci._list_stale_case_names(_Conn(), 1, {"Case A"})
        assert stale == {"Old LLM Case", "P56 Fault"}

    def test_null_names_map_to_empty_string(self):
        import semantic_harness._90_pipeline.case_importer as ci

        class _Conn:
            def cursor(self):
                class _C:
                    def execute(self, sql, params):
                        pass

                    def fetchall(self):
                        return [(None,), ("Kept",)]
                return _C()

        stale = ci._list_stale_case_names(_Conn(), 1, {"Kept"})
        assert stale == {""}


class TestProfileAwareStaleGuardImport:
    """import_cases(upsert): partial profiles SKIP delete_stale_cases."""

    def _run_import(self, monkeypatch, generation_profile, cases=None,
                    stale_deleted=0):
        """Run import_cases(upsert) with DB helpers patched; track calls."""
        import semantic_harness._90_pipeline.case_importer as ci

        cases = cases or [{"case_name": "Case A"}, {"case_name": "Case B"}]
        calls = {"delete_stale": [], "list_stale": 0}

        monkeypatch.setattr(ci, "_get_connection", lambda cs: _FakeConn())
        monkeypatch.setattr(ci, "_resolve_default_library_id",
                            lambda conn, pid: 0)
        monkeypatch.setattr(ci, "_resolve_default_account_id",
                            lambda conn, project_id=0: 0)
        monkeypatch.setattr(ci, "_build_module_library_map",
                            lambda conn, pid, cs, default_library_id=0,
                            account_id=0: {"": default_library_id})
        monkeypatch.setattr(ci, "_record_db_comparison_safe",
                            lambda *a, **k: None)
        monkeypatch.setattr(ci, "delete_stale_cases",
                            lambda conn, pid, keep: (
                                calls["delete_stale"].append(keep),
                                stale_deleted)[1])
        monkeypatch.setattr(ci, "_list_stale_case_names",
                            lambda conn, pid, keep: (
                                calls.__setitem__(
                                    "list_stale", calls["list_stale"] + 1),
                                {"Old LLM Case", "P56 Fault"})[1])
        monkeypatch.setattr(ci, "reconcile_suite_and_runhistory",
                            lambda conn, pid, **k: {"new_case_count": 0,
                                                    "suites_updated": 0,
                                                    "runhistory_invalidated": 0})
        monkeypatch.setattr(ci, "upsert_case",
                            lambda conn, case, pid, library_id=0, account_id=0,
                            precheck_map=None: ci.ImportResult(
                                case_name=case["case_name"], case_id="1",
                                action="updated"))
        monkeypatch.setattr(ci, "insert_case",
                            lambda conn, case, pid, library_id=0, account_id=0,
                            precheck_map=None: ci.ImportResult(
                                case_name=case["case_name"], case_id="2",
                                action="inserted"))
        monkeypatch.setattr(ci, "clean_stale_capabilities",
                            lambda conn, pn: {"stale_learned_deleted": 0,
                                              "open_gaps_deleted": 0})

        results = ci.import_cases(cases, 1, "upsert", "fake_conn_str",
                                  project_name="proj",
                                  generation_profile=generation_profile)
        return calls, results

    def test_debug_profile_skips_stale_delete(self, monkeypatch):
        calls, results = self._run_import(monkeypatch, "debug")
        assert calls["delete_stale"] == [], (
            "debug profile must NOT hard-delete stale cases"
        )
        assert calls["list_stale"] == 1  # preserved cases still reported
        skipped = [r for r in results if r.action == "skipped"]
        assert len(skipped) == 1
        assert "ProfileAwareStaleGuard" in skipped[0].reason

    def test_standard_profile_skips_stale_delete(self, monkeypatch):
        calls, results = self._run_import(monkeypatch, "standard")
        assert calls["delete_stale"] == []
        skipped = [r for r in results if r.action == "skipped"]
        assert len(skipped) == 1
        assert "'standard'" in skipped[0].reason

    def test_full_profile_still_cleans_stale(self, monkeypatch):
        calls, _ = self._run_import(monkeypatch, "full", stale_deleted=2)
        assert len(calls["delete_stale"]) == 1
        assert calls["list_stale"] == 0  # read-only report not needed

    def test_legacy_none_profile_still_cleans_stale(self, monkeypatch):
        """No profile passed (legacy callers) → cleanup runs (fail-open)."""
        calls, _ = self._run_import(monkeypatch, None, stale_deleted=2)
        assert len(calls["delete_stale"]) == 1
        assert calls["list_stale"] == 0


class TestDeleteStaleCases:
    """delete_stale_cases: only deletes DB cases NOT in the keep set."""

    def test_deletes_only_stale_ids(self, monkeypatch):
        import semantic_harness._90_pipeline.case_importer as ci

        # DB contains 3 cases: two kept by name, one stale
        rows = [(101, "Case A"), (202, "Case B"), (303, "Old Case")]

        class _FetchAllCursor:
            def execute(self, sql, params):
                pass

            def fetchall(self):
                return rows

        class _FetchAllConn:
            def cursor(self):
                return _FetchAllCursor()

        deleted_ids = []
        monkeypatch.setattr(
            ci, "delete_cases_by_ids",
            lambda conn, ids: (deleted_ids.extend(ids), len(ids))[1],
        )
        n = ci.delete_stale_cases(_FetchAllConn(), 1, {"Case A", "Case B"})
        assert n == 1
        assert deleted_ids == [303]

    def test_no_stale_cases_no_delete(self, monkeypatch):
        import semantic_harness._90_pipeline.case_importer as ci

        rows = [(101, "Case A"), (202, "Case B")]

        class _FetchAllCursor:
            def execute(self, sql, params):
                pass

            def fetchall(self):
                return rows

        class _FetchAllConn:
            def cursor(self):
                return _FetchAllCursor()

        called = []
        monkeypatch.setattr(
            ci, "delete_cases_by_ids",
            lambda conn, ids: called.append(ids) or 0,
        )
        n = ci.delete_stale_cases(_FetchAllConn(), 1, {"Case A", "Case B"})
        assert n == 0
        assert called == []


class TestImportCasesPerModuleLibraryAssignment:
    """Verify import_cases routes library_id per-case based on module."""

    def test_per_case_library_id_used_in_upsert(self):
        """In incremental mode, upsert_case receives the per-module library_id."""
        from semantic_harness._90_pipeline.case_importer import import_cases
        from unittest.mock import patch, MagicMock

        mock_conn = MagicMock()
        # module_library_map returned by _build_module_library_map
        fake_map = {"": 1, "Home": 100, "Account": 200}
        with patch("semantic_harness._90_pipeline.case_importer._get_connection",
                   return_value=mock_conn):
            with patch("semantic_harness._90_pipeline.case_importer._resolve_default_library_id",
                       return_value=1):
                with patch("semantic_harness._90_pipeline.case_importer._resolve_default_account_id",
                           return_value=1):
                    with patch("semantic_harness._90_pipeline.case_importer._build_module_library_map",
                               return_value=fake_map) as mock_build:
                        with patch("semantic_harness._90_pipeline.case_importer.upsert_case") as mock_upsert:
                            mock_upsert.return_value = MagicMock(
                                case_name="case", case_id="1", action="inserted", reason=""
                            )
                            with patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe"):
                                with patch("semantic_harness._90_pipeline.case_importer._project_display_name",
                                           return_value="test_project"):
                                    import_cases(
                                        cases=[
                                            {"case_name": "case_a", "module": "Home"},
                                            {"case_name": "case_b", "module": "Account"},
                                            {"case_name": "case_c"},  # no module → default
                                        ],
                                        project_id=1,
                                        mode="incremental",
                                        conn_str="fake",
                                        change_impact_report={"affected_case_ids": []},
                                    )
        # _build_module_library_map called once with the right args
        mock_build.assert_called_once()
        # Three upsert calls, each with the right per-case library_id
        assert mock_upsert.call_count == 3
        # First call: Home → library_id=100
        _, kwargs_0 = mock_upsert.call_args_list[0]
        assert kwargs_0["library_id"] == 100
        # Second call: Account → library_id=200
        _, kwargs_1 = mock_upsert.call_args_list[1]
        assert kwargs_1["library_id"] == 200
        # Third call: no module → default library_id=1
        _, kwargs_2 = mock_upsert.call_args_list[2]
        assert kwargs_2["library_id"] == 1

    def test_per_case_library_id_used_in_insert_mode(self):
        """In insert mode, insert_case receives the per-module library_id."""
        from semantic_harness._90_pipeline.case_importer import import_cases
        from unittest.mock import patch, MagicMock

        mock_conn = MagicMock()
        fake_map = {"": 1, "Home": 100}
        with patch("semantic_harness._90_pipeline.case_importer._get_connection",
                   return_value=mock_conn):
            with patch("semantic_harness._90_pipeline.case_importer._resolve_default_library_id",
                       return_value=1):
                with patch("semantic_harness._90_pipeline.case_importer._resolve_default_account_id",
                           return_value=1):
                    with patch("semantic_harness._90_pipeline.case_importer._build_module_library_map",
                               return_value=fake_map):
                        with patch("semantic_harness._90_pipeline.case_importer.delete_all_cases",
                                   return_value=0):
                            with patch("semantic_harness._90_pipeline.case_importer.insert_case") as mock_insert:
                                mock_insert.return_value = MagicMock(
                                    case_name="case", case_id="1", action="inserted", reason=""
                                )
                                with patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe"):
                                    with patch("semantic_harness._90_pipeline.case_importer._project_display_name",
                                               return_value="test_project"):
                                        with patch("semantic_harness._90_pipeline.case_importer.reconcile_suite_and_runhistory",
                                                   return_value={"new_case_count": 0, "suites_updated": 0,
                                                                  "runhistory_invalidated": 0}):
                                            import_cases(
                                                cases=[
                                                    {"case_name": "case_a", "module": "Home"},
                                                    {"case_name": "case_b"},  # no module → default
                                                ],
                                                project_id=1,
                                                mode="insert",
                                                conn_str="fake",
                                            )
        assert mock_insert.call_count == 2
        # Home → 100
        _, kwargs_0 = mock_insert.call_args_list[0]
        assert kwargs_0["library_id"] == 100
        # No module → default 1
        _, kwargs_1 = mock_insert.call_args_list[1]
        assert kwargs_1["library_id"] == 1


# ── P-Fix-ProjectScopedAccount: project-scoped account resolution ────────────

class _FakeCursorReplay:
    """Cursor stub that replays queued query results and records SQL.

    Renamed from _FakeCursor (P-Fix-VariableSuiteId, 2026-09-02): this late
    definition shadowed the minimal _FakeCursor at the top of the file and
    broke every earlier test that instantiated _FakeConn() /
    _FakeConn(rowcount_sequence=...) with the wrong signature.

    Both fetchone() and fetchall() consume from the same FIFO queue so tests
    can queue results in query order regardless of the fetch method used.
    A queued list is returned as-is by fetchall(); a queued tuple/scalar is
    wrapped for fetchall and unwrapped for fetchone.
    """

    def __init__(self, results):
        self._results = list(results)
        self.queries = []

    def execute(self, sql, params=()):
        self.queries.append((sql, params))

    def _next(self):
        return self._results.pop(0) if self._results else None

    def fetchone(self):
        item = self._next()
        if isinstance(item, list):
            return item[0] if item else None
        return item

    def fetchall(self):
        item = self._next()
        if isinstance(item, list):
            return item
        return [item] if item is not None else []


class _FakeConnReplay:
    def __init__(self, results):
        self._cursor = _FakeCursorReplay(results)

    def cursor(self):
        return self._cursor


class TestResolveDefaultAccountProjectScoped:
    """P-Fix-ProjectScopedAccount (2026-09-01): account resolution must be
    scoped to the importing project's environments. Previously the global
    resolver returned the platform "Local Dev" admin account for DealForce
    cases, so every case logged into Testing Coworker instead of the SUT.
    """

    def test_project_scoped_default_account_preferred(self, monkeypatch):
        """When the project has environments, the IsDefault account under a
        project environment wins over the global HARNESS_LOGIN_USER match."""
        monkeypatch.setenv("HARNESS_LOGIN_USER", "admin")
        # Query sequence:
        #   1. Environment WHERE ProjectId → [(2001,)]
        #   2. HARNESS_LOGIN_USER under project envs → None (no match)
        #   3. IsDefault non-placeholder under project envs → [(3001,)]
        conn = _FakeConnReplay([[(2001,)], None, [(3001,)]])
        account_id = _resolve_default_account_id(conn, project_id=1001)
        assert account_id == 3001
        # The account query must be scoped to the project environment
        sql, params = conn._cursor.queries[2]
        assert "EnvironmentId IN" in sql
        assert 2001 in params

    def test_project_scoped_harness_login_user_match(self, monkeypatch):
        """HARNESS_LOGIN_USER resolves first when an account with that name
        exists under one of the project's environments."""
        monkeypatch.setenv("HARNESS_LOGIN_USER", "jun.lu@centific.com")
        conn = _FakeConnReplay([[(2001,)], [(5001,)]])
        account_id = _resolve_default_account_id(conn, project_id=1001)
        assert account_id == 5001
        sql, params = conn._cursor.queries[1]
        assert "EnvironmentId IN" in sql
        assert "LOWER(AccountName)" in sql

    def test_falls_back_to_non_default_project_account(self, monkeypatch):
        """When the project env has no IsDefault account, any non-placeholder
        account under the project envs is used (never a foreign-project one)."""
        monkeypatch.delenv("HARNESS_LOGIN_USER", raising=False)
        # 1. envs → [(2001,)]  2. IsDefault → None  3. any → [(6001,)]
        conn = _FakeConnReplay([[(2001,)], None, [(6001,)]])
        account_id = _resolve_default_account_id(conn, project_id=1001)
        assert account_id == 6001

    def test_legacy_global_fallback_when_no_project_envs(self, monkeypatch):
        """Projects without environments keep the legacy global resolution
        (HARNESS_LOGIN_USER → ai_test → global default)."""
        monkeypatch.setenv("HARNESS_LOGIN_USER", "admin")
        # 1. envs → []  2. global HARNESS_LOGIN_USER → [(7001,)]
        conn = _FakeConnReplay([[], [(7001,)]])
        account_id = _resolve_default_account_id(conn, project_id=1001)
        assert account_id == 7001
        sql, _ = conn._cursor.queries[1]
        assert "EnvironmentId" not in sql

    def test_project_id_zero_uses_legacy_global_path(self, monkeypatch):
        """project_id=0 (legacy callers) skips the project-scoped queries."""
        monkeypatch.delenv("HARNESS_LOGIN_USER", raising=False)
        # Legacy sequence: ai_test → None; global default → [(8001,)]
        conn = _FakeConnReplay([None, [(8001,)]])
        account_id = _resolve_default_account_id(conn)
        assert account_id == 8001
        # No Environment table query should have run
        assert all("FROM Environment " not in q[0] for q in conn._cursor.queries)


# ── P-Fix-SuiteCurationPreserve: surgical suite reconciliation ───────────────

class _ReconcileCursor:
    """SQL-marker-keyed fake cursor for reconcile_suite_and_runhistory tests.

    SELECT results are keyed by a distinctive SQL substring (resolved lazily
    in fetchall() against the most recent execute()); UPDATE statements are
    recorded in ``updates`` as (sql, params) pairs and consume
    ``update_rowcounts`` FIFO for the ``rowcount`` property.
    """

    def __init__(self, select_results, update_rowcounts=None):
        self._select_results = select_results
        self._update_rowcounts = list(update_rowcounts or [])
        self.updates = []
        self._last_sql = ""
        self._rowcount = 0

    def execute(self, sql, params=()):
        self._last_sql = sql
        if sql.lstrip().upper().startswith("UPDATE"):
            self.updates.append((sql, params))
            self._rowcount = (
                self._update_rowcounts.pop(0) if self._update_rowcounts else 1)

    @property
    def rowcount(self):
        return self._rowcount

    def fetchall(self):
        for marker, rows in self._select_results.items():
            if marker in self._last_sql:
                return rows
        return []

    def fetchone(self):
        return None


class _ReconcileConn:
    def __init__(self, select_results, update_rowcounts=None):
        self._cursor = _ReconcileCursor(select_results, update_rowcounts)
        self.commits = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1


class TestReconcileSuiteAndRunhistorySurgical:
    """P-Fix-SuiteCurationPreserve: reconcile must NOT blanket-overwrite
    curated suite memberships with the full project case list."""

    MARK_CASES = "FROM TestCaseEntity "
    MARK_SUITES = "FROM SuiteEntity"
    MARK_HISTORY = "FROM TestCaseRunHistoryEntity"

    def _conn(self, cases, suites, pending_history, update_rowcounts=None):
        return _ReconcileConn(
            {
                self.MARK_CASES: cases,
                self.MARK_SUITES: suites,
                self.MARK_HISTORY: pending_history,
            },
            update_rowcounts=update_rowcounts,
        )

    @staticmethod
    def _suite_updates(cursor):
        return [(s, p) for s, p in cursor.updates if "SuiteEntity" in s]

    @staticmethod
    def _history_updates(cursor):
        return [(s, p) for s, p in cursor.updates
                if "TestCaseRunHistoryEntity" in s]

    def test_upsert_preserves_curated_members(self):
        """Upsert mode: alive members untouched, dead dropped, new inserts
        NOT auto-added, unchanged suites not rewritten."""
        import semantic_harness._90_pipeline.case_importer as ci
        # Alive: 3 curated cases + 1 newly imported (in no suite).
        cases = [(101, "Alpha"), (102, "Beta"), (103, "Gamma"),
                 (104, "New Imported")]
        suites = [(9001, "101,103"), (9002, "101,999")]  # 999 was deleted
        conn = self._conn(cases, suites, [])
        rec = ci.reconcile_suite_and_runhistory(conn, 1)
        suite_updates = self._suite_updates(conn._cursor)
        assert len(suite_updates) == 1, "only the stale suite may be touched"
        assert suite_updates[0][1] == ("101", 9002)
        assert rec["suites_updated"] == 1
        assert rec["suite_members_dropped"] == 1
        assert rec["new_case_count"] == 4
        # Newly imported case 104 must NOT be auto-added anywhere.
        assert all("104" not in p[0] for p, _ in suite_updates)

    def test_replace_flow_remaps_dead_members_by_name(self):
        """Replace flow: old member id remapped to the re-inserted case id
        via the pre-delete name snapshot."""
        import semantic_harness._90_pipeline.case_importer as ci
        # Old case 555 ("Beta") was hard-deleted and re-inserted as 102.
        cases = [(101, "Alpha"), (102, "Beta")]
        suites = [(9001, "101,555")]
        conn = self._conn(cases, suites, [])
        rec = ci.reconcile_suite_and_runhistory(
            conn, 1, pre_delete_case_names={"555": "Beta"})
        suite_updates = self._suite_updates(conn._cursor)
        assert len(suite_updates) == 1
        assert suite_updates[0][1] == ("101,102", 9001)
        assert rec["suite_members_dropped"] == 0

    def test_replace_flow_drops_members_without_name_match(self):
        """Dead members whose name no longer exists are dropped (not
        replaced with garbage)."""
        import semantic_harness._90_pipeline.case_importer as ci
        cases = [(101, "Alpha")]
        suites = [(9001, "101,555")]
        conn = self._conn(cases, suites, [])
        rec = ci.reconcile_suite_and_runhistory(
            conn, 1, pre_delete_case_names={"555": "Gone Forever"})
        suite_updates = self._suite_updates(conn._cursor)
        assert suite_updates[0][1] == ("101", 9001)
        assert rec["suite_members_dropped"] == 1

    def test_unchanged_suites_not_rewritten(self):
        """A suite whose membership is fully valid gets NO update."""
        import semantic_harness._90_pipeline.case_importer as ci
        cases = [(101, "Alpha"), (102, "Beta")]
        suites = [(9001, "101,102")]
        conn = self._conn(cases, suites, [])
        rec = ci.reconcile_suite_and_runhistory(conn, 1)
        assert conn._cursor.updates == []
        assert rec["suites_updated"] == 0

    def test_pending_runhistory_of_alive_cases_not_invalidated(self):
        """Upsert mode keeps case ids — pending runs of kept cases must
        stay schedulable (the old code killed them project-wide)."""
        import semantic_harness._90_pipeline.case_importer as ci
        cases = [(101, "Alpha")]
        pending = [(8001, 101)]
        conn = self._conn(cases, [], pending)
        rec = ci.reconcile_suite_and_runhistory(conn, 1)
        assert self._history_updates(conn._cursor) == []
        assert rec["runhistory_invalidated"] == 0

    def test_dead_pending_runhistory_invalidated(self):
        """Pending RunHistory rows whose TestCaseId is gone are closed so
        AutoJob stops failing with 'TestCase not found'."""
        import semantic_harness._90_pipeline.case_importer as ci
        cases = [(101, "Alpha")]
        pending = [(8001, 101), (8002, 999)]
        conn = self._conn(cases, [], pending, update_rowcounts=[1])
        rec = ci.reconcile_suite_and_runhistory(conn, 1)
        hist = self._history_updates(conn._cursor)
        assert len(hist) == 1
        assert "8002" in hist[0][0]
        assert "8001" not in hist[0][0]
        assert rec["runhistory_invalidated"] == 1

