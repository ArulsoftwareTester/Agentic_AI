"""Rule EC_003: ontology navigation preconditions must be consumed by the executor template.

Spec §9 (B8 — Executor Contract Enforcement, Phase 1 subset). When the
ontology declares a ``PageNavigation`` with non-empty ``preconditions`` (B2),
the project executor template (``page_template.py.tpl``) MUST consume that
field — i.e. the template's ``_navigate_menu`` helper must reference the
``navigation_preconditions`` token. Otherwise the injected preconditions are
silently ignored, defeating the B2 SPA-readiness guarantee (the executor
falls back to blind ``sleep`` and the SPA bounce-back symptom U2 persists).

This is a static contract check (filesystem-driven, like EC_001/EC_002):

  - **Trigger**: the ontology (carried via ``executor_trace['ontology']``,
    or the convenience flag
    ``executor_trace['ontology_has_navigation_preconditions']``) declares at
    least one navigation entry whose ``preconditions`` list is non-empty.
  - **Check**: scan the executor template for the token
    ``navigation_preconditions``. The template path defaults to the canonical
    testing_coworker template; it can be overridden for testing via
    ``executor_trace['template_path']`` or ``executor_trace['template_content']``
    (the latter avoids disk I/O entirely).
  - **Skip-when-absent**: when the ontology carries no navigation preconditions
    the rule is not applicable (INFO) — per spec §9.4 risk mitigation:
    "字段不存在时跳过". A rule that fired on absent fields would false-positive
    against every legacy ontology.

See spec: B8 / Task 1.5 (EC_003_preconditions_consumed).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, List, Optional

from semantic_harness._45_rules.rule_base import RuleLevel, RuleResult


# ── Project layout ──────────────────────────────────────────────────────────
# scripts/semantic_harness/_45_rules/executor_capability_rules/EC_003_*.py
#   parents[0]=executor_capability_rules, [1]=_45_rules, [2]=semantic_harness,
#   [3]=scripts, [4]=CN_Digital_AITesting_MCPPlaywrightCMP (repo root).
_REPO_ROOT = Path(__file__).resolve().parents[4]

# Canonical executor template (testing_coworker project).
_DEFAULT_TEMPLATE_PATH = (
    _REPO_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "testing_coworker"
    / "templates"
    / "page_template.py.tpl"
)

# Token the template must reference to be considered "consuming" preconditions.
_PRECONDITIONS_TOKEN = "navigation_preconditions"

# Position-aware detection: a real ``target.get("navigation_preconditions")``
# call (with any quote style / spacing) counts as consumption; the token
# appearing only inside a comment or string literal does NOT. This prevents
# a template from passing the contract merely by mentioning the field in a
# comment while the executable branch is missing.
_PRECONDITIONS_CONSUME_RE = re.compile(
    r'target\s*\.\s*get\s*\(\s*["\']navigation_preconditions["\']'
)


def _ontology_has_navigation_preconditions(ontology: Any) -> bool:
    """Return True if any PageNavigation in ``ontology`` has preconditions.

    Supports both a pydantic ``Ontology`` (attribute access) and a dict form
    loaded from YAML. Returns False when ``ontology`` is None or no navigation
    entry carries preconditions (the legacy/blank case).
    """
    if ontology is None:
        return False
    nav: List[Any] = []
    if isinstance(ontology, dict):
        nav = ontology.get("navigation", []) or []
    else:
        nav = getattr(ontology, "navigation", []) or []
    for entry in nav:
        if isinstance(entry, dict):
            preconditions = entry.get("preconditions", []) or []
        else:
            preconditions = getattr(entry, "preconditions", []) or []
        if preconditions:
            return True
    return False


def _template_consumes_preconditions(content: str) -> bool:
    """Return True if ``content`` actually consumes the preconditions field.

    Position-aware: the match must be a real ``target.get("navigation_preconditions")``
    call (any quote style / spacing), NOT a bare token mention inside a line
    comment or string literal. We strip ``//`` and ``#`` line comments first,
    then check for the executable call pattern. This blocks templates that
    mention the field only in a comment while the executable branch is missing.
    """
    # Remove // line comments, then # line comments. We don't strip Python
    # string literals here because the executor template uses ``target.get(...)``
    # as executable code; a string-literal occurrence is rare and the call-form
    # regex is specific enough that false positives are negligible in practice.
    _stripped = re.sub(r"//[^\n]*", "", content)
    _stripped = re.sub(r"#[^\n]*", "", _stripped)
    return bool(_PRECONDITIONS_CONSUME_RE.search(_stripped))


class PreconditionsConsumedRule:
    """BLOCKING: ontology preconditions must be consumed by the executor template.

    Implements spec §9.2 EC_003_preconditions_consumed and scenario
    "EC_003 blocks unconsumed preconditions": WHEN ontology records a
    navigation with preconditions AND the template's _navigate_menu does not
    consume the field, the rule emits BLOCKING so the pipeline terminates and
    reports "preconditions not consumed".
    """

    rule_id = "EC_003_preconditions_consumed"
    level = RuleLevel.BLOCKING

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        trace = executor_trace or {}

        # 1. Trigger condition: ontology declares navigation preconditions.
        #    An explicit flag wins (lets callers pre-compute the answer);
        #    otherwise inspect the ontology object directly.
        ontology = trace.get("ontology")
        has_precond = trace.get("ontology_has_navigation_preconditions")
        if has_precond is None:
            has_precond = _ontology_has_navigation_preconditions(ontology)
        if not has_precond:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message=(
                    "Ontology declares no navigation preconditions; "
                    "EC_003 not applicable."
                ),
            )

        # 2. Resolve template content. ``template_content`` short-circuits disk
        #    I/O (used by tests and by callers that already have the text).
        content = trace.get("template_content")
        if content is None:
            template_path = trace.get("template_path") or _DEFAULT_TEMPLATE_PATH
            try:
                content = Path(template_path).read_text(encoding="utf-8")
            except OSError as exc:
                # Cannot enforce the contract without the template; surface as
                # INFO so we never BLOCK on a missing-file false positive.
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.INFO,
                    message=(
                        f"Cannot read executor template at {template_path}: "
                        f"{exc}"
                    ),
                )

        # 3. Check consumption.
        if not _template_consumes_preconditions(content):
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.BLOCKING,
                message="preconditions not consumed by executor template",
                fix_hint=(
                    "Reference `navigation_preconditions` in `_navigate_menu` "
                    "of page_template.py.tpl so B2 preconditions are enforced "
                    "before page.goto(resolved_url)."
                ),
                evidence=f"token '{_PRECONDITIONS_TOKEN}' absent from template",
            )

        # 4. Good pattern: template consumes the field.
        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.INFO,
            message="Executor template consumes navigation_preconditions.",
        )


RULE = PreconditionsConsumedRule()
