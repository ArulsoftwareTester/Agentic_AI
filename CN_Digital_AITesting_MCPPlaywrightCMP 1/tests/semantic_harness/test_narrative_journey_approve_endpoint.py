"""Unit tests for the P71 narrative-journey approval endpoint (Task 2).

Spec: visualize-complex-scenario-process — POST
/api/harness/narrative-journey/approve with X-Harness-Token auth.

Covers:

  1. ``set_candidate_approval`` core (shared by CLI and endpoint): approve
     writes approved=True + approver + UTC timestamp and persists
     atomically (no .tmp left behind); revert clears back to the
     fresh-draft state (the shape build_candidates emits) while other
     candidates are untouched; both directions idempotent; unknown
     candidate → CandidateNotFoundError; missing / corrupt / non-object
     draft → DraftUnreadableError (the endpoint maps it to 422); file
     stays valid JSON in the existing style (indent=2, ensure_ascii=False).
  2. CLI channel ``approve_candidate``: delegates to the core, keeps the
     bool result + before/after print contract.
  3. Endpoint via Starlette TestClient against the REAL handler from
     main.py: token 3-state (correct → 200, wrong → 401, env unset →
     401 fail-closed), missing header → 401, unknown candidate → 404,
     missing/corrupt draft → 422, invalid body → 400, revert via
     approve=false.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_REPO_ROOT / "scripts"), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from semantic_harness._72_diagnosis import narrative_journey_candidates as njc

# Isolated token for endpoint tests (env-driven, never hardcoded in the
# handler — the handler reads os.environ at request time).
TOKEN = "test-harness-token"


# ── Fixtures / helpers ──────────────────────────────────────────────────────

def _candidate(cq_id: str, approved: bool = False) -> Dict[str, Any]:
    conf = (
        {"status": "confirmed", "approved": True,
         "confirmed_by": "Administrator",
         "confirmed_at": "2026-09-12T09:11:13+00:00"}
        if approved
        else {"status": "draft", "approved": False,
              "confirmed_by": None, "confirmed_at": None}
    )
    return {
        "cq_id": cq_id,
        "title_en": f"title {cq_id}",
        # Non-ASCII on purpose: guards the ensure_ascii=False file style.
        "title_zh": f"标题 {cq_id}",
        "confirmation": conf,
    }


def _write_draft(tmp_path: Path, candidates: List[Dict[str, Any]]) -> Path:
    path = (
        tmp_path / "notes" / "testproj" / "harness"
        / "narrative_journey_candidates.draft.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {"project": "testproj",
             "status": "requires_human_confirmation",
             "candidates": candidates},
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )
    return path


def _conf_of(candidates: List[Dict[str, Any]], cq_id: str) -> Dict[str, Any]:
    return next(c for c in candidates if c["cq_id"] == cq_id)["confirmation"]


@pytest.fixture()
def draft_env(tmp_path, monkeypatch):
    """Redirect the module's REPO_ROOT into tmp_path + isolate the token."""
    monkeypatch.setattr(njc, "REPO_ROOT", tmp_path)
    monkeypatch.setenv("HARNESS_TOKEN", TOKEN)
    return tmp_path


@pytest.fixture(scope="module")
def approve_client():
    """Starlette TestClient bound to the REAL handler from main.py.

    The handler is module-level in main.py precisely so tests can exercise
    it without starting uvicorn / the MCP session managers.
    """
    import main
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    app = Starlette(routes=[Route(
        "/api/harness/narrative-journey/approve",
        main.narrative_journey_approve_endpoint,
        methods=["POST"],
    )])
    return TestClient(app)


# ── 1. Approval core: set_candidate_approval ────────────────────────────────

class TestSetCandidateApproval:
    def test_approve_writes_flag_approver_and_utc_timestamp(self, draft_env):
        path = _write_draft(draft_env, [_candidate("NJ-1"), _candidate("NJ-2")])
        out = njc.set_candidate_approval("testproj", "NJ-2", True)
        conf = _conf_of(out, "NJ-2")
        assert conf["approved"] is True
        assert conf["status"] == "confirmed"
        assert conf["confirmed_by"] == "Administrator"
        ts = datetime.fromisoformat(conf["confirmed_at"])
        assert ts.utcoffset() is not None  # timezone-aware UTC stamp
        assert _conf_of(out, "NJ-1")["approved"] is False  # non-target intact
        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert _conf_of(reloaded["candidates"], "NJ-2") == conf
        # JSON style preserved: ensure_ascii=False (raw CJK on disk) and no
        # .tmp artifact left by the atomic rewrite.
        assert "标题 NJ-2" in path.read_text(encoding="utf-8")
        assert not (path.parent / (path.name + ".tmp")).exists()

    def test_approve_custom_approver_passed_through(self, draft_env):
        path = _write_draft(draft_env, [_candidate("NJ-3")])
        out = njc.set_candidate_approval("testproj", "NJ-3", True, approver="Alice")
        assert _conf_of(out, "NJ-3")["confirmed_by"] == "Alice"

    def test_revert_clears_to_fresh_draft_state(self, draft_env):
        path = _write_draft(
            draft_env, [_candidate("NJ-1", approved=True), _candidate("NJ-2")]
        )
        out = njc.set_candidate_approval("testproj", "NJ-1", False)
        conf = _conf_of(out, "NJ-1")
        assert conf == {"status": "draft", "approved": False,
                        "confirmed_by": None, "confirmed_at": None}
        assert _conf_of(out, "NJ-2")["approved"] is False  # non-target intact
        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert _conf_of(reloaded["candidates"], "NJ-1") == conf

    def test_approve_is_idempotent(self, draft_env):
        _write_draft(draft_env, [_candidate("NJ-1")])
        first = njc.set_candidate_approval("testproj", "NJ-1", True)
        second = njc.set_candidate_approval("testproj", "NJ-1", True)
        assert _conf_of(first, "NJ-1")["approved"] is True
        assert _conf_of(second, "NJ-1")["approved"] is True
        assert _conf_of(second, "NJ-1")["confirmed_by"] == "Administrator"

    def test_unknown_candidate_raises(self, draft_env):
        _write_draft(draft_env, [_candidate("NJ-1")])
        with pytest.raises(njc.CandidateNotFoundError):
            njc.set_candidate_approval("testproj", "NJ-99", True)

    def test_missing_draft_raises_structured_error(self, draft_env):
        with pytest.raises(njc.DraftUnreadableError):
            njc.set_candidate_approval("testproj", "NJ-1", True)

    def test_corrupt_json_draft_raises_structured_error(self, draft_env):
        path = _write_draft(draft_env, [_candidate("NJ-1")])
        path.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(njc.DraftUnreadableError):
            njc.set_candidate_approval("testproj", "NJ-1", True)

    def test_non_object_draft_raises_structured_error(self, draft_env):
        path = _write_draft(draft_env, [_candidate("NJ-1")])
        path.write_text("[]", encoding="utf-8")
        with pytest.raises(njc.DraftUnreadableError):
            njc.set_candidate_approval("testproj", "NJ-1", True)


# ── 2. CLI channel keeps its contract ───────────────────────────────────────

class TestCliApproveCandidate:
    def test_cli_approve_delegates_and_keeps_output_contract(self, draft_env, capsys):
        path = _write_draft(draft_env, [_candidate("NJ-2")])
        assert njc.approve_candidate(path, "NJ-2", "Administrator") is True
        out = capsys.readouterr().out
        assert "[P71] NJ-2 confirmation before:" in out
        assert "[P71] NJ-2 confirmation after:" in out
        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert _conf_of(reloaded["candidates"], "NJ-2")["approved"] is True

    def test_cli_approve_unknown_candidate_returns_false(self, draft_env, capsys):
        path = _write_draft(draft_env, [_candidate("NJ-1")])
        assert njc.approve_candidate(path, "NJ-99", "Administrator") is False
        assert "not found" in capsys.readouterr().out

    def test_cli_approve_missing_draft_returns_false(self, draft_env, capsys):
        missing = draft_env / "notes" / "testproj" / "harness" / "nope.json"
        assert njc.approve_candidate(missing, "NJ-1", "Administrator") is False
        assert "draft unreadable" in capsys.readouterr().out


# ── 3. Endpoint: token 3-state + error mapping (real main.py handler) ──────

class TestApproveEndpointAuth:
    def test_correct_token_returns_updated_candidates(self, draft_env, approve_client):
        path = _write_draft(draft_env, [_candidate("NJ-2")])
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-2", "approve": True},
            headers={"X-Harness-Token": TOKEN},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert isinstance(body["candidates"], list)
        assert len(body["candidates"]) == 1
        conf = _conf_of(body["candidates"], "NJ-2")
        assert conf["approved"] is True
        assert conf["confirmed_by"] == "Administrator"
        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert _conf_of(reloaded["candidates"], "NJ-2")["approved"] is True

    def test_wrong_token_401_and_file_untouched(self, draft_env, approve_client):
        path = _write_draft(draft_env, [_candidate("NJ-2")])
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-2", "approve": True},
            headers={"X-Harness-Token": "wrong-token"},
        )
        assert resp.status_code == 401
        assert resp.json() == {"error": "unauthorized"}
        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert _conf_of(reloaded["candidates"], "NJ-2")["approved"] is False

    def test_missing_token_header_401(self, draft_env, approve_client):
        _write_draft(draft_env, [_candidate("NJ-2")])
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-2", "approve": True},
        )
        assert resp.status_code == 401
        assert resp.json() == {"error": "unauthorized"}

    def test_server_env_unset_fails_closed_401(self, draft_env, approve_client, monkeypatch):
        monkeypatch.delenv("HARNESS_TOKEN", raising=False)
        _write_draft(draft_env, [_candidate("NJ-2")])
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-2", "approve": True},
            headers={"X-Harness-Token": TOKEN},
        )
        assert resp.status_code == 401
        assert resp.json() == {"error": "HARNESS_TOKEN not configured on server"}


class TestApproveEndpointErrorMapping:
    def test_unknown_candidate_404(self, draft_env, approve_client):
        _write_draft(draft_env, [_candidate("NJ-2")])
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-99", "approve": True},
            headers={"X-Harness-Token": TOKEN},
        )
        assert resp.status_code == 404
        assert resp.json() == {"error": "candidate not found"}

    def test_missing_draft_422(self, draft_env, approve_client):
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-2", "approve": True},
            headers={"X-Harness-Token": TOKEN},
        )
        assert resp.status_code == 422
        assert "error" in resp.json()

    def test_corrupt_draft_422(self, draft_env, approve_client):
        path = _write_draft(draft_env, [_candidate("NJ-2")])
        path.write_text("{corrupt", encoding="utf-8")
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-2", "approve": True},
            headers={"X-Harness-Token": TOKEN},
        )
        assert resp.status_code == 422
        assert "error" in resp.json()

    def test_invalid_body_400(self, draft_env, approve_client):
        _write_draft(draft_env, [_candidate("NJ-2")])
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj"},  # candidate_id + approve missing
            headers={"X-Harness-Token": TOKEN},
        )
        assert resp.status_code == 400
        assert "error" in resp.json()

    def test_revert_via_endpoint(self, draft_env, approve_client):
        path = _write_draft(draft_env, [_candidate("NJ-2", approved=True)])
        resp = approve_client.post(
            "/api/harness/narrative-journey/approve",
            json={"project": "testproj", "candidate_id": "NJ-2", "approve": False},
            headers={"X-Harness-Token": TOKEN},
        )
        assert resp.status_code == 200
        conf = _conf_of(resp.json()["candidates"], "NJ-2")
        assert conf == {"status": "draft", "approved": False,
                        "confirmed_by": None, "confirmed_at": None}
        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert _conf_of(reloaded["candidates"], "NJ-2")["approved"] is False
