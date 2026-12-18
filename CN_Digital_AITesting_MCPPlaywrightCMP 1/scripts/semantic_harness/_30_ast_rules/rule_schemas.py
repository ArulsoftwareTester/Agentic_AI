"""Business rule schema (Layer 0) — spec §6.

Defines the canonical `BusinessRule` data model extracted from source code (AST)
and documentation (Layer 0.5). Every downstream stage (URR, supervision gate,
coverage calculator, case generator) consumes this schema.

Schema fields (spec §6.1 + §13.18.6 applicable_roles + §13.20.5 doc_excerpt):
    id              : Stable rule identifier (e.g. "R-001")
    source          : "ast" | "doc"  (Layer 0 vs Layer 0.5)
    source_file     : File path where rule was extracted from
    source_section  : Section heading (doc rules) or handler name (AST rules)
    source_line     : 1-based line number in source_file (0 if unknown)
    condition       : Boolean expression that triggers the rule
    action          : What happens when condition is true (return / setState / API call)
    type            : One of RuleType enum
    severity        : One of RuleSeverity enum
    dependencies    : List of inputs/state the rule reads (e.g. ["email", "user.role"])
    precondition    : State required before rule can fire (e.g. "form_loaded")
    postcondition   : State after rule fires (e.g. "error_displayed")
    coverage        : {triggered_by, verified_by} — hints for case generator
    applicable_roles: Roles for which this rule applies (empty = all roles) — §13.18.6
    doc_excerpt     : Short quote from doc source (doc rules only) — §13.20.5
    extraction_method: "structured" | "llm" — used by Stage 3 sampling — §13.20.3a
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class RuleType(str, Enum):
    """Five rule types per spec §6.2.

    Inherits `str` so JSON serialization produces the string value
    (e.g. "validation") rather than `RuleType.validation`.
    """
    VALIDATION = "validation"           # if checks input validity, no DB/API dep
    BUSINESS_LOGIC = "business_logic"   # if depends on external data (DB/API)
    STATE_TRANSITION = "state_transition"  # if changes UI state (disabled/visible)
    API_GUARD = "api_guard"             # pre-API permission/param check
    DATA_DISPLAY = "data_display"       # if decides display format


class RuleSeverity(str, Enum):
    """Three severity levels per spec §6.3.

    critical: crash / data loss / security hole
    major   : breaks functionality, recoverable
    minor   : UX only, not core function
    """
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


@dataclass
class RuleCoverage:
    """Coverage hints attached to a BusinessRule (spec §6.1, §6.4).

    A rule is *covered* by a case iff the case BOTH:
      - triggers the rule (executes an action that makes `condition` true)
      - verifies the rule's effect (checks `action`'s result)

    `triggered_by` / `verified_by` are human-readable hints that the
    case generator uses to construct matching trigger + verify steps.
    """
    triggered_by: str = ""   # e.g. "fill empty value into Email field"
    verified_by: str = ""    # e.g. "check error message 'Email required'"

    def to_dict(self) -> Dict[str, str]:
        return {"triggered_by": self.triggered_by, "verified_by": self.verified_by}

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "RuleCoverage":
        if not data:
            return cls()
        return cls(
            triggered_by=str(data.get("triggered_by", "")),
            verified_by=str(data.get("verified_by", "")),
        )


# Valid type/severity lookup tables (used by validate())
_VALID_TYPES = {t.value for t in RuleType}
_VALID_SEVERITIES = {s.value for s in RuleSeverity}


@dataclass
class BusinessRule:
    """Canonical business rule extracted from source/doc (spec §6.1).

    Use `validate()` to check required fields + enum values before
    serialization. Use `to_dict()` / `from_dict()` for JSON I/O.
    """
    id: str = ""
    source: str = "ast"                                  # "ast" | "doc"
    source_file: str = ""
    source_section: str = ""                             # heading or handler name
    source_line: int = 0                                 # 1-based, 0 if unknown
    condition: str = ""
    action: str = ""
    type: str = ""                                       # RuleType value
    severity: str = ""                                   # RuleSeverity value
    dependencies: List[str] = field(default_factory=list)
    precondition: str = ""
    postcondition: str = ""
    coverage: RuleCoverage = field(default_factory=RuleCoverage)
    applicable_roles: List[str] = field(default_factory=list)   # §13.18.6
    doc_excerpt: str = ""                                        # §13.20.5
    extraction_method: str = "structured"                        # §13.20.3a

    # ── Validation ────────────────────────────────────────────────────────────

    def validate(self) -> None:
        """Raise ValueError if required fields are missing or invalid.

        Required: id, source_file, condition, action, type, severity
        Valid type: one of RuleType values
        Valid severity: one of RuleSeverity values
        Valid source: "ast" or "doc"
        Valid extraction_method: "structured" or "llm"
        """
        missing = [
            name for name in ("id", "source_file", "condition", "action", "type", "severity")
            if not getattr(self, name)
        ]
        if missing:
            raise ValueError(f"BusinessRule missing required field(s): {missing}")

        if self.type not in _VALID_TYPES:
            raise ValueError(
                f"BusinessRule {self.id!r} has invalid type {self.type!r}; "
                f"valid types: {sorted(_VALID_TYPES)}"
            )

        if self.severity not in _VALID_SEVERITIES:
            raise ValueError(
                f"BusinessRule {self.id!r} has invalid severity {self.severity!r}; "
                f"valid severities: {sorted(_VALID_SEVERITIES)}"
            )

        if self.source not in ("ast", "doc"):
            raise ValueError(
                f"BusinessRule {self.id!r} has invalid source {self.source!r}; "
                f"must be 'ast' or 'doc'"
            )

        if self.extraction_method not in ("structured", "llm"):
            raise ValueError(
                f"BusinessRule {self.id!r} has invalid extraction_method "
                f"{self.extraction_method!r}; must be 'structured' or 'llm'"
            )

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-compatible dict (spec §6.1 schema)."""
        return {
            "id": self.id,
            "source": self.source,
            "source_file": self.source_file,
            "source_section": self.source_section,
            "source_line": self.source_line,
            "condition": self.condition,
            "action": self.action,
            "type": self.type,
            "severity": self.severity,
            "dependencies": list(self.dependencies),
            "precondition": self.precondition,
            "postcondition": self.postcondition,
            "coverage": self.coverage.to_dict(),
            "applicable_roles": list(self.applicable_roles),
            "doc_excerpt": self.doc_excerpt,
            "extraction_method": self.extraction_method,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BusinessRule":
        """Deserialize from a dict (spec §6.1 schema).

        Tolerant: missing optional fields default to empty/0/[].
        Does NOT call validate() — caller may want to inspect partial rules.
        """
        return cls(
            id=str(data.get("id", "")),
            source=str(data.get("source", "ast")),
            source_file=str(data.get("source_file", "")),
            source_section=str(data.get("source_section", "")),
            source_line=int(data.get("source_line", 0) or 0),
            condition=str(data.get("condition", "")),
            action=str(data.get("action", "")),
            type=str(data.get("type", "")),
            severity=str(data.get("severity", "")),
            dependencies=list(data.get("dependencies", []) or []),
            precondition=str(data.get("precondition", "")),
            postcondition=str(data.get("postcondition", "")),
            coverage=RuleCoverage.from_dict(data.get("coverage")),
            applicable_roles=list(data.get("applicable_roles", []) or []),
            doc_excerpt=str(data.get("doc_excerpt", "")),
            extraction_method=str(data.get("extraction_method", "structured")),
        )
