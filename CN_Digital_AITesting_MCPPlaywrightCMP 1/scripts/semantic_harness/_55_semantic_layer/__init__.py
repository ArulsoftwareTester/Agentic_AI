"""Semantic layer finalize package — Stage 6.5 (Phase 2).

Finalizes the semantic layer as a FINITE SET before case generation:
  - snapshot.json (moved from dry_run_engine Stage 9)
  - template_extensions/ (moved from template_extender Stage 9.5)
  - semantic_layer_manifest.json (per-page index)
  - semantic_layer_gap_report.json (on validation failure)

Per spec Phase 2: the semantic layer (intent_hints + snapshot + templates) is
finalized BEFORE case generation so downstream stages (case_generator,
dry_run_engine) consume a stable, pre-built finite set rather than building
artifacts reactively during case execution.
"""
