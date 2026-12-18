"""Task 3 unit tests: C# OrchestratorStepExecutor NAV_CLICK_NO_EFFECT mapping.

Background (spec: fix-l1verify-batch-run-stability):
  Task 1 added a new Python root_cause `NAV_CLICK_NO_EFFECT` at WARNING level
  (verdict.status="warning") for navigation-intent clicks that produce
  `no_effect=True AND dom_delta=0 AND url_changed=False`. The case must
  CONTINUE (not fail) — if navigation truly did not happen, the downstream
  step fails visibly (e.g., "element not found"), which is the correct
  user-visible error.

  The C# side has two code paths that could turn the warning into a failure:
    1. Top-level `_l1_root_cause` field: Python playwright_manager.py L723-724
       only sets this when `verdict.status == "failed"`. Since
       NAV_CLICK_NO_EFFECT is a warning, `_l1_root_cause` is None/empty →
       the C# `if (!string.IsNullOrEmpty(l1RootCause))` block is skipped →
       case continues. (Already correct, no change needed.)
    2. STRICT escalation block (for LLM fallback scripts): reads
       `_l1_verify.verdict.root_cause` directly and escalates warnings to
       failed. Without an exemption, NAV_CLICK_NO_EFFECT would be escalated
       to failed → case fails. (THIS is the bug Task 3 fixes.)

Fix (Task 3, OrchestratorStepExecutor.cs STRICT escalation block):
  Added an `else if (l1VerdictRootCause == "NAV_CLICK_NO_EFFECT")` branch
  that skips escalation (mirrors the NO_REFRESH + IsStrictRefreshExempt
  pattern from Task 2). The case continues; downstream step failure is the
  visible error.

Contract:
  - `l1IsRealFailure` stays `true` (B7 fix preserved — Python failed → C#
    failed). NAV_CLICK_NO_EFFECT never reaches `l1IsRealFailure` because:
    (a) top-level `_l1_root_cause` is empty for warnings (Python contract),
    (b) STRICT escalation exempts NAV_CLICK_NO_EFFECT.
  - The exemption is specific to NAV_CLICK_NO_EFFECT. Other warning
    root_causes (SUBMIT_NO_FEEDBACK, etc.) are still escalated in STRICT
    mode (regression guard).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Make src/ importable without installing the package.
_ROOT = Path(__file__).resolve().parent.parent.parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import (  # noqa: E402
    StepIntent,
    VerdictEngine,
)
from playwright_server.side_effect_detector import SideEffect  # noqa: E402

# C# source file under test (source contract test).
_REPO_ROOT = _ROOT.parent
_CS_FILE = (
    _REPO_ROOT
    / "cn_digital_aitesting_mcpplaywright"
    / "YiSha.Business"
    / "YiSha.Business"
    / "AIMCPPlaywright"
    / "Orchestrator"
    / "OrchestratorStepExecutor.cs"
)


# ── SideEffect builder (mirrors test_b7_l1_is_real_failure.py) ────────────────

def _make_effect(**kwargs) -> SideEffect:
    """Build a SideEffect with all defaults; override via kwargs."""
    defaults = dict(
        url_changed=False,
        page_count_changed=False,
        title_changed=False,
        dom_changed=False,
        dom_delta=0,
        modal_appeared=False,
        modal_disappeared=False,
        modal_count_delta=0,
        dropdown_toggled=False,
        wizard_step_changed=False,
        wizard_step_before="",
        wizard_step_after="",
        tab_changed=False,
        tab_before="",
        tab_after="",
        spinner_appeared=False,
        error_toast=False,
        input_value_changed=False,
    )
    defaults.update(kwargs)
    return SideEffect(**defaults)


# ── Python-side: NAV_CLICK_NO_EFFECT is WARNING (not failed) ─────────────────
#
# These tests verify the Python contract that Task 1 established. They are the
# foundation for the C# mapping: if Python ever changed NAV_CLICK_NO_EFFECT to
# "failed", the C# `l1IsRealFailure = true` would correctly treat it as a real
# failure (B7 contract). But Python emits it as "warning", so C# must NOT
# escalate it (Task 3 fix).

def test_nav_click_no_effect_not_in_failed_set():
    """NAV_CLICK_NO_EFFECT is NOT in the failed root_cause closed set.

    The B7 failed closed set is:
      ERROR_TOAST, NAV_NOT_TRIGGERED, MODAL_NOT_OPENED_ZERO_EFFECT,
      MODAL_NOT_OPENED, WIZARD_STUCK, TAB_NOT_SWITCHED, INPUT_REJECTED

    NAV_CLICK_NO_EFFECT must NOT appear in this set — it is a warning.
    """
    expected_failed = {
        "ERROR_TOAST",
        "NAV_NOT_TRIGGERED",
        "MODAL_NOT_OPENED_ZERO_EFFECT",
        "MODAL_NOT_OPENED",
        "WIZARD_STUCK",
        "TAB_NOT_SWITCHED",
        "INPUT_REJECTED",
    }
    assert "NAV_CLICK_NO_EFFECT" not in expected_failed, (
        "NAV_CLICK_NO_EFFECT is a WARNING (per Task 1 / spec "
        "fix-l1verify-batch-run-stability). It must NOT be in the failed "
        "closed set — adding it here would mean Python emits it as "
        "status='failed', which would make C# l1IsRealFailure=true mark it "
        "as a real failure (case stops)."
    )

    # Dynamic verification: actually invoke VerdictEngine with the
    # NAV_CLICK_NO_EFFECT trigger conditions and confirm status='warning'.
    engine = VerdictEngine()
    effect = _make_effect(no_effect=True, dom_delta=0, url_changed=False)
    verdict = engine.judge(
        intent=StepIntent.NAVIGATE,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "warning", (
        f"Expected status='warning' for NAV_CLICK_NO_EFFECT, got "
        f"status={verdict.status!r}: {verdict}"
    )
    assert verdict.root_cause == "NAV_CLICK_NO_EFFECT", (
        f"Expected root_cause='NAV_CLICK_NO_EFFECT', got "
        f"root_cause={verdict.root_cause!r}: {verdict}"
    )


def test_nav_click_no_effect_in_warning_set():
    """NAV_CLICK_NO_EFFECT IS in the discovered warning root_cause set.

    Runs VerdictEngine across a wide matrix of (intent, effect,
    script_action_ok) and confirms NAV_CLICK_NO_EFFECT is discoverable as
    a warning (not failed, not passed-with-null-root_cause).
    """
    discovered_warning: set[str] = set()
    discovered_failed: set[str] = set()

    engine = VerdictEngine()
    effect_variations = [
        {"no_effect": True, "dom_delta": 0, "url_changed": False},
        {"url_changed": True},
        {"dom_delta": 100},
        {"dom_delta": 2000},
        {"title_changed": True},
        {},  # all defaults
    ]
    for eff_vars in effect_variations:
        for script_action_ok in (True, False):
            effect = _make_effect(**eff_vars)
            verdict = engine.judge(
                intent=StepIntent.NAVIGATE,
                effect=effect,
                script_action_ok=script_action_ok,
            )
            if verdict.root_cause:
                if verdict.status == "warning":
                    discovered_warning.add(verdict.root_cause)
                elif verdict.status == "failed":
                    discovered_failed.add(verdict.root_cause)

    assert "NAV_CLICK_NO_EFFECT" in discovered_warning, (
        "NAV_CLICK_NO_EFFECT must be discoverable as a warning root_cause "
        f"(intent=NAVIGATE, no_effect=True, dom_delta=0, url_changed=False, "
        f"script_action_ok=True). Discovered warnings: {discovered_warning}"
    )
    assert "NAV_CLICK_NO_EFFECT" not in discovered_failed, (
        "NAV_CLICK_NO_EFFECT must NOT appear in the failed set. "
        f"Discovered failed: {discovered_failed}"
    )


# ── C# source contract: NAV_CLICK_NO_EFFECT STRICT exemption ─────────────────
#
# These tests read OrchestratorStepExecutor.cs directly and verify the Task 3
# fix is present. They guard against regressions where someone removes the
# exemption or accidentally adds NAV_CLICK_NO_EFFECT to a failed closed set.

def test_cs_file_exists():
    """Sanity check: the C# source file exists at the expected path."""
    assert _CS_FILE.exists(), (
        f"OrchestratorStepExecutor.cs not found at {_CS_FILE}. "
        "Path resolution may have changed."
    )


def _strip_cs_comments(source: str) -> str:
    """Remove C# block comments (/* ... */) and line comments (// ...).

    Simple approximation — does not parse string literals, but sufficient
    for counting "NAV_CLICK_NO_EFFECT" string literals (which don't contain
    comment markers).
    """
    # Remove block comments (non-greedy, multiline).
    source = re.sub(r'/\*.*?\*/', '', source, flags=re.DOTALL)
    # Remove line comments.
    source = re.sub(r'//[^\n]*', '', source)
    return source


def _extract_branch_body(source: str, branch_condition: str) -> str:
    """Extract the body of a C# `else if (...)` branch.

    Finds `else if (<branch_condition>) { ... }` and returns the body.
    Handles nested braces in string interpolation (e.g., `$"{var}"`) by
    matching up to the closing `}` that precedes the next sibling branch
    (`else`) or the enclosing block's end.
    """
    # Locate the branch start.
    pattern = re.compile(
        r'else\s+if\s*\(\s*' + re.escape(branch_condition) + r'\s*\)\s*\{',
        re.MULTILINE,
    )
    match = pattern.search(source)
    if match is None:
        return None  # type: ignore[return-value]

    # Scan forward from the opening brace, tracking depth.
    # Ignore braces inside string literals (simple heuristic: skip chars
    # between unescaped double quotes).
    pos = match.end()  # position right after the opening '{'
    depth = 1
    in_string = False
    while pos < len(source) and depth > 0:
        ch = source[pos]
        if ch == '"' and (pos == 0 or source[pos - 1] != '\\'):
            in_string = not in_string
        elif not in_string:
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
        pos += 1
    # pos is now right after the closing '}'.
    return source[match.end():pos - 1]


def test_cs_strict_block_exempts_nav_click_no_effect():
    """C# STRICT escalation block MUST exempt NAV_CLICK_NO_EFFECT.

    The STRICT block (around L5903) reads `_l1_verify.verdict.root_cause`
    for LLM fallback scripts and escalates warnings to failed. Without an
    exemption, NAV_CLICK_NO_EFFECT would be escalated → case fails (bug).

    Fix: an `else if (l1VerdictRootCause == "NAV_CLICK_NO_EFFECT")` branch
    that logs and does NOT set l1RootCause/l1StrictEscalated.

    This test verifies the exemption branch exists in the source.
    """
    source = _CS_FILE.read_text(encoding="utf-8")

    # 1. The NAV_CLICK_NO_EFFECT exemption branch must be present.
    #    Match the else-if condition (allow whitespace flexibility).
    exempt_pattern = re.compile(
        r'else\s+if\s*\(\s*l1VerdictRootCause\s*==\s*"NAV_CLICK_NO_EFFECT"\s*\)',
        re.MULTILINE,
    )
    assert exempt_pattern.search(source), (
        "STRICT escalation block must have an "
        '`else if (l1VerdictRootCause == "NAV_CLICK_NO_EFFECT")` branch '
        "that exempts NAV_CLICK_NO_EFFECT from being escalated to failed "
        "(Task 3 fix). Without it, LLM fallback scripts with a navigation "
        "click that produced no side effect would be escalated to failed, "
        "causing false case failures."
    )

    # 2. The exemption branch must NOT set l1RootCause or l1StrictEscalated
    #    (which would escalate). Extract the branch body (handles braces
    #    inside string interpolation like $"{runGuid}").
    body = _extract_branch_body(source, 'l1VerdictRootCause == "NAV_CLICK_NO_EFFECT"')
    assert body is not None, (
        "Could not locate the NAV_CLICK_NO_EFFECT exemption branch body."
    )
    assert "l1RootCause = l1VerdictRootCause" not in body, (
        "NAV_CLICK_NO_EFFECT exemption branch MUST NOT assign "
        "l1RootCause = l1VerdictRootCause (that would escalate the warning "
        "to failed). Body was:\n" + body
    )
    assert "l1StrictEscalated = true" not in body, (
        "NAV_CLICK_NO_EFFECT exemption branch MUST NOT set "
        "l1StrictEscalated = true (that would mark it as escalated). "
        "Body was:\n" + body
    )
    # The branch should log the exemption (so it's observable in logs).
    assert "LogHelper" in body, (
        "NAV_CLICK_NO_EFFECT exemption branch should log the exemption "
        "(LogHelper.Info) for observability. Body was:\n" + body
    )


def test_cs_nav_click_no_effect_not_in_failed_closed_set():
    """C# source MUST NOT add NAV_CLICK_NO_EFFECT to any failed closed set.

    The B7 fix uses `bool l1IsRealFailure = true;` (constant true — no
    whitelist). There is no failed closed set literal in C#. This test
    guards against a future regression where someone introduces a closed
    set of "real failure" root_causes and accidentally includes
    NAV_CLICK_NO_EFFECT.

    We verify (on comment-stripped source so comment mentions don't count):
      1. `bool l1IsRealFailure = true;` is still present (B7 pattern).
      2. Exactly 1 code occurrence of `"NAV_CLICK_NO_EFFECT"` string literal
         (in the STRICT exemption branch). If it appears in a collection
         literal (e.g., a HashSet<string> initialiser), that would be a
         failed closed set — a regression.
    """
    raw_source = _CS_FILE.read_text(encoding="utf-8")
    source = _strip_cs_comments(raw_source)

    # 1. B7 invariant: l1IsRealFailure is constant true (no whitelist).
    assert re.search(r'bool\s+l1IsRealFailure\s*=\s*true\s*;', source), (
        "B7 fix regressed: `bool l1IsRealFailure = true;` not found. "
        "C# must NOT reintroduce a whitelist of failed root_causes — "
        "Python failed → C# failed (constant true)."
    )

    # 2. Count occurrences of "NAV_CLICK_NO_EFFECT" string literal in C#
    #    code (comments stripped). Expected: exactly 1 (in the STRICT
    #    exemption branch). If it appears in a collection literal (e.g., a
    #    HashSet<string> initialiser), that would be a failed closed set.
    nav_no_effect_occurrences = [
        m.start() for m in re.finditer(r'"NAV_CLICK_NO_EFFECT"', source)
    ]
    assert len(nav_no_effect_occurrences) == 1, (
        "Expected exactly 1 code occurrence of \"NAV_CLICK_NO_EFFECT\" "
        "string literal in OrchestratorStepExecutor.cs (the STRICT "
        "exemption branch). Found "
        f"{len(nav_no_effect_occurrences)} occurrences — additional "
        "occurrences may indicate a failed closed set / whitelist was "
        "introduced (B7 regression)."
    )

    # 3. The single occurrence must be in the STRICT exemption branch
    #    (else-if condition), not in a collection initialiser or whitelist.
    occurrence_ctx = source[nav_no_effect_occurrences[0]-80:nav_no_effect_occurrences[0]+40]
    assert "else if" in occurrence_ctx or "l1VerdictRootCause ==" in occurrence_ctx, (
        "The \"NAV_CLICK_NO_EFFECT\" string literal must appear in the "
        "STRICT exemption `else if (l1VerdictRootCause == ...)` branch, "
        f"not in a collection/whitelist. Context:\n{occurrence_ctx}"
    )


def test_cs_l1_is_real_failure_comment_documents_nav_click_no_effect():
    """C# `l1IsRealFailure = true;` comment MUST document the
    NAV_CLICK_NO_EFFECT invariant.

    Per Task 3 spec: 'add an explicit comment: NAV_CLICK_NO_EFFECT is
    warning (case continues) — see spec fix-l1verify-batch-run-stability'.

    This guards against someone removing the documentation that explains
    why l1IsRealFailure=true is sound for NAV_CLICK_NO_EFFECT (it never
    reaches that branch).
    """
    source = _CS_FILE.read_text(encoding="utf-8")

    # Find the l1IsRealFailure line and check the preceding comment block
    # mentions NAV_CLICK_NO_EFFECT.
    l1_line_match = re.search(
        r'bool\s+l1IsRealFailure\s*=\s*true\s*;', source)
    assert l1_line_match is not None, "l1IsRealFailure line not found"

    # Look at the 1500 chars before the line (the comment block).
    comment_ctx = source[max(0, l1_line_match.start() - 1500):l1_line_match.start()]
    assert "NAV_CLICK_NO_EFFECT" in comment_ctx, (
        "The comment block above `bool l1IsRealFailure = true;` must "
        "mention NAV_CLICK_NO_EFFECT and explain why the constant-true "
        "pattern is sound for it (Python warning → _l1_root_cause is "
        "empty → C# never enters the L1 failure path; STRICT exemption "
        "prevents escalation)."
    )
    assert "warning" in comment_ctx.lower(), (
        "The comment must state that NAV_CLICK_NO_EFFECT is a warning "
        "(case continues)."
    )


# ── Downstream step failure remains visible (spec requirement) ───────────────
#
# Spec: "If downstream step fails, the downstream step's failure is the real
# failure (visible, not silent)."
#
# This is enforced by the STRICT exemption: NAV_CLICK_NO_EFFECT does NOT
# escalate to failed, so the case continues. If the downstream step fails,
# IT produces the visible error (e.g., "element not found" timeout). The
# NAV_CLICK_NO_EFFECT warning is logged (LogHelper.Info) but does not block.

def test_downstream_step_failure_remains_visible():
    """Source contract: NAV_CLICK_NO_EFFECT is logged but does NOT block
    the case. The downstream step's failure (if any) is the visible error.

    Verification:
      1. The STRICT exemption branch logs (LogHelper.Info) — observable.
      2. The branch does NOT return early or set l1RootCause — case
         continues to the next step.
      3. The branch does NOT call SaveRunResult with status=failed —
         no false failure record is written for the warning step.
    """
    source = _CS_FILE.read_text(encoding="utf-8")

    # Locate the NAV_CLICK_NO_EFFECT exemption branch body (handles braces
    # inside string interpolation like $"{runGuid}").
    body = _extract_branch_body(source, 'l1VerdictRootCause == "NAV_CLICK_NO_EFFECT"')
    assert body is not None, (
        "NAV_CLICK_NO_EFFECT exemption branch not found (see "
        "test_cs_strict_block_exempts_nav_click_no_effect)."
    )

    # 1. Must log (observable in logs for debugging).
    assert "LogHelper" in body, (
        "Exemption branch must log via LogHelper so the warning is "
        "observable in logs (even though it does not block the case)."
    )

    # 2. Must NOT return early (which would skip downstream steps).
    assert "return" not in body, (
        "Exemption branch must NOT return early — the case must continue "
        "to the next step so the downstream failure (if any) is the "
        "visible error. Body was:\n" + body
    )

    # 3. Must NOT write a failed SaveRunResult (no false failure record).
    assert "SaveRunResult" not in body, (
        "Exemption branch must NOT call SaveRunResult with status=failed — "
        "that would write a false failure record for the warning step. "
        "Body was:\n" + body
    )

    # 4. Must NOT set l1RootCause (which would enter the L1 failure path
    #    below the STRICT block).
    assert "l1RootCause =" not in body, (
        "Exemption branch must NOT assign l1RootCause (any assignment "
        "would enter the L1 failure path below). Body was:\n" + body
    )


if __name__ == "__main__":
    # Allow direct execution without pytest
    _mods = list(globals().items())
    for _name, _fn in _mods:
        if _name.startswith("test_") and callable(_fn):
            try:
                _fn()
                print(f"PASS: {_name}")
            except AssertionError as _e:
                print(f"FAIL: {_name}: {_e}")
            except Exception as _e:
                print(f"ERROR: {_name}: {_e}")
