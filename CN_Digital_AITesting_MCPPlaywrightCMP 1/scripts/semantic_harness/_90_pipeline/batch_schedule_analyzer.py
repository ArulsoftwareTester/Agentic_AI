"""Batch Run Scheduling Analyzer — analyzes scheduling patterns from RunHistory data.

Spec: harness-static-precheck-and-platform-polish/spec.md §2.2

Provides 4 analysis dimensions:
  1. Concurrency utilization (slots used vs available over time)
  2. Login mutex contention (wait time per role)
  3. Failure clustering (by role/module/time/category)
  4. Retry efficiency (retry count → success/failure distribution)

Usage:
  python batch_schedule_analyzer.py --suite-id <SuiteId> [--project-id <ProjectId>]
  python batch_schedule_analyzer.py --batch-id <RunHistoryId range start>

Output:
  Prints a structured report to stdout and optionally saves JSON to --output.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pyodbc

# ── Connection string ──────────────────────────────────────────────────────

_DEFAULT_CONN_STR = (
    "Driver={ODBC Driver 18 for SQL Server};"
    "Server=tcp:centificaitestingazuresqlserver.database.chinacloudapi.cn,1433;"
    "Database=AIMCPPlaywrightV2_prod;"
    "UID=centific;PWD=1qaz@WSX123456;"
    "Encrypt=yes;TrustServerCertificate=yes;Connection Timeout=30;"
)

# ── Data classes ───────────────────────────────────────────────────────────


@dataclass
class RunRecord:
    """A single RunHistory row relevant for scheduling analysis."""

    id: int
    test_case_id: int
    test_case_name: str
    suite_id: int
    project_id: int
    run_status: int  # 1=NoStart, 2=Running, 3=Finished
    run_result: int  # 0=Pending, 1=Pass, 2=Fail, 3=Cancelled, 4=Blocked
    priority: int
    module: str
    role_id: Optional[int]
    failure_category: Optional[str]
    start_run_time: Optional[datetime]
    end_run_time: Optional[datetime]
    base_create_time: datetime
    run_guid: Optional[str]


@dataclass
class ConcurrencyBucket:
    """Concurrency utilization in a time window."""

    window_start: datetime
    window_end: datetime
    running_count: int
    finished_in_window: int
    started_in_window: int


@dataclass
class LoginMutexStats:
    """Login mutex contention per role."""

    role_id: Optional[int]
    total_cases: int
    total_wait_seconds: float
    max_wait_seconds: float
    avg_wait_seconds: float


@dataclass
class FailureCluster:
    """Failure clustering by dimension."""

    dimension: str  # "role", "module", "category", "hour"
    value: str
    total: int
    failures: int
    pass_count: int
    fail_rate: float


@dataclass
class RetryStats:
    """Retry efficiency per TestCaseId."""

    test_case_id: int
    attempt_count: int
    final_result: str  # "Pass", "Fail", "Blocked"
    category_sequence: List[str]


@dataclass
class AnalysisReport:
    """Complete scheduling analysis report."""

    suite_id: Optional[int]
    project_id: Optional[int]
    total_cases: int
    concurrency_utilization: List[Dict[str, Any]] = field(default_factory=list)
    login_mutex_contention: List[Dict[str, Any]] = field(default_factory=list)
    failure_clustering: List[Dict[str, Any]] = field(default_factory=list)
    retry_efficiency: List[Dict[str, Any]] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)


# ── DB query ───────────────────────────────────────────────────────────────


def fetch_run_records(
    conn_str: str,
    suite_id: Optional[int] = None,
    project_id: Optional[int] = None,
    batch_start_id: Optional[int] = None,
    hours_back: int = 24,
) -> List[RunRecord]:
    """Fetch RunHistory records matching the filter criteria."""
    query = """
        SELECT
            rh.Id, rh.TestCaseId, ISNULL(tc.TestName, '') AS TestName,
            rh.SuiteId, rh.ProjectId,
            rh.RunStatus, rh.RunResult, ISNULL(rh.Priority, 0) AS Priority,
            ISNULL(rh.Module, '') AS Module, rh.RoleId,
            rh.FailureCategory, rh.StartRunTime, rh.EndRunTime,
            rh.BaseCreateTime, rh.RunGuid
        FROM TestCaseRunHistoryEntity rh
        LEFT JOIN TestCaseEntity tc ON tc.Id = rh.TestCaseId AND tc.BaseIsDelete = 0
        WHERE rh.BaseIsDelete = 0
    """
    params: List[Any] = []
    if suite_id:
        query += " AND rh.SuiteId = ?"
        params.append(suite_id)
    if project_id:
        query += " AND rh.ProjectId = ?"
        params.append(project_id)
    if batch_start_id:
        query += " AND rh.Id >= ?"
        params.append(batch_start_id)
    else:
        cutoff = datetime.now() - timedelta(hours=hours_back)
        query += " AND rh.BaseCreateTime >= ?"
        params.append(cutoff)
    query += " ORDER BY rh.BaseCreateTime"

    records: List[RunRecord] = []
    with pyodbc.connect(conn_str) as conn:
        cursor = conn.execute(query, params)
        for row in cursor:
            records.append(
                RunRecord(
                    id=row.Id,
                    test_case_id=row.TestCaseId,
                    test_case_name=row.TestName,
                    suite_id=row.SuiteId,
                    project_id=row.ProjectId,
                    run_status=row.RunStatus,
                    run_result=row.RunResult,
                    priority=row.Priority,
                    module=row.Module or "",
                    role_id=row.RoleId,
                    failure_category=row.FailureCategory,
                    start_run_time=row.StartRunTime,
                    end_run_time=row.EndRunTime,
                    base_create_time=row.BaseCreateTime,
                    run_guid=row.RunGuid,
                )
            )
    return records


# ── Analysis 1: Concurrency Utilization ────────────────────────────────────


def analyze_concurrency(
    records: List[RunRecord], window_minutes: int = 5
) -> List[Dict[str, Any]]:
    """Analyze concurrency utilization over time (slots used vs available).

    Groups records into time windows and counts how many cases were running
    simultaneously. Identifies under-utilization (0 running) and saturation
    (3+ running, assuming max 3 concurrent slots per project).
    """
    if not records:
        return []

    min_time = min(r.base_create_time for r in records)
    max_time = max(
        (r.end_run_time or r.start_run_time or r.base_create_time) for r in records
    )
    window = timedelta(minutes=window_minutes)
    buckets: List[Dict[str, Any]] = []

    current = min_time
    while current < max_time:
        window_end = current + window
        running_in_window = 0
        started_in_window = 0
        finished_in_window = 0

        for r in records:
            start = r.start_run_time or r.base_create_time
            end = r.end_run_time
            if start and end:
                # Running during this window?
                if start < window_end and end > current:
                    running_in_window += 1
            if start and current <= start < window_end:
                started_in_window += 1
            if end and current <= end < window_end:
                finished_in_window += 1

        buckets.append(
            {
                "window_start": current.isoformat(),
                "window_end": window_end.isoformat(),
                "running_count": running_in_window,
                "started_in_window": started_in_window,
                "finished_in_window": finished_in_window,
                "utilization": "idle"
                if running_in_window == 0
                else "saturated"
                if running_in_window >= 3
                else "active",
            }
        )
        current = window_end

    return buckets


# ── Analysis 2: Login Mutex Contention ─────────────────────────────────────


def analyze_login_mutex(records: List[RunRecord]) -> List[Dict[str, Any]]:
    """Analyze login mutex contention per role.

    Measures the gap between BaseCreateTime (enqueue) and StartRunTime (actual
    start) to estimate how long cases waited for a login slot.
    """
    by_role: Dict[Optional[int], List[RunRecord]] = defaultdict(list)
    for r in records:
        by_role[r.role_id].append(r)

    results: List[Dict[str, Any]] = []
    for role_id, group in by_role.items():
        wait_times: List[float] = []
        for r in group:
            if r.start_run_time and r.base_create_time:
                wait = (r.start_run_time - r.base_create_time).total_seconds()
                if wait >= 0:
                    wait_times.append(wait)

        if not wait_times:
            continue

        results.append(
            {
                "role_id": role_id,
                "role_label": f"Role {role_id}" if role_id else "No Role",
                "total_cases": len(group),
                "cases_with_timing": len(wait_times),
                "total_wait_seconds": round(sum(wait_times), 1),
                "max_wait_seconds": round(max(wait_times), 1),
                "avg_wait_seconds": round(sum(wait_times) / len(wait_times), 1),
                "median_wait_seconds": round(
                    sorted(wait_times)[len(wait_times) // 2], 1
                ),
            }
        )

    return sorted(results, key=lambda x: x["total_wait_seconds"], reverse=True)


# ── Analysis 3: Failure Clustering ─────────────────────────────────────────


def analyze_failure_clustering(records: List[RunRecord]) -> List[Dict[str, Any]]:
    """Analyze failure clustering by role, module, category, and time-of-day.

    Identifies dimensions where failures concentrate disproportionately
    compared to the overall pass rate.
    """
    finished = [r for r in records if r.run_result in (1, 2, 4)]  # Pass, Fail, Blocked
    if not finished:
        return []

    overall_total = len(finished)
    overall_fail = sum(1 for r in finished if r.run_result in (2, 4))
    overall_fail_rate = overall_fail / overall_total if overall_total > 0 else 0

    clusters: List[Dict[str, Any]] = []

    # Cluster by RoleId
    by_role: Dict[str, List[RunRecord]] = defaultdict(list)
    for r in finished:
        label = f"Role {r.role_id}" if r.role_id else "No Role"
        by_role[label].append(r)
    for label, group in by_role.items():
        fails = sum(1 for r in group if r.run_result in (2, 4))
        passes = sum(1 for r in group if r.run_result == 1)
        clusters.append(
            {
                "dimension": "role",
                "value": label,
                "total": len(group),
                "failures": fails,
                "passes": passes,
                "fail_rate": round(fails / len(group), 3) if group else 0,
                "vs_overall": round(
                    (fails / len(group) - overall_fail_rate) * 100, 1
                )
                if group
                else 0,
            }
        )

    # Cluster by Module
    by_module: Dict[str, List[RunRecord]] = defaultdict(list)
    for r in finished:
        by_module[r.module or "(none)"].append(r)
    for label, group in by_module.items():
        fails = sum(1 for r in group if r.run_result in (2, 4))
        passes = sum(1 for r in group if r.run_result == 1)
        clusters.append(
            {
                "dimension": "module",
                "value": label,
                "total": len(group),
                "failures": fails,
                "passes": passes,
                "fail_rate": round(fails / len(group), 3) if group else 0,
                "vs_overall": round(
                    (fails / len(group) - overall_fail_rate) * 100, 1
                )
                if group
                else 0,
            }
        )

    # Cluster by FailureCategory
    by_cat: Dict[str, List[RunRecord]] = defaultdict(list)
    for r in finished:
        by_cat[r.failure_category or "(none)"].append(r)
    for label, group in by_cat.items():
        fails = sum(1 for r in group if r.run_result in (2, 4))
        passes = sum(1 for r in group if r.run_result == 1)
        clusters.append(
            {
                "dimension": "category",
                "value": label,
                "total": len(group),
                "failures": fails,
                "passes": passes,
                "fail_rate": round(fails / len(group), 3) if group else 0,
                "vs_overall": round(
                    (fails / len(group) - overall_fail_rate) * 100, 1
                )
                if group
                else 0,
            }
        )

    # Cluster by hour-of-day
    by_hour: Dict[str, List[RunRecord]] = defaultdict(list)
    for r in finished:
        if r.start_run_time:
            by_hour[f"{r.start_run_time.hour:02d}:00"].append(r)
    for label, group in by_hour.items():
        fails = sum(1 for r in group if r.run_result in (2, 4))
        passes = sum(1 for r in group if r.run_result == 1)
        clusters.append(
            {
                "dimension": "hour",
                "value": label,
                "total": len(group),
                "failures": fails,
                "passes": passes,
                "fail_rate": round(fails / len(group), 3) if group else 0,
                "vs_overall": round(
                    (fails / len(group) - overall_fail_rate) * 100, 1
                )
                if group
                else 0,
            }
        )

    # Sort: highest fail_rate deviation first
    return sorted(clusters, key=lambda x: x["vs_overall"], reverse=True)


# ── Analysis 4: Retry Efficiency ───────────────────────────────────────────


def analyze_retry_efficiency(records: List[RunRecord]) -> List[Dict[str, Any]]:
    """Analyze retry efficiency per TestCaseId.

    Groups records by TestCaseId to identify cases that were retried multiple
    times. Shows the sequence of FailureCategories and the final outcome.
    """
    by_case: Dict[int, List[RunRecord]] = defaultdict(list)
    for r in records:
        by_case[r.test_case_id].append(r)

    results: List[Dict[str, Any]] = []
    for tc_id, group in by_case.items():
        # Sort by BaseCreateTime to get chronological order
        sorted_group = sorted(group, key=lambda r: r.base_create_time)
        if len(sorted_group) <= 1:
            continue  # No retries

        # Get final result
        last = sorted_group[-1]
        final_result = {0: "Pending", 1: "Pass", 2: "Fail", 3: "Cancelled", 4: "Blocked"}.get(
            last.run_result, "Unknown"
        )

        # Collect failure categories for each attempt
        categories = [
            r.failure_category or "(none)"
            for r in sorted_group
            if r.run_result in (2, 4)
        ]

        results.append(
            {
                "test_case_id": tc_id,
                "test_case_name": last.test_case_name,
                "attempt_count": len(sorted_group),
                "final_result": final_result,
                "category_sequence": categories,
                "same_category_repeats": _count_same_category_repeats(categories),
            }
        )

    # Sort: most attempts first
    return sorted(results, key=lambda x: x["attempt_count"], reverse=True)


def _count_same_category_repeats(categories: List[str]) -> int:
    """Count how many times the same category appears consecutively (max run)."""
    if not categories:
        return 0
    max_run = 1
    current_run = 1
    for i in range(1, len(categories)):
        if categories[i] == categories[i - 1]:
            current_run += 1
            max_run = max(max_run, current_run)
        else:
            current_run = 1
    return max_run


# ── Report generation ──────────────────────────────────────────────────────


def generate_report(
    records: List[RunRecord],
    suite_id: Optional[int],
    project_id: Optional[int],
) -> AnalysisReport:
    """Generate the complete analysis report."""
    report = AnalysisReport(
        suite_id=suite_id,
        project_id=project_id,
        total_cases=len(records),
    )

    # 1. Concurrency utilization
    report.concurrency_utilization = analyze_concurrency(records)

    # 2. Login mutex contention
    report.login_mutex_contention = analyze_login_mutex(records)

    # 3. Failure clustering
    report.failure_clustering = analyze_failure_clustering(records)

    # 4. Retry efficiency
    report.retry_efficiency = analyze_retry_efficiency(records)

    # Summary
    finished = [r for r in records if r.run_result in (1, 2, 4)]
    passed = sum(1 for r in finished if r.run_result == 1)
    failed = sum(1 for r in finished if r.run_result in (2, 4))
    report.summary = {
        "total_records": len(records),
        "finished": len(finished),
        "passed": passed,
        "failed": failed,
        "pass_rate": round(passed / len(finished), 3) if finished else 0,
        "concurrency_windows": len(report.concurrency_utilization),
        "idle_windows": sum(
            1 for b in report.concurrency_utilization if b["utilization"] == "idle"
        ),
        "saturated_windows": sum(
            1 for b in report.concurrency_utilization if b["utilization"] == "saturated"
        ),
        "roles_with_contention": len(
            [r for r in report.login_mutex_contention if r["avg_wait_seconds"] > 60]
        ),
        "cases_retried": len(report.retry_efficiency),
        "cases_with_3plus_same_category": len(
            [r for r in report.retry_efficiency if r["same_category_repeats"] >= 3]
        ),
        "top_failure_category": _get_top_failure_category(records),
    }

    return report


def _get_top_failure_category(records: List[RunRecord]) -> Optional[str]:
    """Get the most common failure category."""
    cats = [
        r.failure_category
        for r in records
        if r.failure_category and r.run_result in (2, 4)
    ]
    if not cats:
        return None
    return Counter(cats).most_common(1)[0][0]


# ── CLI ────────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="Analyze batch run scheduling patterns from RunHistory data."
    )
    parser.add_argument("--suite-id", type=int, help="Filter by SuiteId")
    parser.add_argument("--project-id", type=int, help="Filter by ProjectId")
    parser.add_argument(
        "--batch-start-id", type=int, help="Filter by RunHistory.Id >= value"
    )
    parser.add_argument(
        "--hours-back", type=int, default=24, help="Look back N hours (default: 24)"
    )
    parser.add_argument(
        "--conn-str", default=_DEFAULT_CONN_STR, help="ODBC connection string"
    )
    parser.add_argument(
        "--output", type=str, help="Save JSON report to this file path"
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Print detailed tables"
    )
    args = parser.parse_args()

    print("=== Batch Schedule Analyzer ===")
    print(f"  SuiteId: {args.suite_id or '(all)'}")
    print(f"  ProjectId: {args.project_id or '(all)'}")
    print(f"  BatchStartId: {args.batch_start_id or '(none)'}")
    print(f"  HoursBack: {args.hours_back}")
    print()

    # Fetch records
    records = fetch_run_records(
        args.conn_str,
        suite_id=args.suite_id,
        project_id=args.project_id,
        batch_start_id=args.batch_start_id,
        hours_back=args.hours_back,
    )
    print(f"Fetched {len(records)} RunHistory records")

    if not records:
        print("No records found. Exiting.")
        return

    # Generate report
    report = generate_report(records, args.suite_id, args.project_id)

    # Print summary
    print()
    print("=== Summary ===")
    for k, v in report.summary.items():
        print(f"  {k}: {v}")

    # Print concurrency utilization (condensed)
    print()
    print("=== Concurrency Utilization ===")
    print(f"  Total windows: {len(report.concurrency_utilization)}")
    idle = sum(1 for b in report.concurrency_utilization if b["utilization"] == "idle")
    active = sum(1 for b in report.concurrency_utilization if b["utilization"] == "active")
    saturated = sum(1 for b in report.concurrency_utilization if b["utilization"] == "saturated")
    print(f"  Idle: {idle} ({idle*100//max(len(report.concurrency_utilization),1)}%)")
    print(f"  Active: {active} ({active*100//max(len(report.concurrency_utilization),1)}%)")
    print(f"  Saturated: {saturated} ({saturated*100//max(len(report.concurrency_utilization),1)}%)")
    if args.verbose:
        for b in report.concurrency_utilization:
            print(f"    {b['window_start'][:19]} → {b['window_end'][:19]}: "
                  f"running={b['running_count']} started={b['started_in_window']} "
                  f"finished={b['finished_in_window']} [{b['utilization']}]")

    # Print login mutex contention
    print()
    print("=== Login Mutex Contention ===")
    for r in report.login_mutex_contention:
        print(f"  {r['role_label']}: {r['total_cases']} cases, "
              f"avg_wait={r['avg_wait_seconds']}s, max_wait={r['max_wait_seconds']}s")

    # Print failure clustering (top 10)
    print()
    print("=== Failure Clustering (top 10 by deviation from overall) ===")
    for c in report.failure_clustering[:10]:
        print(f"  [{c['dimension']}] {c['value']}: {c['total']} cases, "
              f"fail_rate={c['fail_rate']:.1%}, vs_overall={c['vs_overall']:+.1f}pp")

    # Print retry efficiency (top 10)
    print()
    print("=== Retry Efficiency (top 10 by attempt count) ===")
    for r in report.retry_efficiency[:10]:
        print(f"  TestCaseId={r['test_case_id']} ({r['test_case_name'][:40]}): "
              f"{r['attempt_count']} attempts → {r['final_result']}, "
              f"max_same_category_repeat={r['same_category_repeats']}")

    # Save JSON if requested
    if args.output:
        output_path = Path(args.output)
        report_dict = {
            "suite_id": report.suite_id,
            "project_id": report.project_id,
            "total_cases": report.total_cases,
            "concurrency_utilization": report.concurrency_utilization,
            "login_mutex_contention": report.login_mutex_contention,
            "failure_clustering": report.failure_clustering,
            "retry_efficiency": report.retry_efficiency,
            "summary": report.summary,
        }
        output_path.write_text(json.dumps(report_dict, indent=2, default=str), encoding="utf-8")
        print(f"\nJSON report saved to: {output_path}")


if __name__ == "__main__":
    main()
