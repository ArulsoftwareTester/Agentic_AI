"""Unit tests for the P71 narrative-journey case builder (Task 5.3/5.4/5.5).

Covers:

  1. Approval gate — a draft with 4 candidates all approved=False builds 0
     cases; count_pending_narrative_candidates reports 4 (and 0 when the
     draft is missing).
  2. Approved expansion — a candidate with concrete page + endpoint
     evidence expands into ONE P71 case: >= 10 steps (navigate → action →
     verify per semantic step), scenario_id="P71", source="narrative_journey",
     "[NJ]" naming, the entity token from the create step's action flows
     into later steps' actions, skip_reason empty, no skip records.
  3. Evidence gate — an approved candidate with an unattributed page (or
     one lacking navigation evidence, or too few honest steps) is SKIPPED
     with an explicit reason record — never a phantom-label case.
  4. Approval CLI — --approve flips the target candidate's confirmation
     (approved/confirmed_by/confirmed_at), prints a before/after diff,
     rewrites the draft atomically; non-target candidates untouched;
     --list works; --approve without --confirmed-by errors.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._60_generator import narrative_journey_builder as njb
from semantic_harness._72_diagnosis import narrative_journey_candidates as njc


# ── Global-state isolation ───────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _restore_nav_menu_globals():
    """Snapshot & restore nav_menu_config module state around every test.

    ``build_narrative_journey_cases`` calls
    ``nav_menu_config.configure_for_project(project)`` which MUTATES the
    module-level ROUTE_TO_MENU / ACTUAL_MENUS / MENU_TO_ROUTE / ROUTE_TO_URL
    dicts (cleared + refilled in place) and rebinds DEFAULT_START_URL /
    CURRENT_PROJECT. Without restoration, the fixture projects used here
    ("narrativefixture" / "cli_fixture") leak into every later test module
    (observed 2026-09-12: test_reachability_fix / test_root_cause_5layer_fix /
    test_supervision_gate saw the fixture's menu set instead of the platform
    default). Patching ``get_menu_label`` in individual tests does NOT prevent
    the configure_for_project mutation, hence this module-wide guard.
    """
    from semantic_harness._00_config import nav_menu_config as nmc

    snap = {
        "route_to_menu": dict(nmc.ROUTE_TO_MENU),
        "actual_menus": set(nmc.ACTUAL_MENUS),
        "menu_to_route": dict(nmc.MENU_TO_ROUTE),
        "route_to_url": dict(getattr(nmc, "ROUTE_TO_URL", {}) or {}),
        "start_url": nmc.DEFAULT_START_URL,
        "current_project": getattr(nmc, "CURRENT_PROJECT", None),
    }
    yield
    nmc.ROUTE_TO_MENU.clear()
    nmc.ROUTE_TO_MENU.update(snap["route_to_menu"])
    nmc.ACTUAL_MENUS.clear()
    nmc.ACTUAL_MENUS.update(snap["actual_menus"])
    nmc.MENU_TO_ROUTE.clear()
    nmc.MENU_TO_ROUTE.update(snap["menu_to_route"])
    if hasattr(nmc, "ROUTE_TO_URL"):
        nmc.ROUTE_TO_URL.clear()
        nmc.ROUTE_TO_URL.update(snap["route_to_url"])
    nmc.DEFAULT_START_URL = snap["start_url"]
    nmc.CURRENT_PROJECT = snap["current_project"]


# ── Draft fixtures ───────────────────────────────────────────────────────────

def _sem_step(order, kind, fn, page, action, expected):
    """A fully-evidenced semantic step as the drafter writes it."""
    return {
        "order": order,
        "kind": kind,
        "client_fn": fn,
        "action_en": action,
        "expected_en": expected,
        "endpoint": {"method": "POST", "path": f"/api/v1/{fn}"},
        "page": page,
        "page_source": "source_attributed",
        "status": "resolved",
    }


def _candidate(cq_id, approved=False, steps=None, title="Journey title"):
    return {
        "cq_id": cq_id,
        "title_en": title,
        "title_zh": title,
        "role": "Pre-Sales Engineer",
        "goal_en": "Walk the business story end to end.",
        "goal_zh": "走通业务故事。",
        "steps": steps if steps is not None else [],
        "confirmation": {
            "status": "draft",
            "approved": approved,
            "confirmed_by": None,
            "confirmed_at": None,
        },
    }


def _evidenced_steps():
    """4 semantic steps over two pages — expands to 12 honest steps."""
    return [
        _sem_step(1, "create", "createDeal", "PageA",
                  "Register a new deal", "Deal created"),
        _sem_step(2, "update", "scoreDeal", "PageA",
                  "Submit the Go/No-Go score", "Score returned"),
        _sem_step(3, "verify", "listDeals", "PageB",
                  "Locate the deal in the list", "Deal visible"),
        _sem_step(4, "verify", "listDeals", "PageA",
                  "Re-open the deal list", "Deal visible"),
    ]


def _write_draft(harness: Path, candidates) -> Path:
    harness.mkdir(parents=True, exist_ok=True)
    path = harness / njb.DRAFT_FILENAME
    path.write_text(json.dumps({
        "project": "narrativefixture",
        "status": "requires_human_confirmation",
        "candidates": candidates,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


@pytest.fixture()
def harness(tmp_path):
    """A tmp harness dir wired through config.output_dir (pipeline shape)."""
    out_dir = tmp_path / "harness"
    config = SimpleNamespace(output_dir=out_dir)
    return out_dir, config


# ── 1. Approval gate + pending count ─────────────────────────────────────────

class TestApprovalGate:
    def test_all_unapproved_builds_zero_and_pending_is_four(self, harness):
        out_dir, config = harness
        _write_draft(out_dir, [
            _candidate("NJ-1"), _candidate("NJ-2"),
            _candidate("NJ-3"), _candidate("NJ-4"),
        ])
        cases = njb.build_narrative_journey_cases("narrativefixture", config)
        assert cases == []
        assert njb.count_pending_narrative_candidates(
            "narrativefixture", config) == 4

    def test_missing_draft_builds_zero_and_pending_is_zero(self, harness):
        _, config = harness
        assert njb.build_narrative_journey_cases("narrativefixture", config) == []
        assert njb.count_pending_narrative_candidates(
            "narrativefixture", config) == 0

    def test_mixed_approval_only_approved_expands(self, harness, monkeypatch):
        out_dir, config = harness
        _write_draft(out_dir, [
            _candidate("NJ-1", approved=False),
            _candidate("NJ-2", approved=True, steps=_evidenced_steps()),
        ])
        # Menu-label truth injected (probe evidence stands in for the real
        # route_to_menu.json the live probe would generate).
        from semantic_harness._00_config import nav_menu_config
        monkeypatch.setattr(
            nav_menu_config, "get_menu_label",
            lambda page: {"PageA": "Menu A", "PageB": "Menu B"}.get(page),
        )
        cases = njb.build_narrative_journey_cases("narrativefixture", config)
        assert [c["case_id"] for c in cases] == ["NJ-2"]
        assert njb.count_pending_narrative_candidates(
            "narrativefixture", config) == 1


# ── 2. Approved candidate expansion ──────────────────────────────────────────

class TestApprovedExpansion:
    @pytest.fixture()
    def cases(self, harness, monkeypatch):
        out_dir, config = harness
        _write_draft(out_dir, [
            _candidate("NJ-2", approved=True, steps=_evidenced_steps()),
        ])
        from semantic_harness._00_config import nav_menu_config
        monkeypatch.setattr(
            nav_menu_config, "get_menu_label",
            lambda page: {"PageA": "Menu A", "PageB": "Menu B"}.get(page),
        )
        njb.drain_narrative_skip_records()  # isolate the skip ledger
        return njb.build_narrative_journey_cases("narrativefixture", config)

    def test_one_case_with_shape_and_min_steps(self, cases):
        assert len(cases) == 1
        case = cases[0]
        assert case["scenario_id"] == "P71"
        assert case["source"] == "narrative_journey"
        assert case["case_name"].startswith("[NJ] ")
        assert case["variant_type"] == "narrative_journey"
        assert case["page_name"] == "PageA"
        assert len(case["steps"]) >= 10
        assert case["skip_reason"] == ""

    def test_step_chain_navigate_action_verify(self, cases):
        steps = cases[0]["steps"]
        # Each semantic step expands into navigate → action → verify.
        assert all(s["step_no"] == i + 1 for i, s in enumerate(steps))
        navs = [s for s in steps if s["intent"] == "navigate"]
        assert navs, "navigation steps must be present"
        assert all(
            s["action"].startswith("Click header menu '") for s in navs
        )
        # Verify steps sit at every 3rd position in the chain.
        verifies = [s for s in steps if s["step_no"] % 3 == 0]
        assert verifies, "verify steps must be present"
        assert all(
            s["action"].startswith("Verify ") and s["intent"] == "verify"
            for s in verifies
        )
        # Action steps sit between nav and verify, between-menu navs aside.
        actions = [s for s in steps if s["step_no"] % 3 == 2]
        assert all(
            s["intent"] in ("form_submit", "verify") for s in actions
        )

    def test_token_flows_from_create_into_later_steps(self, cases):
        steps = cases[0]["steps"]
        token = njb.NJ_TOKEN  # "AutoTest-{timestamp}" — P70 builtin convention
        # The create step (first semantic step → steps[1]) introduces it...
        assert token in steps[1]["action"]
        # ...and a LATER step references the same token.
        later = [s["action"] for s in steps[2:] if token in s["action"]]
        assert later, "token must flow into at least one later step"

    def test_no_skip_records_for_evidenced_candidate(self, cases):
        assert cases[0]["skip_reason"] == ""
        assert njb.drain_narrative_skip_records() == []


# ── 3. Evidence gate — skip with reason, never a phantom case ────────────────

class TestEvidenceGate:
    def _build_one(self, harness, monkeypatch, steps, url_map=None):
        out_dir, config = harness
        _write_draft(out_dir, [_candidate("NJ-BAD", approved=True, steps=steps)])
        from semantic_harness._00_config import nav_menu_config
        monkeypatch.setattr(
            nav_menu_config, "get_menu_label",
            lambda page: (url_map or {}).get(page),
        )
        njb.drain_narrative_skip_records()
        cases = njb.build_narrative_journey_cases("narrativefixture", config)
        return cases, njb.drain_narrative_skip_records()

    def test_unattributed_page_skipped_with_reason(self, harness, monkeypatch):
        steps = _evidenced_steps()
        steps[0]["page"] = None  # drafter stamps unattributed pages as None
        cases, skips = self._build_one(harness, monkeypatch, steps)
        assert cases == []
        assert len(skips) == 1
        assert skips[0]["scenario_id"] == "P71"
        assert skips[0]["reason"] == "unattributed_page"
        assert "never guess labels" in skips[0]["detail"]

    def test_page_without_navigation_evidence_skipped(self, harness, monkeypatch):
        cases, skips = self._build_one(
            harness, monkeypatch, _evidenced_steps(), url_map={}
        )
        assert cases == []
        assert skips[0]["reason"] == "no_navigation_evidence"
        assert "PageA" in skips[0]["detail"]

    def test_too_few_honest_steps_skipped_not_padded(self, harness, monkeypatch):
        # 2 semantic steps → only 6 honest steps (< 10 floor): skip, no pad.
        steps = [
            _sem_step(1, "create", "createDeal", "PageA", "Register", "Created"),
            _sem_step(2, "verify", "listDeals", "PageA", "Re-open", "Visible"),
        ]
        cases, skips = self._build_one(
            harness, monkeypatch, steps,
            url_map={"PageA": "Menu A"},
        )
        assert cases == []
        assert skips[0]["reason"] == "too_few_steps"

    def test_url_fallback_navigation_when_no_menu(self, harness, monkeypatch):
        # No menu labels — but the probe's route_inventory knows the URL.
        out_dir, config = harness
        _write_draft(out_dir, [
            _candidate("NJ-U", approved=True, steps=_evidenced_steps()),
        ])
        (out_dir / "static_probe_results.json").write_text(json.dumps({
            "route_inventory": [
                {"page_name": "PageA", "path": "?view=a"},
                {"page_name": "PageB", "path": "?view=b"},
            ],
        }), encoding="utf-8")
        from semantic_harness._00_config import nav_menu_config
        monkeypatch.setattr(nav_menu_config, "get_menu_label", lambda page: None)
        njb.drain_narrative_skip_records()
        cases = njb.build_narrative_journey_cases("narrativefixture", config)
        assert len(cases) == 1
        navs = [s for s in cases[0]["steps"] if s["intent"] == "navigate"]
        assert all(s["action"].startswith("Access page url ") for s in navs)
        assert cases[0]["start_url"] == "?view=a"


# ── 4. Approval CLI (drafter extension) ──────────────────────────────────────

def _cli_draft(tmp_path):
    path = tmp_path / "narrative_journey_candidates.draft.json"
    path.write_text(json.dumps({
        "project": "cli_fixture",
        "candidates": [
            _candidate("NJ-1"), _candidate("NJ-2"),
            _candidate("NJ-3"),
        ],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class TestApprovalCli:
    def test_approve_flips_confirmation_and_rewrites_file(self, tmp_path, capsys):
        path = _cli_draft(tmp_path)
        rc = njc.main([
            "--project", "cli_fixture", "--out", str(path),
            "--approve", "NJ-2", "--confirmed-by", "Alice",
        ])
        assert rc == 0
        draft = json.loads(path.read_text(encoding="utf-8"))
        conf = draft["candidates"][1]["confirmation"]
        assert conf["approved"] is True
        assert conf["confirmed_by"] == "Alice"
        # ISO timestamp parseable.
        datetime.fromisoformat(conf["confirmed_at"])
        # Non-target candidates untouched.
        for idx in (0, 2):
            other = draft["candidates"][idx]["confirmation"]
            assert other["approved"] is False
            assert other["confirmed_by"] is None
        # Before/after diff printed.
        out = capsys.readouterr().out
        assert "confirmation before" in out
        assert "confirmation after" in out
        assert not list(tmp_path.glob("*.tmp")), "atomic write leaves no tmp"

    def test_approve_unknown_candidate_returns_nonzero(self, tmp_path, capsys):
        path = _cli_draft(tmp_path)
        rc = njc.main([
            "--project", "cli_fixture", "--out", str(path),
            "--approve", "NJ-99", "--confirmed-by", "Alice",
        ])
        assert rc == 1
        assert "not found" in capsys.readouterr().out

    def test_approve_requires_confirmed_by(self, tmp_path):
        path = _cli_draft(tmp_path)
        with pytest.raises(SystemExit):
            njc.main([
                "--project", "cli_fixture", "--out", str(path),
                "--approve", "NJ-2",
            ])

    def test_list_shows_id_title_approved(self, tmp_path, capsys):
        path = _cli_draft(tmp_path)
        rc = njc.main([
            "--project", "cli_fixture", "--out", str(path), "--list",
        ])
        assert rc == 0
        out = capsys.readouterr().out
        assert "NJ-1" in out and "NJ-2" in out
        assert "approved=False" in out

    def test_list_missing_draft_returns_nonzero(self, tmp_path):
        rc = njc.main([
            "--project", "cli_fixture",
            "--out", str(tmp_path / "nope.json"), "--list",
        ])
        assert rc == 1
