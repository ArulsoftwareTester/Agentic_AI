"""Dry run engine package — Phase 4.

5-stage compiler + mock runner that produces ready-to-executable artifacts
and catches runtime gaps BEFORE browser execution.

Modules:
  - dry_run_engine (4A): consumes nested intent_hints.json (single source of truth)
  - snapshot_builder (4G): element_registry → Semantic Snapshot YAML
  - script_builder (4B/4E): IntentHint + Snapshot → Python script (calls MCP action_codegen)
  - mock_runner (4C): script + virtual DOM → execution trace (<10ms/case)
  - gap_reporter (4D): template gaps → CapabilityGapEntity table
  - precondition_analyzer (4F): source guard clauses → precondition
  - template_auto_extender (4H): source handler → template action block
  - executor_extender (4I): auto-register new action builders in MCP
  - dry_run_engine: orchestrator tying 4A+4B+4C+4D+4F+4G+4H+4I together
"""
