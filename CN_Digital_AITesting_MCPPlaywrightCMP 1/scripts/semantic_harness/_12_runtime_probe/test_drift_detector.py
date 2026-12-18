"""Unit tests for the UI drift detector (Task 4 + versioned-baseline) + API client.

Covers the pure logic of
``semantic_harness._12_runtime_probe.drift_detector`` and the HTTP contract
of ``drift_api_client`` (with mocked requests — NO real API calls):

  - snapshot item building (census artifact → ImportDomCensusSnapshot items,
    incl. the BaselineVersion stamp)
  - diff classification: Added / Removed / Changed (visibility flip, count
    change, enabled change); empty batches; identical batches → no rows
  - version-pair selection (spec: versioned-baseline-drift-triage): latest =
    newest batch of the baseline version, prev = newest batch of the
    previous version (auto or --prev pinned); empty-version legacy batches
    never participate; missing prev → RuntimeError with the seed-script hint
  - census element-set fingerprint (sha1 distortion guard input)
  - case step label extraction: TestStepComplete base64 decoding,
    intent_hint target.label, action-text fallback via TestCaseDetail
  - case matching: removed label on same page → changed; different page →
    not matched; exact vs substring label matching; Added elements never
    mark cases; non-affected cases → unchanged
  - suite sync (Task 2): membership delta computation, DB/API sync of the
    "UI Drift Recovery" suite (fake DB conn + mocked client), and
    non-blocking orchestration behavior
  - seed migration (Task 1.3): latest-batch backfill of BaselineVersion,
    idempotent skip, never overwriting an existing stamp (fake DB conn)
  - scanner aggregation (visible = any instance, in_modal, count) reused
    from full_page_scanner's pure summarize path
  - end-to-end orchestration with a mocked DriftApiClient: first run
    (baseline only), version-pair run with drift, identical content across
    versions, distortion flagging, missing prev version
  - API client Tag==1 envelope handling and error paths (never hits the
    real backend)

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_12_runtime_probe/test_drift_detector.py -q
    python -m semantic_harness._12_runtime_probe.test_drift_detector
"""
from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._12_runtime_probe import drift_api_client
from semantic_harness._12_runtime_probe import drift_detector
from semantic_harness._12_runtime_probe import seed_baseline_version as seed_mod
from semantic_harness._12_runtime_probe.drift_api_client import (
    DriftApiClient,
    DriftApiError,
)
from semantic_harness._12_runtime_probe.drift_detector import (
    CHANGE_ADDED,
    CHANGE_CHANGED,
    CHANGE_REMOVED,
    RECOVERY_SUITE_NAME,
    STATUS_CHANGED,
    STATUS_UNCHANGED,
    SUITE_CREATE_ENDPOINT,
    build_snapshot_items,
    census_element_hash,
    compute_suite_membership_changes,
    diff_batches,
    extract_case_labels,
    match_cases_to_drift,
    select_version_pair_batches,
    sync_recovery_suite,
)
from semantic_harness._12_runtime_probe.full_page_scanner import (
    summarize_elements,
)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _row(page: str, label: str, element_type: str = "button",
         visible: bool = True, enabled: bool = True, count: int = 1) -> dict:
    """One DomCensusSnapshotEntity-shaped row (backend PascalCase)."""
    return {
        "PageName": page, "ElementLabel": label, "ElementType": element_type,
        "Visible": visible, "Enabled": enabled, "Count": count,
        "InModal": False,
    }


def _encode_tsc(steps: list) -> str:
    """Encode steps into the TestStepComplete storage format (base64 JSON)."""
    return base64.b64encode(
        json.dumps({"steps": steps, "source": "import_prebuild"}).encode("utf-8")
    ).decode("ascii")


def _case(case_id: int, name: str, page: str, labels=None, tsc_steps=None,
          detail: str = "") -> dict:
    """One TestCaseModel-shaped case dict with TestStepComplete built from
    (label, action) pairs or explicit TSC steps."""
    if tsc_steps is None:
        tsc_steps = [
            {
                "step_no": i + 1,
                "action": f"Click '{label}' button",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "button", "label": label},
                },
            }
            for i, label in enumerate(labels or [])
        ]
    return {
        "Id": str(case_id),
        "TestName": name,
        "Module": page,
        "TestCaseDetail": detail,
        "TestStepComplete": _encode_tsc(tsc_steps),
    }


# ── Snapshot item building ──────────────────────────────────────────────────

class TestBuildSnapshotItems(unittest.TestCase):

    def test_flatten_census_into_items(self):
        census = {
            "project": "dealforce",
            "pages": {
                "PipelinePage": {
                    "url": "https://host/?view=pipeline",
                    "elements": [
                        {"element_type": "button", "label": "＋ New",
                         "count": 2, "visible": True, "enabled": False,
                         "in_modal": False},
                        {"element_type": "select", "label": "Stage",
                         "count": 1, "visible": False, "enabled": True,
                         "in_modal": True},
                    ],
                },
            },
        }
        items = build_snapshot_items(census)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0], {
            "PageName": "PipelinePage",
            "Url": "https://host/?view=pipeline",
            "ElementLabel": "＋ New",
            "ElementType": "button",
            "Visible": True,
            "Enabled": False,
            "Count": 2,
            "InModal": False,
        })
        self.assertEqual(items[1]["InModal"], True)
        self.assertEqual(items[1]["Visible"], False)

    def test_empty_census_yields_no_items(self):
        self.assertEqual(build_snapshot_items({"pages": {}}), [])
        self.assertEqual(build_snapshot_items({}), [])

    def test_baseline_version_stamp_per_item(self):
        """When a baseline version is given, EVERY item carries it (spec:
        every snapshot row is stamped with its capture version)."""
        census = {
            "pages": {
                "P": {"url": "u", "elements": [
                    {"element_type": "button", "label": "Save", "count": 1,
                     "visible": True, "enabled": True, "in_modal": False},
                ]},
            },
        }
        items = build_snapshot_items(census, baseline_version="v1.2")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["BaselineVersion"], "v1.2")
        # No version → no stamp (legacy shape preserved).
        self.assertNotIn("BaselineVersion", build_snapshot_items(census)[0])


# ── Diff classification ─────────────────────────────────────────────────────

class TestDiffBatches(unittest.TestCase):

    def test_removed_element(self):
        """Prev has the element, latest does not → Removed."""
        report = diff_batches(
            [_row("HistoricalPage", "+ New Deal")],
            [],
        )
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["ChangeType"], CHANGE_REMOVED)
        self.assertEqual(report[0]["PageName"], "HistoricalPage")
        self.assertEqual(report[0]["ElementLabel"], "+ New Deal")
        self.assertEqual(
            report[0]["Detail"],
            "Button '+ New Deal' no longer present on HistoricalPage",
        )

    def test_added_element(self):
        """Latest has a new input, prev does not → Added."""
        report = diff_batches(
            [],
            [_row("TaskBoardPage", "Search tasks or assignees…", "input")],
        )
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["ChangeType"], CHANGE_ADDED)
        self.assertIn("newly present on TaskBoardPage", report[0]["Detail"])

    def test_visibility_flip_is_changed(self):
        report = diff_batches(
            [_row("P", "Draft", visible=True)],
            [_row("P", "Draft", visible=False)],
        )
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["ChangeType"], CHANGE_CHANGED)
        self.assertIn("visible True→False", report[0]["Detail"])

    def test_count_change_is_changed(self):
        report = diff_batches(
            [_row("P", "Edit", count=3)],
            [_row("P", "Edit", count=1)],
        )
        self.assertEqual(report[0]["ChangeType"], CHANGE_CHANGED)
        self.assertIn("count 3→1", report[0]["Detail"])

    def test_enabled_change_is_changed(self):
        report = diff_batches(
            [_row("P", "Submit", enabled=True)],
            [_row("P", "Submit", enabled=False)],
        )
        self.assertEqual(report[0]["ChangeType"], CHANGE_CHANGED)
        self.assertIn("enabled True→False", report[0]["Detail"])

    def test_identical_batches_no_rows(self):
        rows = [_row("P", "A"), _row("P", "B", "input"), _row("Q", "C")]
        self.assertEqual(diff_batches(rows, [dict(r) for r in rows]), [])

    def test_empty_batches_no_rows(self):
        self.assertEqual(diff_batches([], []), [])
        self.assertEqual(diff_batches([], [_row("P", "X")])[0]["ChangeType"],
                         CHANGE_ADDED)
        self.assertEqual(diff_batches([_row("P", "X")], [])[0]["ChangeType"],
                         CHANGE_REMOVED)

    def test_same_label_different_pages_are_independent(self):
        """The diff key is (PageName, ElementLabel) — the same label on two
        pages never cancels out."""
        report = diff_batches(
            [_row("PageA", "Save"), _row("PageB", "Save")],
            [_row("PageA", "Save")],
        )
        self.assertEqual(
            [(r["PageName"], r["ChangeType"]) for r in report],
            [("PageB", CHANGE_REMOVED)],
        )

    def test_unchanged_fields_do_not_trigger_changed(self):
        """Only Visible/Enabled/Count participate in Changed — InModal and
        Url differences alone are NOT drift."""
        report = diff_batches(
            [{**_row("P", "X"), "InModal": False, "Url": "http://old"}],
            [{**_row("P", "X"), "InModal": True, "Url": "http://new"}],
        )
        self.assertEqual(report, [])


# ── Version-pair selection (spec: versioned-baseline-drift-triage) ──────────

def _batch(batch_id: str, version: str, probe_time: str = "") -> dict:
    """One GetDomCensusBatches row (newest-first list order matters)."""
    return {
        "BatchId": batch_id, "ProbeTime": probe_time,
        "ItemCount": 1, "BaselineVersion": version,
    }


class TestSelectVersionPairBatches(unittest.TestCase):
    """latest = newest batch of the baseline version; prev = newest batch of
    the previous version (auto or pinned); empty-version batches excluded."""

    def test_auto_prev_picks_newest_other_version(self):
        batches = [
            _batch("B4", "v1.2"), _batch("B3", "v1.2"),
            _batch("B2", "v1.1"), _batch("B1", "v1.0"),
        ]
        latest, prev = select_version_pair_batches(batches, "v1.2")
        self.assertEqual(latest["BatchId"], "B4")
        self.assertEqual(prev["BatchId"], "B2")

    def test_latest_is_newest_batch_of_baseline_version(self):
        """Same version may have many batches — the newest one is latest."""
        batches = [
            _batch("B3", "v1.2"), _batch("B2", "v1.2"), _batch("B1", "v1.1"),
        ]
        latest, prev = select_version_pair_batches(batches, "v1.2")
        self.assertEqual(latest["BatchId"], "B3")
        self.assertEqual(prev["BatchId"], "B1")

    def test_explicit_prev_pins_the_version(self):
        batches = [
            _batch("B3", "v1.2"), _batch("B2", "v1.1"), _batch("B1", "v1.0"),
        ]
        latest, prev = select_version_pair_batches(
            batches, "v1.2", prev_version="v1.0",
        )
        self.assertEqual(prev["BatchId"], "B1")

    def test_empty_version_batches_never_participate(self):
        """Legacy unseeded batches (BaselineVersion='') are skipped in AUTO
        prev detection even when they are newer than the seeded one."""
        batches = [
            _batch("B3", "v1.2"), _batch("B2", ""), _batch("B1", "v1.1"),
        ]
        latest, prev = select_version_pair_batches(batches, "v1.2")
        self.assertEqual(latest["BatchId"], "B3")
        self.assertEqual(prev["BatchId"], "B1")

    def test_prev_equal_to_baseline_raises(self):
        batches = [_batch("B1", "v1.1"), _batch("B0", "v1.1")]
        with self.assertRaises(RuntimeError) as ctx:
            select_version_pair_batches(batches, "v1.1", prev_version="v1.1")
        self.assertIn("cannot be diffed against itself", str(ctx.exception))

    def test_missing_prev_raises_with_seed_hint(self):
        """No batch of another version → fail-fast pointing at the seed
        script (no implicit backfill)."""
        batches = [_batch("B2", "v1.2"), _batch("B1", "")]
        with self.assertRaises(RuntimeError) as ctx:
            select_version_pair_batches(batches, "v1.2")
        self.assertIn("seed", str(ctx.exception))

    def test_missing_prev_all_legacy_batches_mentions_migration(self):
        """When NO batch carries any version (latest resolves only via the
        just-imported fallback), the prev-missing error additionally points
        at the version-aware backend / Task 1 migration."""
        batches = [_batch("B2", ""), _batch("B1", "")]
        with self.assertRaises(RuntimeError) as ctx:
            select_version_pair_batches(
                batches, "v1.2", current_batch_id="B2",
            )
        self.assertIn("BaselineVersion", str(ctx.exception))
        self.assertIn("seed", str(ctx.exception))

    def test_legacy_backend_latest_falls_back_to_current_batch(self):
        """All-empty versions: even with the just-imported batch standing in
        as latest, prev is still missing (all legacy) → seed-hint error."""
        batches = [_batch("B2", ""), _batch("B1", "")]
        with self.assertRaises(RuntimeError) as ctx:
            select_version_pair_batches(
                batches, "v1.2", current_batch_id="B2",
            )
        self.assertIn("seed", str(ctx.exception))

    def test_legacy_backend_latest_fallback_with_seeded_prev(self):
        batches = [_batch("B2", ""), _batch("B1", "v1.1")]
        latest, prev = select_version_pair_batches(
            batches, "v1.2", current_batch_id="B2",
        )
        self.assertEqual(latest["BatchId"], "B2")
        self.assertEqual(prev["BatchId"], "B1")

    def test_current_batch_missing_and_no_version_match_raises(self):
        batches = [_batch("B9", "v9.9")]
        with self.assertRaises(RuntimeError):
            select_version_pair_batches(
                batches, "v1.2", current_batch_id="B2",
            )

    def test_explicit_prev_without_census_raises_with_seed_hint(self):
        batches = [_batch("B2", "v1.2"), _batch("B1", "v1.1")]
        with self.assertRaises(RuntimeError) as ctx:
            select_version_pair_batches(
                batches, "v1.2", prev_version="v1.0",
            )
        self.assertIn("seed", str(ctx.exception))


class TestCensusElementHash(unittest.TestCase):
    """sha1 fingerprint over sorted (page, label, type) triples — the
    distortion guard's input."""

    def test_order_insensitive(self):
        a = [_row("P", "B"), _row("P", "A"), _row("Q", "C")]
        b = [_row("Q", "C"), _row("P", "A"), _row("P", "B")]
        self.assertEqual(census_element_hash(a), census_element_hash(b))

    def test_flags_do_not_affect_hash(self):
        """Only (page, label, type) participates — Visible/Count noise must
        not trigger the distortion warning."""
        a = [_row("P", "X", visible=True, count=3)]
        b = [{**_row("P", "X"), "Visible": False, "Count": 9,
              "InModal": True, "Url": "http://x"}]
        self.assertEqual(census_element_hash(a), census_element_hash(b))

    def test_added_removed_renamed_and_page_changes_detected(self):
        base = [_row("P", "A"), _row("P", "B")]
        self.assertNotEqual(
            census_element_hash(base),
            census_element_hash([_row("P", "A")]),  # removed
        )
        self.assertNotEqual(
            census_element_hash(base),
            census_element_hash([_row("P", "A"), _row("P", "B2")]),  # renamed
        )
        self.assertNotEqual(
            census_element_hash(base),
            census_element_hash([_row("P", "A"), _row("Q", "B")]),  # page move
        )
        self.assertNotEqual(
            census_element_hash(base),
            census_element_hash([_row("P", "A"), _row("P", "B", "input")]),
        )  # type change

    def test_empty_rows_hash_is_stable(self):
        self.assertEqual(census_element_hash([]), census_element_hash([]))
        self.assertNotEqual(census_element_hash([]), census_element_hash(
            [_row("P", "X")],
        ))


# ── Case step label extraction ──────────────────────────────────────────────

class TestExtractCaseLabels(unittest.TestCase):

    def test_labels_from_intent_hints(self):
        case = _case(1, "c", "P", labels=["Save", "Cancel"])
        self.assertEqual(extract_case_labels(case), ["Save", "Cancel"])

    def test_intent_hint_target_text_fallback(self):
        steps = [{
            "step_no": 1, "action": "click",
            "intent_hint": {"target": {"text": "Close"}},
        }]
        case = _case(1, "c", "P", tsc_steps=steps)
        self.assertEqual(extract_case_labels(case), ["Close"])

    def test_action_text_fallback_when_no_intent_hint(self):
        steps = [
            {"step_no": 1, "action": "Click 'Submit' button"},
            {"step_no": 2, "action": "Fill 'ACME' into the input field with "
                                     "label or placeholder 'Client Name'"},
        ]
        case = _case(1, "c", "P", tsc_steps=steps)
        self.assertEqual(extract_case_labels(case), ["Submit", "Client Name"])

    def test_test_case_detail_fallback(self):
        """Cases without TestStepComplete: labels parsed from the
        TestCaseDetail action lines."""
        case = {
            "Id": "7", "TestName": "legacy", "Module": "P",
            "TestCaseDetail": "1.Click 'New' button\n2.Click 'Save' button",
            "TestStepComplete": "",
        }
        self.assertEqual(extract_case_labels(case), ["New", "Save"])

    def test_empty_case(self):
        self.assertEqual(extract_case_labels({"TestStepComplete": ""}), [])

    def test_garbage_tsc_decodes_to_empty(self):
        self.assertEqual(
            extract_case_labels({"TestStepComplete": "!!!not-base64!!!"}),
            [],
        )


# ── Case ↔ drift matching ───────────────────────────────────────────────────

class TestMatchCasesToDrift(unittest.TestCase):

    def test_removed_label_on_same_page_marks_changed(self):
        report = [{
            "PageName": "HistoricalPage", "ElementLabel": "+ New Deal",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "Button '+ New Deal' no longer present on HistoricalPage",
        }]
        case = _case(11, "Create deal", "HistoricalPage",
                     labels=["+ New Deal", "Save"])
        updates = match_cases_to_drift(report, [case], "20260905T100000")
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["TestCaseId"], 11)
        self.assertEqual(updates[0]["UiDriftStatus"], "changed")
        self.assertEqual(
            updates[0]["UiDriftDetail"],
            "Button '+ New Deal' no longer present on HistoricalPage "
            "(batch 20260905T100000)",
        )

    def test_removed_label_on_different_page_not_matched(self):
        """Label exists in the case, but on another page → NOT changed
        (page-scoped matching)."""
        report = [{
            "PageName": "HistoricalPage", "ElementLabel": "+ New Deal",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "x",
        }]
        case = _case(11, "Create deal", "PipelinePage", labels=["+ New Deal"])
        updates = match_cases_to_drift(report, [case])
        self.assertEqual(updates[0]["UiDriftStatus"], "unchanged")
        self.assertIsNone(updates[0]["UiDriftDetail"])

    def test_page_suffix_normalization_matches(self):
        """Case Module 'Pipeline' matches report PageName 'PipelinePage'
        (suffix-insensitive, mirrors the precheck's page resolution)."""
        report = [{
            "PageName": "PipelinePage", "ElementLabel": "Add",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "x",
        }]
        case = _case(11, "c", "Pipeline", labels=["Add"])
        updates = match_cases_to_drift(report, [case])
        self.assertEqual(updates[0]["UiDriftStatus"], "changed")

    def test_label_matching_is_exact_not_substring(self):
        """A case step referencing 'New' must NOT match a removed label
        'New Deal' (exact match, consistent with the precheck's
        ``label in remove`` approach)."""
        report = [{
            "PageName": "P", "ElementLabel": "New Deal",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "x",
        }]
        case = _case(11, "c", "P", labels=["New"])
        updates = match_cases_to_drift(report, [case])
        self.assertEqual(updates[0]["UiDriftStatus"], "unchanged")

    def test_added_elements_never_mark_cases(self):
        report = [{
            "PageName": "P", "ElementLabel": "Brand New Button",
            "ElementType": "button", "ChangeType": CHANGE_ADDED,
            "Detail": "x",
        }]
        case = _case(11, "c", "P", labels=["Brand New Button"])
        updates = match_cases_to_drift(report, [case])
        self.assertEqual(updates[0]["UiDriftStatus"], "unchanged")

    def test_changed_element_marks_changed_with_detail(self):
        report = [{
            "PageName": "P", "ElementLabel": "Submit",
            "ElementType": "button", "ChangeType": CHANGE_CHANGED,
            "Detail": "Button 'Submit' changed on P: count 3→1",
        }]
        case = _case(11, "c", "P", labels=["Submit"])
        updates = match_cases_to_drift(report, [case], "B2")
        self.assertEqual(updates[0]["UiDriftStatus"], "changed")
        self.assertIn("Button 'Submit' changed on P (batch B2)", 
                      updates[0]["UiDriftDetail"])
        self.assertIn("count 3→1", updates[0]["UiDriftDetail"])

    def test_unaffected_case_marked_unchanged(self):
        report = [{
            "PageName": "P", "ElementLabel": "Gone",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "x",
        }]
        case = _case(12, "other", "P", labels=["Unrelated"])
        updates = match_cases_to_drift(report, [case])
        self.assertEqual(updates[0]["UiDriftStatus"], "unchanged")
        self.assertIsNone(updates[0]["UiDriftDetail"])

    def test_no_report_marks_all_unchanged(self):
        cases = [_case(1, "a", "P", labels=["X"]), _case(2, "b", "Q")]
        updates = match_cases_to_drift([], cases)
        self.assertEqual(
            [u["UiDriftStatus"] for u in updates],
            ["unchanged", "unchanged"],
        )

    def test_multiple_drift_notes_joined_and_capped(self):
        report = [
            {"PageName": "P", "ElementLabel": f"Btn {i}",
             "ElementType": "button", "ChangeType": CHANGE_REMOVED,
             "Detail": "x"}
            for i in range(50)
        ]
        case = _case(1, "c", "P", labels=[f"Btn {i}" for i in range(50)])
        updates = match_cases_to_drift(report, [case])
        self.assertEqual(updates[0]["UiDriftStatus"], "changed")
        self.assertLessEqual(len(updates[0]["UiDriftDetail"]), 500)

    def test_case_without_usable_id_skipped(self):
        report = [{
            "PageName": "P", "ElementLabel": "X",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "x",
        }]
        bad = _case(0, "no id", "P", labels=["X"])
        self.assertEqual(match_cases_to_drift(report, [bad]), [])

    def test_legacy_drifted_case_never_overwritten(self):
        """A case already carrying the legacy live-mask 'drifted' mark is
        skipped — even when its label matches a Removed element — so the
        versioned verdict cannot clobber the pre-versioning signal."""
        report = [{
            "PageName": "P", "ElementLabel": "X",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "x",
        }]
        drifted = {**_case(11, "c", "P", labels=["X"]),
                   "UiDriftStatus": "drifted"}
        fresh = _case(12, "d", "P", labels=["X"])
        updates = match_cases_to_drift(report, [drifted, fresh])
        self.assertEqual([u["TestCaseId"] for u in updates], [12])
        self.assertEqual(updates[0]["UiDriftStatus"], "changed")


# ── Suite sync (Task 2: recovery suite membership) ──────────────────────────

class TestComputeSuiteMembershipChanges(unittest.TestCase):
    """Pure delta: to_add = drifted − current, to_remove = current − drifted."""

    def test_empty_drifted_removes_all_members(self):
        to_add, to_remove = compute_suite_membership_changes([1, 2, 3], set())
        self.assertEqual(to_add, [])
        self.assertEqual(to_remove, [1, 2, 3])

    def test_new_drifted_adds_difference_only(self):
        to_add, to_remove = compute_suite_membership_changes([], {5, 6})
        self.assertEqual(to_add, [5, 6])
        self.assertEqual(to_remove, [])

    def test_overlap_adds_and_removes_only_differences(self):
        to_add, to_remove = compute_suite_membership_changes([1, 2, 3], {2, 3, 4})
        self.assertEqual(to_add, [4])
        self.assertEqual(to_remove, [1])

    def test_identical_sets_no_changes(self):
        self.assertEqual(
            compute_suite_membership_changes([2, 1], {1, 2}), ([], []),
        )

    def test_both_empty(self):
        self.assertEqual(compute_suite_membership_changes([], set()), ([], []))

    def test_duplicates_and_garbage_coerced(self):
        """Ids are int-coerced + deduped; non-positive / unparseable dropped."""
        to_add, to_remove = compute_suite_membership_changes(
            [7, "7", "x", 0, -3], {"7", 9},
        )
        self.assertEqual(to_add, [9])
        self.assertEqual(to_remove, [])

    def test_results_sorted(self):
        to_add, to_remove = compute_suite_membership_changes([9, 4], {1, 9})
        self.assertEqual(to_add, [1])
        self.assertEqual(to_remove, [4])


class _FakeDbCursor:
    def __init__(self, conn):
        self._conn = conn

    def fetchone(self):
        if self._conn.fetchone_results:
            return self._conn.fetchone_results.pop(0)
        return None


class _FakeDbConn:
    """Minimal case_importer-style connection recording executed SQL."""

    def __init__(self):
        self.fetchone_results = []
        self.commits = 0
        self.closed = False

    def cursor(self):
        return _FakeDbCursor(self)

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


class TestSyncRecoverySuite(unittest.TestCase):
    """sync_recovery_suite with a fake DB connection + mocked API client
    (case_importer._execute is patched — never touches a real DB)."""

    PROJECT_ID = 42

    def setUp(self):
        self.client = mock.Mock(spec=DriftApiClient)

    @staticmethod
    def _run(fake_conn, drifted, client):
        recorded = []

        def fake_execute(cursor, sql, params=(), conn=None):
            recorded.append((sql, params))

        with mock.patch(
            "semantic_harness._90_pipeline.case_importer._execute",
            side_effect=fake_execute,
        ):
            result = sync_recovery_suite(
                TestSyncRecoverySuite.PROJECT_ID, drifted,
                client=client, conn=fake_conn,
            )
        return result, recorded

    @staticmethod
    def _update_calls(recorded):
        return [(sql, params) for sql, params in recorded
                if "UPDATE SuiteEntity" in sql]

    def test_no_suite_no_drift_skips_creation_and_update(self):
        """Design decision: no empty suite is created on clean runs."""
        conn = _FakeDbConn()  # fetchone → None → suite missing
        result, recorded = self._run(conn, set(), self.client)
        self.assertEqual(result, 0)
        self.client._request.assert_not_called()
        self.assertEqual(self._update_calls(recorded), [])
        self.assertEqual(conn.commits, 0)

    def test_prunes_members_when_drift_resolved(self):
        """Existing suite with members + no drifted cases → emptied."""
        conn = _FakeDbConn()
        conn.fetchone_results = [(555, "101,102")]
        result, recorded = self._run(conn, set(), self.client)
        self.assertEqual(result, 0)
        updates = self._update_calls(recorded)
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0][1], ("", 555))
        self.assertEqual(conn.commits, 1)

    def test_sets_membership_exactly(self):
        conn = _FakeDbConn()
        conn.fetchone_results = [(555, "1,2")]
        result, recorded = self._run(conn, {2, 3}, self.client)
        self.assertEqual(result, 2)
        updates = self._update_calls(recorded)
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0][1], ("2,3", 555))
        self.assertEqual(conn.commits, 1)

    def test_already_in_sync_noop(self):
        conn = _FakeDbConn()
        conn.fetchone_results = [(555, "2,3")]
        result, recorded = self._run(conn, {2, 3}, self.client)
        self.assertEqual(result, 2)
        self.assertEqual(self._update_calls(recorded), [])
        self.assertEqual(conn.commits, 0)
        self.client._request.assert_not_called()

    def test_creates_suite_via_api_then_sets_members(self):
        """Missing suite + drifted cases → POST /Suite/CreateOrUpdate then
        membership UPDATE on the new suite row."""
        conn = _FakeDbConn()
        # 1st fetchone: suite lookup (missing); 2nd: re-resolve after create.
        conn.fetchone_results = [None, (999, "")]
        self.client._request.return_value = {"Tag": 1, "Data": "999"}

        result, recorded = self._run(conn, {5}, self.client)

        self.assertEqual(result, 1)
        self.client._request.assert_called_once()
        args, kwargs = self.client._request.call_args
        self.assertEqual(args[0], "POST")
        self.assertEqual(args[1], SUITE_CREATE_ENDPOINT)
        body = kwargs["json_body"]
        self.assertEqual(body["Name"], RECOVERY_SUITE_NAME)
        self.assertEqual(body["ProjectId"], str(self.PROJECT_ID))
        updates = self._update_calls(recorded)
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0][1], ("5", 999))
        self.assertEqual(conn.commits, 1)

    def test_create_api_failure_propagates_to_caller(self):
        """The caller (run_drift_detection) owns the non-blocking handling —
        sync itself lets the error bubble up."""
        conn = _FakeDbConn()
        conn.fetchone_results = [None]  # suite missing
        self.client._request.side_effect = DriftApiError("401 unauthorized")
        with self.assertRaises(DriftApiError):
            self._run(conn, {5}, self.client)


# ── Scanner aggregation (spec: dedup + any-visible + any-in-modal) ──────────

class TestScannerAggregation(unittest.TestCase):

    def test_aggregate_identical_rows_with_count(self):
        raw = [
            {"element_type": "button", "label": "Edit", "visible": True,
             "enabled": True, "in_modal": False},
            {"element_type": "button", "label": "Edit", "visible": False,
             "enabled": False, "in_modal": False},
            {"element_type": "button", "label": "Edit", "visible": False,
             "enabled": False, "in_modal": True},
        ]
        self.assertEqual(
            summarize_elements(raw),
            [{"element_type": "button", "label": "Edit", "count": 3,
              "visible": True, "enabled": False, "in_modal": True}],
        )

    def test_garbage_labels_dropped(self):
        raw = [
            {"element_type": "button", "label": "", "visible": True,
             "enabled": True, "in_modal": False},
            {"element_type": "button", "label": "✕", "visible": True,
             "enabled": True, "in_modal": False},
        ]
        self.assertEqual(summarize_elements(raw), [])


# ── API client (mocked transport) ───────────────────────────────────────────

class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or json.dumps(payload or {})

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class TestDriftApiClient(unittest.TestCase):
    """HTTP contract tests with mocked requests.request — never hits the
    real backend."""

    def setUp(self):
        self.client = DriftApiClient(api_base="http://backend.test")
        # Bypass the real login flow — unauthenticated calls.
        self.client._headers = {}

    def test_tag_one_success_envelope(self):
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload={"Tag": 1, "Data": {"Imported": 5}}),
        ) as req:
            imported = self.client.import_dom_census_snapshot(
                42, "B1", "2026-09-05T10:00:00",
                [{"PageName": "P", "Url": "u", "ElementLabel": "X",
                  "ElementType": "button", "Visible": True, "Enabled": True,
                  "Count": 1, "InModal": False}],
            )
        self.assertEqual(imported, 5)
        self.assertEqual(req.call_args.args[0], "POST")
        self.assertEqual(
            req.call_args.args[1], "http://backend.test/TestCase/ImportDomCensusSnapshot",
        )
        body = req.call_args.kwargs["json"]
        self.assertEqual(body["ProjectId"], 42)
        self.assertEqual(body["BatchId"], "B1")
        self.assertEqual(len(body["Items"]), 1)

    def test_tag_zero_raises(self):
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload={"Tag": 0, "Message": "boom"}),
        ):
            with self.assertRaises(DriftApiError) as ctx:
                self.client.import_dom_census_snapshot(
                    1, "B", "t", [{"PageName": "P"}],
                )
            self.assertIn("boom", str(ctx.exception))

    def test_non_200_raises(self):
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(status_code=500, payload={},
                                       text="server error"),
        ):
            with self.assertRaises(DriftApiError):
                self.client.get_dom_census_batches(1)

    def test_get_batches_normalizes_rows(self):
        payload = {"Tag": 1, "Data": [
            {"BatchId": "B2", "ProbeTime": "2026-09-05T10:00:00",
             "ItemCount": 30, "BaselineVersion": "v1.2"},
            {"BatchId": "B1", "ProbeTime": "2026-09-04T10:00:00",
             "ItemCount": 28, "BaselineVersion": "v1.1"},
        ]}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ) as req:
            batches = self.client.get_dom_census_batches(42, top=2)
        self.assertEqual(batches[0]["BatchId"], "B2")
        self.assertEqual(batches[1]["ItemCount"], 28)
        self.assertEqual(batches[0]["BaselineVersion"], "v1.2")
        self.assertEqual(batches[1]["BaselineVersion"], "v1.1")
        self.assertEqual(
            req.call_args.kwargs["params"], {"projectId": 42, "top": 2},
        )

    def test_get_batches_missing_version_normalizes_to_empty(self):
        """Backends predating the versioned migration return no
        BaselineVersion — normalized to "" (never None)."""
        payload = {"Tag": 1, "Data": [{"BatchId": "B1", "ItemCount": 1}]}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ):
            batches = self.client.get_dom_census_batches(42)
        self.assertEqual(batches[0]["BaselineVersion"], "")

    def test_get_batches_normalizes_master_fields(self):
        """Master-data revision: batch rows additionally carry VersionCode /
        VersionName (empty on backends predating the revision)."""
        payload = {"Tag": 1, "Data": [
            {"BatchId": "B2", "ItemCount": 30, "BaselineVersion": "V2",
             "VersionCode": "V2", "VersionName": "v1.2"},
            {"BatchId": "B1", "ItemCount": 28, "BaselineVersion": "V1"},
        ]}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ):
            batches = self.client.get_dom_census_batches(42)
        self.assertEqual(batches[0]["VersionCode"], "V2")
        self.assertEqual(batches[0]["VersionName"], "v1.2")
        self.assertEqual(batches[1]["VersionCode"], "")
        self.assertEqual(batches[1]["VersionName"], "")

    def test_resolve_version_master_sends_raw_and_source(self):
        payload = {"Tag": 1, "Data": {
            "Id": "7", "ProjectId": 42, "VersionCode": "V1",
            "DisplayName": "v1.1-legacy", "Confirmed": False,
            "Source": "seed", "Remark": "",
        }}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ) as req:
            master = self.client.resolve_drift_version_master(
                42, raw_version="v1.1-legacy", source="seed",
            )
        self.assertEqual(
            req.call_args.args[1],
            "http://backend.test/TestCase/ResolveDriftVersionMaster",
        )
        body = req.call_args.kwargs["json"]
        self.assertEqual(body["ProjectId"], 42)
        self.assertEqual(body["RawVersion"], "v1.1-legacy")
        self.assertEqual(body["Source"], "seed")
        # Normalized (string-safe) master row comes back.
        self.assertEqual(master["Id"], 7)
        self.assertEqual(master["VersionCode"], "V1")
        self.assertEqual(master["DisplayName"], "v1.1-legacy")
        self.assertEqual(master["Source"], "seed")

    def test_resolve_version_master_omits_source_by_default(self):
        payload = {"Tag": 1, "Data": {"Id": 1, "VersionCode": "V1"}}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ) as req:
            self.client.resolve_drift_version_master(42)
        self.assertNotIn("Source", req.call_args.kwargs["json"])
        self.assertEqual(req.call_args.kwargs["json"]["RawVersion"], "")

    def test_save_version_master_omits_confirmed_when_none(self):
        payload = {"Tag": 1, "Data": {"Id": 1, "VersionCode": "V1",
                                      "DisplayName": "v1.2"}}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ) as req:
            master = self.client.save_drift_version_master(
                master_id=1, display_name="v1.2", remark="renamed",
            )
        self.assertEqual(
            req.call_args.args[1],
            "http://backend.test/TestCase/SaveDriftVersionMaster",
        )
        body = req.call_args.kwargs["json"]
        self.assertEqual(body["Id"], 1)
        self.assertEqual(body["DisplayName"], "v1.2")
        self.assertNotIn("Confirmed", body)
        self.assertEqual(master["DisplayName"], "v1.2")

    def test_save_version_master_sends_confirmed_when_given(self):
        payload = {"Tag": 1, "Data": {"Id": 1, "Confirmed": True}}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ) as req:
            self.client.save_drift_version_master(
                master_id=1, confirmed=True,
            )
        self.assertIs(req.call_args.kwargs["json"]["Confirmed"], True)

    def test_get_version_master_list_normalizes_rows(self):
        payload = {"Tag": 1, "Data": [
            {"VersionCode": "V1", "DisplayName": "v1.1-legacy",
             "Source": "seed"},
            {"versionCode": "V2", "displayName": "v1.2"},
        ]}
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload=payload),
        ) as req:
            masters = self.client.get_drift_version_master_list(42)
        self.assertEqual(
            req.call_args.kwargs["params"], {"projectId": 42},
        )
        self.assertEqual(masters[0]["VersionCode"], "V1")
        self.assertEqual(masters[0]["Source"], "seed")
        # camelCase payloads normalize to the same shape.
        self.assertEqual(masters[1]["VersionCode"], "V2")
        self.assertEqual(masters[1]["DisplayName"], "v1.2")

    def test_import_snapshot_sends_batch_level_version(self):
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload={"Tag": 1, "Data": {"Imported": 1}}),
        ) as req:
            self.client.import_dom_census_snapshot(
                42, "B1", "t",
                [{"PageName": "P", "ElementLabel": "X", "ElementType": "button",
                  "Visible": True, "Enabled": True, "Count": 1}],
                baseline_version="v1.2",
            )
        body = req.call_args.kwargs["json"]
        self.assertEqual(body["BaselineVersion"], "v1.2")

    def test_import_snapshot_without_version_omits_field(self):
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload={"Tag": 1, "Data": {"Imported": 1}}),
        ) as req:
            self.client.import_dom_census_snapshot(
                42, "B1", "t",
                [{"PageName": "P", "ElementLabel": "X", "ElementType": "button",
                  "Visible": True, "Enabled": True, "Count": 1}],
            )
        self.assertNotIn("BaselineVersion", req.call_args.kwargs["json"])

    def test_get_snapshot_rows_pages_through(self):
        page1 = {"Tag": 1, "Data": [_row("P", f"L{i}") for i in range(500)],
                 "Total": 600}
        page2 = {"Tag": 1, "Data": [_row("P", f"L{i}") for i in range(500, 600)],
                 "Total": 600}
        with mock.patch.object(
            drift_api_client.requests, "request",
            side_effect=[_FakeResponse(payload=page1),
                         _FakeResponse(payload=page2)],
        ) as req:
            rows = self.client.get_dom_census_snapshot_rows(42, "B1")
        self.assertEqual(len(rows), 600)
        self.assertEqual(req.call_count, 2)
        self.assertEqual(req.call_args_list[1].kwargs["json"]["PageIndex"], 2)

    def test_empty_items_rejected_client_side(self):
        """The backend rejects empty items — the client must refuse to call."""
        with mock.patch.object(drift_api_client.requests, "request"):
            with self.assertRaises(DriftApiError):
                self.client.save_ui_drift_report(1, "a", "b", [])
            with self.assertRaises(DriftApiError):
                self.client.update_ui_drift_status([])
            with self.assertRaises(DriftApiError):
                self.client.import_dom_census_snapshot(1, "B", "t", [])

    def test_update_status_request_shape(self):
        with mock.patch.object(
            drift_api_client.requests, "request",
            return_value=_FakeResponse(payload={"Tag": 1, "Data": {"Updated": 3}}),
        ) as req:
            updated = self.client.update_ui_drift_status([
                {"TestCaseId": 1, "UiDriftStatus": "drifted",
                 "UiDriftDetail": "d"},
                {"TestCaseId": 2, "UiDriftStatus": "clean",
                 "UiDriftDetail": None},
            ])
        self.assertEqual(updated, 3)
        body = req.call_args.kwargs["json"]
        self.assertEqual(body["Updates"][0]["TestCaseId"], 1)
        self.assertEqual(body["Updates"][0]["UiDriftStatus"], "drifted")

    def test_get_project_test_cases_pages_through(self):
        def make_cases(n, start):
            return [
                {"Id": str(start + i), "TestName": f"case {start + i}",
                 "Module": "P", "TestCaseDetail": "1.Click 'X'",
                 "TestStepComplete": ""}
                for i in range(n)
            ]
        page1 = {"Tag": 1, "Data": make_cases(500, 1)}
        page2 = {"Tag": 1, "Data": make_cases(10, 501)}
        with mock.patch.object(
            drift_api_client.requests, "request",
            side_effect=[_FakeResponse(payload=page1),
                         _FakeResponse(payload=page2)],
        ) as req:
            cases = self.client.get_project_test_cases(42)
        self.assertEqual(len(cases), 510)
        self.assertEqual(cases[0]["TestName"], "case 1")
        self.assertEqual(
            req.call_args_list[0].kwargs["json"]["ProjectId"], "42",
        )


# ── Orchestration (mocked client + mocked scan) ────────────────────────────

def _census(pages_spec: dict) -> dict:
    """Build a minimal full_dom_census artifact."""
    return {
        "project": "drifttest",
        "probe_time": "2026-09-05T10:00:00+08:00",
        "login_succeeded": True,
        "pages": {
            page: {
                "url": f"https://host/?view={page}",
                "probe_time": "2026-09-05T10:00:01+08:00",
                "elements": [
                    {"element_type": t, "label": l, "count": 1,
                     "visible": True, "enabled": True, "in_modal": False}
                    for (t, l) in elements
                ],
            }
            for page, elements in pages_spec.items()
        },
    }


class TestRunDriftDetection(unittest.TestCase):
    """End-to-end orchestration with the API client fully mocked."""

    PROJECT = "drifttest"

    def setUp(self):
        # Census fixture: one page, two buttons, stamped with the capture
        # version (production path: the probe writes the FE package.json
        # version into the census artifact — never re-guessed later).
        self.census = _census({
            "PipelinePage": [("button", "Save"), ("button", "＋ New")],
        })
        self.census["baseline_version"] = "v1.2"
        # Drift: "＋ New" was removed between the two batches.
        self.report_items = [{
            "PageName": "PipelinePage", "ElementLabel": "＋ New",
            "ElementType": "button", "ChangeType": CHANGE_REMOVED,
            "Detail": "Button '＋ New' no longer present on PipelinePage",
        }]
        self.cases = [
            _case(101, "create", "PipelinePage", labels=["＋ New"]),
            _case(102, "view", "PipelinePage", labels=["Save"]),
        ]

    def _client(self, batches, prev_rows, latest_rows, cases):
        """Mock DriftApiClient mirroring production ordering: the run first
        IMPORTS the fresh snapshot (under a generated batch id) and only
        THEN fetches the batch list — so the fixture's NEWEST batch entry
        stands for the just-imported batch and gets the real id patched in
        (otherwise the distortion guard would mistake it for a previous
        same-version batch). Row lookups for that id resolve to the
        fixture's newest-batch rows."""
        client = mock.Mock(spec=DriftApiClient)
        state = {
            "current": "",
            "fixture_newest": batches[0]["BatchId"] if batches else "",
        }

        def fake_import(**kwargs):
            state["current"] = str(kwargs.get("batch_id") or "")
            return len(kwargs.get("items") or [])

        def fake_batches(project_id, top=50):
            out = [dict(b) for b in batches]
            if out and state["current"]:
                out[0]["BatchId"] = state["current"]
            return out

        def fake_rows(project_id, batch_id):
            if batch_id in (prev_rows or {}):
                return prev_rows[batch_id]
            if batch_id == state["current"]:
                batch_id = state["fixture_newest"]
            return (latest_rows or {}).get(batch_id, [])

        client.import_dom_census_snapshot.side_effect = fake_import
        client.get_dom_census_batches.side_effect = fake_batches
        client.get_dom_census_snapshot_rows.side_effect = fake_rows
        client.save_ui_drift_report.return_value = len(self.report_items)
        client.get_project_test_cases.return_value = cases
        client.update_ui_drift_status.return_value = len(cases)
        # Master-table display names (display-only lookup in the detector).
        client.get_drift_version_master_list.return_value = []
        return client

    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.ProjectConfig")
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.DriftApiClient")
    def test_first_run_baseline_only(self, client_cls, config_cls):
        """Only 1 batch in DB → snapshot saved, NO diff, NO case updates."""
        config_cls.load.return_value = mock.Mock(project_id=42, output_dir=Path(tempfile_dir()))
        client = self._client(
            batches=[{"BatchId": "B1", "ProbeTime": "t", "ItemCount": 2,
                      "BaselineVersion": ""}],
            prev_rows={}, latest_rows={}, cases=self.cases,
        )
        client_cls.return_value = client

        summary = drift_detector.run_drift_detection(
            self.PROJECT, census=self.census,
        )
        self.assertTrue(summary["ok"])
        self.assertTrue(summary["first_batch"])
        self.assertTrue(summary["batch_id"])
        self.assertEqual(summary["baseline_version"], "v1.2")
        client.import_dom_census_snapshot.assert_called_once()
        client.get_dom_census_snapshot_rows.assert_not_called()
        client.save_ui_drift_report.assert_not_called()
        client.update_ui_drift_status.assert_not_called()
        self.assertEqual(summary["pages"], 1)
        self.assertEqual(summary["elements"], 2)

    @mock.patch(
        "semantic_harness._12_runtime_probe.drift_detector.sync_recovery_suite",
        return_value=0,
    )
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.ProjectConfig")
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.DriftApiClient")
    def test_version_pair_run_marks_changed_and_unchanged(
        self, client_cls, config_cls, sync_mock,
    ):
        """v1.2 vs v1.1 version-pair diff: '＋ New' removed → the case
        referencing it is marked changed@v1.2, all others unchanged@v1.2."""
        config_cls.load.return_value = mock.Mock(project_id=42, output_dir=Path(tempfile_dir()))
        prev_rows = {"B1": [_row("PipelinePage", "Save"),
                            _row("PipelinePage", "＋ New")]}
        latest_rows = {"B2": [_row("PipelinePage", "Save")]}
        client = self._client(
            batches=[
                {"BatchId": "B2", "ProbeTime": "t2", "ItemCount": 1,
                 "BaselineVersion": "v1.2"},
                {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 2,
                 "BaselineVersion": "v1.1"},
            ],
            prev_rows=prev_rows, latest_rows=latest_rows, cases=self.cases,
        )
        # Master rows carry the formal display names (master-data revision).
        client.get_drift_version_master_list.return_value = [
            {"VersionCode": "v1.2", "DisplayName": "v1.2"},
            {"VersionCode": "v1.1", "DisplayName": "v1.1-legacy"},
        ]
        client_cls.return_value = client

        summary = drift_detector.run_drift_detection(self.PROJECT, census=self.census)
        current_id = client.import_dom_census_snapshot.call_args.kwargs["batch_id"]

        self.assertTrue(summary["ok"])
        self.assertFalse(summary["first_batch"])
        self.assertEqual(summary["batch_id_prev"], "B1")
        self.assertEqual(summary["batch_id_latest"], current_id)
        self.assertEqual(summary["baseline_version"], "v1.2")
        self.assertEqual(summary["prev_version"], "v1.1")
        # Display names resolved from the master table (summary-only).
        self.assertEqual(summary["version_name"], "v1.2")
        self.assertEqual(summary["prev_version_name"], "v1.1-legacy")
        self.assertEqual(summary["version_distortion"], False)
        self.assertEqual(summary["report_rows"], 1)
        self.assertEqual(summary["cases_changed"], 1)
        self.assertEqual(summary["cases_unchanged"], 1)
        # Legacy aliases kept for drift_recovery / run_pipeline readers.
        self.assertEqual(summary["cases_drifted"], 1)
        self.assertEqual(summary["cases_clean"], 1)

        # Report saved with prev/latest batch ids.
        save_kwargs = client.save_ui_drift_report.call_args.kwargs
        self.assertEqual(save_kwargs["batch_id_prev"], "B1")
        self.assertEqual(save_kwargs["batch_id_latest"], current_id)
        self.assertEqual(len(save_kwargs["items"]), 1)
        self.assertEqual(save_kwargs["items"][0]["ChangeType"], CHANGE_REMOVED)

        # Case verdicts: one changed with detail, one unchanged — both
        # stamped with the verdict version (backend Task 2.1 batch write).
        updates = client.update_ui_drift_status.call_args.args[0]
        self.assertEqual(
            client.update_ui_drift_status.call_args.kwargs.get("version"),
            "v1.2",
        )
        by_id = {u["TestCaseId"]: u for u in updates}
        self.assertEqual(by_id[101]["UiDriftStatus"], STATUS_CHANGED)
        self.assertIn("'＋ New'", by_id[101]["UiDriftDetail"])
        self.assertEqual(by_id[102]["UiDriftStatus"], STATUS_UNCHANGED)
        # Suite membership target = exactly the changed case ids.
        sync_mock.assert_called_once()
        self.assertEqual(sync_mock.call_args.args[1], {101})

    @mock.patch(
        "semantic_harness._12_runtime_probe.drift_detector.sync_recovery_suite",
        return_value=0,
    )
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.ProjectConfig")
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.DriftApiClient")
    def test_legacy_drifted_cases_counted_and_preserved(
        self, client_cls, config_cls, sync_mock,
    ):
        """Dual-signal coexistence: a case with the legacy live-mask
        'drifted' status keeps it (no update emitted) and the summary
        reports it under legacy_drifted."""
        config_cls.load.return_value = mock.Mock(project_id=42, output_dir=Path(tempfile_dir()))
        prev_rows = {"B1": [_row("PipelinePage", "Save")]}
        latest_rows = {"B2": [_row("PipelinePage", "Save")]}
        cases = self.cases + [
            {**_case(103, "legacy", "PipelinePage", labels=["Save"]),
             "UiDriftStatus": "drifted"},
        ]
        client = self._client(
            batches=[
                {"BatchId": "B2", "ProbeTime": "t2", "ItemCount": 1,
                 "BaselineVersion": "v1.2"},
                {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 1,
                 "BaselineVersion": "v1.1"},
            ],
            prev_rows=prev_rows, latest_rows=latest_rows, cases=cases,
        )
        client_cls.return_value = client

        summary = drift_detector.run_drift_detection(self.PROJECT, census=self.census)
        self.assertEqual(summary["legacy_drifted"], 1)
        self.assertTrue(summary["legacy_drifted_note"])
        updates = client.update_ui_drift_status.call_args.args[0]
        self.assertEqual(
            sorted(u["TestCaseId"] for u in updates), [101, 102],
        )

    @mock.patch(
        "semantic_harness._12_runtime_probe.drift_detector.sync_recovery_suite",
        return_value=0,
    )
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.ProjectConfig")
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.DriftApiClient")
    def test_identical_versions_no_report_rows_but_unchanged_marking(
        self, client_cls, config_cls, sync_mock,
    ):
        """Identical element sets across the version pair: no
        SaveUiDriftReport call (backend rejects empty items) — but all cases
        are still marked unchanged@v1.2."""
        config_cls.load.return_value = mock.Mock(project_id=42, output_dir=Path(tempfile_dir()))
        rows = {"B1": [_row("PipelinePage", "Save")],
                "B2": [_row("PipelinePage", "Save")]}
        client = self._client(
            batches=[
                {"BatchId": "B2", "ProbeTime": "t2", "ItemCount": 1,
                 "BaselineVersion": "v1.2"},
                {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 1,
                 "BaselineVersion": "v1.1"},
            ],
            prev_rows=rows, latest_rows=rows, cases=self.cases,
        )
        client_cls.return_value = client

        summary = drift_detector.run_drift_detection(self.PROJECT, census=self.census)
        self.assertEqual(summary["report_rows"], 0)
        self.assertEqual(summary["version_distortion"], False)
        client.save_ui_drift_report.assert_not_called()
        client.update_ui_drift_status.assert_called_once()
        self.assertEqual(summary["cases_changed"], 0)
        self.assertEqual(summary["cases_unchanged"], 2)
        updates = client.update_ui_drift_status.call_args.args[0]
        self.assertTrue(
            all(u["UiDriftStatus"] == STATUS_UNCHANGED for u in updates)
        )

    @mock.patch(
        "semantic_harness._12_runtime_probe.drift_detector.sync_recovery_suite",
        return_value=0,
    )
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.ProjectConfig")
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.DriftApiClient")
    def test_version_pair_picks_each_versions_newest_batch(
        self, client_cls, config_cls, sync_mock,
    ):
        """A version may have many batches: prev must be the newest v1.1
        batch (B1), NOT the previous batch in list order (B2, also v1.2)."""
        config_cls.load.return_value = mock.Mock(project_id=42, output_dir=Path(tempfile_dir()))
        current_rows = [_row("PipelinePage", "Save"),
                        _row("PipelinePage", "＋ New")]
        client = self._client(
            batches=[
                {"BatchId": "B3", "ProbeTime": "t3", "ItemCount": 2,
                 "BaselineVersion": "v1.2"},   # just-imported (current)
                {"BatchId": "B2", "ProbeTime": "t2", "ItemCount": 2,
                 "BaselineVersion": "v1.2"},   # older v1.2 batch
                {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 2,
                 "BaselineVersion": "v1.1"},   # newest v1.1 batch
            ],
            prev_rows={"B2": current_rows},   # distortion guard reads B2
            latest_rows={"B1": current_rows, "B3": current_rows},
            cases=self.cases,
        )
        client_cls.return_value = client

        summary = drift_detector.run_drift_detection(self.PROJECT, census=self.census)
        current_id = client.import_dom_census_snapshot.call_args.kwargs["batch_id"]
        self.assertEqual(summary["batch_id_latest"], current_id)
        self.assertEqual(summary["batch_id_prev"], "B1")
        self.assertEqual(summary["prev_version"], "v1.1")
        fetched = [
            call.args[1]
            for call in client.get_dom_census_snapshot_rows.call_args_list
        ]
        self.assertIn("B1", fetched)       # prev = newest batch of v1.1
        self.assertIn(current_id, fetched)  # latest = newest batch of v1.2
        self.assertEqual(summary["report_rows"], 0)  # identical content

    @mock.patch(
        "semantic_harness._12_runtime_probe.drift_detector.sync_recovery_suite",
        return_value=0,
    )
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.ProjectConfig")
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.DriftApiClient")
    def test_version_distortion_flagged_when_element_set_changed(
        self, client_cls, config_cls, sync_mock,
    ):
        """Same version string, changed element set vs the previous
        same-version batch → version_distortion=True and the run CONTINUES
        (warning-level guard, non-blocking)."""
        config_cls.load.return_value = mock.Mock(project_id=42, output_dir=Path(tempfile_dir()))
        client = self._client(
            batches=[
                {"BatchId": "B3", "ProbeTime": "t3", "ItemCount": 2,
                 "BaselineVersion": "v1.2"},   # just-imported (current)
                {"BatchId": "B2", "ProbeTime": "t2", "ItemCount": 2,
                 "BaselineVersion": "v1.1"},   # previous version → diff pair
                {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 1,
                 "BaselineVersion": "v1.2"},   # older SAME-version batch
            ],
            # B1 lost "＋ New": FE code changed without a version bump.
            prev_rows={"B1": [_row("PipelinePage", "Save")]},
            latest_rows={"B2": [_row("PipelinePage", "Save"),
                                _row("PipelinePage", "＋ New")],
                         "B3": [_row("PipelinePage", "Save"),
                                _row("PipelinePage", "＋ New")]},
            cases=self.cases,
        )
        client_cls.return_value = client

        summary = drift_detector.run_drift_detection(self.PROJECT, census=self.census)
        current_id = client.import_dom_census_snapshot.call_args.kwargs["batch_id"]
        self.assertTrue(summary["ok"])
        self.assertTrue(summary["version_distortion"])
        # The version-pair diff itself is clean (v1.1 content == v1.2 content).
        self.assertEqual(summary["batch_id_prev"], "B2")
        self.assertEqual(summary["batch_id_latest"], current_id)
        self.assertEqual(summary["report_rows"], 0)

    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.ProjectConfig")
    @mock.patch("semantic_harness._12_runtime_probe.drift_detector.DriftApiClient")
    def test_missing_prev_version_fails_with_seed_hint(
        self, client_cls, config_cls,
    ):
        """Only empty-version legacy batches besides the fresh one →
        fail-fast pointing at the one-shot seed script (no implicit
        backfill)."""
        config_cls.load.return_value = mock.Mock(project_id=42, output_dir=Path(tempfile_dir()))
        client = self._client(
            batches=[
                {"BatchId": "B2", "ProbeTime": "t2", "ItemCount": 2,
                 "BaselineVersion": ""},   # just-imported (legacy backend)
                {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 2,
                 "BaselineVersion": ""},   # legacy batch, never seeded
            ],
            prev_rows={}, latest_rows={}, cases=self.cases,
        )
        client_cls.return_value = client

        with self.assertRaises(RuntimeError) as ctx:
            drift_detector.run_drift_detection(self.PROJECT, census=self.census)
        self.assertIn("seed", str(ctx.exception))

    def test_empty_scan_raises(self):
        from semantic_harness._12_runtime_probe.drift_detector import (
            run_drift_detection,
        )
        with self.assertRaises(RuntimeError):
            run_drift_detection(self.PROJECT, census={"pages": {}})


# ── Seed migration (Task 1.3, master-data revision: master row + backfill) ──

class TestSeedBaselineVersion(unittest.TestCase):
    """seed_baseline_version with a fake DB conn (case_importer._execute is
    patched — never touches a real DB) and a mocked DriftApiClient for the
    master-row resolution.

    DB call order under test (fetchone FIFO): 1) latest batch, 2) existing
    stamp, 3) unstamped count, 4) post-update unstamped count (only when an
    UPDATE ran).
    """

    PROJECT_ID = 42

    def _client(self, master=None):
        client = mock.Mock(spec=DriftApiClient)
        client.resolve_drift_version_master.return_value = master or {
            "Id": 7, "ProjectId": self.PROJECT_ID, "VersionCode": "V1",
            "DisplayName": "v1.1-legacy", "Confirmed": False,
            "Source": "seed", "Remark": "",
        }
        client.get_drift_version_master_list.return_value = []
        return client

    def _run(self, fake_conn, client, display="v1.1-legacy", code=""):
        recorded = []

        def fake_execute(cursor, sql, params=(), conn=None):
            recorded.append((sql, params))

        with mock.patch(
            "semantic_harness._90_pipeline.case_importer._execute",
            side_effect=fake_execute,
        ):
            backfilled = seed_mod.seed_baseline_version(
                TestSeedBaselineVersion.PROJECT_ID, display=display,
                code=code, conn=fake_conn, client=client,
            )
        return backfilled, recorded

    @staticmethod
    def _updates(recorded):
        return [(sql, params) for sql, params in recorded
                if sql.lstrip().upper().startswith("UPDATE")]

    def test_backfills_latest_batch_with_master_code(self):
        """Resolve-or-create (Source=seed) → the newest batch's EMPTY rows
        are stamped with the master row's STABLE VersionCode."""
        conn = _FakeDbConn()
        conn.fetchone_results = [("B9",), None, (3,), (0,)]
        client = self._client()
        backfilled, recorded = self._run(conn, client)
        self.assertEqual(backfilled, 3)
        client.resolve_drift_version_master.assert_called_once_with(
            self.PROJECT_ID, raw_version="v1.1-legacy", source="seed",
        )
        updates = self._updates(recorded)
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0][1], ("V1", self.PROJECT_ID, "B9"))
        # Idempotency guard lives in the WHERE clause: only EMPTY-version
        # rows are touched (older batches stay empty-version by design).
        self.assertIn("BaselineVersion IS NULL OR BaselineVersion = ''",
                      updates[0][0])
        self.assertEqual(conn.commits, 1)

    def test_existing_stamp_becomes_the_resolve_raw(self):
        """A batch already stamped by the LEGACY raw-version script ('v1.1')
        resolves a master row for THAT stamp — the master table always
        matches the DB data instead of growing a second version row."""
        conn = _FakeDbConn()
        conn.fetchone_results = [("B9",), ("v1.1",), (0,)]
        client = self._client()
        backfilled, recorded = self._run(conn, client)
        self.assertEqual(backfilled, 0)
        client.resolve_drift_version_master.assert_called_once_with(
            self.PROJECT_ID, raw_version="v1.1", source="seed",
        )
        self.assertEqual(self._updates(recorded), [])
        self.assertEqual(conn.commits, 0)

    def test_idempotent_skip_when_already_stamped_with_master_code(self):
        """Latest batch fully stamped with the master's VersionCode → no-op."""
        conn = _FakeDbConn()
        conn.fetchone_results = [("B9",), ("V1",), (0,)]
        client = self._client()
        backfilled, recorded = self._run(conn, client)
        self.assertEqual(backfilled, 0)
        self.assertEqual(self._updates(recorded), [])
        self.assertEqual(conn.commits, 0)

    def test_never_overwrites_a_different_stamp(self):
        """Latest batch stamped with ANOTHER version → refuse, no UPDATE."""
        conn = _FakeDbConn()
        conn.fetchone_results = [("B9",), ("v2.0",), (0,)]
        backfilled, recorded = self._run(conn, self._client())
        self.assertEqual(backfilled, 0)
        self.assertEqual(self._updates(recorded), [])
        self.assertEqual(conn.commits, 0)

    def test_mixed_batch_refused(self):
        """Partially stamped batch whose stamp differs from the master code →
        refuse entirely (mixing versions inside one batch = pollution)."""
        conn = _FakeDbConn()
        conn.fetchone_results = [("B9",), ("v1.1",), (2,)]
        backfilled, recorded = self._run(conn, self._client())
        self.assertEqual(backfilled, 0)
        self.assertEqual(self._updates(recorded), [])
        self.assertEqual(conn.commits, 0)

    def test_no_census_batches_noop(self):
        conn = _FakeDbConn()
        conn.fetchone_results = [None]  # latest-batch lookup → no row
        client = self._client()
        backfilled, recorded = self._run(conn, client)
        self.assertEqual(backfilled, 0)
        self.assertEqual(self._updates(recorded), [])
        client.resolve_drift_version_master.assert_not_called()

    def test_empty_display_arg_rejected(self):
        """Empty display + no --code → fail-fast BEFORE any DB/API access."""
        conn = _FakeDbConn()
        with self.assertRaises(RuntimeError):
            seed_mod.seed_baseline_version(
                self.PROJECT_ID, display="  ", conn=conn,
                client=self._client(),
            )
        self.assertEqual(conn.fetchone_results, [])

    def test_code_targets_existing_master_row(self):
        """--code skips resolve-or-create and stamps with that master row's
        code directly (never invents a new row)."""
        conn = _FakeDbConn()
        conn.fetchone_results = [("B9",), None, (2,), (0,)]
        client = self._client()
        client.get_drift_version_master_list.return_value = [
            {"Id": 3, "ProjectId": self.PROJECT_ID, "VersionCode": "V2",
             "DisplayName": "v1.2", "Confirmed": True, "Source": "pkg",
             "Remark": ""},
        ]
        backfilled, recorded = self._run(conn, client, code="V2")
        self.assertEqual(backfilled, 2)
        client.resolve_drift_version_master.assert_not_called()
        updates = self._updates(recorded)
        self.assertEqual(updates[0][1], ("V2", self.PROJECT_ID, "B9"))

    def test_code_missing_row_raises(self):
        conn = _FakeDbConn()
        conn.fetchone_results = [("B9",), None]
        client = self._client()
        with self.assertRaises(RuntimeError) as ctx:
            self._run(conn, client, code="V9")
        self.assertIn("no drift version master row", str(ctx.exception))


def tempfile_dir() -> str:
    """A temp dir for the local report artifact (auto-cleaned via
    TemporaryDirectory kept alive for the test duration)."""
    import tempfile
    global _TMP_DIRS
    try:
        tmp = tempfile.TemporaryDirectory()
        _TMP_DIRS.append(tmp)
        return tmp.name
    finally:
        pass


_TMP_DIRS: list = []


if __name__ == "__main__":
    unittest.main()
