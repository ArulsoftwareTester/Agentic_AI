# Contract: CASES_ONLY_STAGE_POLICY

**Status: ACCEPTED (Task 4.3, assess-harness-strategic-goal-gap ADR 2026-09-23).**
**Source of truth: `scripts/semantic_harness/_90_pipeline/run_pipeline.py`
(`CASES_ONLY_STAGE_POLICY` L1227, `_validate_cases_only_stage_policy` L1248).
This doc pins the contract in prose; the code is authoritative.**

## What it governs

`--cases-only` mode re-runs the pipeline against the EXISTING case pool in the
DB (no generation). Every stage in `STAGE_ORDER` MUST declare one policy token
declaring what it does in that mode. Adding a stage without a policy entry
previously degraded silently to `policy=None` (the defect Task 5.4 closed).

## Policy tokens (exact semantics)

| Token | Meaning | Cases-only behavior |
|---|---|---|
| `R` | **Reuse** | Stage is skipped (listed in `CASES_ONLY_SKIP_STAGES`) OR runs its `cases_only` variant if one exists (currently: `semantic_builder` consumes `inferred_ontology`; `semantic_finalize` is a pass-through finalize). Never re-probes / re-classifies from scratch. |
| `S` | **Skip-unless-flag** | Stage does nothing unless its explicit flag is passed (currently: `auto_execute` runs only under `--auto-execute`, in any mode). |
| `W` | **Must-run (Write)** | Stage ALWAYS runs — it produces the routing signal or mutates case data. `ontology_audit` = advisory + `registry_stale` routing signal, never fails the cases-only run. `case_generator` = loads DB Library cases (authoritative count = artifact `case_count`, no generation). `standardize` / `resolver` = append-only IntentHint refinement + `resolved_*` injection. `import_postprocess` = write-back postprocessing. |
| `A` | **Advisory** | Stage runs and FLAGS only — never gates/blocks. Flags feed `repair_queue.json` (whole_case_validation / validation / capabilitygap_processing / precheck). |

## Guard (fail-fast, import-time)

`_validate_cases_only_stage_policy()` enforces **bidirectional** sync:

- stage in `STAGE_ORDER` without a policy → `ValueError`
- policy entry for a stage not in `STAGE_ORDER` (dead config) → `ValueError`

Tests: `tests/semantic_harness/test_cases_only_stage_policy_guard.py` (6 cases).

## not_run reason enum (kept separate, never merged)

Any stage that outputs `not_run` MUST carry exactly one of
(`ontology_freshness_audit.NOT_RUN_REASONS`):

1. `artifact_missing` — a settled artifact the stage needs is absent
2. `census_stale` — census too old to trust
3. `registry_drift` — registry/census identity drift beyond threshold
4. `auth_unavailable` — environment unusable (precheck login smoke fails)

`repair_queue.root_cause` references the same enum so classification and
write-off routing never conflate distinct trigger paths.

## Repair queue consumer semantics (paired contract)

Advisory `A` stages flag; `repair_queue.py` collects → entries auto-graded by
suggested-fix ACTION OBJECT into `cases_only` (case edit; cleared by a
reproduced-and-fixed rerun) vs `requires_source_driven` (ontology/census/
template/credential repair; reproduction-confirm only, cleared by a
source-driven action or ops). Merging is idempotent on
`(stage, case_id, step_no, root_cause)`.

## Change rules

- New stage ⇒ MUST add a policy token in the same change (guard fails otherwise).
- Token re-grading (e.g. `A`→`W`) ⇒ MUST update this doc and the guard tests
  in the same change, with the spec reference in the commit message.
- The four `not_run` reasons MUST NOT be extended without updating
  `NOT_RUN_REASONS` and this doc together.
