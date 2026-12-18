"""Guard the order of ENTITY_PREFIX_TO_DOMAIN list.

ENTITY_PREFIX_TO_DOMAIN is a List[Tuple[str, str]] (NOT a dict) used by
``map_class_to_domain`` with first-match-wins ``startswith`` semantics.
Order is load-bearing: compound prefixes (TestCaseVariable, TestCaseDependency)
MUST appear before the generic "TestCase" prefix, otherwise
``TestCaseVariableEntity`` would match "TestCase" first and route to domain A
(TestCase Lifecycle) instead of domain F (Variable).

If a developer adds/removes/reorders entries, this test will fail and force
them to update ``EXPECTED_ORDER`` below. This prevents silent priority changes
that could break business-domain routing in the semantic harness.

Wave 3 Task 11.1 (arch-debt-paydown-from-phase4-audit).
"""
from __future__ import annotations

import pytest

from semantic_harness._10_source_probe.business_flow_probe import (
    ENTITY_PREFIX_TO_DOMAIN,
    map_class_to_domain,
)


# ── Expected order (mirror of source as of Wave 3 Task 11) ──────────────────
# Format: (prefix, domain_id)
# If you intentionally change the order in business_flow_probe.py, update this
# list to match. The test exists to catch *unintentional* reordering.
EXPECTED_ORDER: list[tuple[str, str]] = [
    ("TestCaseVariable", "F"),
    ("TestCaseDependency", "G"),
    ("Variable", "F"),
    ("Dependency", "G"),
    ("BreakingChange", "J"),
    ("CapabilityGap", "K"),
    ("CapabilityLearned", "K"),
    ("Terminology", "D"),
    ("TermKnowledge", "D"),
    ("Intent", "E"),
    ("TestCase", "A"),
    ("Suit", "B"),
    ("BatchRun", "C"),
    ("RunPass", "C"),
    ("RunHistory", "C"),
    ("Environment", "H"),
    ("Site", "H"),
    ("ServiceAccount", "H"),
    ("Account", "H"),
    ("Prd", "I"),
]


# ── Order-unchanged guard ───────────────────────────────────────────────────

def test_entity_prefix_order_unchanged():
    """Entity prefix matching order must not change silently.

    ENTITY_PREFIX_TO_DOMAIN uses first-match-wins startswith semantics. Any
    reordering can silently change which domain a class maps to. If you
    intentionally reorder, update EXPECTED_ORDER above.
    """
    actual = list(ENTITY_PREFIX_TO_DOMAIN)
    assert actual == EXPECTED_ORDER, (
        f"ENTITY_PREFIX_TO_DOMAIN order changed!\n"
        f"Expected: {EXPECTED_ORDER}\n"
        f"Actual:   {actual}\n"
        f"If you intentionally changed the order, update EXPECTED_ORDER "
        f"in test_entity_prefix_rule_order.py."
    )


def test_entity_prefix_count_unchanged():
    """The number of prefix entries must not change silently."""
    expected_count = len(EXPECTED_ORDER)
    actual_count = len(ENTITY_PREFIX_TO_DOMAIN)
    assert actual_count == expected_count, (
        f"ENTITY_PREFIX_TO_DOMAIN entry count changed: "
        f"expected {expected_count}, got {actual_count}. "
        f"Update EXPECTED_ORDER if this is intentional."
    )


# ── Critical priority guards (compound-before-generic) ──────────────────────
# These are the load-bearing ordering constraints. Even if someone updates
# EXPECTED_ORDER to match a new list, these tests independently verify the
# semantic contract that makes the order matter.

def test_testcase_variable_before_testcase():
    """TestCaseVariable MUST come before TestCase in the list.

    Without this ordering, ``TestCaseVariableEntity.startswith("TestCase")``
    would be True and the class would route to domain A (TestCase Lifecycle)
    instead of domain F (Variable).
    """
    prefixes = [p for p, _ in ENTITY_PREFIX_TO_DOMAIN]
    tcv_idx = prefixes.index("TestCaseVariable")
    tc_idx = prefixes.index("TestCase")
    assert tcv_idx < tc_idx, (
        f"TestCaseVariable (index {tcv_idx}) must come before TestCase "
        f"(index {tc_idx}) — otherwise TestCaseVariableEntity is misrouted "
        f"to domain A instead of F."
    )


def test_testcase_dependency_before_testcase():
    """TestCaseDependency MUST come before TestCase in the list.

    Without this ordering, ``TestCaseDependencyEntity.startswith("TestCase")``
    would be True and route to domain A instead of domain G (Dependency).
    """
    prefixes = [p for p, _ in ENTITY_PREFIX_TO_DOMAIN]
    tcd_idx = prefixes.index("TestCaseDependency")
    tc_idx = prefixes.index("TestCase")
    assert tcd_idx < tc_idx, (
        f"TestCaseDependency (index {tcd_idx}) must come before TestCase "
        f"(index {tc_idx}) — otherwise TestCaseDependencyEntity is misrouted "
        f"to domain A instead of G."
    )


# ── First-match-wins behavior guards ────────────────────────────────────────
# These verify the actual routing semantics, not just list structure. They
# will catch regressions even if someone restructures ENTITY_PREFIX_TO_DOMAIN
# into a different data structure (e.g. dict with custom matcher).

@pytest.mark.parametrize("class_name,expected_domain", [
    # Compound prefixes must win over generic TestCase
    ("TestCaseVariableEntity", "F"),
    ("TestCaseVariableBLL", "F"),
    ("TestCaseDependencyEntity", "G"),
    ("TestCaseDependencyBLL", "G"),
    # Generic TestCase prefix
    ("TestCaseEntity", "A"),
    ("TestCaseBLL", "A"),
    ("TestCaseRunHistoryEntity", "A"),
    # Other compound/generic pairs
    ("CapabilityGapEntity", "K"),
    ("CapabilityLearnedEntity", "K"),
    ("TermKnowledgeEntity", "D"),
    ("TerminologyEntity", "D"),
    ("ServiceAccountEntity", "H"),
    ("AccountEntity", "H"),
    # Suit matches Suite (KNOT-D-A: "Suit" before "Suite" would be wrong, but
    # "Suit" is intentionally the prefix to match Suite/SuitTestCaseMap)
    ("SuiteEntity", "B"),
    ("SuitTestCaseMapEntity", "B"),
])
def test_first_match_wins_routing(class_name, expected_domain):
    """Verify that first-match-wins startswith routing produces correct domain.

    This is the behavioral expression of the ordering constraint: compound
    prefixes must be matched before generic ones.
    """
    actual = map_class_to_domain(class_name)
    assert actual == expected_domain, (
        f"{class_name} routed to domain '{actual}', expected '{expected_domain}'. "
        f"This likely means ENTITY_PREFIX_TO_DOMAIN ordering is wrong — "
        f"a generic prefix is shadowing a compound one."
    )


def test_unmapped_class_returns_empty():
    """Classes matching no prefix must return empty string (not crash)."""
    assert map_class_to_domain("SomeRandomClass") == ""
    assert map_class_to_domain("") == ""
