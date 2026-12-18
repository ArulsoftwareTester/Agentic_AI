"""Semantic model builders — Phase 2.

Consumes Phase 1 probe results (static_probe_results.json) and produces:
  - element_registry.json (2A): complete inventory of every interactable UI element
  - operation_registry.json (2B): every (element, action) pair → intent
  - constraint_registry.json (2C): per-operation preconditions + postconditions
"""
