"""Unit tests for streaming case generation (SubTask 5.1).

Verifies the spec Phase 5 "Streaming case generation" contract:

  1. ``stream_cases_to_disk`` yields batches of ``batch_size`` cases
     (default 50). With 200 cases + batch_size=50, exactly 4 batches
     are yielded (Test 1).
  2. Each batch is flushed to disk immediately — the JSONL file grows
     by ~batch_size cases per yield (Test 2).
  3. Streaming produces the same total case count as the non-streaming
     path (``generate_case_matrix``) — preserves the 222/222 baseline
     when called on the real testing_coworker ontology (Test 3).

  4. ``generate_case_matrix(stream=True)`` delegates to the streaming
     path and reports ``streamed_total_cases`` (Test 4).

The tests use mocks for the LLM client (rule-based fallback path) and
the REAL testing_coworker ontology.yaml for the 222-baseline check
(located at config/scan_profiles/testing_coworker.ontology.yaml).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_05_ontology/test_case_streaming.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_case_streaming -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# CMP repo root (parents[3] = codenew/CN_Digital_AITesting_MCPPlaywrightCMP)
# for locating the real testing_coworker.ontology.yaml + scan_profiles.
_CMP_ROOT = Path(__file__).resolve().parents[3]
_REAL_ONT = _CMP_ROOT / "config" / "scan_profiles" / "testing_coworker.ontology.yaml"

from semantic_harness._05_ontology.case_matrix_generator import (  # noqa: E402
    DEFAULT_STREAM_BATCH_SIZE,
    derive_user_tasks,
    extract_scenarios,
    generate_case_matrix,
    generate_matrix,
    load_ontology,
    stream_cases_to_disk,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _make_fake_case(idx: int) -> Dict[str, Any]:
    """Build a minimal case dict for streaming tests."""
    return {
        "case_id": f"case_{idx}",
        "user_task": "run-pass",
        "scenario": f"/page_{idx % 4}",
        "target_url": f"/page_{idx % 4}",
        "expected_steps": ["navigate", "click"],
        "expected_entities": ["Entity"],
        "source": "rule_based",
        "boundary_kind": "normal",
        "case_type": "matrix",
    }


def _stream_with_mock_cases(
    output_path: Path,
    n_cases: int,
    batch_size: int = 50,
) -> List[List[Dict[str, Any]]]:
    """Run stream_cases_to_disk with a mocked matrix of n_cases cases.

    Patches ``generate_matrix`` to return n_cases fake cases (so we
    control the count) and ``enhance_with_llm`` /
    ``enhance_cross_page_with_llm`` / ``deduplicate_cases`` to no-ops
    (so the case set is exactly the fakes). Returns the list of
    yielded batches.
    """
    fakes = [_make_fake_case(i) for i in range(n_cases)]
    noop = lambda *a, **k: None  # noqa: E731 — test-only noop

    def _fake_dedup(cases):
        return cases, {
            "total_before_dedup": len(cases),
            "total_after_dedup": len(cases),
            "duplicates_removed": 0,
            "duplicates_removed_by_case_type": {},
        }

    with patch(
        "semantic_harness._05_ontology.case_matrix_generator.generate_matrix",
        return_value=fakes,
    ), patch(
        "semantic_harness._05_ontology.case_matrix_generator.enhance_with_llm",
        side_effect=noop,
    ), patch(
        "semantic_harness._05_ontology.case_matrix_generator."
        "enhance_cross_page_with_llm",
        side_effect=noop,
    ), patch(
        "semantic_harness._05_ontology.case_matrix_generator.deduplicate_cases",
        side_effect=_fake_dedup,
    ):
        return list(stream_cases_to_disk(
            ontology=None,  # axes are mocked; ontology unused
            output_path=output_path,
            batch_size=batch_size,
        ))


def _read_jsonl_cases(path: Path) -> List[Dict[str, Any]]:
    """Read a streamed JSONL file: skip the _meta header, return cases."""
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if obj.get("_meta"):
            continue
        out.append(obj)
    return out


# ── Test 1: stream_cases_to_disk yields batches of 50 ──────────────────────


class TestStreamBatchSize(unittest.TestCase):
    """Test 1: stream_cases_to_disk yields batches of 50."""

    def test_yields_4_batches_of_50_for_200_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "cases.jsonl"
            batches = _stream_with_mock_cases(
                out_path, n_cases=200, batch_size=50,
            )
            # 200 / 50 = 4 batches.
            self.assertEqual(len(batches), 4)
            # Each of the first 3 batches is exactly 50; the last may
            # be smaller (here 200 is divisible so all are 50).
            for batch in batches:
                self.assertEqual(len(batch), 50)

    def test_default_batch_size_is_50(self):
        self.assertEqual(DEFAULT_STREAM_BATCH_SIZE, 50)

    def test_last_batch_smaller_when_not_divisible(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "cases.jsonl"
            batches = _stream_with_mock_cases(
                out_path, n_cases=210, batch_size=50,
            )
            # 210 / 50 = 4 full batches + 1 partial of 10.
            self.assertEqual(len(batches), 5)
            self.assertEqual(len(batches[0]), 50)
            self.assertEqual(len(batches[-1]), 10)

    def test_batch_size_1_yields_one_case_per_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "cases.jsonl"
            batches = _stream_with_mock_cases(
                out_path, n_cases=5, batch_size=1,
            )
            self.assertEqual(len(batches), 5)
            for batch in batches:
                self.assertEqual(len(batch), 1)

    def test_batch_size_lt_1_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "cases.jsonl"
            with self.assertRaises(ValueError):
                list(stream_cases_to_disk(
                    ontology=None, output_path=out_path, batch_size=0,
                ))


# ── Test 2: each batch flushed to disk immediately ─────────────────────────


class TestStreamFlushPerBatch(unittest.TestCase):
    """Test 2: each batch is flushed to disk before the next is yielded."""

    def test_file_grows_by_batch_size_per_yield(self):
        """After each yield, the file should contain the cases yielded so far.

        We pause the generator between yields + read the file. Each
        yield should have appended exactly batch_size cases (the
        generator flushes before yielding).
        """
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "cases.jsonl"
            fakes = [_make_case_for_flush(i) for i in range(150)]

            noop = lambda *a, **k: None  # noqa: E731

            def _fake_dedup(cases):
                return cases, {
                    "total_before_dedup": len(cases),
                    "total_after_dedup": len(cases),
                    "duplicates_removed": 0,
                    "duplicates_removed_by_case_type": {},
                }

            with patch(
                "semantic_harness._05_ontology.case_matrix_generator."
                "generate_matrix",
                return_value=fakes,
            ), patch(
                "semantic_harness._05_ontology.case_matrix_generator."
                "enhance_with_llm",
                side_effect=noop,
            ), patch(
                "semantic_harness._05_ontology.case_matrix_generator."
                "enhance_cross_page_with_llm",
                side_effect=noop,
            ), patch(
                "semantic_harness._05_ontology.case_matrix_generator."
                "deduplicate_cases",
                side_effect=_fake_dedup,
            ):
                gen = stream_cases_to_disk(
                    ontology=None, output_path=out_path, batch_size=50,
                )
                # Pull the first batch — file should now have 50 cases.
                first = next(gen)
                self.assertEqual(len(first), 50)
                # The file may not have been fully flushed to the OS
                # buffer until the with-block exits, but flush() should
                # push the bytes to the file. Read what's there.
                cases_so_far = _read_jsonl_cases(out_path)
                self.assertEqual(
                    len(cases_so_far), 50,
                    f"after 1st yield expected 50 cases on disk, "
                    f"got {len(cases_so_far)}",
                )
                # Pull the second batch — file should have 100 cases.
                second = next(gen)
                self.assertEqual(len(second), 50)
                cases_so_far = _read_jsonl_cases(out_path)
                self.assertEqual(len(cases_so_far), 100)
                # Pull the third batch — file should have 150 cases.
                third = next(gen)
                self.assertEqual(len(third), 50)
                cases_so_far = _read_jsonl_cases(out_path)
                self.assertEqual(len(cases_so_far), 150)
                with self.assertRaises(StopIteration):
                    next(gen)

    def test_header_line_written_before_first_batch(self):
        """The _meta header line is written + flushed before the first batch."""
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "cases.jsonl"
            batches = _stream_with_mock_cases(
                out_path, n_cases=10, batch_size=5,
            )
            self.assertEqual(len(batches), 2)
            # First line should be the _meta header.
            lines = out_path.read_text(encoding="utf-8").splitlines()
            self.assertGreaterEqual(len(lines), 1)
            header = json.loads(lines[0])
            self.assertTrue(header.get("_meta"))
            self.assertEqual(header["total_cases"], 10)
            self.assertEqual(header["batch_size"], 5)
            # Total lines = 1 header + 10 cases.
            self.assertEqual(len(lines), 11)


def _make_case_for_flush(idx: int) -> Dict[str, Any]:
    """Distinct case IDs so the JSONL lines are distinguishable."""
    return {
        "case_id": f"flush_case_{idx}",
        "user_task": "run-pass",
        "scenario": f"/p_{idx}",
        "target_url": f"/p_{idx}",
        "expected_steps": ["navigate"],
        "expected_entities": [],
        "source": "rule_based",
        "boundary_kind": "normal",
        "case_type": "matrix",
    }


# ── Test 3: streaming produces same total count as non-streaming ───────────


class TestStreamCountMatchesNonStream(unittest.TestCase):
    """Test 3: streaming produces the same total case count as non-streaming.

    Uses the REAL testing_coworker ontology.yaml so the 222/222 baseline
    is the reference. Skipped when the ontology file is missing (e.g.
    on a fresh checkout without scan_profiles).
    """

    @unittest.skipUnless(
        _REAL_ONT.exists(),
        f"real ontology not found at {_REAL_ONT} — skipping 222-baseline check",
    )
    def test_streaming_count_equals_nonstreaming_count(self):
        # Non-streaming path: generate_case_matrix returns the full list.
        # write_manifest=False so we don't write the YAML file.
        non_stream = generate_case_matrix(
            "testing_coworker",
            write_manifest=False,
        )
        non_stream_count = len(non_stream["cases"])
        self.assertGreater(
            non_stream_count, 0,
            "non-streaming path produced 0 cases — ontology load failed?",
        )

        # Streaming path: stream to a JSONL file.
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "streamed.jsonl"
            batches = list(stream_cases_to_disk(
                ontology=load_ontology("testing_coworker"),
                output_path=out_path,
                batch_size=50,
            ))
            streamed_count = sum(len(b) for b in batches)
            # Same generation pipeline (matrix + cross-page + boundary
            # + dedup) → same case count.
            self.assertEqual(
                streamed_count, non_stream_count,
                f"streaming produced {streamed_count} cases but "
                f"non-streaming produced {non_stream_count} — baseline "
                f"regression",
            )
            # The JSONL file should also have the same count.
            on_disk = _read_jsonl_cases(out_path)
            self.assertEqual(len(on_disk), non_stream_count)


# ── Test 4: generate_case_matrix(stream=True) delegates to streaming ───────


class TestGenerateCaseMatrixStreamKwarg(unittest.TestCase):
    """Test 4: generate_case_matrix(stream=True) delegates to streaming."""

    @unittest.skipUnless(
        _REAL_ONT.exists(),
        f"real ontology not found at {_REAL_ONT} — skipping",
    )
    def test_stream_kwarg_writes_jsonl_and_reports_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "via_orchestrator.jsonl"
            result = generate_case_matrix(
                "testing_coworker",
                write_manifest=False,
                stream=True,
                stream_output_path=out_path,
                stream_batch_size=50,
            )
            self.assertTrue(result.get("streamed"))
            self.assertGreater(result.get("streamed_total_cases", 0), 0)
            self.assertEqual(result["manifest_path"], str(out_path))
            # The JSONL file exists + has the same count.
            self.assertTrue(out_path.exists())
            on_disk = _read_jsonl_cases(out_path)
            self.assertEqual(
                len(on_disk), result["streamed_total_cases"],
            )

    def test_stream_kwarg_default_is_false(self):
        """When stream=False (default), behavior is unchanged."""
        import inspect
        sig = inspect.signature(generate_case_matrix)
        self.assertIn("stream", sig.parameters)
        self.assertFalse(sig.parameters["stream"].default)


if __name__ == "__main__":
    unittest.main()
