"""Automatic diagnosis modules (skill auto-trigger layer).

Skill census-reliability-audit and supervision-gate-audit live here as
executable modules wired into the pipeline so they run automatically —
no manual invocation required.

Wiring points (see run_pipeline.py):
  - census_reliability_audit  → after Stage 2 runtime_census writes
    runtime_dom_inventory.json
  - supervision_gate_audit    → after Stage 5 supervision_gate writes
    supervision_report.json
"""
