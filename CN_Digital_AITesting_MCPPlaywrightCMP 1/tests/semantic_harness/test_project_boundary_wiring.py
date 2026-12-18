"""P-Boundary-Project wiring (2026-09-12): run_pipeline Stage 5 must invoke the
F3 project-scoped boundary generator so the "[Boundary]" family is self-sustaining
across regenerations instead of relying on out-of-band seeding.

Regression this pins: DealForce's 21 "[Boundary] form on NewDealPage" cases were
seeded out-of-band (never wired into any pipeline stage), so the 2026-09-10
regeneration no longer produced them and the importer's stale cleanup
hard-deleted the family (visible 285 -> 211 case-count drop).
"""
import unittest

from semantic_harness._60_generator import case_matrix_generators
from semantic_harness._90_pipeline import run_pipeline


class TestProjectBoundaryWiring(unittest.TestCase):

    def test_run_pipeline_imports_boundary_generator(self):
        """The generator import gate is ON and points at the F3 function."""
        self.assertTrue(run_pipeline.PROJECT_BOUNDARY_GENERATOR_AVAILABLE)
        self.assertIs(
            run_pipeline._generate_project_boundary_cases,
            case_matrix_generators.generate_project_boundary_cases,
        )


if __name__ == "__main__":
    unittest.main()
