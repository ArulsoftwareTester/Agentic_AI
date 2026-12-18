"""Gap reporter — Phase 4D.

Reports template gaps to the CapabilityGapEntity table when the mock runner
or script builder detects an unsupported action.

Gap types:
  - TemplateUnsupported: action not supported by any registered builder
  - ElementNotFound: element not found in element_registry (label mismatch)
  - FieldTypeMismatch: fill on non-form-field element

Closed-loop with template_auto_extender (4H):
  1. dry run detects gap → gap_reporter writes to CapabilityGap table
  2. template_auto_extender reads source handler for the missing action
  3. If pattern matched → auto-generate block → re-run dry run → gap closed
  4. If pattern NOT matched → leave in CapabilityGap table for MANUAL intervention

Note: This module only writes gap records to the DB table. The actual
template extension is handled by template_auto_extender.py (4H).
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Gap Types ──────────────────────────────────────────────────────────────

GAP_TYPE_TEMPLATE_UNSUPPORTED = "TemplateUnsupported"
GAP_TYPE_ELEMENT_NOT_FOUND = "ElementNotFound"
GAP_TYPE_FIELD_TYPE_MISMATCH = "FieldTypeMismatch"

# Root cause codes
ROOT_CAUSE_TEMPLATE_GAP = "TEMPLATE_GAP"
ROOT_CAUSE_MISSING_ELEMENT = "MISSING_ELEMENT"
ROOT_CAUSE_TYPE_MISMATCH = "TYPE_MISMATCH"


@dataclass
class GapRecord:
    """A single gap record for the CapabilityGap table."""
    project: str
    gap_type: str                          # TemplateUnsupported | ElementNotFound | FieldTypeMismatch
    error_pattern: str                     # human-readable error description
    root_cause_code: str                   # TEMPLATE_GAP | MISSING_ELEMENT | TYPE_MISMATCH
    suggested_fix: str                     # what the developer should do
    case_name: str = ""                    # which case triggered the gap
    missing_action: str = ""               # for TemplateUnsupported: the action name
    template_name: str = ""                # for TemplateUnsupported: the template file
    element_label: str = ""                # for ElementNotFound: the missing label
    context: str = ""                      # MCP context (page/form/table/modal)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Gap Reporters ───────────────────────────────────────────────────────────

def report_template_gap(
    project: str,
    case_name: str,
    missing_action: str,
    template_name: str,
    context: str = "",
) -> GapRecord:
    """Report a template gap (unsupported action).

    Args:
        project: Project name (e.g., "testing_coworker").
        case_name: Name of the case that triggered the gap.
        missing_action: The action not supported by the template (e.g., "sort_desc").
        template_name: The template file name (e.g., "page_template.py.tpl").
        context: MCP context (page/form/table/modal).

    Returns:
        GapRecord for the template gap.
    """
    record = GapRecord(
        project=project,
        gap_type=GAP_TYPE_TEMPLATE_UNSUPPORTED,
        error_pattern=f"template '{template_name}' missing handler for action '{missing_action}'",
        root_cause_code=ROOT_CAUSE_TEMPLATE_GAP,
        suggested_fix=f"MANUALLY add '{missing_action}' handler to {template_name} "
                      f"(or run template_auto_extender to auto-generate from source)",
        case_name=case_name,
        missing_action=missing_action,
        template_name=template_name,
        context=context,
    )
    logger.warning(
        "[GapReporter] Template gap: project=%s, case=%s, action=%s, template=%s",
        project, case_name, missing_action, template_name,
    )
    return record


def report_element_not_found(
    project: str,
    case_name: str,
    element_label: str,
    page: str = "",
) -> GapRecord:
    """Report an element not found gap (label mismatch).

    Args:
        project: Project name.
        case_name: Name of the case that triggered the gap.
        element_label: The label that was not found in element_registry.
        page: The page where the element was expected.

    Returns:
        GapRecord for the missing element.
    """
    record = GapRecord(
        project=project,
        gap_type=GAP_TYPE_ELEMENT_NOT_FOUND,
        error_pattern=f"element with label '{element_label}' not found on page '{page}'",
        root_cause_code=ROOT_CAUSE_MISSING_ELEMENT,
        suggested_fix=f"check label spelling or add element '{element_label}' to element_registry "
                      f"(or update static_probe to extract this element)",
        case_name=case_name,
        element_label=element_label,
        context=page,
    )
    logger.warning(
        "[GapReporter] Element not found: project=%s, case=%s, label=%s, page=%s",
        project, case_name, element_label, page,
    )
    return record


def report_field_type_mismatch(
    project: str,
    case_name: str,
    element_label: str,
    expected_type: str,
    actual_type: str,
) -> GapRecord:
    """Report a field type mismatch gap.

    Args:
        project: Project name.
        case_name: Name of the case that triggered the gap.
        element_label: The label of the mismatched element.
        expected_type: The expected element type (e.g., "form_field").
        actual_type: The actual element type (e.g., "button").

    Returns:
        GapRecord for the type mismatch.
    """
    record = GapRecord(
        project=project,
        gap_type=GAP_TYPE_FIELD_TYPE_MISMATCH,
        error_pattern=f"element '{element_label}' is {actual_type}, expected {expected_type}",
        root_cause_code=ROOT_CAUSE_TYPE_MISMATCH,
        suggested_fix=f"update case step to use correct action for {actual_type} element, "
                      f"or update element_registry if the type is wrong",
        case_name=case_name,
        element_label=element_label,
    )
    logger.warning(
        "[GapReporter] Field type mismatch: project=%s, case=%s, label=%s, "
        "expected=%s, actual=%s",
        project, case_name, element_label, expected_type, actual_type,
    )
    return record


# ── Gap Aggregator ──────────────────────────────────────────────────────────

def aggregate_gaps(
    mock_run_results: List[Dict[str, Any]],
    project: str,
) -> List[GapRecord]:
    """Aggregate gaps from mock run results.

    Converts mock run failures into GapRecords:
      - "fill target 'X' not in element_registry" → ElementNotFound
      - "fill target 'X' is button, not a form field" → FieldTypeMismatch
      - "click target 'X' not in element_registry" → ElementNotFound
      - "sort target column 'X' not in element_registry" → ElementNotFound

    Args:
        mock_run_results: List of MockRunResult.to_dict() outputs.
        project: Project name.

    Returns:
        List of GapRecord for all detected gaps.
    """
    gaps: List[GapRecord] = []

    for result in mock_run_results:
        if result.get("passed", True):
            continue

        case_name = result.get("case_name", "")
        root_cause = result.get("root_cause", "")

        # Parse root cause to determine gap type
        if "not in element_registry" in root_cause:
            # Extract label from "fill target 'X' not in element_registry"
            import re
            match = re.search(r"'([^']*)'", root_cause)
            label = match.group(1) if match else ""
            gaps.append(report_element_not_found(
                project=project,
                case_name=case_name,
                element_label=label,
            ))
        elif "is" in root_cause and ", not a" in root_cause:
            # Extract from "fill target 'X' is button, not a form field"
            import re
            match = re.search(r"'([^']*)'", root_cause)
            label = match.group(1) if match else ""
            type_match = re.search(r"is (\w+), not a (\w+)", root_cause)
            if type_match:
                actual_type = type_match.group(1)
                expected_type = type_match.group(2)
                gaps.append(report_field_type_mismatch(
                    project=project,
                    case_name=case_name,
                    element_label=label,
                    expected_type=expected_type,
                    actual_type=actual_type,
                ))
        else:
            # Unknown failure — log but don't create a gap record
            logger.debug(
                "[GapReporter] Unrecognized root cause: %r — no gap record created",
                root_cause,
            )

    return gaps


def save_gaps_to_json(
    gaps: List[GapRecord],
    output_path: Any,
) -> None:
    """Save gap records to a JSON file.

    Args:
        gaps: List of GapRecord objects.
        output_path: Path object to write to.
    """
    from pathlib import Path
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "generated_at": datetime.now().isoformat(),
        "gap_count": len(gaps),
        "gaps": [g.to_dict() for g in gaps],
    }
    output_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Gap report saved to %s (%d gaps)", output_path, len(gaps))
