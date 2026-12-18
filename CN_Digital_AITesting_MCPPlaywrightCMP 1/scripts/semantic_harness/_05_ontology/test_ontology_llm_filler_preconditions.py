"""Unit tests for ontology_llm_filler action_preconditions inference — spec
`ontology-llm-augmentation-and-scale` Phase 3 SubTask 3.3.

Verifies the spec §横切原则 (cross-cutting fallback) contract for the new
``infer_action_preconditions`` API:

  1. Rule-based disabled-button extraction from .tsx source scans
     (the LLM-free fallback path). Delete→item_selected, Save→modal_open,
     Submit→form_valid.
  2. LLM path: when ``AzureOpenAIClient.is_configured()`` is True and the
     call succeeds, LLM output is used and entries are marked
     ``llm_inferred: true``.
  3. Fallback when the LLM API key is missing (``is_configured()`` False):
     returns rule-based proposals marked ``llm_inferred: false`` — NEVER
     raises (spec 横切原则 + §4 Principle 6).
  4. Empty component tree → returns empty list (no crash).
  5. ``generate_proposals`` now includes ``action_preconditions`` in the
     proposal dict, and ``write_pending_proposals`` persists them to
     ``ontology_updates_pending.yaml``.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_ontology_llm_filler_preconditions.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_05_ontology/test_ontology_llm_filler_preconditions.py -v --timeout=60
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_llm_filler import (  # noqa: E402
    LLMConfigError,
    _derive_action_name,
    _extract_disabled_buttons,
    _normalise_action_precondition_prop,
    _rule_based_action_preconditions,
    _strip_tags,
    generate_proposals,
    infer_action_preconditions,
    write_pending_proposals,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)


# ── Test doubles ──────────────────────────────────────────────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls. ``is_configured()`` and
    ``__call__`` are controlled by the test via constructor flags.
    """

    def __init__(self, configured=True, responses=None, raise_on_call=None):
        self._configured = configured
        self._responses = list(responses or [])
        self._raise_on_call = raise_on_call
        self.call_count = 0
        self.last_prompt = ""

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self.call_count += 1
        self.last_prompt = prompt
        if self._raise_on_call is not None:
            raise self._raise_on_call
        if self._responses:
            return self._responses.pop(0)
        return ""


class _FakeRateLimiter:
    """Fake RateLimiter whose acquire_sync either succeeds or raises."""

    def __init__(self, raise_on_acquire=False):
        self._raise = raise_on_acquire
        self.acquire_count = 0

    def acquire_sync(self, timeout=None):
        self.acquire_count += 1
        if self._raise:
            raise RateLimitExceeded("test-induced rate limit")

    def reset(self):
        pass


# ── Test fixtures (synthetic .tsx) ────────────────────────────────────────


# Test 1 fixture: disabled Delete button inside a Table with row selection.
# The rule-based fallback maps delete→item_selected (from the canonical
# action precondition map). The table context (rowSelection) is detected
# as evidence for the LLM prompt.
_TABLE_DELETE_TSX = """\
import React from 'react';
import { Table, Button } from 'antd';

const CaseListPage = () => {
  return (
    <Table
      rowSelection={{ selectedRowKeys: [] }}
      columns={[
        {
          title: 'Action',
          render: () => <Button disabled>Delete</Button>,
        },
      ]}
    />
  );
};
"""

# Test 2 fixture: disabled Save button inside a Modal. The rule-based
# fallback maps save→modal_open (from the canonical action precondition
# map). The modal context (<Modal visible={true}>) is detected as evidence.
_MODAL_SAVE_TSX = """\
import React from 'react';
import { Modal, Button } from 'antd';

const EditModal = () => {
  return (
    <Modal visible={true} title="Edit">
      <Button disabled>Save</Button>
    </Modal>
  );
};
"""

# Test 3 fixture: disabled Submit button inside a Form with required fields.
# The rule-based fallback maps submit→form_valid (from the canonical action
# precondition map). The form context (<Form> + required rules) is detected.
_FORM_SUBMIT_TSX = """\
import React from 'react';
import { Form, Button, Input } from 'antd';

const CreateForm = () => {
  return (
    <Form>
      <Form.Item label="Name" name="name" rules={[{ required: true }]}>
        <Input />
      </Form.Item>
      <Button disabled>Submit</Button>
    </Form>
  );
};
"""

# Combined fixture: all three disabled buttons in one file (for the
# multi-action test). Used to verify de-duplication and the full
# rule-based mapping in one pass.
_ALL_ACTIONS_TSX = """\
import React from 'react';
import { Table, Modal, Form, Button, Input } from 'antd';

const AllActionsPage = () => {
  return (
    <div>
      <Table
        rowSelection={{ selectedRowKeys: [] }}
        columns={[
          { render: () => <Button disabled>Delete</Button> },
        ]}
      />
      <Modal visible={true}>
        <Button disabled>Save</Button>
      </Modal>
      <Form>
        <Form.Item label="Name" name="name" rules={[{ required: true }]}>
          <Input />
        </Form.Item>
        <Button disabled>Submit</Button>
      </Form>
    </div>
  );
};
"""


def _write_fe_with(tmp: Path, tsx_content: str, page_name: str = "TestPage") -> Path:
    """Write a single .tsx file under tmp/src/pages/<page_name>/ and return the FE root.

    The page directory mirrors the real FE source layout so the page hint
    extractor (_page_hint_from_path) picks up the correct page name.
    """
    fe_root = tmp / "src"
    page_dir = fe_root / "pages" / page_name
    page_dir.mkdir(parents=True, exist_ok=True)
    (page_dir / f"{page_name}.tsx").write_text(tsx_content, encoding="utf-8")
    return fe_root


def _write_routes_tsx(tmp: Path) -> Path:
    """Write a minimal routes.config.tsx under tmp and return its path.

    The route file is needed by generate_proposals (which calls infer_scenarios).
    """
    routes_path = tmp / "routes" / "routes.config.tsx"
    routes_path.parent.mkdir(parents=True, exist_ok=True)
    routes_path.write_text(
        "export const routes = [\n"
        "  { path: '/', element: <Home /> },\n"
        "  { path: '/test', element: <TestPage /> },\n"
        "];\n",
        encoding="utf-8",
    )
    return routes_path


# ── Part 1: rule-based extractor helpers ──────────────────────────────────


class TestRuleBasedHelpers(unittest.TestCase):
    """Unit tests for the disabled-button rule-based helper functions."""

    def test_strip_tags_removes_html(self):
        self.assertEqual(_strip_tags("<Icon name='delete' />Delete"), "Delete")
        self.assertEqual(_strip_tags("<span>Save</span>"), "Save")
        self.assertEqual(_strip_tags("Cancel"), "Cancel")
        self.assertEqual(_strip_tags(""), "")

    def test_derive_action_name_from_text(self):
        self.assertEqual(_derive_action_name("Delete", ""), "delete")
        self.assertEqual(_derive_action_name("Save", ""), "save")
        self.assertEqual(_derive_action_name("Submit", ""), "submit")
        self.assertEqual(_derive_action_name("Edit", ""), "edit")
        self.assertEqual(_derive_action_name("Export", ""), "export")
        self.assertEqual(_derive_action_name("Cancel", ""), "cancel")

    def test_derive_action_name_from_aria_label(self):
        self.assertEqual(_derive_action_name("", "Delete"), "delete")
        self.assertEqual(_derive_action_name("", "Save Item"), "save")

    def test_derive_action_name_priority_order(self):
        # delete > remove > edit > save > cancel > submit > export
        self.assertEqual(_derive_action_name("Delete Save", ""), "delete")
        self.assertEqual(_derive_action_name("Save Delete", ""), "delete")
        self.assertEqual(_derive_action_name("Submit Export", ""), "submit")

    def test_derive_action_name_unknown_returns_empty(self):
        self.assertEqual(_derive_action_name("Refresh", ""), "")
        self.assertEqual(_derive_action_name("", ""), "")


# ── Part 2: rule-based disabled-button extraction ─────────────────────────


class TestExtractDisabledButtons(unittest.TestCase):
    """_extract_disabled_buttons: scan .tsx for disabled buttons + context."""

    def test_finds_disabled_delete_button_in_table(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            evidence = _extract_disabled_buttons(fe_root)
        # One disabled button (Delete) found.
        self.assertEqual(len(evidence), 1)
        ev = evidence[0]
        self.assertEqual(ev["action_name"], "delete")
        self.assertEqual(ev["action_text"], "Delete")
        # Table context detected (rowSelection signal).
        self.assertTrue(ev["in_table"])

    def test_finds_disabled_save_button_in_modal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _MODAL_SAVE_TSX, "EditModal",
            )
            evidence = _extract_disabled_buttons(fe_root)
        self.assertEqual(len(evidence), 1)
        ev = evidence[0]
        self.assertEqual(ev["action_name"], "save")
        self.assertTrue(ev["in_modal"])

    def test_finds_disabled_submit_button_in_form(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _FORM_SUBMIT_TSX, "CreateForm",
            )
            evidence = _extract_disabled_buttons(fe_root)
        self.assertEqual(len(evidence), 1)
        ev = evidence[0]
        self.assertEqual(ev["action_name"], "submit")
        self.assertTrue(ev["in_form"])

    def test_finds_all_three_disabled_buttons(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _ALL_ACTIONS_TSX, "AllActionsPage",
            )
            evidence = _extract_disabled_buttons(fe_root)
        actions = {ev["action_name"] for ev in evidence}
        self.assertEqual(actions, {"delete", "save", "submit"})

    def test_missing_dir_returns_empty(self):
        self.assertEqual(_extract_disabled_buttons(Path("/nonexistent/path")), [])

    def test_skips_non_disabled_buttons(self):
        # Buttons without a disabled indicator are not extracted.
        tsx = (
            "import { Button } from 'antd';\n"
            "const P = () => <Button>Delete</Button>;\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(Path(tmpdir), tsx, "P")
            evidence = _extract_disabled_buttons(fe_root)
        self.assertEqual(evidence, [])

    def test_detects_aria_disabled_true(self):
        tsx = (
            "import { Button } from 'antd';\n"
            "const P = () => <Button aria-disabled=\"true\">Delete</Button>;\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(Path(tmpdir), tsx, "P")
            evidence = _extract_disabled_buttons(fe_root)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["action_name"], "delete")

    def test_detects_ant_btn_disabled_class(self):
        tsx = (
            "import { Button } from 'antd';\n"
            "const P = () => <Button className=\"ant-btn-disabled\">Delete</Button>;\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(Path(tmpdir), tsx, "P")
            evidence = _extract_disabled_buttons(fe_root)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["action_name"], "delete")


# ── Part 3: rule-based action_preconditions proposals ────────────────────


class TestRuleBasedActionPreconditions(unittest.TestCase):
    """_rule_based_action_preconditions: canonical action→precondition map."""

    def test_delete_in_table_infers_item_selected(self):
        # Test 1: disabled Delete button in a table → item_selected.
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = _rule_based_action_preconditions(fe_root)
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p["action"], "delete")
        self.assertEqual(p["preconditions"], ["item_selected"])
        self.assertTrue(p["selector_hint"])
        self.assertFalse(p["llm_inferred"])

    def test_save_in_modal_infers_modal_open(self):
        # Test 2: disabled Save button inside a modal → modal_open.
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _MODAL_SAVE_TSX, "EditModal",
            )
            proposals = _rule_based_action_preconditions(fe_root)
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p["action"], "save")
        self.assertEqual(p["preconditions"], ["modal_open"])
        self.assertFalse(p["llm_inferred"])

    def test_submit_in_form_infers_form_valid(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _FORM_SUBMIT_TSX, "CreateForm",
            )
            proposals = _rule_based_action_preconditions(fe_root)
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p["action"], "submit")
        self.assertEqual(p["preconditions"], ["form_valid"])

    def test_dedupes_by_action_name(self):
        # Multiple disabled Delete buttons collapse to one proposal.
        tsx = (
            "import { Button } from 'antd';\n"
            "const P = () => (\n"
            "  <div>\n"
            "    <Button disabled>Delete</Button>\n"
            "    <Button disabled>Delete</Button>\n"
            "  </div>\n"
            ");\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(Path(tmpdir), tsx, "P")
            proposals = _rule_based_action_preconditions(fe_root)
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]["action"], "delete")

    def test_missing_dir_returns_empty(self):
        self.assertEqual(
            _rule_based_action_preconditions(Path("/nonexistent/path")), [],
        )

    def test_empty_component_tree_returns_empty(self):
        # Test 4: empty FE source dir (no .tsx files) → empty list, no crash.
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = Path(tmpdir) / "src"
            fe_root.mkdir(parents=True, exist_ok=True)
            proposals = _rule_based_action_preconditions(fe_root)
        self.assertEqual(proposals, [])


# ── Part 4: infer_action_preconditions (public API) ─────────────────────


class TestInferActionPreconditionsFallback(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → rule-based fallback, no raise."""

    def setUp(self):
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_falls_back_when_unconfigured_delete_in_table(self):
        # Test 1 + Test 3: LLM unavailable → rule-based fallback infers
        # delete→item_selected from a disabled Delete button in a table.
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = infer_action_preconditions(fe_root)
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p["action"], "delete")
        self.assertEqual(p["preconditions"], ["item_selected"])
        self.assertFalse(p["llm_inferred"])

    def test_falls_back_when_unconfigured_save_in_modal(self):
        # Test 2 + Test 3: LLM unavailable → rule-based fallback infers
        # save→modal_open from a disabled Save button in a modal.
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _MODAL_SAVE_TSX, "EditModal",
            )
            proposals = infer_action_preconditions(fe_root)
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p["action"], "save")
        self.assertEqual(p["preconditions"], ["modal_open"])
        self.assertFalse(p["llm_inferred"])

    def test_falls_back_when_unconfigured_all_actions(self):
        # Test 3: LLM unavailable → rule-based fallback produces reasonable
        # preconditions for delete/save/submit.
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _ALL_ACTIONS_TSX, "AllActionsPage",
            )
            proposals = infer_action_preconditions(fe_root)
        by_action = {p["action"]: p for p in proposals}
        self.assertEqual(by_action["delete"]["preconditions"], ["item_selected"])
        self.assertEqual(by_action["save"]["preconditions"], ["modal_open"])
        self.assertEqual(by_action["submit"]["preconditions"], ["form_valid"])
        self.assertTrue(all(not p["llm_inferred"] for p in proposals))

    def test_empty_component_tree_returns_empty_no_crash(self):
        # Test 4: empty component tree → empty list (no crash).
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = Path(tmpdir) / "src"
            fe_root.mkdir(parents=True, exist_ok=True)
            proposals = infer_action_preconditions(fe_root)
        self.assertEqual(proposals, [])

    def test_missing_dir_returns_empty_no_crash(self):
        proposals = infer_action_preconditions(Path("/nonexistent/path"))
        self.assertEqual(proposals, [])


# ── Part 5: LLM success path ──────────────────────────────────────────────


class TestInferActionPreconditionsLLMSuccess(unittest.TestCase):
    """LLM configured + call succeeds → LLM output used, marked inferred."""

    def test_uses_llm_output_when_configured(self):
        llm_response = json.dumps([
            {"action": "delete", "preconditions": ["item_selected"],
             "selector_hint": "button[aria-label='Delete']"},
            {"action": "save", "preconditions": ["modal_open"],
             "selector_hint": "button[type='submit']"},
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = infer_action_preconditions(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(len(proposals), 2)
        by_action = {p["action"]: p for p in proposals}
        self.assertTrue(by_action["delete"]["llm_inferred"])
        self.assertTrue(by_action["save"]["llm_inferred"])
        self.assertEqual(
            by_action["delete"]["preconditions"], ["item_selected"],
        )
        # Prompt embedded the disabled-button evidence.
        self.assertIn("Disabled-button evidence", client.last_prompt)

    def test_llm_anchor_runtime_state_names_in_prompt(self):
        # runtime_state_names are embedded in the prompt as known states.
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            infer_action_preconditions(
                fe_root, llm_client=client, rate_limiter=rl,
                runtime_state_names=["item_selected", "modal_open"],
            )
        self.assertIn("Known runtime_states", client.last_prompt)
        self.assertIn("item_selected", client.last_prompt)


# ── Part 6: LLM failure fallbacks ────────────────────────────────────────


class TestInferActionPreconditionsLLMFailures(unittest.TestCase):
    """Per spec §4 Principle 6: LLM failures never block the pipeline."""

    def test_empty_llm_response_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = infer_action_preconditions(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]["action"], "delete")
        self.assertFalse(proposals[0]["llm_inferred"])

    def test_unparseable_json_falls_back(self):
        client = _FakeLLMClient(
            configured=True, responses=["not json at all"],
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = infer_action_preconditions(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(len(proposals), 1)
        self.assertFalse(proposals[0]["llm_inferred"])

    def test_rate_limit_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter(raise_on_acquire=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = infer_action_preconditions(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        # Rate limiter raised → LLM NOT called → rule-based fallback.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(len(proposals), 1)
        self.assertFalse(proposals[0]["llm_inferred"])

    def test_llm_call_raises_falls_back(self):
        client = _FakeLLMClient(
            configured=True, raise_on_call=RuntimeError("boom"),
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = infer_action_preconditions(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(len(proposals), 1)
        self.assertFalse(proposals[0]["llm_inferred"])

    def test_llm_empty_array_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            fe_root = _write_fe_with(
                Path(tmpdir), _TABLE_DELETE_TSX, "CaseListPage",
            )
            proposals = infer_action_preconditions(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        # Empty array → no parseable entries → rule-based fallback.
        self.assertEqual(len(proposals), 1)
        self.assertFalse(proposals[0]["llm_inferred"])


# ── Part 7: normaliser ────────────────────────────────────────────────────


class TestNormaliseActionPreconditionProp(unittest.TestCase):
    """_normalise_action_precondition_prop: LLM output → schema shape."""

    def test_normalises_complete_entry(self):
        p = {"action": "Delete", "preconditions": ["item_selected"],
             "selector_hint": "button[aria-label='Delete']"}
        out = _normalise_action_precondition_prop(p)
        self.assertEqual(out["action"], "delete")  # lowercased
        self.assertEqual(out["preconditions"], ["item_selected"])
        self.assertEqual(out["selector_hint"], "button[aria-label='Delete']")
        self.assertTrue(out["llm_inferred"])

    def test_fills_selector_hint_from_defaults(self):
        # Missing selector_hint → filled from _ACTION_DEFAULT_SELECTORS.
        p = {"action": "delete", "preconditions": ["item_selected"]}
        out = _normalise_action_precondition_prop(p)
        self.assertIn("anticon-delete", out["selector_hint"])

    def test_drops_entry_missing_action(self):
        self.assertEqual(_normalise_action_precondition_prop({"preconditions": []}), {})
        self.assertEqual(_normalise_action_precondition_prop({"action": ""}), {})

    def test_coerces_non_list_preconditions(self):
        p = {"action": "delete", "preconditions": "not a list"}
        out = _normalise_action_precondition_prop(p)
        self.assertEqual(out["preconditions"], [])

    def test_strips_whitespace_from_preconditions(self):
        p = {"action": "delete", "preconditions": ["  item_selected  ", ""]}
        out = _normalise_action_precondition_prop(p)
        self.assertEqual(out["preconditions"], ["item_selected"])


# ── Part 8: generate_proposals + write_pending integration ──────────────


class TestGenerateProposalsActionPreconditions(unittest.TestCase):
    """generate_proposals now includes action_preconditions (SubTask 3.3)."""

    def test_generate_proposals_includes_action_preconditions_key(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_fe_with(tmp, _TABLE_DELETE_TSX, "CaseListPage")
            routes_path = _write_routes_tsx(tmp)
            proposal = generate_proposals(
                "test_project",
                {"fe_src_path": fe_root, "route_config_path": routes_path},
            )
        self.assertIn("action_preconditions", proposal)
        self.assertGreater(len(proposal["action_preconditions"]), 0)
        # All rule-based (no LLM configured by default).
        self.assertTrue(all(
            not p["llm_inferred"] for p in proposal["action_preconditions"]
        ))

    def test_generate_proposals_source_llm_when_action_preconditions_inferred(self):
        # Script LLM responses for all 4 inference calls: entity_properties,
        # scenarios, runtime_states, action_preconditions.
        ep_response = json.dumps([
            {"entity": "Account", "name": "accountName",
             "dom_label": "Account Name"},
        ])
        sc_response = json.dumps([
            {"target_url": "/test", "page_name": "TestPage",
             "navigation_preconditions": []},
        ])
        rs_response = json.dumps([
            {"page": "CaseListPage", "name": "item_selected",
             "detect": "table tbody tr", "affects": ["delete"]},
        ])
        ap_response = json.dumps([
            {"action": "delete", "preconditions": ["item_selected"],
             "selector_hint": "button[aria-label='Delete']"},
        ])
        client = _FakeLLMClient(
            configured=True,
            responses=[ep_response, sc_response, rs_response, ap_response],
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_fe_with(tmp, _TABLE_DELETE_TSX, "CaseListPage")
            routes_path = _write_routes_tsx(tmp)
            proposal = generate_proposals(
                "test_project",
                {"fe_src_path": fe_root, "route_config_path": routes_path},
                llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(proposal["source"], "llm")
        self.assertTrue(proposal["action_preconditions"][0]["llm_inferred"])
        # 4 LLM calls: entity_properties + scenarios + runtime_states +
        # action_preconditions.
        self.assertEqual(client.call_count, 4)


class TestWritePendingActionPreconditions(unittest.TestCase):
    """write_pending_proposals now persists action_preconditions."""

    def test_write_pending_includes_action_preconditions(self):
        proposal = {
            "project": "test_project",
            "generated_at": "2026-08-26T10:00:00+00:00",
            "source": "llm",
            "entity_properties": [],
            "scenarios": [],
            "runtime_states": [],
            "action_preconditions": [
                {"action": "delete", "preconditions": ["item_selected"],
                 "selector_hint": "button[aria-label='Delete']",
                 "llm_inferred": True},
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            out = write_pending_proposals(
                proposal, "test_project", config_dir=tmpdir,
            )
            import yaml
            loaded = yaml.safe_load(out.read_text(encoding="utf-8"))
        self.assertIn("action_preconditions", loaded)
        self.assertEqual(len(loaded["action_preconditions"]), 1)
        self.assertTrue(loaded["action_preconditions"][0]["llm_inferred"])
        self.assertEqual(
            loaded["action_preconditions"][0]["action"], "delete",
        )

    def test_write_pending_action_preconditions_defaults_empty(self):
        # Proposals without action_preconditions key → empty list in YAML.
        proposal = {"project": "p", "entity_properties": [], "scenarios": []}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = write_pending_proposals(proposal, "p", config_dir=tmpdir)
            import yaml
            loaded = yaml.safe_load(out.read_text(encoding="utf-8"))
        self.assertEqual(loaded["action_preconditions"], [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
