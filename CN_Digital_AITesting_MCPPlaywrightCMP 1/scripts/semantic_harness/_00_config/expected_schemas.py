"""Expected DB schemas for harness table validation.

Per spec §9.4: each module that queries the DB declares its expected
schemas here. At module import time, ``schema_cache.validate_all_tables``
cross-checks these against ``INFORMATION_SCHEMA.COLUMNS`` and raises
``SchemaDriftError`` on drift (case-sensitive per spec §11.1).

The column names below are sourced from the OLD ``runtime_enricher.py``
SELECT statements — they are the columns actually queried by the
``fetch_*`` functions in ``_05_runtime/db/queries.py``. If the DB schema
drifts (column renamed/dropped), validation catches it at import time
rather than at runtime (per spec §1.1 struggle point D1).

This dict is the single source of truth for "which columns does the
harness expect?" — never duplicate these lists in other modules.
"""
from __future__ import annotations

from typing import Dict, List

__all__ = ["_EXPECTED_SCHEMAS"]

# ── Expected schemas for the 5 harness DB tables ──────────────────────────
#
# Column names are case-sensitive (per spec §11.1) — they MUST match
# INFORMATION_SCHEMA.COLUMNS exactly. Sourced from the SELECT statements
# in _05_runtime/db/queries.py (which mirror the OLD runtime_enricher.py).
#
# Notes:
# - BaseIsDelete / BaseCreateTime are YiSha framework columns present on
#   every entity table (soft-delete flag + creation timestamp).
# - LEFT(col, N) AS col aliases preserve the original column name in the
#   query result — the schema validation checks the underlying column,
#   not the alias.
_EXPECTED_SCHEMAS: Dict[str, List[str]] = {
    # TestCaseRunHistoryEntity — fetched by fetch_run_history
    # Used for: case_name → latest RunGuid mapping (Pass 1)
    "TestCaseRunHistoryEntity": [
        "TestName",
        "RunGuid",
        "RunStatus",
        "BaseCreateTime",
        "TestCaseId",
        "SuiteId",
        "IssueSummary",
        "AiSuggestion",
        "ProjectId",
        "BaseIsDelete",
    ],

    # DebugInfoEntity — fetched by fetch_debug_info
    # Used for: per-step debug/error/warn signals (Pass 2)
    "DebugInfoEntity": [
        "RunGuid",
        "StepNo",
        "Category",
        "Severity",
        "Message",
        "Detail",
        "Suggestion",
        "ExpectedValue",
        "ActualValue",
        "StackTrace",
        "ProviderTestCaseName",
        "ProviderStepNo",
        "Id",
        "BaseIsDelete",
    ],

    # ExecutionTraceEntity — fetched by fetch_execution_trace
    # Used for: per-run execution timeline (Pass 2)
    "ExecutionTraceEntity": [
        "RunGuid",
        "Phase",
        "Status",
        "DurationMs",
        "ErrorMessage",
        "InputSnapshot",
        "OutputSnapshot",
        "Suggestion",
        "StartTime",
        "EndTime",
        "BaseCreateTime",
        "BaseIsDelete",
    ],

    # TestCaseRunResultEntity — fetched by fetch_run_results
    # Used for: per-step ActualResult (base64-encoded JSON, decoded at
    # fetch time) + ExpectResult (Pass 2)
    "TestCaseRunResultEntity": [
        "RunGuid",
        "TestSteps",
        "ActualResult",
        "ExpectResult",
        "BaseIsDelete",
    ],

    # CapabilityGapEntity — fetched by fetch_capability_gaps
    # Used for: proactive gap prediction (Pass 3) + reverse-map of
    # affected cases/steps.
    "CapabilityGapEntity": [
        "Id",
        "Project",
        "Context",
        "Action",
        "TargetType",
        "GapType",
        "OccurrenceCount",
        "ErrorPattern",
        "RootCauseCode",
        "Status",
        "IsCascadedFailure",
        "RootStepNo",
        "StepNo",
        "RunGuid",
        "IntentSnippet",
        "PageUrl",
        "DomSummary",
        "BaseCreateTime",
        "BaseIsDelete",
    ],
}
