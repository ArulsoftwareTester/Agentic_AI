"""Generate testing_coworker.gen.yaml by running snapshot_builder with the
saved element_registry.json. This validates the P-Fix-PrefixCls fix in
snapshot_builder.py (scans antdConfig.ts for prefixCls='ai-testing')."""
import json
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent.parent / "scripts"
sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._65_dryrun.snapshot_builder import build_and_write_snapshot

# Load saved element_registry
er_path = (
    Path(__file__).resolve().parent.parent.parent
    / "notes" / "testing_coworker" / "harness" / "element_registry.json"
)
print(f"Loading element_registry from: {er_path}")
with er_path.open(encoding="utf-8") as f:
    element_registry = json.load(f)

print(f"Loaded {len(element_registry)} elements")
print()

# Run snapshot builder
print("Running build_and_write_snapshot('testing_coworker')...")
result = build_and_write_snapshot(element_registry, "testing_coworker")

print()
print(f"=== Result ===")
print(f"Framework: {result.framework.label}")
print(f"CSS prefix: {result.framework.css_prefix!r}")
print(f"Elements used: {result.elements_used}")
print(f"Output path: {result.output_path}")
print()

# Verify the .gen.yaml was written
gen_path = (
    Path(__file__).resolve().parent.parent.parent
    / "config" / "scan_profiles" / "testing_coworker.gen.yaml"
)
if gen_path.exists():
    print(f"PASS: {gen_path.name} exists (size={gen_path.stat().st_size} bytes)")
    print(f"Last modified: {gen_path.stat().st_mtime}")
else:
    print(f"FAIL: {gen_path} was NOT created")
    sys.exit(1)

# Verify the snapshot contains ai-testing selectors
print()
print("=== Snapshot framework + table selector ===")
print(f"framework: {result.snapshot.get('framework')}")
print(f"css_prefix: {result.snapshot.get('css_prefix')}")
print(f"table.container: {result.snapshot.get('table', {}).get('container')}")
print(f"form.container: {result.snapshot.get('form', {}).get('container')}")
print(f"dialog.container: {result.snapshot.get('dialog', {}).get('container')}")

# Check that table.container uses ai-testing prefix
table_container = result.snapshot.get("table", {}).get("container", "")
if "ai-testing" in table_container:
    print()
    print("PASS: table.container uses 'ai-testing' prefix (P-Fix-PrefixCls working)")
else:
    print()
    print(f"FAIL: table.container does NOT use 'ai-testing' prefix: {table_container!r}")
    sys.exit(1)
