"""Tests for P-LabelLiveWriteback (2026-09-18).

Root cause being fixed: registry labels are statically scanned from the app
source tree; the census's fuzzy selectors still match after the deployed app
drifts, so a stale label silently propagated into test_points → generated
case assertions → 60/99 batch failures (DealForce Search-family evidence).

Covers:
- census_probe._label_match_result (match / drift / unknown)
- census_probe._build_test_point (live label preferred on drift, traceability)
- census_probe._apply_live_label_writeback (heal + history cap + graceful
  no-op paths)
- ontology_freshness_audit.census_confirmed_keys (effective live label key)
- ontology_freshness_audit.compute_freshness (no false missing after heal,
  label drifts surfaced)
- ontology_freshness_audit.build_freshness_report (label_drift_count)

All fixtures are small inline dicts / tmp JSON files — no network, no LLM,
no browser.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_12_runtime_probe/test_live_label_writeback.py -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when
# pytest runs from the repo root without an editable install.
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._12_runtime_probe import census_probe as cp  # noqa: E402
from semantic_harness._35_audit import ontology_freshness_audit as ofa  # noqa: E402


class TestLabelMatchResult(unittest.TestCase):
    """_label_match_result: normalized compare, None = undeterminable."""

    def test_drift_returns_false(self):
        self.assertFalse(
            cp._label_match_result("Search RFP name…", "Search RFP Name, ppportunity Name or deal ID…")
        )

    def test_match_ignores_case_and_whitespace(self):
        self.assertTrue(cp._label_match_result("Search  Tasks", "search tasks"))

    def test_empty_live_label_is_unknown_not_drift(self):
        self.assertIsNone(cp._label_match_result("Anything", ""))
        self.assertIsNone(cp._label_match_result("", ""))


class TestBuildTestPointLiveLabel(unittest.TestCase):
    """_build_test_point: live label wins on drift; registry label otherwise."""

    def _element(self, label: str = "Search RFP name…") -> dict:
        return {
            "element_id": "e1",
            "page": "RfpAnalyzerPage",
            "element_type": "search_input",
            "label": label,
        }

    def test_drifted_label_uses_live_text_with_traceability(self):
        tp = cp._build_test_point(
            "RfpAnalyzerPage", self._element(),
            {"visible": True, "enabled": True, "live_label": "Search RFP Name, ppportunity Name or deal ID…"},
        )
        self.assertEqual(tp["label"], "Search RFP Name, ppportunity Name or deal ID…")
        self.assertEqual(tp["label_source"], "live")
        self.assertEqual(tp["label_drift_from"], "Search RFP name…")
        self.assertTrue(tp["runtime_visible"])

    def test_matching_label_keeps_registry_text_and_no_marker(self):
        tp = cp._build_test_point(
            "RfpAnalyzerPage", self._element(),
            {"visible": True, "live_label": "Search RFP name…"},
        )
        self.assertEqual(tp["label"], "Search RFP name…")
        self.assertNotIn("label_source", tp)
        self.assertNotIn("label_drift_from", tp)

    def test_unreadable_live_label_keeps_registry_text(self):
        tp = cp._build_test_point(
            "RfpAnalyzerPage", self._element(), {"visible": True, "live_label": ""},
        )
        self.assertEqual(tp["label"], "Search RFP name…")
        self.assertNotIn("label_source", tp)

    def test_no_runtime_state_keeps_registry_text(self):
        tp = cp._build_test_point("RfpAnalyzerPage", self._element(), None)
        self.assertEqual(tp["label"], "Search RFP name…")

    def test_drifted_label_reinfers_action_verb(self):
        # A drifted button label must drive action_verb from the LIVE text.
        tp = cp._build_test_point(
            "NewDealPage",
            {"element_id": "b1", "element_type": "button", "label": "Old Export"},
            {"visible": True, "live_label": "Create Deal"},
        )
        self.assertEqual(tp["label"], "Create Deal")
        self.assertEqual(tp["action_verb"], "Create")


class TestApplyLiveLabelWriteback(unittest.TestCase):
    """_apply_live_label_writeback: heal registry labels + history cap."""

    def _write_registry(self, path: Path, entries: list) -> None:
        path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")

    def _inventory(self, records: list) -> dict:
        return {
            "probe_time": "2026-09-18T19:00:00+08:00",
            "pages": {
                "RfpAnalyzerPage": {
                    "elements": {r["element_id"]: r for r in records},
                },
            },
        }

    def test_heals_drifted_label_and_appends_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            reg = out / "element_registry.json"
            self._write_registry(reg, [
                {"element_id": "e1", "page": "RfpAnalyzerPage", "label": "Search RFP name…"},
            ])
            inv = self._inventory([
                {"element_id": "e1", "label": "Search RFP name…", "visible": True,
                 "count": 1, "label_match": False,
                 "live_label": "Search RFP Name, ppportunity Name or deal ID…"},
            ])
            healed = cp._apply_live_label_writeback(out, inv)
            self.assertEqual(healed, 1)
            entries = json.loads(reg.read_text(encoding="utf-8"))
            self.assertEqual(entries[0]["label"], "Search RFP Name, ppportunity Name or deal ID…")
            self.assertEqual(len(entries[0]["label_drift_history"]), 1)
            self.assertEqual(entries[0]["label_drift_history"][0]["from"], "Search RFP name…")

    def test_history_capped_at_five(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            reg = out / "element_registry.json"
            entry = {
                "element_id": "e1", "page": "P",
                "label": "L0",
                "label_drift_history": [
                    {"from": f"L{i}", "to": f"L{i+1}", "at": f"t{i}"}
                    for i in range(5)
                ],
            }
            self._write_registry(reg, [entry])
            inv = self._inventory([
                {"element_id": "e1", "label": "L0", "visible": True, "count": 1,
                 "label_match": False, "live_label": "L6"},
            ])
            healed = cp._apply_live_label_writeback(out, inv)
            self.assertEqual(healed, 1)
            entries = json.loads(reg.read_text(encoding="utf-8"))
            self.assertEqual(len(entries[0]["label_drift_history"]), 5)
            self.assertEqual(entries[0]["label"], "L6")

    def test_matching_and_unknown_records_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            reg = out / "element_registry.json"
            self._write_registry(reg, [
                {"element_id": "e1", "page": "P", "label": "Keep"},
                {"element_id": "e2", "page": "P", "label": "AlsoKeep"},
            ])
            inv = self._inventory([
                {"element_id": "e1", "label": "Keep", "visible": True, "count": 1,
                 "label_match": True, "live_label": "Keep"},
                {"element_id": "e2", "label": "AlsoKeep", "visible": True, "count": 1,
                 "label_match": None, "live_label": ""},
            ])
            self.assertEqual(cp._apply_live_label_writeback(out, inv), 0)
            entries = json.loads(reg.read_text(encoding="utf-8"))
            self.assertEqual(entries[0]["label"], "Keep")
            self.assertEqual(entries[1]["label"], "AlsoKeep")

    def test_missing_registry_is_graceful_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                cp._apply_live_label_writeback(Path(tmp), self._inventory([])), 0,
            )

    def test_unknown_element_id_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            reg = out / "element_registry.json"
            self._write_registry(reg, [
                {"element_id": "other", "page": "P", "label": "X"},
            ])
            inv = self._inventory([
                {"element_id": "ghost", "label": "X", "visible": True, "count": 1,
                 "label_match": False, "live_label": "Live"},
            ])
            self.assertEqual(cp._apply_live_label_writeback(out, inv), 0)

    def test_dict_shaped_registry_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            reg = out / "element_registry.json"
            reg.write_text(
                json.dumps({"elements": [
                    {"element_id": "e1", "page": "P", "label": "Old"},
                ]}, ensure_ascii=False),
                encoding="utf-8",
            )
            inv = self._inventory([
                {"element_id": "e1", "label": "Old", "visible": True, "count": 1,
                 "label_match": False, "live_label": "New"},
            ])
            self.assertEqual(cp._apply_live_label_writeback(out, inv), 1)
            payload = json.loads(reg.read_text(encoding="utf-8"))
            self.assertEqual(payload["elements"][0]["label"], "New")


def _census_with(records: list) -> dict:
    """Build a minimal census inventory shape for audit helpers."""
    return {
        "probe_time": "2026-09-18T19:00:00+08:00",
        "skipped": False,
        "login_succeeded": True,
        "pages": {
            "RfpAnalyzerPage": {
                "elements": {r["element_id"]: r for r in records},
            },
        },
    }


_DRIFT_RECORD = {
    "element_id": "e1",
    "label": "Search RFP name…",
    "visible": True,
    "count": 1,
    "label_match": False,
    "live_label": "Search RFP Name, ppportunity Name or deal ID…",
}


class TestAuditConfirmedKeys(unittest.TestCase):
    """census_confirmed_keys: effective label = live label when present."""

    def test_drifted_record_keys_by_live_label(self):
        keys = ofa.census_confirmed_keys(_census_with([_DRIFT_RECORD]))
        self.assertIn(("RfpAnalyzerPage", "Search RFP Name, ppportunity Name or deal ID…"), keys)
        self.assertNotIn(("RfpAnalyzerPage", "Search RFP name…"), keys)

    def test_plain_record_keeps_registry_label_key(self):
        census = _census_with([
            {"element_id": "e2", "label": "Plain", "visible": True, "count": 1},
        ])
        self.assertIn(("RfpAnalyzerPage", "Plain"), ofa.census_confirmed_keys(census))


class TestComputeFreshnessWithHeal(unittest.TestCase):
    """compute_freshness: healed registry + drifted census → no false missing."""

    def test_healed_registry_not_reported_missing(self):
        registry = [
            # Healed label — what _apply_live_label_writeback wrote back.
            {"element_id": "e1", "page": "RfpAnalyzerPage",
             "label": "Search RFP Name, ppportunity Name or deal ID…"},
        ]
        result = ofa.compute_freshness(registry, _census_with([_DRIFT_RECORD]))
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["drift_rate"], 0.0)
        self.assertEqual(result["confirmed_count"], 1)

    def test_label_drifts_surfaced(self):
        result = ofa.compute_freshness(
            [{"element_id": "e1", "page": "RfpAnalyzerPage", "label": "Search RFP name…"}],
            _census_with([_DRIFT_RECORD]),
        )
        self.assertEqual(len(result["label_drifts"]), 1)
        drift = result["label_drifts"][0]
        self.assertEqual(drift["page"], "RfpAnalyzerPage")
        self.assertEqual(drift["registry_label"], "Search RFP name…")
        self.assertEqual(drift["live_label"], "Search RFP Name, ppportunity Name or deal ID…")


class TestFreshnessReportDriftVisibility(unittest.TestCase):
    """build_freshness_report: label_drift_count surfaced in the artifact."""

    def test_report_includes_label_drift_count(self):
        freshness = ofa.compute_freshness(
            [{"element_id": "e1", "page": "RfpAnalyzerPage", "label": "Search RFP name…"}],
            _census_with([_DRIFT_RECORD]),
        )
        report = ofa.build_freshness_report(freshness, threshold=0.1, project="dealforce")
        self.assertEqual(report["label_drift_count"], 1)
        self.assertEqual(report["label_drifts"][0]["registry_label"], "Search RFP name…")
        self.assertIn("label_drift_count", report["rule"])


if __name__ == "__main__":
    unittest.main()
