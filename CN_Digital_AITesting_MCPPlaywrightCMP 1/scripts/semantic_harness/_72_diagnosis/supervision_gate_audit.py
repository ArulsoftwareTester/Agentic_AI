"""Supervision Gate Audit — auto-triggered after Stage 5 supervision_gate.

Skill: supervision-gate-audit (auto-executed by run_pipeline, no manual
invocation needed).

The supervision gate silently rejects non-compliant cases. When a check is
over-strict (implementation stricter than its intent), valid cases are
dropped with no signal — DealForce 9/3: Check 7 (_is_ascii) rejected 97
cases (44%) merely for quoting real UI labels containing '→' / '⟳'.

Audit question (same as the manual skill): would a human reviewer reject
the cases the gate rejected? Signals of an over-strict gate:
  - a single check rejecting a large share of pre-gate cases
    (default threshold: > 25%)
  - a single check rejecting a large absolute number of cases
    (default threshold: >= 30 cases)

Output artifact: supervision_gate_audit.json in the harness output dir.
"""
import json
from pathlib import Path
from typing import Dict, List, Optional

from loguru import logger

# Over-strict detection thresholds.
REJECT_RATE_THRESHOLD = 0.25   # check rejects > 25% of pre-gate cases
REJECT_ABS_THRESHOLD = 30      # or >= 30 cases rejected by one check
MAX_SAMPLES = 10               # sample entries kept in the report


def audit_supervision_gate(
    output_dir: Path,
    pre_gate_count: int,
    report_dict: Optional[Dict[str, object]],
    rejected_cases: Optional[List[Dict[str, object]]] = None,
    project: str = "",
) -> Optional[Dict[str, object]]:
    """Audit a supervision gate run for over-strict checks.

    Args:
      output_dir: harness output dir (writes supervision_gate_audit.json).
      pre_gate_count: number of cases that entered the gate.
      report_dict: supervision gate report as dict (checks with
        passed/severity/failed_cases). None → audit skipped gracefully.
      rejected_cases: the rejected case dicts (case_name used for loss
        attribution). Optional.

    Auto-invoked by run_pipeline right after supervision_report.json is
    written. Never raises — the audit must not break the pipeline.
    """
    if not isinstance(report_dict, dict):
        return None

    checks = report_dict.get("checks") or []
    rejected_count = len(rejected_cases or [])

    # Per-check rejection stats (reject-severity failed checks only).
    check_stats: List[Dict[str, object]] = []
    suspects: List[Dict[str, object]] = []
    for chk in checks:
        if not isinstance(chk, dict) or chk.get("passed"):
            continue
        if chk.get("severity") != "reject":
            continue
        failed_entries: List[str] = list(chk.get("failed_cases") or [])
        n_rejected = len(failed_entries)
        rate = (n_rejected / pre_gate_count) if pre_gate_count else 0.0
        over_strict = (
            pre_gate_count > 0
            and (rate > REJECT_RATE_THRESHOLD or n_rejected >= REJECT_ABS_THRESHOLD)
        )
        stat = {
            "check": chk.get("check_name") or chk.get("name") or "<unnamed>",
            "rejected": n_rejected,
            "reject_rate": round(rate, 4),
            "potential_over_strict": over_strict,
            "sample_failed": failed_entries[:MAX_SAMPLES],
        }
        check_stats.append(stat)
        if over_strict:
            suspects.append(stat)

    total_loss_rate = (
        rejected_count / pre_gate_count if pre_gate_count else 0.0
    )
    report: Dict[str, object] = {
        "project": project,
        "pre_gate_count": pre_gate_count,
        "rejected_count": rejected_count,
        "total_loss_rate": round(total_loss_rate, 4),
        "checks": check_stats,
        "suspect_checks": [s["check"] for s in suspects],
        "audit_verdict": (
            "over_strict_suspected"
            if suspects
            else "normal"
        ),
        "note": (
            "A check flagged potential_over_strict rejects a suspiciously "
            "large share of cases. Manually review whether the check "
            "implementation is stricter than its intent (skill: "
            "supervision-gate-audit) BEFORE accepting the loss."
        ),
    }

    try:
        report_path = Path(output_dir) / "supervision_gate_audit.json"
        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8",
        )
    except OSError as exc:
        logger.warning(
            "[SupervisionGateAudit] failed to write report: %s", exc,
        )

    if suspects:
        logger.warning(
            "[SupervisionGateAudit] OVER-STRICT GATE SUSPECTED — %s "
            "rejects %d/%d cases (%.0f%%). Review before accepting the "
            "loss: see supervision_gate_audit.json",
            report["suspect_checks"],
            rejected_count, pre_gate_count, total_loss_rate * 100,
        )
    else:
        logger.info(
            "[SupervisionGateAudit] gate looks normal — %d/%d rejected "
            "(%.0f%%), no check exceeds thresholds",
            rejected_count, pre_gate_count, total_loss_rate * 100,
        )
    return report
