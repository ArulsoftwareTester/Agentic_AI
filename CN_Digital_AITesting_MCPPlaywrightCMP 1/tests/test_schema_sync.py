"""Validate JSON schema and C# mirror are in sync with the LIVE Python source.

This is the authoritative drift guard for the IntentHint 3-way schema contract:
    Python src/mcp_server/intent_models.py   (single source of truth)
      ↕ scripts/generate_schema_artifacts.py
    src/mcp_server/intent_hint.schema.json   (JSON Schema wire format)
    cn_digital_.../IntentHintSchema.Generated.cs  (C# partial-class mirror)

Why this test exists (and supersedes the old guard):
    The C# test IntentHintSchemaTests.M_CSharp_Const_Arrays_Match_Python_Generated_Schema_File
    compares the JSON file against the C# arrays. That passes while BOTH sides
    are stale together — exactly the Wave 1 Task 1 bug (Python had 14 actions,
    JSON and C# both stale at 10, C# test green). This test reflects on the LIVE
    Python module instead, so it fails the moment intent_models.py changes
    without regenerating the artifacts.

What it enforces:
    - Action enum:           Python ActionLiteral        == JSON action enum == C# consts
    - TargetType enum:       Python TargetTypeLiteral    == JSON target.type enum == C# array
    - Context enum:          Python ContextLiteral       == JSON sem.context enum == C# array
    - AssertionType enum:    Python AssertionTypeLiteral == JSON assertion.type enum == C# array
    - Operator enum:         Python OperatorLiteral      == JSON assertion.operator enum == C# array
    - Field-name sets:       Python model_fields         == C# AllowedXxxFields arrays
    - Cross-check:           AssertionTypeLiteral        == _SUPPORTED_ASSERTION_TYPES (verify_intent.py)
    - CI guard:              generator is idempotent (regenerating changes nothing)

Run: pytest tests/test_schema_sync.py -v
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, Set

import pytest

# ─────────────────────────────────────────────────────────────────────────────
# Path resolution (works from any CWD via this file's location)
# ─────────────────────────────────────────────────────────────────────────────

PROJECT_ROOT = Path(__file__).resolve().parent.parent  # CN_Digital_AITesting_MCPPlaywrightCMP
INTENT_MODELS = PROJECT_ROOT / "src" / "mcp_server" / "intent_models.py"
JSON_SCHEMA = PROJECT_ROOT / "src" / "mcp_server" / "intent_hint.schema.json"
GENERATOR_SCRIPT = PROJECT_ROOT / "scripts" / "generate_schema_artifacts.py"
VERIFY_INTENT = PROJECT_ROOT / "src" / "mcp_server" / "verify_engine" / "verify_intent.py"

REPO_ROOT = PROJECT_ROOT.parent
CS_GENERATED = (
    REPO_ROOT
    / "cn_digital_aitesting_mcpplaywright"
    / "YiSha.Business"
    / "YiSha.Business"
    / "AIMCPPlaywright"
    / "Orchestrator"
    / "IntentHintSchema.Generated.cs"
)


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def im():
    """Load intent_models.py via importlib, bypassing mcp_server/__init__.py
    circular import (same strategy as tests/test_intent_models.py)."""
    spec = importlib.util.spec_from_file_location("intent_models_sync", INTENT_MODELS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["intent_models_sync"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def schema():
    return json.loads(JSON_SCHEMA.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def cs_code():
    if not CS_GENERATED.exists():
        pytest.skip(f"C# generated file not found at {CS_GENERATED} (Python-only checkout)")
    return CS_GENERATED.read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# Parsing helpers
# ─────────────────────────────────────────────────────────────────────────────


def _json_enum(node: dict) -> Set[str]:
    """Extract enum values from a JSON Schema node (direct enum or anyOf[enum])."""
    if "enum" in node:
        return set(node["enum"])
    for branch in node.get("anyOf", []):
        if "enum" in branch:
            return set(branch["enum"])
    pytest.fail(f"JSON Schema node has no enum: {json.dumps(node)[:200]}")


_CS_ARRAY_RE = re.compile(
    r'public static readonly string\[\]\s+(\w+)\s*=\s*\{([^}]*)\}', re.S
)
_CS_ACTION_CONST_RE = re.compile(
    r'public const string (Action\w+)\s*=\s*"([^"]+)"'
)


def _cs_arrays(cs_code: str) -> Dict[str, Set[str]]:
    """Map C# array name → set of string-literal values in its initializer."""
    return {
        name: set(re.findall(r'"([^"]+)"', body))
        for name, body in _CS_ARRAY_RE.findall(cs_code)
    }


def _cs_action_consts(cs_code: str) -> Set[str]:
    """Set of action string values declared as `public const string ActionXxx`."""
    return {value for _name, value in _CS_ACTION_CONST_RE.findall(cs_code)}


def _diff(a: Set[str], b: Set[str]) -> str:
    return f"Python-only={a - b}, other-only={b - a}"


# ─────────────────────────────────────────────────────────────────────────────
# Actions (Wave 1 Task 1 primary drift: was 14 / 10 / 10)
# ─────────────────────────────────────────────────────────────────────────────


class TestActions:
    def test_python_matches_json(self, im, schema):
        python_actions = set(im.ActionLiteral.__args__)
        json_actions = set(schema["properties"]["action"]["enum"])
        assert python_actions == json_actions, _diff(python_actions, json_actions)

    def test_python_matches_csharp_consts(self, im, cs_code):
        python_actions = set(im.ActionLiteral.__args__)
        cs_actions = _cs_action_consts(cs_code)
        assert python_actions == cs_actions, _diff(python_actions, cs_actions)

    def test_python_matches_csharp_allowed_actions_array(self, im, cs_code):
        """AllowedActions array (const references) must resolve to the same set.
        The array uses `ActionClick` identifiers, not literals, so resolve via
        the const map and confirm the array references exactly the consts."""
        python_actions = set(im.ActionLiteral.__args__)
        consts = dict(_CS_ACTION_CONST_RE.findall(cs_code))  # "ActionClick" -> "click"
        all_arrays = dict(re.findall(
            r'public static readonly string\[\]\s+(\w+)\s*=\s*\{([^}]*)\}', cs_code, re.S
        ))
        allowed_body = all_arrays.get("AllowedActions", "")
        referenced_names = set(re.findall(r'\b(Action\w+)\b', allowed_body))
        referenced_values = {consts[n] for n in referenced_names if n in consts}
        assert referenced_values == python_actions, _diff(python_actions, referenced_values)

    def test_previously_missing_four_actions_present(self, im):
        """Regression guard: clear/hover/drag/submit were the 4 actions missing
        from JSON/C# before Wave 1 Task 1. They must stay in ActionLiteral."""
        actions = set(im.ActionLiteral.__args__)
        for a in ("clear", "hover", "drag", "submit"):
            assert a in actions, f"action '{a}' missing from ActionLiteral"

    def test_intent_hint_action_field_uses_action_literal(self, im):
        """Wiring check: IntentHint.action must be annotated with ActionLiteral
        (so model_fields reflection and the alias stay coupled)."""
        annotation = im.IntentHint.model_fields["action"].annotation
        assert annotation is im.ActionLiteral, (
            f"IntentHint.action annotation is {annotation!r}, expected ActionLiteral"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Other Literal unions (Python == JSON == C#)
# ─────────────────────────────────────────────────────────────────────────────


class TestTargetTypes:
    def test_python_matches_json(self, im, schema):
        python = set(im.TargetTypeLiteral.__args__)
        node = schema["properties"]["target"]["properties"]["type"]
        assert python == _json_enum(node), _diff(python, _json_enum(node))

    def test_python_matches_csharp(self, im, cs_code):
        python = set(im.TargetTypeLiteral.__args__)
        cs = _cs_arrays(cs_code).get("AllowedTargetTypes", set())
        assert python == cs, _diff(python, cs)


class TestContexts:
    def test_python_matches_json(self, im, schema):
        python = set(im.ContextLiteral.__args__)
        sem_def = schema["properties"]["target"]["$defs"]["SemanticLocator"]
        node = sem_def["properties"]["context"]
        assert python == _json_enum(node), _diff(python, _json_enum(node))

    def test_python_matches_csharp(self, im, cs_code):
        python = set(im.ContextLiteral.__args__)
        cs = _cs_arrays(cs_code).get("AllowedContexts", set())
        assert python == cs, _diff(python, cs)


class TestAssertionTypes:
    def test_python_matches_json(self, im, schema):
        python = set(im.AssertionTypeLiteral.__args__)
        node = schema["properties"]["assertion"]["properties"]["type"]
        assert python == _json_enum(node), _diff(python, _json_enum(node))

    def test_python_matches_csharp(self, im, cs_code):
        python = set(im.AssertionTypeLiteral.__args__)
        cs = _cs_arrays(cs_code).get("AllowedAssertionTypes", set())
        assert python == cs, _diff(python, cs)

    def test_all_checked_unchecked_present(self, im):
        """Regression guard: all_checked/all_unchecked are used by
        verify_intent.py + verify_runtime.py.tpl but were missing from
        AssertionTypeLiteral (STRICT_SCHEMA=1 rejected them). Must stay."""
        types = set(im.AssertionTypeLiteral.__args__)
        assert "all_checked" in types and "all_unchecked" in types


class TestOperators:
    def test_python_matches_json(self, im, schema):
        python = set(im.OperatorLiteral.__args__)
        node = schema["properties"]["assertion"]["properties"]["operator"]
        assert python == _json_enum(node), _diff(python, _json_enum(node))

    def test_python_matches_csharp(self, im, cs_code):
        python = set(im.OperatorLiteral.__args__)
        cs = _cs_arrays(cs_code).get("AllowedOperators", set())
        assert python == cs, _diff(python, cs)


# ─────────────────────────────────────────────────────────────────────────────
# Field-name sets (Python model_fields == C# AllowedXxxFields arrays)
# ─────────────────────────────────────────────────────────────────────────────


class TestFieldSets:
    def test_root_fields(self, im, cs_code):
        python = set(im.IntentHint.model_fields.keys())
        cs = _cs_arrays(cs_code).get("AllowedRootFields", set())
        assert python == cs, _diff(python, cs)

    def test_target_fields(self, im, cs_code):
        python = set(im.Target.model_fields.keys())
        cs = _cs_arrays(cs_code).get("AllowedTargetFields", set())
        assert python == cs, _diff(python, cs)

    def test_semantic_locator_fields(self, im, cs_code):
        python = set(im.SemanticLocator.model_fields.keys())
        cs = _cs_arrays(cs_code).get("AllowedSemanticLocatorFields", set())
        assert python == cs, _diff(python, cs)

    def test_assertion_fields(self, im, cs_code):
        python = set(im.Assertion.model_fields.keys())
        cs = _cs_arrays(cs_code).get("AllowedAssertionFields", set())
        assert python == cs, _diff(python, cs)

    def test_container_anchor_fields(self, im, cs_code):
        python = set(im.ContainerAnchor.model_fields.keys())
        cs = _cs_arrays(cs_code).get("AllowedContainerAnchorFields", set())
        assert python == cs, _diff(python, cs)


# ─────────────────────────────────────────────────────────────────────────────
# Field-level Literal values (Python SemanticLocator Literal == C# arrays)
# ─────────────────────────────────────────────────────────────────────────────


class TestFieldLevelLiterals:
    """Verify field-level Literal values on SemanticLocator are mirrored to C#.

    P-Fix-ExecutabilityContractGate: IntentHintSchema.cs references
    AllowedRowSpecValues / AllowedColumnSpecValues for runtime validation of
    row_spec / column_spec fields. Without these arrays, the C# build fails
    (CS0117). These tests guard against the generator dropping them again.
    """

    @staticmethod
    def _extract_literal_values(field) -> set:
        """Extract string Literal values from a Pydantic field annotation.

        Handles Optional[Literal[...]] (Union[Literal[...], NoneType]) by
        unwrapping the Union to find the inner Literal. Mirrors the logic
        in intent_models.py export_csharp_poco._extract_field_literal_values.
        """
        annotation = getattr(field, "annotation", None)
        if annotation is None:
            return set()
        # Direct Literal[...] case
        if hasattr(annotation, "__args__") and all(isinstance(a, str) for a in annotation.__args__):
            return set(annotation.__args__)
        # Optional[Literal[...]] = Union[Literal[...], NoneType] case
        if hasattr(annotation, "__args__"):
            for arg in annotation.__args__:
                if arg is type(None):
                    continue
                if hasattr(arg, "__args__") and all(isinstance(a, str) for a in arg.__args__):
                    return set(arg.__args__)
        return set()

    def test_row_spec_values_match(self, im, cs_code):
        """SemanticLocator.row_spec Literal values == C# AllowedRowSpecValues."""
        row_spec_field = im.SemanticLocator.model_fields.get("row_spec")
        assert row_spec_field is not None, "SemanticLocator.row_spec field missing"
        python = self._extract_literal_values(row_spec_field)
        cs = _cs_arrays(cs_code).get("AllowedRowSpecValues", set())
        assert python == cs, _diff(python, cs)

    def test_column_spec_values_match(self, im, cs_code):
        """SemanticLocator.column_spec Literal values == C# AllowedColumnSpecValues."""
        col_spec_field = im.SemanticLocator.model_fields.get("column_spec")
        assert col_spec_field is not None, "SemanticLocator.column_spec field missing"
        python = self._extract_literal_values(col_spec_field)
        cs = _cs_arrays(cs_code).get("AllowedColumnSpecValues", set())
        assert python == cs, _diff(python, cs)

    def test_row_spec_values_non_empty(self, cs_code):
        """AllowedRowSpecValues must be non-empty (first/last/second/third/fourth/fifth/N)."""
        cs = _cs_arrays(cs_code).get("AllowedRowSpecValues", set())
        assert len(cs) >= 5, f"AllowedRowSpecValues too small: {cs}"

    def test_column_spec_values_non_empty(self, cs_code):
        """AllowedColumnSpecValues must be non-empty (first/last/N)."""
        cs = _cs_arrays(cs_code).get("AllowedColumnSpecValues", set())
        assert len(cs) >= 3, f"AllowedColumnSpecValues too small: {cs}"


# ─────────────────────────────────────────────────────────────────────────────
# Cross-check: AssertionTypeLiteral == _SUPPORTED_ASSERTION_TYPES (verify_intent.py)
# ─────────────────────────────────────────────────────────────────────────────


class TestVerifyIntentCrossCheck:
    def test_assertion_types_match_supported_set(self, im):
        """intent_models.py AssertionTypeLiteral MUST equal _SUPPORTED_ASSERTION_TYPES
        in verify_intent.py. Parsed with `ast` (not regex) so comments inside the
        frozenset block — e.g. the "In Progress"/"Completed" example strings in
        the wait_until comment — are ignored. Catches the all_checked/all_unchecked
        class of drift where the Literal and the runtime support set diverge."""
        tree = ast.parse(VERIFY_INTENT.read_text(encoding="utf-8"))
        supported = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "_SUPPORTED_ASSERTION_TYPES":
                        value_node = node.value
                        # The assignment is `frozenset({...})`; literal_eval can't
                        # evaluate the Call, so unwrap to the inner Set literal.
                        if (isinstance(value_node, ast.Call)
                                and getattr(value_node.func, "id", None) == "frozenset"
                                and value_node.args):
                            value_node = value_node.args[0]
                        supported = ast.literal_eval(value_node)
                        break
                if supported is not None:
                    break
        assert supported is not None, "could not find _SUPPORTED_ASSERTION_TYPES in verify_intent.py"
        literal = set(im.AssertionTypeLiteral.__args__)
        assert literal == set(supported), _diff(literal, set(supported))


# ─────────────────────────────────────────────────────────────────────────────
# CI guard: generator is idempotent
# ─────────────────────────────────────────────────────────────────────────────


class TestGeneratorIdempotent:
    def test_regenerating_changes_nothing(self):
        """Running generate_schema_artifacts.py must not change the committed
        artifacts. Fails when someone edits intent_models.py without
        regenerating — the exact Wave 1 Task 1 regression we're preventing."""
        if not CS_GENERATED.exists():
            pytest.skip("C# checkout not present; idempotency check requires both repos")
        if not GENERATOR_SCRIPT.exists():
            pytest.skip("generator script not present")
        json_before = JSON_SCHEMA.read_text(encoding="utf-8")
        cs_before = CS_GENERATED.read_text(encoding="utf-8")

        result = subprocess.run(
            [sys.executable, str(GENERATOR_SCRIPT)],
            capture_output=True, text=True, cwd=str(PROJECT_ROOT),
        )
        assert result.returncode == 0, (
            f"generator exited {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )

        json_after = JSON_SCHEMA.read_text(encoding="utf-8")
        cs_after = CS_GENERATED.read_text(encoding="utf-8")
        assert json_before == json_after, (
            "intent_hint.schema.json changed after re-running the generator. "
            "Run `python scripts/generate_schema_artifacts.py` and commit the result."
        )
        assert cs_before == cs_after, (
            "IntentHintSchema.Generated.cs changed after re-running the generator. "
            "Run `python scripts/generate_schema_artifacts.py` and commit the result."
        )
