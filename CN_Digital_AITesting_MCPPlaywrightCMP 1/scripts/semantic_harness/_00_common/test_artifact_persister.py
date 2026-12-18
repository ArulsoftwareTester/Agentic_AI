"""Unit tests for artifact_persister URL construction (P-Fix-ArtifactApiPrefix).

Covers the 2026-09-02 run7 failure: all 50 canonical-file persists
returned HTTP 404 because the built URL lacked the /api prefix required
by the backend route attribute [Route("api/[controller]/[action]")].

Tests (httpx is mocked — no backend required):
  1. persist_canonical_file appends /api when the base URL lacks it.
  2. persist_canonical_file does NOT double-append /api.
  3. persist_canonical_file sends the expected payload.
  4. persist_validation_result appends /api (same fix).
  5. persist_validation_result does NOT double-append /api.
  6. Non-200 responses return False (non-blocking, no raise).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._00_common.test_artifact_persister -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._00_common import artifact_persister


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {"saved": True}

    def json(self):
        return self._payload


class _FakeClient:
    """Records the (url, json) of every POST and returns a fixed response."""

    last_url: str | None = None
    last_json: dict | None = None
    response: _FakeResponse = _FakeResponse()

    def __init__(self, timeout: float = 0.0):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url: str, json: dict | None = None):
        type(self).last_url = url
        type(self).last_json = json
        return type(self).response


class TestApiPrefix(unittest.TestCase):

    def setUp(self):
        _FakeClient.last_url = None
        _FakeClient.last_json = None
        _FakeClient.response = _FakeResponse(200, {"saved": True})

    def _patch_httpx(self):
        # artifact_persister does `import httpx` inside the function, so
        # patch the module attribute it resolves.
        import httpx
        return patch.object(httpx, "Client", _FakeClient)

    # ── persist_canonical_file ────────────────────────────────────────

    def test_canonical_appends_api_prefix(self):
        with self._patch_httpx():
            ok = artifact_persister.persist_canonical_file(
                project_id=1, file_name="dry_run_report.json",
                content="{}", api_base="http://localhost:5001",
            )
        self.assertTrue(ok)
        self.assertEqual(
            _FakeClient.last_url,
            "http://localhost:5001/api/Harness/SaveCanonicalFile",
        )

    def test_canonical_does_not_double_append_api(self):
        with self._patch_httpx():
            ok = artifact_persister.persist_canonical_file(
                project_id=1, file_name="report.json",
                content="{}", api_base="http://localhost:5001/api",
            )
        self.assertTrue(ok)
        self.assertEqual(
            _FakeClient.last_url,
            "http://localhost:5001/api/Harness/SaveCanonicalFile",
        )

    def test_canonical_sends_expected_payload(self):
        with self._patch_httpx():
            artifact_persister.persist_canonical_file(
                project_id=42, file_name=r"C:\x\y\dry_run_report.json",
                content='{"k": 1}', api_base="http://localhost:5001",
                source="rule",
            )
        self.assertEqual(
            _FakeClient.last_json,
            {
                "ProjectId": 42,
                "FileName": "dry_run_report.json",
                "Content": '{"k": 1}',
                "Source": "rule",
            },
        )

    def test_canonical_non_200_returns_false(self):
        _FakeClient.response = _FakeResponse(404, {})
        with self._patch_httpx():
            ok = artifact_persister.persist_canonical_file(
                project_id=1, file_name="x.json",
                content="{}", api_base="http://localhost:5001",
            )
        self.assertFalse(ok)

    # ── persist_validation_result ─────────────────────────────────────
    # The validation endpoint returns {Tag: 1} on success (not "saved").

    def test_validation_appends_api_prefix(self):
        _FakeClient.response = _FakeResponse(200, {"Tag": 1})
        with self._patch_httpx():
            ok = artifact_persister.persist_validation_result(
                project_id=1, test_case_id=99,
                validation_result={
                    "case_id": "c1", "total_warnings": 0,
                    "should_fail": False, "warnings": [],
                },
                api_base="http://localhost:5001",
            )
        self.assertTrue(ok)
        self.assertEqual(
            _FakeClient.last_url,
            "http://localhost:5001/api/TestCaseValidation/Upsert",
        )

    def test_validation_does_not_double_append_api(self):
        _FakeClient.response = _FakeResponse(200, {"Tag": 1})
        with self._patch_httpx():
            ok = artifact_persister.persist_validation_result(
                project_id=1, test_case_id=99,
                validation_result={"warnings": []},
                api_base="http://localhost:5001/api/",
            )
        self.assertTrue(ok)
        self.assertEqual(
            _FakeClient.last_url,
            "http://localhost:5001/api/TestCaseValidation/Upsert",
        )


if __name__ == "__main__":
    unittest.main()
