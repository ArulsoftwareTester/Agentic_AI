"""Tests for Task 6 — IntentHints JSON field contract lock.

Locks the IntentHints DB-column envelope contract between:
  - Python writer: case_importer.build_intent_hints_json()
  - C# reader:     IntentHintLoader → JsonConvert.DeserializeObject
                   <List<IntentHintEntry>> (DTO in OrchestratorModels.cs)

The C# side binds JSON members to fixed IntentHintEntry properties and
SILENTLY DROPS unknown members (Newtonsoft default) — the historical
"expected:false / assertion payload stripped" incident class. These tests
guarantee that a field can never be silently added/stripped on one side
again:

  1. Writer-side: every envelope key written belongs to
     INTENT_HINTS_SCHEMA_FIELDS (guards constant drift).
  2. Reader-side: parse the C# IntentHintEntry DTO source (property names /
     JsonProperty attributes) and assert fields_read_by_csharp ==
     fields_written_by_python, with a diff message naming
     "written-but-not-read" (risk: silently stripped) and
     "read-but-not-written".
  3. Sentinels: Target is a passthrough JObject — falsy `expected` and
     assertion payloads inside Target survive build_intent_hints_json
     (regression lock for the 'expected:false stripped' incident).

All fixtures are small inline dicts — no network, no LLM, no browser.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_90_pipeline/test_intent_hints_contract.py -v

Or standalone::

    python scripts/semantic_harness/_90_pipeline/test_intent_hints_contract.py

C# source discovery: the tests first honor env overrides
INTENT_HINT_CONTRACT_LOADER_CS / INTENT_HINT_CONTRACT_MODELS_CS (absolute
paths to IntentHintLoader.cs / OrchestratorModels.cs), then try the
sibling C# repo location, then a pruned workspace walk. If the C# source
cannot be located, the reader-side test SKIPS with a clear reason — it
never fabricates the read field set.
"""
from __future__ import annotations

import json
import os
import re
import sys
import unittest
from pathlib import Path

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
# parents: [_90_pipeline, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline import case_importer as ci

# ── C# source discovery ──────────────────────────────────────────────────────

ENV_LOADER_CS = "INTENT_HINT_CONTRACT_LOADER_CS"
ENV_MODELS_CS = "INTENT_HINT_CONTRACT_MODELS_CS"

# test file: .../codenew/CN_Digital_AITesting_MCPPlaywrightCMP/scripts/
#            semantic_harness/_90_pipeline/
# parents: [0]=_90_pipeline, [1]=semantic_harness, [2]=scripts,
#          [3]=CN_Digital_AITesting_MCPPlaywrightCMP, [4]=codenew (workspace root)
_WORKSPACE_ROOT = Path(__file__).resolve().parents[4]

# Sibling C# repo (verified location at time of writing).
_CSHARP_REPO_NAME = "CN_Digital_AITesting_MCPPlaywright"
_LOADER_REL = Path("YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/IntentHintLoader.cs")
_MODELS_REL = Path("YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorModels.cs")

# Directory names pruned from the workspace-walk fallback.
_PRUNED_DIRS = {"node_modules", ".git", "bin", "obj", ".venv", "venv", "__pycache__"}


def _walk_find(filename: str) -> Path | None:
    """Pruned os.walk fallback over the workspace root."""
    for dirpath, dirnames, filenames in os.walk(_WORKSPACE_ROOT):
        dirnames[:] = [d for d in dirnames if d not in _PRUNED_DIRS]
        if filename in filenames:
            return Path(dirpath) / filename
    return None


def _locate_csharp_file(env_var: str, rel_candidates: list, filename: str):
    """Locate a C# source file. Env override wins, then known relative
    locations, then a pruned workspace walk. Returns (path_or_None, reason).
    """
    env_val = os.environ.get(env_var)
    if env_val:
        p = Path(env_val)
        if p.is_file():
            return p, ""
        return None, (
            f"env {env_var}={env_val!r} does not point to an existing file"
        )
    for rel in rel_candidates:
        if rel.is_file():
            return rel, ""
    walked = _walk_find(filename)
    if walked is not None:
        return walked, ""
    return None, (
        f"C# source '{filename}' not found (tried env {env_var}, sibling repo "
        f"{_CSHARP_REPO_NAME}, and workspace walk). Set {env_var} to the "
        f"absolute path to enable the cross-language contract test."
    )


def _locate_loader():
    return _locate_csharp_file(
        ENV_LOADER_CS,
        [_WORKSPACE_ROOT / _CSHARP_REPO_NAME / _LOADER_REL],
        "IntentHintLoader.cs",
    )


def _locate_models():
    return _locate_csharp_file(
        ENV_MODELS_CS,
        [_WORKSPACE_ROOT / _CSHARP_REPO_NAME / _MODELS_REL],
        "OrchestratorModels.cs",
    )


# ── C# DTO parsing ───────────────────────────────────────────────────────────


def _extract_class_body(source: str, class_name: str) -> str:
    """Return the brace-balanced body of `class <class_name>` in a .cs file."""
    match = re.search(rf"\bclass\s+{re.escape(class_name)}\b", source)
    if match is None:
        return ""
    brace_start = source.find("{", match.end())
    if brace_start == -1:
        return ""
    depth = 0
    for i in range(brace_start, len(source)):
        ch = source[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[brace_start : i + 1]
    return ""


# public <Type> <Name> { get; ... }   (tolerant of generics/initializers)
_CS_PROP_RE = re.compile(r"public\s+(.+?)\s+(\w+)\s*\{\s*get")
# [JsonProperty("x")] public <Type> <Name> { get; ... } → JSON name override
_CS_JSONPROP_RE = re.compile(
    r'\[JsonProperty\s*\(\s*(?:PropertyName\s*=\s*)?"([^"]+)"\s*\)\]\s*'
    r"public\s+(.+?)\s+(\w+)\s*\{\s*get"
)


def _csharp_entry_json_fields(models_src: str) -> set:
    """JSON member names the C# IntentHintEntry DTO binds during
    deserialization: property names, overridden by [JsonProperty] when present.
    """
    body = _extract_class_body(models_src, "IntentHintEntry")
    if not body:
        return set()
    overrides = {m.group(2): m.group(1) for m in _CS_JSONPROP_RE.finditer(body)}
    fields = set()
    for m in _CS_PROP_RE.finditer(body):
        csharp_name = m.group(2)
        fields.add(overrides.get(csharp_name, csharp_name))
    return fields


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _plain_case() -> dict:
    """Non-platform case (stamped project) with one hinted step."""
    return {
        "case_id": "c1",
        "project": "dealforce",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Submit' button",
                "intent_hint": {
                    "action": "click",
                    "target_type": "button",
                    "label": "Submit",
                },
            },
        ],
    }


_SENTINEL_HINT = {
    "action": "verify",
    "target_type": "text",
    "label": "Total Amount",
    "expected": False,  # falsy assertion state — historical strip victim
    "assertion": {"type": "text", "operator": "equals", "expected": False},
    "llm_fallback_eligible": True,
}


def _verify_case() -> dict:
    """Case whose step carries assertion data with falsy expected."""
    return {
        "case_id": "c2",
        "project": "dealforce",
        "steps": [
            {
                "step_no": 1,
                "action": "Verify 'Total Amount' text",
                "intent_hint": dict(_SENTINEL_HINT),
            },
        ],
    }


def _click_with_expected_case() -> dict:
    """Non-verify step carrying expected:false in Target (Python must pass it
    through untouched — the C# load-time scrub of non-verify targets is a
    deliberate runtime sanitizer on the reader side, NOT a writer contract)."""
    return {
        "case_id": "c3",
        "project": "dealforce",
        "steps": [
            {
                "step_no": 3,
                "action": "Click 'Add Account' button",
                "intent_hint": {
                    "action": "click",
                    "target_type": "button",
                    "label": "Add Account",
                    "value": "",
                    "expected": False,
                },
            },
        ],
    }


def _platform_case() -> dict:
    """Legacy platform case (no 'project' key) → with project_id set, a DNA
    project-switch Step 1 is prepended and user steps shift by +1."""
    return {
        "case_id": "c4",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Reports' menu",
                "intent_hint": {"action": "click", "target_type": "menu_item",
                                "label": "Reports"},
            },
        ],
    }


def _set_project_display_cache(project_id: int, name: str):
    """Pin _project_display_name for a synthetic project id so fixtures don't
    depend on real _00_config/projects content."""
    ci._PROJECT_DISPLAY_NAME_CACHE[project_id] = name


# ── Writer-side tests ────────────────────────────────────────────────────────


class WriterEnvelopeContractTests(unittest.TestCase):
    """Every envelope key written by build_intent_hints_json must belong to
    INTENT_HINTS_SCHEMA_FIELDS (guards constant drift)."""

    FIXTURES = [
        ("plain", _plain_case, 0),
        ("verify_sentinel", _verify_case, 0),
        ("click_with_expected", _click_with_expected_case, 0),
        ("platform_dna", _platform_case, 987654321),
    ]

    def test_constant_is_frozen_and_documented_shape(self):
        self.assertIsInstance(ci.INTENT_HINTS_SCHEMA_FIELDS, frozenset)
        # Pins the documented contract; combined with the C# equality test
        # below this is the two-sided lock.
        self.assertEqual(
            ci.INTENT_HINTS_SCHEMA_FIELDS,
            {"StepNo", "Action", "Target", "LlmFallbackEligible", "Source"},
        )

    def test_every_written_key_is_in_schema_constant(self):
        for name, factory, project_id in self.FIXTURES:
            with self.subTest(fixture=name):
                if name == "platform_dna":
                    _set_project_display_cache(project_id, "Testing Coworker")
                entries = json.loads(ci.build_intent_hints_json(factory(), project_id))
                self.assertTrue(entries, "fixture must produce at least one entry")
                for entry in entries:
                    self.assertLessEqual(
                        set(entry), ci.INTENT_HINTS_SCHEMA_FIELDS,
                        f"fixture={name}: envelope key(s) "
                        f"{sorted(set(entry) - ci.INTENT_HINTS_SCHEMA_FIELDS)} "
                        "not declared in INTENT_HINTS_SCHEMA_FIELDS",
                    )

    def test_fixtures_write_the_full_envelope(self):
        """All five fields are unconditional (no OPTIONAL_FIELDS split) — each
        fixture entry must write exactly the constant, nothing less."""
        for name, factory, project_id in self.FIXTURES:
            with self.subTest(fixture=name):
                if name == "platform_dna":
                    _set_project_display_cache(project_id, "Testing Coworker")
                entries = json.loads(ci.build_intent_hints_json(factory(), project_id))
                for entry in entries:
                    self.assertEqual(
                        set(entry), ci.INTENT_HINTS_SCHEMA_FIELDS,
                        f"fixture={name}: entry wrote {sorted(entry)}",
                    )

    def test_output_bytes_are_locked(self):
        """Byte-identical output lock: key order + separators + ensure_ascii."""
        expected = json.dumps(
            [
                {
                    "StepNo": 1,
                    "Action": "click",
                    "Target": {"action": "click", "target_type": "button",
                               "label": "Submit"},
                    "LlmFallbackEligible": False,
                    "Source": "harness_standardize",
                }
            ],
            ensure_ascii=False,
        )
        self.assertEqual(ci.build_intent_hints_json(_plain_case(), 0), expected)

    def test_in_function_guard_raises_on_undeclared_field(self):
        """The import-time guard converts envelope drift into a loud error
        (the C# DTO would otherwise silently drop the unknown member)."""
        from unittest.mock import patch

        with patch.object(ci, "INTENT_HINTS_SCHEMA_FIELDS", frozenset({"StepNo"})):
            with self.assertRaises(ValueError) as ctx:
                ci.build_intent_hints_json(_plain_case(), 0)
            self.assertIn("Action", str(ctx.exception))

    def test_no_hints_and_malformed_steps(self):
        self.assertEqual(ci.build_intent_hints_json({"steps": []}, 0), "[]")
        self.assertEqual(
            ci.build_intent_hints_json({"steps": [{"step_no": 1}]}, 0), "[]")
        self.assertEqual(ci.build_intent_hints_json({"steps": "nope"}, 0), "[]")


# ── Sentinel tests (historical incident regressions) ─────────────────────────


class TargetPassthroughSentinelTests(unittest.TestCase):
    """Target is a passthrough JObject on the C# side — falsy `expected` and
    assertion payloads inside Target must survive build_intent_hints_json
    (regression lock for the 'expected:false stripped' incident)."""

    def test_falsy_expected_and_assertion_payload_survive(self):
        raw = ci.build_intent_hints_json(_verify_case(), 0)
        entries = json.loads(raw)
        self.assertEqual(len(entries), 1)
        target = entries[0]["Target"]
        # `is False` (not falsy check): must be present AND false.
        self.assertIs(target["expected"], False)
        self.assertEqual(
            target["assertion"],
            {"type": "text", "operator": "equals", "expected": False},
        )
        self.assertIs(entries[0]["LlmFallbackEligible"], True)

    def test_non_verify_expected_false_passes_through_untouched(self):
        """Python writer never scrubs; C# SanitizeNonVerifyTargetFields is the
        deliberate reader-side runtime sanitizer (out of writer scope)."""
        raw = ci.build_intent_hints_json(_click_with_expected_case(), 0)
        entry = json.loads(raw)[0]
        self.assertIs(entry["Target"]["expected"], False)
        self.assertEqual(entry["Target"]["value"], "")

    def test_dna_step1_entry_fields_survive(self):
        """DNA handshake contract: the prepended project-switch Step 1 entry
        carries dna_id/dna_params/fallback_ead_alias inside Target and joins
        TestStepComplete by StepNo."""
        project_id = 987654321
        _set_project_display_cache(project_id, "Testing Coworker")
        raw = ci.build_intent_hints_json(_platform_case(), project_id)
        entries = json.loads(raw)
        self.assertEqual(len(entries), 2)
        step1 = entries[0]
        self.assertEqual(step1["StepNo"], 1)
        self.assertEqual(step1["Action"], "select")
        self.assertEqual(step1["Source"], "harness_dna")
        self.assertIs(step1["LlmFallbackEligible"], False)
        self.assertEqual(step1["Target"]["dna_id"], "project_selector")
        self.assertEqual(
            step1["Target"]["dna_params"],
            {"project_name": "Testing Coworker", "project_id": str(project_id)},
        )
        self.assertEqual(
            step1["Target"]["fallback_ead_alias"], "project_navigator")
        # User step renumbered +1 to match TestStepComplete.
        self.assertEqual(entries[1]["StepNo"], 2)


# ── Reader-side (C#) contract test ───────────────────────────────────────────


class CsharpReaderContractTests(unittest.TestCase):
    """Parse the C# IntentHintLoader + IntentHintEntry DTO sources and assert
    fields_read_by_csharp == fields_written_by_python. Skips (never
    fabricates) when the C# sources cannot be located."""

    def test_csharp_read_fields_equal_python_written_fields(self):
        models_path, models_reason = _locate_models()
        if models_path is None:
            self.skipTest(models_reason)
        loader_path, _loader_reason = _locate_loader()

        models_src = models_path.read_text(encoding="utf-8-sig")
        read_fields = _csharp_entry_json_fields(models_src)
        self.assertTrue(
            read_fields,
            f"No public properties parsed from class IntentHintEntry in "
            f"{models_path} — parser or file drift",
        )

        # Guard against the reader switching DTOs silently: the loader must
        # still deserialize the column into List<IntentHintEntry>.
        if loader_path is not None:
            loader_src = loader_path.read_text(encoding="utf-8-sig")
            self.assertIn(
                "DeserializeObject<List<IntentHintEntry>>", loader_src,
                f"{loader_path} no longer deserializes IntentHints into "
                "List<IntentHintEntry> — update this contract test",
            )

        written_fields = set(ci.INTENT_HINTS_SCHEMA_FIELDS)
        written_not_read = sorted(written_fields - read_fields)
        read_not_written = sorted(read_fields - written_fields)
        self.assertEqual(
            written_fields, read_fields,
            "IntentHints JSON field contract mismatch (Python writer vs C# "
            f"IntentHintEntry DTO in {models_path}).\n"
            "written-but-not-read (C# silently strips these — the historical "
            f"bug): {written_not_read}\n"
            "read-but-not-written (C# binds these but Python never writes "
            f"them): {read_not_written}",
        )

    def test_reader_fixture_parser_selfcheck(self):
        """Parser self-check: a synthetic DTO body with a JsonProperty override
        must resolve to the JSON member names, not the C# property names."""
        synthetic = """
        public class IntentHintEntry
        {
            public int StepNo { get; set; }
            [JsonProperty("Target")]
            public JObject Target { get; set; }
            public bool LlmFallbackEligible { get; set; } = false;
        }
        """
        self.assertEqual(
            _csharp_entry_json_fields(synthetic),
            {"StepNo", "Target", "LlmFallbackEligible"},
        )


if __name__ == "__main__":
    unittest.main()
