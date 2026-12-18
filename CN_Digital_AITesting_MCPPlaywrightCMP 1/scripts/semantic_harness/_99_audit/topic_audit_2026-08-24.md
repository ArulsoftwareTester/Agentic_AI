# P-Fix-Topic Audit (2026-08-24)

Source: `scripts/semantic_harness/_60_generator/case_matrix_generators.py`

## Summary

- **Distinct topics found:** 11 (TopicL, Topic3, Topic4, Topic5, Topic6, Topic7, Topic9, Topic10, Topic11, Topic11-CacheCollision — matches the 11 expected topics)
- **Total annotations found:** 22 (the task spec expected 14; the file has grown — Topic3/Topic9/Topic10 each carry more annotations than the spec listed)
- **Active:** 22
- **Disabled / regressed:** 0

Methodology: every annotation was read in context (30–40 surrounding lines). For each, the fix code path was traced to confirm it is (a) reached at runtime — not behind an early `return` / `if False:` / dead branch, (b) not overridden or disabled by later code in the same function, and (c) producing the documented behavior (verb, quoted target, button label, real modal field label, etc.).

Per-topic annotation counts (found vs expected):

| Topic | Found | Spec expected |
|-------|-------|---------------|
| TopicL | 2 | 1 |
| Topic3 | 5 | 1 |
| Topic4 | 1 | 1 |
| Topic5 | 1 | 1 |
| Topic6 | 1 | 1 |
| Topic7 | 1 | 1 |
| Topic9 | 3 | 2 |
| Topic10 | 6 | 4 |
| Topic11 | 1 | 1 |
| Topic11-CacheCollision | 1 | 1 |
| **Total** | **22** | **14** |

## Audit Table

| Topic | Name | Line | Status | Verification Note |
|-------|------|------|--------|-------------------|
| TopicL | Batch Run select_row (docstring) | L838 | active | Docstring of `_build_select_row_step`. Behavior is implemented in the body; the builder is invoked for the Batch Run flow at L2757 (`DomainL._l1_...`). No short-circuit disables the method. |
| Topic3 | "Click" verb (docstring) | L851 | active | `_build_select_row_step` action_text at L977/L981 uses `"Click '{row_label}' ..."` — "Click" (not "Select"). Matches page_intents. |
| Topic5 | Quoted 'first row' (docstring) | L857 | active | `row_label` is wrapped in single quotes at L977/L981 (`Click '{row_label}' ...`). Satisfies audit Check 11. |
| Topic11 | Helpers moved to base class | L1206 | active | `_load_test_points` (L1224) and `_page_form_name_field_label` (L1326) are defined in base `DomainGenerator`; subclasses (DomainA/B/H/L/N) call `self._page_form_name_field_label(...)` — resolves the prior AttributeError. |
| Topic11-CacheCollision | `_test_points_list_cache` rename | L1212 | active | Cache attr declared at L1222 as `_test_points_list_cache: Optional[List[Dict[str, Any]]] = None`; no collision with the existing `_test_points_cache` dict used by `_load_test_point_labels`. |
| Topic9 | `_page_create_button_label` returns real label | L1268 | active | Method (L1265) scans test_points.json and returns real labels ('New Library' / 'New Test Suite' / 'Create' …); called at L3451/L3452 (P50 builder). Fallback `"New"` only when no button found. |
| Topic10 | `_MODAL_NAME_FIELD_LABELS` dict | L1306 | active | Dict at L1320: `Library→"Library"`, `Site→"Test Suite Name"`, `Account→"Account Name"` (corrected by P-Fix-CrossFormMixing). No later override. |
| Topic10 | `_page_form_name_field_label` mapping | L1330 | active | Method at L1326 returns `self._MODAL_NAME_FIELD_LABELS.get(page, f"{page} Name")`; straight return, no override. |
| Topic10 | `_a1_create_testcase` real modal label | L1648 | active | L1651 `_name_label = self._page_form_name_field_label("Library")`; used in `_build_fill_step` at L1655. `_a1_create_testcase` is called from `DomainA.generate()` at L1638. |
| Topic9 | `_a1_create_testcase` uses "New Library" | L1654 | active | L1656 `_build_click_step(2, "New Library")` (not "New"). |
| Topic10 | `_a2_edit_testcase` minimal case (no Edit) | L1667 | active | L1674–L1684 return a minimal case with NO Edit button click (Library page has no Edit button); intended to be filtered by dry_run_audit. Called from generate() L1639. No override re-enables the broken Edit flow. |
| Topic3 | `_a5_view_testcase_detail` uses select_row | L1714 | active | L1722 `_build_select_row_step(2, page_name="Library")`; verify step at L1723 verifies the table is visible (no hallucinated "Test Case Detail" page). Called from generate() L1642. |
| Topic3 | `_b4_add_testcase_to_suite` uses "Associate" | L1802 | active | L1809 `_build_click_step(3, "Associate")` (not "Add Test Case"); no separate Edit step. Called from `DomainB.generate()` L1753. |
| Topic3 | H4 removed from DomainH | L2300 | active | `sub_domains = ["H1","H2","H3"]` (L2317); `generate()` (L2330–L2332) returns only `_h1_create_account()`. No H4 method or call. (Note: the separate P-Fix-AccountPollution annotation at L2320 additionally excludes H2/H3 from generation — it does NOT re-add H4, so Topic3's H4-removal fix remains intact.) |
| Topic3 | DomainK reduced to K1/K6/K7/K8 | L2582 | active | `sub_domains = ["K1","K6","K7","K8"]` (L2594); `generate()` returns `_k1/_k6/_k7/_k8` only. Non-existent K2–K5 elements removed. |
| Topic6 | DomainL only reachable pages | L2714 | active | `sub_domains = ["L1","L2"]` (L2726); `generate()` (L2728–L2732) returns `_l1`/`_l2` which target only Library/Site/CapabilityInsights (reachable pages). Unreachable L3–L8 removed. |
| TopicL | REAL FIX: select_row before Batch Run | L2742 | active | L2757 `_build_select_row_step(5, "first row", "The first row is selected and toolbar Batch Run button is enabled", page_name="Site")` inserted BEFORE L2760 `_build_click_step(6, "Batch Run", page="Site")`. `_l1_create_suite_run_view_insights` is called from generate() L2730. No short-circuit between the select-row step and the Batch Run click. |
| Topic10 | `_l2_create_testcase_export` real label | L2779 | active | L2781 `_name_label = self._page_form_name_field_label("Library")`; used in fill at L2785. `_l2_create_testcase_export` called from generate() L2731. |
| Topic10 | `_build_p50` uses real modal labels | L3437 | active | L3446/L3447 call `_page_form_name_field_label(parent_page)` / `(child_page)`; labels used in `_build_fill_step` at L3460/L3464. Precondition guards at L3402–L3436 (`return None` for same-page / no-nav / no-create-button) run BEFORE the fix and do not override the labels — they only skip invalid flows. `_build_p50` is called from `DomainN.generate()` at L3341. |
| Topic7 | `_build_p51` select_row before Delete | L3526 | active | L3534 `_build_select_row_step(2, page_name=parent_page)` BEFORE L3535 `_build_click_step(3, "Delete")`. `_build_p51` is called from `DomainN.generate()` at L3342. Precondition `return None` guards at L3515–L3520 (no Delete button) run before the fix and do not disable it. |
| Topic9 | `_legacy_generate` uses "New Test Suite" | L3631 | active | L3633 `_build_click_step(2, "New Test Suite")` (not "New"). This is `DomainN._legacy_generate` (L3626), invoked at L3314 as the fallback when `_load_cross_object_flows()` returns empty. Reachable runtime path. |
| Topic4 | Domains C/D/E/F/G/I/J removed | L3954 | active | `DOMAIN_GENERATORS` (L3962) = `[DomainA, DomainB, DomainH, DomainK, DomainL, DomainN, DomainCQ]`. Domains C/D/E/F/G/I/J are absent — their classes are retained for reference but excluded from generation, so no unreachable-page cases are produced. |

## Conclusion

All 22 P-Fix-Topic annotations across all 11 topics are **active** at runtime. No annotation was found behind a dead-code short-circuit, and no later code overrides or disables any documented fix. Each fix produces the behavior its annotation describes (correct verb, quoted target, real button label, real modal field label, select-row prerequisite before row-level toolbar actions, removed unreachable-page cases).

Note on count: the task spec listed 14 expected annotations, but the file currently carries 22. The 8 additional annotations are extra Topic3 (L1714, L1802, L2300, L2582), extra Topic9 (L3631), extra Topic10 (L1667, L2779, L3437), and an extra TopicL call-site fix (L2742). All were audited with the same reachability/override checks and all passed.
