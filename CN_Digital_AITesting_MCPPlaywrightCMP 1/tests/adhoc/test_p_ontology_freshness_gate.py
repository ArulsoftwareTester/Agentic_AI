"""P2-A: Ontology freshness gate unit tests.

Spec: close-quality-loop-hint-gate-and-ontology-freshness / Requirement:
"Ontology 新鲜度闸门（P2-A）".

Pure-logic tests — no live pipeline, no Playwright:
    1. compute_freshness: 20-element registry, census missing 3 + 1 new
       unregistered → drift_rate 0.20 → exceeds the 0.10 default threshold;
       missing/new classified by (page, label) identity.
    2. Low drift (3%) passes; refresh_last_seen_census stamps only confirmed
       elements and returns the correct count (untouched elements keep old
       values).
    3. Threshold is configurable: pass/fail boundary at a custom threshold
       (fail only when drift STRICTLY exceeds), plus CLI arg / env var /
       default resolution order.
    4. build_freshness_report + write_freshness_report produce the
       documented ontology_freshness_report.json structure.
    5. Census confirmation semantics: probed-but-not-found (count=0) is
       "not seen" (missing); visible_after_interaction / count>0 count as
       confirmed.
    6. Registry dict shape ({"elements": [...]}) is supported.
    7. run_ontology_audit stage behavior: pass / fail-fast (StageError) /
       skip on unusable census, threshold from args and env.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_ontology_freshness_gate.py -v --tb=short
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

from semantic_harness._35_audit.ontology_freshness_audit import (  # noqa: E402
    DEFAULT_DRIFT_THRESHOLD,
    DRIFT_THRESHOLD_ENV,
    apply_census_refresh,
    build_freshness_report,
    census_confirmed_keys,
    compute_freshness,
    drift_exceeds_threshold,
    refresh_last_seen_census,
    resolve_drift_threshold,
    run_ontology_audit,
    write_freshness_report,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _no_drift_env(monkeypatch):
    """Keep ONTOLOGY_DRIFT_THRESHOLD out of every test's environment."""
    monkeypatch.delenv(DRIFT_THRESHOLD_ENV, raising=False)


def _registry_entry(page: str, label: str, element_type: str = "button") -> dict:
    return {
        "element_id": f"{page}-{label}",
        "page": page,
        "element_type": element_type,
        "label": label,
    }


def _census_record(label: str, *, count: int = 1, visible: bool = True, **extra) -> dict:
    return {
        "label": label,
        "visible": visible,
        "enabled": visible,
        "count": count,
        "in_modal": False,
        **extra,
    }


def _census(pages: dict, probe_time: str = "2026-09-03T18:53:32+08:00") -> dict:
    return {
        "project": "testproj",
        "probe_time": probe_time,
        "login_succeeded": True,
        "pages": pages,
        "skipped": False,
        "skip_reason": "",
    }


def _build_drift20():
    """Registry of 20 elements; census misses 3 and shows 1 new unregistered.

    OrdersPage: 10 registry elements, all 10 confirmed.
    ReportsPage: 10 registry elements, only 7 confirmed (B8/B9/B10 absent
    from the census) + 1 census-only element ("New Button").
    → drift_rate = (3 missing + 1 new) / 20 = 0.20.
    """
    registry = (
        [_registry_entry("OrdersPage", f"A{i}") for i in range(1, 11)]
        + [_registry_entry("ReportsPage", f"B{i}") for i in range(1, 11)]
    )
    pages = {
        "OrdersPage": {
            "elements": {
                f"orders-a{i}": _census_record(f"A{i}") for i in range(1, 11)
            }
        },
        "ReportsPage": {
            "elements": {
                **{f"reports-b{i}": _census_record(f"B{i}") for i in range(1, 8)},
                "reports-new": _census_record("New Button"),
            }
        },
    }
    return registry, _census(pages)


def _build_low_drift3():
    """Registry of 100 elements; census misses 3 → drift_rate = 0.03."""
    registry = []
    pages = {}
    missing = [("Page3", "L2"), ("Page5", "L7"), ("Page9", "L0")]
    for p in range(10):
        page_name = f"Page{p}"
        elements = {}
        for n in range(10):
            label = f"L{n}"
            registry.append(_registry_entry(page_name, label))
            if (page_name, label) not in missing:
                elements[f"el-{p}-{n}"] = _census_record(label)
        pages[page_name] = {"elements": elements}
    return registry, _census(pages), missing


# ── 1. compute_freshness — drift exceeds default threshold ─────────────────

def test_compute_freshness_drift_exceeds_default_threshold():
    registry, census = _build_drift20()
    result = compute_freshness(registry, census)

    assert result["total_registry_elements"] == 20
    assert result["drift_rate"] == pytest.approx(0.20)
    # 3 missing registry elements, classified by (page, label).
    assert sorted((d["page"], d["label"]) for d in result["missing"]) == [
        ("ReportsPage", "B10"),
        ("ReportsPage", "B8"),
        ("ReportsPage", "B9"),
    ]
    # Missing entries carry the element_type for the drift list artifact.
    assert all(d["element_type"] == "button" for d in result["missing"])
    # 1 census-confirmed element absent from the registry.
    assert result["new_unregistered"] == [
        {"page": "ReportsPage", "label": "New Button"}
    ]
    # 17 of 20 registry elements confirmed by the census.
    assert result["confirmed_count"] == 17
    # Gate decision at the default 0.10 threshold: 0.20 > 0.10 → fail.
    assert drift_exceeds_threshold(result, DEFAULT_DRIFT_THRESHOLD) is True


# ── 2. Low drift passes; refresh stamps confirmed elements only ────────────

def test_low_drift_passes_and_refresh_updates_confirmed_only():
    registry, census, missing = _build_low_drift3()
    result = compute_freshness(registry, census)

    assert result["drift_rate"] == pytest.approx(0.03)
    assert drift_exceeds_threshold(result, DEFAULT_DRIFT_THRESHOLD) is False

    # Pre-existing timestamp on one missing element must survive the refresh.
    old_ts = "2020-01-01T00:00:00+00:00"
    registry[0]["last_seen_census"] = old_ts  # Page0/L0 — confirmed
    stale_el = next(
        e for e in registry
        if (e["page"], e["label"]) == missing[0]
    )
    stale_el["last_seen_census"] = old_ts  # Page3/L2 — NOT confirmed

    ts = census["probe_time"]
    refreshed = refresh_last_seen_census(registry, result["confirmed_keys"], ts)

    assert refreshed == 97
    assert registry[0]["last_seen_census"] == ts
    assert stale_el["last_seen_census"] == old_ts  # untouched
    stamped = [e for e in registry if e.get("last_seen_census") == ts]
    assert len(stamped) == 97
    assert all((e["page"], e["label"]) not in missing for e in stamped)


# ── 3. Threshold configurable — boundary is strictly-greater ────────────────

def test_threshold_configurable_boundary():
    registry, census = _build_drift20()
    result = compute_freshness(registry, census)  # drift_rate == 0.20

    assert drift_exceeds_threshold(result, 0.10) is True   # fail
    assert drift_exceeds_threshold(result, 0.20) is False  # boundary → pass
    assert drift_exceeds_threshold(result, 0.25) is False  # pass

    assert build_freshness_report(result, 0.10)["verdict"] == "fail"
    assert build_freshness_report(result, 0.20)["verdict"] == "pass"
    assert build_freshness_report(result, 0.25)["verdict"] == "pass"


def test_resolve_drift_threshold_order(monkeypatch):
    # Default when no arg and no env.
    assert resolve_drift_threshold() == DEFAULT_DRIFT_THRESHOLD
    assert resolve_drift_threshold(argparse.Namespace(ontology_drift_threshold=None)) == 0.10

    # Env applies when the CLI flag was omitted (None).
    monkeypatch.setenv(DRIFT_THRESHOLD_ENV, "0.3")
    assert resolve_drift_threshold() == pytest.approx(0.3)
    assert resolve_drift_threshold(
        argparse.Namespace(ontology_drift_threshold=None),
    ) == pytest.approx(0.3)

    # Explicit CLI arg wins over env.
    assert resolve_drift_threshold(
        argparse.Namespace(ontology_drift_threshold=0.5),
    ) == pytest.approx(0.5)

    # Invalid env value falls back to the default.
    monkeypatch.setenv(DRIFT_THRESHOLD_ENV, "not-a-number")
    assert resolve_drift_threshold() == DEFAULT_DRIFT_THRESHOLD


# ── 4. Report artifact structure ────────────────────────────────────────────

def test_report_structure_written_correctly(tmp_path):
    registry, census = _build_drift20()
    result = compute_freshness(registry, census)

    report = build_freshness_report(
        result, 0.10, project="dealforce", census_probe_time=census["probe_time"],
    )
    assert set(report.keys()) == {
        "project", "generated_at", "census_probe_time", "rule",
        "threshold", "drift_rate", "verdict", "total_registry_elements",
        "expected_hidden_count", "confirmed_count", "missing_count",
        "new_unregistered_count",
        "missing", "new_unregistered",
    }
    assert report["verdict"] == "fail"
    assert report["threshold"] == pytest.approx(0.10)
    assert report["drift_rate"] == pytest.approx(0.20)
    assert report["project"] == "dealforce"
    assert report["census_probe_time"] == census["probe_time"]
    assert report["total_registry_elements"] == 20
    assert report["confirmed_count"] == 17
    assert report["missing_count"] == 3
    assert report["new_unregistered_count"] == 1
    assert len(report["missing"]) == 3
    assert len(report["new_unregistered"]) == 1

    # The report (incl. the drift list) must round-trip through the artifact.
    path = write_freshness_report(report, tmp_path)
    assert path.name == "ontology_freshness_report.json"
    assert json.loads(path.read_text(encoding="utf-8")) == report


# ── 4.5. P-Fix-ExpectedHiddenExempt: runtime_visible=False exemption ────────


def test_expected_hidden_elements_exempt_from_drift():
    """Registry entries marked runtime_visible=False are expected invisible.

    DealForce evidence (2026-09-03): 92/92 drift-flagged elements were
    wizard-step-2+ fields / KPI cards already marked runtime_visible=False
    — a base-page census not seeing them is normal, not stale drift. They
    are excluded from numerator AND denominator.
    """
    registry = [
        _registry_entry("AppPage", "Visible Btn"),                    # confirmed
        _registry_entry("AppPage", "Wizard Step2 Field"),             # invisible
        _registry_entry("AppPage", "Modal Only Btn"),                 # invisible
    ]
    # runtime_visible=False marks the two expected-hidden entries
    registry[1]["runtime_visible"] = False
    registry[2]["runtime_visible"] = False

    census = _census({
        "AppPage": {"elements": {
            "el-1": _census_record("Visible Btn"),
            "el-2": _census_record("Wizard Step2 Field", count=0, visible=False),
            "el-3": _census_record("Modal Only Btn", count=0, visible=False),
        }},
    })
    result = compute_freshness(registry, census)

    assert result["drift_rate"] == 0.0
    assert result["missing"] == []
    assert result["expected_hidden_count"] == 2
    assert result["total_registry_elements"] == 1  # auditable only
    assert result["confirmed_count"] == 1


def test_previously_visible_element_gone_still_drifts():
    """A runtime_visible=True element the census no longer sees = TRUE drift.

    The exemption must not mask real staleness: an element confirmed in a
    previous census (runtime_visible=True) that the current census cannot
    find is exactly the stale-ontology signal.
    """
    registry = [
        _registry_entry("AppPage", "Was Visible"),
        {"page": "AppPage", "label": "Was Visible",
         "runtime_visible": True, "element_type": "button"},
    ]
    # keep only the flagged entry (dedup by identity keeps first)
    registry = [registry[1]]
    census = _census({
        "AppPage": {"elements": {
            "el-1": _census_record("Was Visible", count=0, visible=False),
        }},
    })
    result = compute_freshness(registry, census)
    assert result["drift_rate"] == 1.0
    assert result["missing"] == [
        {"page": "AppPage", "label": "Was Visible", "element_type": "button"}
    ]
    assert result["expected_hidden_count"] == 0


def test_refresh_runtime_visible_stamps_census_verdict():
    """apply path: census verdict is written back to the registry."""
    from semantic_harness._35_audit.ontology_freshness_audit import (
        refresh_runtime_visible,
    )

    registry = [
        _registry_entry("AppPage", "Seen"),
        _registry_entry("AppPage", "Unseen"),
    ]
    confirmed = {("AppPage", "Seen")}
    stamped = refresh_runtime_visible(registry, confirmed)

    assert stamped == 2  # both entries changed from unset
    assert registry[0]["runtime_visible"] is True
    assert registry[1]["runtime_visible"] is False


# ── 5. Census confirmation semantics ────────────────────────────────────────

@pytest.mark.parametrize(
    "record,confirmed_expected",
    [
        # Probed but NOT found → the census did not see it → missing.
        ({"label": "Btn", "visible": False, "count": 0}, False),
        # Found in the DOM (count > 0), even if hidden → confirmed.
        ({"label": "Btn", "visible": False, "count": 2}, True),
        # Visible in the first pass → confirmed.
        ({"label": "Btn", "visible": True, "count": 1}, True),
        # Only visible after opening the modal/wizard → confirmed.
        ({"label": "Btn", "visible": False, "count": 0,
          "visible_after_interaction": True}, True),
    ],
)
def test_census_confirmation_semantics(record, confirmed_expected):
    registry = [_registry_entry("Page1", "Btn")]
    census = _census({"Page1": {"elements": {"el-1": record}}})
    confirmed = census_confirmed_keys(census)
    if confirmed_expected:
        assert confirmed == {("Page1", "Btn")}
    else:
        assert confirmed == set()
    result = compute_freshness(registry, census)
    if confirmed_expected:
        assert result["drift_rate"] == 0.0
        assert result["missing"] == []
    else:
        assert result["drift_rate"] == 1.0
        assert result["missing"] == [
            {"page": "Page1", "label": "Btn", "element_type": "button"}
        ]


def test_missing_via_probed_not_found_counts_as_drift():
    """Spec scenario: 30 of 200 registry elements invisible → fail fast.

    A probed-but-not-found record (count=0, visible=False) counts as
    "本次 census 未见" — invisible registry elements are drift, which is
    exactly the stale-ontology signal the gate exists to catch.
    """
    registry = [
        _registry_entry("AppPage", f"El{i:03d}") for i in range(200)
    ]
    elements = {
        f"el-{i:03d}": (
            _census_record(f"El{i:03d}") if i < 170
            else _census_record(f"El{i:03d}", count=0, visible=False)
        )
        for i in range(200)
    }
    census = _census({"AppPage": {"elements": elements}})
    result = compute_freshness(registry, census)
    assert result["total_registry_elements"] == 200
    assert len(result["missing"]) == 30
    assert result["drift_rate"] == pytest.approx(30 / 200)  # 15% > 10%
    assert drift_exceeds_threshold(result, DEFAULT_DRIFT_THRESHOLD) is True


# ── 6. Registry dict shape ({"elements": [...]}) ────────────────────────────

def test_registry_dict_shape_supported(tmp_path):
    registry_list, census = _build_drift20()
    registry_dict = {"elements": [dict(e) for e in registry_list]}

    result_list = compute_freshness(registry_list, census)
    result_dict = compute_freshness(registry_dict, census)
    assert result_dict["drift_rate"] == result_list["drift_rate"] == pytest.approx(0.20)
    assert result_dict["missing"] == result_list["missing"]
    assert result_dict["new_unregistered"] == result_list["new_unregistered"]

    refreshed = refresh_last_seen_census(
        registry_dict, result_dict["confirmed_keys"], "2026-09-03T00:00:00+08:00",
    )
    assert refreshed == 17
    assert sum(
        1 for e in registry_dict["elements"] if "last_seen_census" in e
    ) == 17


def test_apply_census_refresh_persists_registry(tmp_path):
    registry, census, _missing = _build_low_drift3()
    (tmp_path / "element_registry.json").write_text(
        json.dumps(registry), encoding="utf-8",
    )
    refreshed = apply_census_refresh(tmp_path, census)
    assert refreshed == 97
    saved = json.loads(
        (tmp_path / "element_registry.json").read_text(encoding="utf-8")
    )
    stamped = [e for e in saved if e.get("last_seen_census")]
    assert len(stamped) == 97
    assert all(e["last_seen_census"] == census["probe_time"] for e in stamped)


def test_apply_census_refresh_without_registry_file(tmp_path):
    assert apply_census_refresh(tmp_path, _census({"P": {"elements": {}}})) == 0


# ── 7. Stage runner behavior (no live pipeline loop) ───────────────────────

class _FakeConfig:
    def __init__(self, output_dir: Path, project_name: str = "testproj"):
        self.output_dir = output_dir
        self.project_name = project_name


def _write_harness(tmp_path, registry, census):
    (tmp_path / "element_registry.json").write_text(
        json.dumps(registry, indent=2), encoding="utf-8",
    )
    if census is not None:
        (tmp_path / "runtime_dom_inventory.json").write_text(
            json.dumps(census, indent=2), encoding="utf-8",
        )


_ARGS = argparse.Namespace(ontology_drift_threshold=None)


def test_run_ontology_audit_pass_refreshes_and_writes_report(tmp_path):
    registry, census, _ = _build_low_drift3()
    _write_harness(tmp_path, registry, census)

    stamp = run_ontology_audit(_FakeConfig(tmp_path), _ARGS)

    assert stamp.stage == "ontology_audit"
    assert stamp.status == "ok"
    report_path = tmp_path / "ontology_freshness_report.json"
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["verdict"] == "pass"
    assert report["drift_rate"] == pytest.approx(0.03)
    saved = json.loads(
        (tmp_path / "element_registry.json").read_text(encoding="utf-8")
    )
    assert sum(1 for e in saved if e.get("last_seen_census")) == 97


def test_run_ontology_audit_fail_fast_raises_stage_error(tmp_path):
    registry, census = _build_drift20()
    _write_harness(tmp_path, registry, census)

    from semantic_harness._90_pipeline.run_pipeline import StageError

    with pytest.raises(StageError, match="ontology_audit"):
        run_ontology_audit(_FakeConfig(tmp_path), _ARGS)

    # The drift list artifact is written BEFORE the stage aborts, and the
    # registry is NOT refreshed on the fail path.
    report = json.loads(
        (tmp_path / "ontology_freshness_report.json").read_text(encoding="utf-8")
    )
    assert report["verdict"] == "fail"
    assert report["missing_count"] == 3
    assert report["new_unregistered_count"] == 1
    saved = json.loads(
        (tmp_path / "element_registry.json").read_text(encoding="utf-8")
    )
    assert not any(e.get("last_seen_census") for e in saved)


def test_run_ontology_audit_custom_threshold_via_args(tmp_path):
    registry, census = _build_drift20()  # drift 0.20
    _write_harness(tmp_path, registry, census)

    stamp = run_ontology_audit(
        _FakeConfig(tmp_path),
        argparse.Namespace(ontology_drift_threshold=0.5),
    )
    assert stamp.status == "ok"
    report = json.loads(
        (tmp_path / "ontology_freshness_report.json").read_text(encoding="utf-8")
    )
    assert report["verdict"] == "pass"
    assert report["threshold"] == pytest.approx(0.5)


def test_run_ontology_audit_threshold_via_env(tmp_path, monkeypatch):
    registry, census = _build_drift20()  # drift 0.20

    # Env threshold above the drift → pass.
    _write_harness(tmp_path, registry, census)
    monkeypatch.setenv(DRIFT_THRESHOLD_ENV, "0.5")
    stamp = run_ontology_audit(_FakeConfig(tmp_path), _ARGS)
    assert stamp.status == "ok"

    # Env threshold below the drift → fail fast.
    monkeypatch.setenv(DRIFT_THRESHOLD_ENV, "0.05")
    from semantic_harness._90_pipeline.run_pipeline import StageError

    with pytest.raises(StageError):
        run_ontology_audit(_FakeConfig(tmp_path), _ARGS)


def test_run_ontology_audit_skips_on_unusable_census(tmp_path):
    registry, _ = _build_drift20()

    # Census artifact absent → skip (nothing to gate on).
    _write_harness(tmp_path, registry, None)
    stamp = run_ontology_audit(_FakeConfig(tmp_path), _ARGS)
    assert stamp.status == "skipped"

    # Census skipped (e.g. login failed) → skip, NOT a 100%-drift failure.
    skipped_census = _census({})
    skipped_census.update(skipped=True, skip_reason="login_failed",
                          login_succeeded=False)
    (tmp_path / "runtime_dom_inventory.json").write_text(
        json.dumps(skipped_census), encoding="utf-8",
    )
    stamp = run_ontology_audit(_FakeConfig(tmp_path), _ARGS)
    assert stamp.status == "skipped"
    assert "login_failed" in (stamp.error or "")

    # Registry absent → skip.
    empty_dir = tmp_path / "no_harness"
    empty_dir.mkdir()
    stamp = run_ontology_audit(_FakeConfig(empty_dir), _ARGS)
    assert stamp.status == "skipped"
