"""SINGLE SOURCE OF TRUTH for verify helpers that must stay INLINE.

P-Fix-FindInContextNameError (2026-09-07; R4b hardening 2026-09-08):
``verify_executor._strip_verify_helpers`` strips every top-level
``def _*`` / ``async def _*`` helper from verify_runtime.py.tpl and relies on
runtime helper injection (helper_bundle "verify_engine" namespace) to provide
them again. A small set of helpers is invoked DIRECTLY by the sliced
``_assert_type`` dispatch chain, so it must stay INLINE in the sample_code to
remain injection-independent: when runtime injection is skipped (project
detection failure or missing plan), the sample would raise
``NameError: name '<helper>' is not defined``.

History shows this class of bug recurs whenever a kept helper gains (or is
found to have) a callee that is still stripped: keeping ``_find_in_context``
alone still produced ``name '_text_candidates' is not defined`` because the
dispatch builds its candidate list via ``_text_candidates``. The static test
``tests/verify_engine/test_verify_runtime_keep_list.py`` enforces:

- every listed name exists as a top-level helper in the template;
- CLOSURE: every top-level helper called from inside a kept helper is itself
  kept (the keep-list must be closed under callees);
- NO-DEAD-ENTRIES: every kept helper is actually called somewhere in the
  template outside its own definition;
- STRIP-SANITY: ``_strip_verify_helpers`` output still compiles (wrapped in
  an ``async def``, mirroring verify_executor's own wrapping).

Consumers:
  - verify_executor._VERIFY_INLINE_KEEP_HELPERS (imported from here).
"""

VERIFY_INLINE_KEEP_HELPERS = frozenset({
    "_find_in_context",      # called directly by sliced dispatch branches
    "_pick_visible",         # only callee of _find_in_context
    "_text_candidates",      # called directly by dispatch branches to build candidates
    "_verify_text_on_page",  # called directly by the 'text' assert branch (L2863);
                             # evidence: batch bf9481e4 case raised
                             # "name '_verify_text_on_page' is not defined"
})
