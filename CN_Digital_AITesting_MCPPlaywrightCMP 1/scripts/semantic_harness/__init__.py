"""Semantic Harness — source-driven semantic layer builder.

Builds a 3-layer semantic model from project source code:
  Layer 1: intent_hints (atomic intents from source)
  Layer 2: snapshot (page structure / component tree)
  Layer 3: 4 execution templates (form/page/modal/table .py.tpl)

Pipeline (per spec §3.2):
  Step 1: static_probe.py    → scan FE + BE source → static_probe_results.json
  Step 2: intent_extractor   → extract atomic intents → intent_hints.json
  Step 3: snapshot_builder   → build component tree → snapshot.json
  Step 4: templates          → copy from OneForma + adapt (already done)
  Step 5: case_generator     → generate cases from semantic layer
  Step 6: source_validator   → validate cases against source
  Step 7: self-verify        → run 4 typical cases
  Step 9: case_importer      → import to TestCaseEntity table
"""
