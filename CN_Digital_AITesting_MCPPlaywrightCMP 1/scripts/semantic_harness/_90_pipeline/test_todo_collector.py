"""Unit tests for TodoCollector stale-gap auto-resolution (F5).

Spec: harness-console-todo-autoclose — pipeline must auto-resolve open
CapabilityGap rows that were re-measured this run but no longer re-occur,
so the HarnessConsole "Action Items" list reflects the CURRENT state
instead of accumulating stale todos forever.

Safety properties under test:
  1. Only collector-managed gap types (4/5/6/7) are auto-resolved.
  2. Only gap types whose report file was present this run (measured)
     are auto-resolved — a missing report must NOT resolve its rows.
  3. Rows that re-occur this run (key in current_keys) are NOT resolved.
  4. When the open-gap listing fails, nothing is resolved.

Run:
    python -m semantic_harness._90_pipeline.test_todo_collector
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from semantic_harness._90_pipeline import todo_collector  # noqa: E402


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = str(json_data)

    def json(self):
        if self._json_data is None:
            raise ValueError("no json")
        return self._json_data


class _FakeRequests:
    """Minimal stand-in for the requests module (GET/POST recording)."""

    def __init__(self):
        self.get_calls = []
        self.post_calls = []
        self.get_responses = []  # queued _FakeResponse per GET call
        self.post_response = _FakeResponse(200, {"Tag": 1, "Data": True})

    def get(self, url, params=None, timeout=None):
        self.get_calls.append((url, params))
        if self.get_responses:
            return self.get_responses.pop(0)
        return _FakeResponse(200, [])

    def post(self, url, json=None, timeout=None):
        self.post_calls.append((url, json))
        return self.post_response


def _open_row(row_id, gap_type, context, action):
    return {
        "Id": row_id,
        "Project": "p1",
        "GapType": gap_type,
        "Context": context,
        "Action": action,
        "Status": "open",
    }


class TestAutoResolveStaleGaps(unittest.TestCase):
    def setUp(self):
        self._fake = _FakeRequests()
        self._orig_requests = todo_collector.requests
        self._orig_has = todo_collector._HAS_REQUESTS
        todo_collector.requests = self._fake
        todo_collector._HAS_REQUESTS = True

    def tearDown(self):
        todo_collector.requests = self._orig_requests
        todo_collector._HAS_REQUESTS = self._orig_has

    def test_resolves_only_stale_measured_managed_rows(self):
        """Stale row → resolved; re-occurring / unmeasured / non-managed
        / other-source rows → untouched."""
        rows = [
            # STALE: GapType 7 measured, key absent from current_keys
            _open_row(101, 7, "dry_run", "caseA"),
            # RE-OCCURRING: GapType 7 measured, key present
            _open_row(102, 7, "dry_run", "caseB"),
            # NOT MEASURED: GapType 4 report missing this run
            _open_row(103, 4, "coverage", "SomePage"),
            # NON-MANAGED: GapType 8 reported by case_semantic_auditor
            _open_row(104, 8, "llm_fallback", "caseX#step2"),
            # NON-MANAGED: GapType 1 reported by MCP runtime
            _open_row(105, 1, "page", "iframe"),
        ]
        self._fake.get_responses.append(
            _FakeResponse(200, {"Tag": 1, "Data": rows})
        )
        current_keys = {(7, "dry_run", "caseB")}
        measured = {7}  # only dry-run report present this run

        resolved = todo_collector._auto_resolve_stale_gaps(
            "p1", current_keys, measured, "http://localhost:5001",
        )

        self.assertEqual(resolved, 1)
        resolve_calls = [
            c for c in self._fake.post_calls if c[0].endswith("/resolve")
        ]
        self.assertEqual(len(resolve_calls), 1)
        url, body = resolve_calls[0]
        self.assertEqual(body, {"id": 101, "resolvedBy": "todo-collector"})

    def test_nothing_resolved_when_listing_fails(self):
        """Backend offline / non-200 → skip auto-resolution entirely."""
        self._fake.get_responses.append(_FakeResponse(503, None))
        resolved = todo_collector._auto_resolve_stale_gaps(
            "p1", set(), {7}, "http://localhost:5001",
        )
        self.assertEqual(resolved, 0)
        self.assertFalse(
            any(c[0].endswith("/resolve") for c in self._fake.post_calls)
        )

    def test_nothing_resolved_when_measured_types_empty(self):
        """No report files measured → no auto-resolution attempted (and
        no GET is even issued)."""
        resolved = todo_collector._auto_resolve_stale_gaps(
            "p1", set(), set(), "http://localhost:5001",
        )
        self.assertEqual(resolved, 0)
        self.assertEqual(self._fake.get_calls, [])

    def test_list_open_gaps_parses_tdata_and_raw_list(self):
        """Backend TData shape {"Tag":1,"Data":[...]} and raw list both
        parse; camelCase 'data' tolerated."""
        for payload in (
            {"Tag": 1, "Data": [_open_row(1, 7, "dry_run", "a")]},
            [_open_row(1, 7, "dry_run", "a")],
            {"tag": 1, "data": [_open_row(1, 7, "dry_run", "a")]},
        ):
            self._fake.get_responses.append(_FakeResponse(200, payload))
            rows = todo_collector._list_open_gaps(
                "p1", "http://localhost:5001",
            )
            self.assertIsNotNone(rows)
            self.assertEqual(len(rows), 1)

    def test_unexpected_json_shape_returns_none(self):
        self._fake.get_responses.append(_FakeResponse(200, {"Tag": 0}))
        rows = todo_collector._list_open_gaps("p1", "http://localhost:5001")
        self.assertIsNone(rows)


class TestCollectTodosClosedLoop(unittest.TestCase):
    """End-to-end through collect_todos with report files on disk."""

    def setUp(self):
        self._fake = _FakeRequests()
        self._orig_requests = todo_collector.requests
        self._orig_has = todo_collector._HAS_REQUESTS
        todo_collector.requests = self._fake
        todo_collector._HAS_REQUESTS = True
        self._tmp = tempfile.TemporaryDirectory()
        self._harness_dir = Path(self._tmp.name)

    def tearDown(self):
        todo_collector.requests = self._orig_requests
        todo_collector._HAS_REQUESTS = self._orig_has
        self._tmp.cleanup()

    def _write_json(self, name, data):
        (self._harness_dir / name).write_text(
            __import__("json").dumps(data), encoding="utf-8",
        )

    def test_dry_run_report_drives_stale_resolution(self):
        """A previously-failed case that no longer fails gets its open
        gap auto-resolved; the still-failing case's gap stays open."""
        # dry_run_report.json: only caseB fails this run
        self._write_json(
            "dry_run_report.json",
            {"total_cases": 2, "passed": 1, "failed": 1,
             "failures": [{"case_name": "caseB", "error": "boom"}]},
        )
        # Backend open rows: caseA (now passing → stale) + caseB (still
        # failing → keep open)
        self._fake.get_responses.append(_FakeResponse(200, {
            "Tag": 1,
            "Data": [
                _open_row(201, 7, "dry_run", "caseA"),
                _open_row(202, 7, "dry_run", "caseB"),
            ],
        }))

        counts = todo_collector.collect_todos(
            "p1", self._harness_dir, "run-1", "http://localhost:5001",
        )

        self.assertEqual(counts["DryRunFailure"], 1)
        self.assertEqual(counts["AutoResolvedStale"], 1)
        resolve_calls = [
            c for c in self._fake.post_calls if c[0].endswith("/resolve")
        ]
        self.assertEqual(len(resolve_calls), 1)
        self.assertEqual(resolve_calls[0][1]["id"], 201)
        # caseB's gap was re-recorded this run (upsert)
        record_calls = [
            c for c in self._fake.post_calls if c[0].endswith("/record")
        ]
        self.assertEqual(len(record_calls), 1)
        self.assertEqual(record_calls[0][1]["Action"], "caseB")

    def test_missing_report_leaves_its_gaps_untouched(self):
        """No dry_run_report.json on disk → GapType 7 rows must NOT be
        auto-resolved (not measured)."""
        # Only coverage report present
        self._write_json(
            "coverage_gap_report.json",
            {"gaps": [{"page": "Page1", "component_coverage": 0.2}]},
        )
        self._fake.get_responses.append(_FakeResponse(200, {
            "Tag": 1,
            "Data": [
                _open_row(301, 7, "dry_run", "caseA"),  # unmeasured type
                _open_row(302, 4, "coverage", "Page2"),  # stale coverage
            ],
        }))

        counts = todo_collector.collect_todos(
            "p1", self._harness_dir, "run-1", "http://localhost:5001",
        )

        self.assertEqual(counts["AutoResolvedStale"], 1)
        resolve_calls = [
            c for c in self._fake.post_calls if c[0].endswith("/resolve")
        ]
        self.assertEqual(len(resolve_calls), 1)
        self.assertEqual(resolve_calls[0][1]["id"], 302)

    def test_keys_use_truncated_action_to_match_db_rows(self):
        """Long case names are truncated to 64 chars on BOTH the record
        POST and the current-key set, so stale detection still matches."""
        long_name = "x" * 100
        self._write_json(
            "dry_run_report.json",
            {"failures": [{"case_name": long_name, "error": "e"}]},
        )
        self._fake.get_responses.append(_FakeResponse(200, {
            "Tag": 1,
            "Data": [_open_row(401, 7, "dry_run", "x" * 64)],
        }))

        counts = todo_collector.collect_todos(
            "p1", self._harness_dir, "run-1", "http://localhost:5001",
        )

        # The open row (Action truncated to 64 x's) re-occurs this run →
        # NOT stale → not resolved.
        self.assertEqual(counts["AutoResolvedStale"], 0)
        self.assertFalse(
            any(c[0].endswith("/resolve") for c in self._fake.post_calls)
        )


if __name__ == "__main__":
    unittest.main()
