"""
Testing Coworker project module.

The Testing Coworker project is the AI Testing Platform itself (SUT).
It has its OWN 4 executors (page/form/table/modal) — scaffolded from oneforma
but isolated for project-specific customization.

Project routing in nl_tools_registry.py routes "Testing Coworker" →
"testing_coworker" (its own executors), NOT to "oneforma" anymore.

The 4 executors + 4 templates were scaffolded by:
    python -m scripts.wave_pipeline.scaffold_project_executors \\
        --project testing_coworker --reference oneforma

To customize for Testing Coworker's specific UI patterns, edit the
.py.tpl files under templates/ directly — they are project-isolated.
"""
