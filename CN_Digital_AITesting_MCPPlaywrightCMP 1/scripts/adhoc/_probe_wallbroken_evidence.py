"""Probe: full JSON of verified-bearing steps, both verdict groups."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

import task9_batch_validate as task9  # noqa: E402

led = json.load(open(
    ROOT / "notes/dealforce/harness/suite_final_ledger.json",
    encoding="utf-8"))
broken = next(c for c in led["cases"] if c["verdict"] == "WALL_BROKEN")
held = next(c for c in led["cases"] if c["verdict"] == "wall_held")

for label, c in (("WALL_BROKEN", broken), ("wall_held", held)):
    steps = task9._fetch_step_actuals(c["id"])
    print(f"=== {label} case {c['id']}")
    for i, s in enumerate(steps):
        if "verified" in s or "via" in s or set(s.keys()) == {"status"}:
            print(f" step[{i}] {json.dumps(s, ensure_ascii=False)[:500]}")
    print()
