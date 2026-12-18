"""P1-Precheck (harness-runtime-executability-precheck): runtime executability precheck stage.

Stage 7.5 in the 8-stage pipeline model. Runs AFTER convergence_audit (inside
the ``validation`` stage) and BEFORE case_importer (inside the
``import_postprocess`` stage). For each generated case, the precheck:

1. Launches ONE headless chromium session (reused across all cases — fast).
2. ``page.goto(case.start_url)`` (wait_until="networkidle").
3. Executes steps 1..N (default N=4 from :data:`PRECHECK_DEPTH`) via the
   existing ``template_base.ExecutorBase.build()`` executor (DO NOT reimplement
   step execution — the executor is the source of truth for step semantics).
4. After each step, captures a side-effect snapshot (URL, modal_open,
   tab_active, dom_delta) using
   :class:`src.playwright_server.side_effect_detector.SideEffectDetector`.
5. Before step N+1, locates the next step's target element on the current
   page state. If not found → ``precheck_result = "failed"`` with reason
   ``target_unreachable_from_prior_step_state``.
6. On step execution error (timeout, exception) → ``precheck_result = "failed"``
   with reason ``step_execution_error: <error>``.
7. On all-first-N-steps-success → ``precheck_result = "passed"``.

Per-case timeout: 60s (hard-coded for V1 per spec "Open Questions" point 2).
On browser session crash mid-case → restart browser, mark current case as
``precheck_result = "skipped"`` (different from failed — environment issue,
not case issue).

Results are written to ``notes/{project}/harness/precheck_results.json``.
The case_importer reads this file and stamps ``precheck_result`` on each
imported TestCaseEntity row; cases with ``"failed"`` are imported with
``RunStatus = Blocked`` so they don't pollute batch-run pass-rate metrics.
"""
