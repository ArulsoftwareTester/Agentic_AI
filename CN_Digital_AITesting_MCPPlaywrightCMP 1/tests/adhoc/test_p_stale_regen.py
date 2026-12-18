"""P3: census-drift-triggered selective regeneration unit tests.

Spec: close-quality-loop-hint-gate-and-ontology-freshness / Requirement:
"census 漂移触发选择性再生成（P3）".

Pure-logic tests — no LLM, no network, no live pipeline:
    1. mark_stale_cases: case referencing a missing element label (quoted
       in action text, bare substring for labels >= 4 chars, or exact
       intent_hint target label) → stale=true + stale_reason; case not
       referencing → unchanged (pre-existing flags cleared idempotently);
       short labels (<4 chars) do NOT substring-match (no false positives).
    2. merge_regen_output: 220-case style fixture — 40 stale cases
       regenerated (same names), 180 non-stale preserved deep-equal (the
       same dict objects, byte-identical), stale originals dropped, fresh
       duplicates of non-stale cases discarded, output count = 220; no
       stale cases → no-op; stale case regenerated under a NEW name → old
       dropped + new appended.
    3. load_stale_snapshot: existing payload + stale names / missing file.
    4. run_stale_marking (file-based, tmp_path): cases JSON + drift report
       → cases file rewritten with stale flags; missing inputs → skip.
    5. run_ontology_audit wiring: both the fail-fast and the
       drift-below-threshold pass paths mark stale cases in
       generated_cases_v2.json.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_stale_regen.py -v --tb=short
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._35_audit.stale_case_marker import (  # noqa: E402
    GENERATED_CASES_FILENAME,
    load_stale_snapshot,
    mark_stale_cases,
    merge_regen_output,
    run_stale_marking,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

def _step(step_no: int, action: str, label=None, target_type: str = "button") -> dict:
    """A generated-case step mirroring generated_cases_v2.json's schema."""
    step = {
        "step_no": step_no,
        "action": action,
        "expected": f"{action} works",
        "scenario_id": "P1",
        "covers_rules": [],
        "parameter": "",
        "contractType": 0,
    }
    if label is not None:
        step["intent_hint"] = {
            "action": "click",
            "target": {"type": target_type, "label": label},
        }
    return step


def _case(name: str, steps: list) -> dict:
    return {
        "case_name": name,
        "case_type": "crud_field",
        "scenario_id": "P1",
        "scenario_name": "Create Entity",
        "steps": steps,
        "start_url": "?view=pipeline",
        "page_name": "Deals",
        "covers_rules": [],
        "module": "",
        "project": "dealforce",
    }


def _drift(missing: list) -> dict:
    """compute_freshness()/report-shaped drift payload (only 'missing' used)."""
    return {
        "drift_rate": 0.05,
        "missing": [
            {"page": page, "label": label, "element_type": "button"}
            for page, label in missing
        ],
        "new_unregistered": [],
        "total_registry_elements": 100,
    }


# ── 1. mark_stale_cases ─────────────────────────────────────────────────────

def test_mark_stale_cases_quoted_action_reference():
    drift = _drift([("Deals", "New Deal")])
    stale_case = _case("Deals - Create Entity (P1) - New Deal", [
        _step(1, "Click header menu 'Deals'", "Deals", "menu"),
        _step(2, "Click 'New Deal' button", "New Deal"),
    ])
    clean_case = _case("Deals - Create Entity (P1) - Create Deal", [
        _step(1, "Click header menu 'Deals'", "Deals", "menu"),
        _step(2, "Click 'Create Deal' button", "Create Deal"),
    ])
    clean_original = json.loads(json.dumps(clean_case))

    stats = mark_stale_cases([stale_case, clean_case], drift)

    assert stale_case["stale"] is True
    assert stale_case["stale_reason"] == (
        "references drifted element 'New Deal' (page=Deals)"
    )
    # Case not referencing the drifted element is untouched.
    assert clean_case == clean_original
    assert "stale" not in clean_case
    # Stats are correct.
    assert stats == {
        "total": 2,
        "stale": 1,
        "stale_case_names": ["Deals - Create Entity (P1) - New Deal"],
    }


def test_mark_stale_cases_intent_hint_label_reference():
    """Label reachable only via intent_hint.target.label still marks the case."""
    drift = _drift([("Deals", "New Deal")])
    case = _case("hint-only reference", [
        _step(1, "Open the creation wizard", "New Deal"),
    ])
    stats = mark_stale_cases([case], drift)
    assert case["stale"] is True
    assert "references drifted element 'New Deal'" in case["stale_reason"]
    assert stats["stale"] == 1


def test_mark_stale_cases_long_label_substring_match():
    """Labels >= 4 chars match as bare substrings of the action text."""
    drift = _drift([("Dashboard", "Dashboard View")])
    case = _case("dashboard check", [
        # No quotes around the label — plain prose mention.
        _step(1, "Verify Dashboard View is loaded"),
    ])
    mark_stale_cases([case], drift)
    assert case["stale"] is True


def test_mark_stale_cases_short_label_no_substring_false_positive():
    """Short labels (<4 chars) must NOT bare-substring-match.

    Drifted label "Add" must not flag "Click 'Additional Info' button"
    ("Add" is a substring of "Additional") — only an exact QUOTED 'Add'
    (or an intent_hint label equality) counts.
    """
    drift = _drift([("Deals", "Add")])
    false_positive = _case("additional info", [
        _step(1, "Click 'Additional Info' button", "Additional Info"),
    ])
    quoted_hit = _case("add button", [
        _step(1, "Click 'Add' button"),
    ])

    stats = mark_stale_cases([false_positive, quoted_hit], drift)

    assert "stale" not in false_positive  # substring alone is not a hit
    assert quoted_hit["stale"] is True    # quoted exact match IS a hit
    assert stats == {
        "total": 2,
        "stale": 1,
        "stale_case_names": ["add button"],
    }


def test_mark_stale_cases_clears_flags_idempotently():
    """Re-running against a fresh drift result re-evaluates flags.

    A case marked stale by a previous run whose element is no longer
    missing gets its stale/stale_reason flags REMOVED.
    """
    case = _case("previously stale", [
        _step(1, "Click 'New Deal' button", "New Deal"),
    ])
    case["stale"] = True
    case["stale_reason"] = "references drifted element 'New Deal' (page=Deals)"

    # Drift resolved: 'New Deal' no longer missing (only another element is).
    stats = mark_stale_cases([case], _drift([("Reports", "Export")]))
    assert "stale" not in case
    assert "stale_reason" not in case
    assert stats["stale"] == 0

    # And re-marking with the old drift restores the flag (idempotent cycle).
    mark_stale_cases([case], _drift([("Deals", "New Deal")]))
    assert case["stale"] is True


def test_mark_stale_cases_empty_drift_marks_nothing():
    cases = [_case("a", [_step(1, "Click 'Anything' button", "Anything")])]
    stats = mark_stale_cases(cases, {"missing": [], "new_unregistered": []})
    assert stats == {"total": 1, "stale": 0, "stale_case_names": []}
    assert "stale" not in cases[0]


def test_mark_stale_cases_multiple_stale_case_names_in_order():
    drift = _drift([("Deals", "New Deal"), ("Deals", "Create Deal")])
    cases = [
        _case("c1", [_step(1, "Click 'Create Deal' button", "Create Deal")]),
        _case("c2", [_step(1, "Click 'New Deal' button", "New Deal")]),
        _case("c3", [_step(1, "Verify 'Export' button", "Export")]),
        _case("c4", [_step(1, "Click 'New Deal' button", "New Deal")]),
    ]
    stats = mark_stale_cases(cases, drift)
    assert stats["total"] == 4
    assert stats["stale"] == 3
    assert stats["stale_case_names"] == ["c1", "c2", "c4"]


# ── 2. merge_regen_output ───────────────────────────────────────────────────

def _merge_case(name: str, marker: str) -> dict:
    return _case(name, [_step(1, f"Click '{marker}' button", marker)])


def test_merge_regen_output_220_case_style():
    """Spec scenario: 220 cases, 40 stale → only those 40 regenerate.

    old: 220 cases — first 40 marked stale.
    new: FULL fresh set — fresh replacements for the 40 stale names AND
         fresh duplicates of the 180 non-stale names (must be discarded).
    """
    old_cases = []
    for i in range(220):
        c = _merge_case(f"case-{i:03d}", f"Old-{i:03d}")
        if i < 40:
            c["stale"] = True
            c["stale_reason"] = "references drifted element 'Old' (page=Deals)"
        old_cases.append(c)
    stale_names = [c["case_name"] for c in old_cases if c.get("stale")]
    assert len(stale_names) == 40

    new_cases = [
        _merge_case(f"case-{i:03d}", f"Fresh-{i:03d}") for i in range(220)
    ]

    merged = merge_regen_output(old_cases, new_cases, stale_names)

    # Output count stays 220 (40 replaced in place, no duplicates).
    assert len(merged) == 220
    assert len({c["case_name"] for c in merged}) == 220

    # The 180 non-stale cases are preserved EXACTLY — the very same dict
    # objects (byte-identical pass-through), not their fresh duplicates.
    for i in range(40, 220):
        assert merged[i] is old_cases[i]
        assert merged[i]["steps"][0]["action"] == f"Click 'Old-{i:03d}' button"

    # The 40 stale slots hold the FRESH replacements (same case_name).
    for i in range(40):
        assert merged[i] is new_cases[i]
        assert merged[i]["case_name"] == f"case-{i:03d}"
        assert merged[i]["steps"][0]["action"] == f"Click 'Fresh-{i:03d}' button"
        # Fresh replacements do not carry the stale flags forward.
        assert "stale" not in merged[i]

    # The stale originals are gone (their old content is nowhere in output).
    assert all(
        c["steps"][0]["action"] != f"Click 'Old-{i:03d}' button"
        for c in merged for i in range(40)
    )


def test_merge_regen_output_no_stale_cases_is_noop():
    """No stale cases → output identical to the old input.

    Fresh duplicates of existing names are discarded (old wins); with no
    new names the merge is a pure no-op.
    """
    old_cases = [_merge_case(f"case-{i}", f"Old-{i}") for i in range(5)]
    fresh_dupes = [_merge_case(f"case-{i}", f"Fresh-{i}") for i in range(5)]

    # Full fresh set with the same names → old preserved verbatim.
    merged = merge_regen_output(old_cases, fresh_dupes, [])
    assert merged == old_cases
    assert all(merged[i] is old_cases[i] for i in range(5))

    # Empty fresh set → also a pure no-op.
    assert merge_regen_output(old_cases, [], []) == old_cases


def test_merge_regen_output_renamed_replacement_appended():
    """Stale case regenerated under a NEW name: old dropped, new appended.

    The fresh set also contains same-name duplicates of the non-stale old
    cases — those must be discarded (old byte-identical versions win).
    """
    old_a = _merge_case("A - old name", "OldA")
    old_a["stale"] = True
    old_b = _merge_case("B", "OldB")
    old_c = _merge_case("C", "OldC")
    fresh_b = _merge_case("B", "FreshB")     # duplicate of non-stale B → discarded
    fresh_a2 = _merge_case("A - renamed", "FreshA")  # renamed replacement → appended
    fresh_c = _merge_case("C", "FreshC")     # duplicate of non-stale C → discarded

    merged = merge_regen_output(
        [old_a, old_b, old_c], [fresh_b, fresh_a2, fresh_c], ["A - old name"],
    )

    # Stale original dropped, renamed replacement appended at the end.
    assert [c["case_name"] for c in merged] == ["B", "C", "A - renamed"]
    # Non-stale cases keep their old objects (byte-identical).
    assert merged[0] is old_b
    assert merged[1] is old_c
    # Fresh duplicates of preserved names did NOT leak in.
    assert all(c is not fresh_b for c in merged)
    assert all(c is not fresh_c for c in merged)


def test_merge_regen_output_stale_without_replacement_dropped():
    """Stale case whose scenario no longer generates (or whose replacement
    was rejected by the supervision gate) is dropped, not preserved."""
    old_a = _merge_case("A", "OldA")
    old_a["stale"] = True
    old_b = _merge_case("B", "OldB")

    merged = merge_regen_output([old_a, old_b], [old_b], ["A"])
    assert [c["case_name"] for c in merged] == ["B"]


def test_merge_regen_output_genuinely_new_case_appended():
    """A brand-new case (name absent from the old set) is appended."""
    old = [_merge_case("A", "OldA")]
    new_name = _merge_case("Brand New", "Fresh")
    merged = merge_regen_output(old, [new_name], [])
    assert [c["case_name"] for c in merged] == ["A", "Brand New"]


# ── 3. load_stale_snapshot ──────────────────────────────────────────────────

def test_load_stale_snapshot(tmp_path):
    cases_path = tmp_path / GENERATED_CASES_FILENAME
    payload = {
        "generated_at": "2026-09-03T18:55:08.508684",
        "case_count": 3,
        "cases": [
            {**_merge_case("s1", "X"), "stale": True,
             "stale_reason": "references drifted element 'X' (page=P)"},
            _merge_case("k1", "Y"),
            {**_merge_case("s2", "Z"), "stale": True,
             "stale_reason": "references drifted element 'Z' (page=P)"},
        ],
    }
    cases_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    loaded, stale_names = load_stale_snapshot(cases_path)
    assert loaded is not None
    assert loaded["case_count"] == 3
    assert stale_names == ["s1", "s2"]

    # Missing file → (None, []).
    assert load_stale_snapshot(tmp_path / "nope.json") == (None, [])


# ── 4. run_stale_marking (file-based) ───────────────────────────────────────

def test_run_stale_marking_marks_and_writes_back(tmp_path):
    cases_payload = {
        "generated_at": "2026-09-03T18:55:08.508684",
        "case_count": 2,
        "cases": [
            _case("stale candidate", [
                _step(1, "Click header menu 'Deals'", "Deals", "menu"),
                _step(2, "Click 'New Deal' button", "New Deal"),
            ]),
            _case("clean case", [
                _step(1, "Click 'Create Deal' button", "Create Deal"),
            ]),
        ],
    }
    (tmp_path / GENERATED_CASES_FILENAME).write_text(
        json.dumps(cases_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "ontology_freshness_report.json").write_text(
        json.dumps(_drift([("Deals", "New Deal")]), indent=2),
        encoding="utf-8",
    )

    stats = run_stale_marking(tmp_path)

    assert stats == {
        "total": 2, "stale": 1, "stale_case_names": ["stale candidate"],
    }
    saved = json.loads(
        (tmp_path / GENERATED_CASES_FILENAME).read_text(encoding="utf-8")
    )
    assert saved["case_count"] == 2
    by_name = {c["case_name"]: c for c in saved["cases"]}
    assert by_name["stale candidate"]["stale"] is True
    assert by_name["stale candidate"]["stale_reason"] == (
        "references drifted element 'New Deal' (page=Deals)"
    )
    assert "stale" not in by_name["clean case"]
    # Formatting preserved: indent=2 + ensure_ascii=False round-trip.
    raw = (tmp_path / GENERATED_CASES_FILENAME).read_text(encoding="utf-8")
    assert raw.startswith('{\n  "generated_at":')


def test_run_stale_marking_skips_without_cases_file(tmp_path):
    # No generated_cases_v2.json at all → silent skip (None).
    assert run_stale_marking(tmp_path) is None
    # Cases file present but no drift evidence anywhere → skip.
    (tmp_path / GENERATED_CASES_FILENAME).write_text(
        json.dumps({"case_count": 1, "cases": [_merge_case("a", "X")]}),
        encoding="utf-8",
    )
    assert run_stale_marking(tmp_path) is None


# ── 5. run_ontology_audit wiring (P3 stale marking on drift) ────────────────

class _FakeConfig:
    def __init__(self, output_dir: Path, project_name: str = "testproj"):
        self.output_dir = output_dir
        self.project_name = project_name


_ARGS = argparse.Namespace(ontology_drift_threshold=None)


def _write_drift20_harness(tmp_path):
    """Registry of 20 elements, census missing 3 (B8/B9/B10) + 1 new → 0.20."""
    registry = [
        {"element_id": f"orders-a{i}", "page": "OrdersPage",
         "element_type": "button", "label": f"A{i}"}
        for i in range(1, 11)
    ] + [
        {"element_id": f"reports-b{i}", "page": "ReportsPage",
         "element_type": "button", "label": f"B{i}"}
        for i in range(1, 11)
    ]
    census_pages = {
        "OrdersPage": {"elements": {
            f"orders-a{i}": {"label": f"A{i}", "visible": True, "count": 1}
            for i in range(1, 11)
        }},
        "ReportsPage": {"elements": {
            **{f"reports-b{i}": {"label": f"B{i}", "visible": True, "count": 1}
               for i in range(1, 8)},
            "reports-new": {"label": "New Button", "visible": True, "count": 1},
        }},
    }
    (tmp_path / "element_registry.json").write_text(
        json.dumps(registry, indent=2), encoding="utf-8",
    )
    (tmp_path / "runtime_dom_inventory.json").write_text(
        json.dumps({
            "project": "testproj", "probe_time": "2026-09-03T18:53:32+08:00",
            "login_succeeded": True, "skipped": False, "pages": census_pages,
        }, indent=2),
        encoding="utf-8",
    )
    # Generated cases: one references the drifted B8 (quoted), one references
    # a confirmed element only.
    cases_payload = {
        "generated_at": "2026-09-03T18:55:08.508684",
        "case_count": 2,
        "cases": [
            _case("uses B8", [_step(1, "Click 'B8' button", "B8")]),
            _case("uses A1 only", [_step(1, "Click 'A1' button", "A1")]),
        ],
    }
    (tmp_path / GENERATED_CASES_FILENAME).write_text(
        json.dumps(cases_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def test_run_ontology_audit_fail_path_marks_stale_cases(tmp_path):
    """Drift 20% > threshold → StageError raised, but generated cases that
    reference drifted elements are still marked stale for operators."""
    from semantic_harness._35_audit.ontology_freshness_audit import (
        run_ontology_audit,
    )
    from semantic_harness._90_pipeline.run_pipeline import StageError

    _write_drift20_harness(tmp_path)
    with pytest.raises(StageError, match="ontology_audit"):
        run_ontology_audit(_FakeConfig(tmp_path), _ARGS)

    saved = json.loads(
        (tmp_path / GENERATED_CASES_FILENAME).read_text(encoding="utf-8")
    )
    by_name = {c["case_name"]: c for c in saved["cases"]}
    assert by_name["uses B8"]["stale"] is True
    assert by_name["uses B8"]["stale_reason"] == (
        "references drifted element 'B8' (page=ReportsPage)"
    )
    assert "stale" not in by_name["uses A1 only"]


def test_run_ontology_audit_pass_path_marks_stale_cases(tmp_path):
    """Drift below threshold → stage passes, stale flags still written."""
    from semantic_harness._35_audit.ontology_freshness_audit import (
        run_ontology_audit,
    )

    _write_drift20_harness(tmp_path)
    # Raise the threshold so the same 20% drift passes.
    stamp = run_ontology_audit(
        _FakeConfig(tmp_path),
        argparse.Namespace(ontology_drift_threshold=0.5),
    )
    assert stamp.status == "ok"

    saved = json.loads(
        (tmp_path / GENERATED_CASES_FILENAME).read_text(encoding="utf-8")
    )
    by_name = {c["case_name"]: c for c in saved["cases"]}
    assert by_name["uses B8"]["stale"] is True
    assert "stale" not in by_name["uses A1 only"]


def test_run_ontology_audit_without_cases_file_still_ok(tmp_path):
    """No generated_cases_v2.json yet → stale marking skips silently."""
    from semantic_harness._35_audit.ontology_freshness_audit import (
        run_ontology_audit,
    )

    _write_drift20_harness(tmp_path)
    (tmp_path / GENERATED_CASES_FILENAME).unlink()

    stamp = run_ontology_audit(
        _FakeConfig(tmp_path),
        argparse.Namespace(ontology_drift_threshold=0.5),
    )
    assert stamp.status == "ok"
    assert not (tmp_path / GENERATED_CASES_FILENAME).exists()
