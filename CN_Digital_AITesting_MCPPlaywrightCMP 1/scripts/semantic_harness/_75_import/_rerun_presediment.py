"""Re-run pre-sediment with corrected per-step intent_hints.

Usage:
    python -m semantic_harness._75_import._rerun_presediment --project testing_coworker
"""
import argparse
import json
import sys
from pathlib import Path

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._75_import.import_pre_sediment import run_import_pre_sediment

DEFAULT_CONN_STR = (
    "Server=tcp:centificaitestingazuresqlserver.database.chinacloudapi.cn,1433;"
    "Database=AIMCPPlaywrightV2_prod;"
    "User ID=centific;Password=1qaz@WSX123456;"
    "Encrypt=yes;TrustServerCertificate=yes;Connection Timeout=30;"
)


def main():
    parser = argparse.ArgumentParser(description="Re-run pre-sediment with corrected intent_hints")
    parser.add_argument("--project", required=True, help="Project name (e.g., testing_coworker)")
    parser.add_argument("--project-id", type=int, default=1001196378115809280,
                        help="Project ID in DB")
    parser.add_argument("--conn-str", default=DEFAULT_CONN_STR, help="DB connection string")
    args = parser.parse_args()

    config = ProjectConfig.load(args.project)
    cases_path = config.output_dir / "generated_cases_v2.json"
    if not cases_path.exists():
        print(f"ERROR: {cases_path} not found")
        sys.exit(1)

    raw = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = raw.get("cases", raw) if isinstance(raw, dict) else raw
    print(f"Loaded {len(cases)} cases from {cases_path}")

    # Check intent_hints are present
    sample = cases[0] if cases else {}
    steps = sample.get("steps", [])
    has_intents = all("intent_hint" in s for s in steps) if steps else False
    print(f"Sample case: {sample.get('case_name', 'N/A')}")
    for s in steps[:4]:
        ih = s.get("intent_hint", {})
        print(f"  Step {s.get('step_no')}: action={ih.get('action','?')} label={ih.get('target',{}).get('semantic_locator',{}).get('label','?')}")

    if not has_intents:
        print("WARNING: Some steps missing intent_hint — pre-sediment may not work correctly")

    # Run pre-sediment
    print(f"\nRunning pre-sediment for {len(cases)} cases...")
    report = run_import_pre_sediment(
        cases=cases,
        project_name=args.project,
        project_id=args.project_id,
        conn_str=args.conn_str,
        dry_run_report=None,  # Force fallback to operation_registry
        output_dir=config.output_dir,
    )

    print(f"\n=== Pre-Sediment Report ===")
    print(f"  Total cases:     {report.total_cases}")
    print(f"  Cases merged:    {report.cases_with_intents_merged}")
    print(f"  Steps updated:   {report.total_steps_updated}")
    print(f"  Sedimented:      {report.sedimented_count}")
    print(f"  Skipped:         {report.skipped_count}")
    print(f"  Errors:          {report.error_count}")
    print(f"  Duration:        {report.duration_seconds:.1f}s")


if __name__ == "__main__":
    main()
