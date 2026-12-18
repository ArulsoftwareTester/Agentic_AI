"""Cross-Project Action Handler Library (Phase v7).

Small-grained, reusable Action Handlers that produce standardized step
dicts for the case generation pipeline. Each handler is a pure function:
``(context) -> step_dict`` — no I/O, no side effects, trivially testable.

Consumers:
  - ``_50_scenarios/scenario_templates.py`` — scenario template functions
    compose handlers instead of building steps inline.
  - ``_60_generator/case_matrix_generators.py`` — boundary expansion and
    domain generators compose handlers for navigate/fill/verify steps.

Granularity (per user preference):
  - **Action Handler**: produces 1-N step dicts (e.g., navigate.py,
    fill_field.py, verify_result.py).
  - **Helper Function**: supports handlers, produces no steps (e.g.,
    button_finder.py finds button labels from intents).
  - **Constant**: lookup tables and keyword aliases (constants.py).

Project overrides follow the existing ``BaseLoginStrategy`` pattern:
the registry returns the default handler unless a project-specific
override is registered.
"""
from __future__ import annotations
