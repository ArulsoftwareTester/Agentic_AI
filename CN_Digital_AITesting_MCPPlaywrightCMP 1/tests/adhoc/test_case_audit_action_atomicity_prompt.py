"""Source-contract tests for the Action Atomicity rule in the Standardize prompt.

Spec source: case-generation-pipeline-end-to-end-audit Rule 1/2/3 (Task 7).
  - Rule 1: Standardize Prompt — Action Text Atomicity Rule (NEW)
  - Rule 2: Standardize Prompt — intent_hint Consistency Rule (NEW)
  - Rule 3: Standardize Prompt — Mode 2 Rewrite Exception (MODIFY)

Convention (SOP B7/B9/B10/B11): these tests do NOT run C# code. They read the
prompt source file (01-StandardizeTestSteps-System.txt) and assert that the
required rule contracts are present as text. This guards against regressions
where a prompt edit accidentally removes the action-atomicity or label-drift
rules.
"""
from pathlib import Path

PROMPT_PATH = Path(
    r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywright\YiSha.Business"
    r"\YiSha.Business\AIMCPPlaywright\Orchestrator\Prompts"
    r"\01-StandardizeTestSteps-System.txt"
)
PROMPT = PROMPT_PATH.read_text(encoding="utf-8")


def test_prompt_has_no_conditional_branch_rule_block():
    """Rule 1: a '禁止条件分支描述' (Action Atomicity) rule block must exist."""
    assert "禁止条件分支描述" in PROMPT
    assert "Action Atomicity" in PROMPT


def test_prompt_forbids_retry_if_pattern():
    """Rule 1: 'Retry...if' must be listed in the forbidden conditional-branch keywords."""
    forbidden_section = _extract_forbidden_section()
    assert forbidden_section, "Forbidden conditional-branch keywords block not found"
    assert "Retry" in forbidden_section


def test_prompt_forbids_unless_pattern():
    """Rule 1: 'unless' must be listed in the forbidden conditional-branch keywords."""
    forbidden_section = _extract_forbidden_section()
    assert forbidden_section, "Forbidden conditional-branch keywords block not found"
    assert "unless" in forbidden_section


def test_prompt_forbids_depending_on_pattern():
    """Rule 1: 'depending on' must be listed in the forbidden conditional-branch keywords."""
    forbidden_section = _extract_forbidden_section()
    assert forbidden_section, "Forbidden conditional-branch keywords block not found"
    assert "depending on" in forbidden_section


def test_prompt_does_NOT_forbid_when_keyword():
    """Rule 1: 'when' must NOT be forbidden; it belongs to the time-sequence (legal) list."""
    forbidden_section = _extract_forbidden_section()
    not_forbidden_section = _extract_not_forbidden_section()
    assert forbidden_section, "Forbidden conditional-branch keywords block not found"
    assert not_forbidden_section, "NOT forbidden time-sequence block not found"
    assert "when" not in forbidden_section.lower()
    assert "when" in not_forbidden_section.lower()


def test_prompt_preserves_originalActionText_field():
    """Rule 1: original action text must be preserved in the NEW field 'originalActionText'."""
    assert "originalActionText" in PROMPT


def test_prompt_does_NOT_use_originalValue_for_action_text():
    """Rule 1: originalValue must NOT be reused for action text (variable-substitution semantics)."""
    assert "originalActionText" in PROMPT
    assert "originalValue" in PROMPT
    assert "DO NOT reuse" in PROMPT
    assert "variable-substitution" in PROMPT


def test_prompt_has_label_consistency_rule():
    """Rule 2: an 'intent_hint 与 action 一致性校验' (Label Drift) rule must exist."""
    assert "intent_hint 与 action 一致性校验" in PROMPT
    assert "Label Drift" in PROMPT


def test_prompt_mode2_exception_for_conditional_branch():
    """Rule 3: Mode 2 (Re-Standardization) must carry an Exception for conditional-branch keywords."""
    idx_mode2 = PROMPT.find("Mode 2")
    assert idx_mode2 != -1, "Mode 2 section not found"
    idx_exception = PROMPT.find("Exception", idx_mode2)
    assert idx_exception > idx_mode2, "Exception not found within Mode 2 section"
    exc_slice = PROMPT[idx_exception:idx_exception + 300].lower()
    assert "conditional-branch" in exc_slice or "conditional" in exc_slice


def test_prompt_p2_fix_rule_preserved():
    """Regression guard: P2-Fix 复合模式拆分规则 (then/然后/并/and) must still be present."""
    assert "P2-Fix" in PROMPT
    assert "然后" in PROMPT
    assert "并" in PROMPT


def _extract_forbidden_section():
    """Return the prompt slice that lists forbidden conditional-branch keywords."""
    start = PROMPT.find("Forbidden conditional-branch keywords")
    end = PROMPT.find("NOT forbidden")
    if start == -1 or end == -1 or end <= start:
        return ""
    return PROMPT[start:end]


def _extract_not_forbidden_section():
    """Return the prompt slice that lists NOT-forbidden time-sequence keywords."""
    start = PROMPT.find("NOT forbidden")
    if start == -1:
        return ""
    return PROMPT[start:start + 400]
