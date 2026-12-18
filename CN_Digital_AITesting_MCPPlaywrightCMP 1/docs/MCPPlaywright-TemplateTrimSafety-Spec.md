# MCPPlaywright — Template Trim Syntax Safety Spec

> Version: 1.0 | Date: 2026-07-02 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

The on-demand helper injection (**P3.2/P3.3**) is implemented and active, producing
trimmed `sample_code` by slicing the full template into `HEADER_BASE + helpers + ACTION_BLOCK + FALLBACK`:

| Component | File | Role |
|-----------|------|------|
| `ExecutorBase.build()` | [template_base.py:131-160](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/template_base.py#L131-L160) | Slices + composes trimmed sample_code |
| `BaseExecutor.compose_action_sample_code_v2()` | [base_executor.py:226-265](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/base_executor.py#L226-L265) | Pure string concatenation, **no validation** |
| `encode_custom_code()` | [nl_tools_registry.py:58-112](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L58-L112) | Wraps into `__exec__` + AST check (**warning only**) |
| `_validate_generated_script()` | [nl_tools_registry.py:127-205](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L127-L205) | `logger.warning()` on undefined var, **no raise** |

### 1.2 Why Change

**Three confirmed gaps** that let syntax errors flow to runtime:

1. **No post-trim compile() check** — `compose_action_sample_code_v2` returns a concatenated
   string without verifying it parses. Indentation/scope errors from slicing only surface
   when Playwright tries to `exec()` the base64-decoded script.

2. **AST validation is warning-only** — `_validate_generated_script` logs `AST_WARNING` for
   undefined variables (placeholder residue) but does NOT raise. A `{FAST_TIMEOUT}` that
   failed to replace becomes a `NameError` at runtime, swallowed by the `try/except` as a
   generic "failed" — masking the real cause.

3. **No template-load precheck** — `.tpl` files are loaded via `Path.read_text()` at module
   import. A syntax error in the template (e.g. a bad edit) only surfaces on first execution,
   not at server startup.

**Quantified impact** (from recent debugging sessions):
- Step5/Step6 failures required 3+ reruns to diagnose because errors were masked by `try/except`.
- `Unsupported action for table context: toggle` was a logic gap, but the *initial* symptom
  (`unexpected indent` from a hasty template edit) was a syntax error that compile() would
  have caught instantly.
- Full templates are 77-141KB; a single bad indent in a 2747-line `form_template.py.tpl`
  is hard to spot manually.

### 1.3 Target State

```
Template load (server start) ──► compile() precheck ──► fail fast if syntax error
                                      │
                                      ▼
Trim (per execution) ──► compile() post-trim ──► raise on syntax error
                                      │
                                      ▼
encode_custom_code ──► AST raise on undefined var ──► no more masked NameError
                                      │
                                      ▼
Execute ──► only business/logic errors reach try/except
```

**Design principle**: Syntax errors are **never** recoverable — they must fail at generation,
never at execution. Business errors (Timeout, element not found) remain in `try/except`.

---

## 2. Call Site Inventory

### 2.1 Backend Consumers (Python MCP)

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|--------------------|
| 1 | `template_base.py` | 131-160 | `ExecutorBase.build()` — trim compose | Add `compile()` check in P1 |
| 2 | `base_executor.py` | 226-265 | `compose_action_sample_code_v2` — concat | Caller validates; keep pure |
| 3 | `nl_tools_registry.py` | 58-112 | `encode_custom_code` — wrap + AST | Upgrade warning→raise in P3 |
| 4 | `nl_tools_registry.py` | 127-205 | `_validate_generated_script` | Add raise mode in P3 |
| 5 | `projects/*/table_executor.py` | module load | `Path.read_text()` template | Add load-time precheck in P2 |
| 6 | `projects/*/page_executor.py` | module load | `Path.read_text()` template | Add load-time precheck in P2 |
| 7 | `projects/*/form_executor.py` | module load | `Path.read_text()` template | Add load-time precheck in P2 |

### 2.2 API Endpoints

None — this is internal Python-only. No HTTP surface change.

### 2.3 Frontend Consumers

None.

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `tests/test_ptrim_verify.py` | Extend: assert compile() for all (context, action) |
| 2 | `tests/test_encode_custom_code.py` | Extend: assert AST raises on placeholder residue |
| 3 | `tests/test_template_load_precheck.py` | **Create** — new test for P2 |
| 4 | `tests/test_trim_safety_regression.py` | **Create** — new test for P4 |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: Post-Trim compile() Guard (High)

**Goal**: `ExecutorBase.build()` validates trimmed sample_code with `compile()` before returning.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/template_base.py` | Add `_validate_trimmed_code()` in `build()`, raise `TemplateSyntaxError` on failure |
| `src/mcp_server/base_executor.py` | Add `TemplateSyntaxError` exception class |

**Verification**:
- [ ] `ExecutorBase.build("click", intent)` for all 6 flow_page sub-actions passes `compile()`
- [ ] Injecting a deliberate indent error raises `TemplateSyntaxError` with line number
- [ ] Existing `test_ptrim_verify.py` section 4 (compile check) still passes
- [ ] RunFromStart on a known-good case still passes (no false positive)

**Rollback**: Revert `template_base.py` — `build()` returns to pure concatenation.

**RunFromStart Impact**: ✅ None (only fails on actual syntax errors, which were already broken)

---

### Phase P2: Template Load-Time Precheck (High)

**Goal**: All `.tpl` files are `compile()`-checked at module import; server fails fast on bad template.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/template_base.py` | Add `_precheck_template()` called in `__init_subclass__` |
| `src/mcp_server/base_executor.py` | Add `precheck_template(template_str, context)` static method |

**Logic**:
```python
@staticmethod
def precheck_template(template_str: str, context: str) -> None:
    """Compile-check a template at load time. Raise on syntax error."""
    # Replace placeholders with dummy values for compile
    probe = template_str.replace("__INTENT_JSON__", "{}")
    probe = probe.replace("{FAST_TIMEOUT}", "5000")
    probe = probe.replace("{LOAD_TIMEOUT}", "10000")
    probe = probe.replace("{NAV_TIMEOUT}", "15000")
    try:
        compile(probe, f"<{context}_template>", "exec")
    except SyntaxError as e:
        raise TemplateSyntaxError(
            f"[{context}] template syntax error at line {e.lineno}: {e.msg}\n"
            f"Text: {e.text}"
        ) from e
```

**Verification**:
- [ ] MCP Server startup fails with clear error if any `.tpl` has syntax error
- [ ] All 11 existing `.tpl` files pass precheck on clean load
- [ ] Injecting one bad indent into `table_template.py.tpl` → server refuses to start
- [ ] After revert, server starts normally

**Rollback**: Remove `_precheck_template()` call from `__init_subclass__`.

**RunFromStart Impact**: ✅ None (templates already work; only catches future bad edits)

---

### Phase P3: AST Validation Upgrade — Warning → Raise (High)

**Goal**: `encode_custom_code()` raises on undefined variables (placeholder residue), not just warns.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/nl_tools_registry.py` | `_validate_generated_script` raises `TemplateSyntaxError` for undefined names NOT in whitelist |
| `src/mcp_server/nl_tools_registry.py` | Keep `logger.warning` for scope-analysis gaps (in-function names), raise only for true undefined |

**Critical distinction** (to avoid false positives):
```python
# RAISE: names that are clearly placeholder residue
#   - {FAST_TIMEOUT} not replaced → NameError
#   - {custom_var} left in f-string → NameError
# WARN: names that may be scope-analysis gaps
#   - variables assigned inside try/except (AST may miss)
#   - comprehension variables
#   - walrus operator targets
```

**Verification**:
- [ ] Deliberate `{MISSING_VAR}` in sample_code → raises, not warns
- [ ] All existing passing cases still pass (no false positive)
- [ ] `test_encode_custom_code.py` extended with raise-mode assertions
- [ ] RunFromStart on known-good case: no regression

**Rollback**: Change `raise` back to `logger.warning`.

**RunFromStart Impact**: ⚠️ If a template has a latent placeholder bug, it will now fail at
generation instead of being masked. This is **desired** (fail fast) but may surface previously
hidden bugs. Mitigation: run full regression suite before enabling.

---

### Phase P4: Regression Test Coverage (Medium)

**Goal**: Every `(context, action)` combination has a compile()+AST test.

**Changes**:
| File | Change |
|------|--------|
| `tests/test_trim_safety_regression.py` | **Create** — matrix test for all (context, action) |

**Test matrix**:
```python
CONTEXTS = ["flow_page", "flow_form", "flow_table",
            "oneforma_page", "oneforma_form", "oneforma_table",
            "intune_page", "intune_form", "intune_table", "intune_modal"]
ACTIONS = ["click", "fill", "verify", "toggle", "navigate"]

# For each (context, action) where action is supported:
#   1. build() sample_code
#   2. compile() must succeed
#   3. No AST_WARNING for undefined names (post-P3)
#   4. __INTENT_JSON__ placeholder fully replaced
```

**Verification**:
- [ ] Test matrix covers all registered (context, action) pairs
- [ ] Test runs in <5 seconds (compile-only, no Playwright)
- [ ] CI gate: test must pass before merge

**Rollback**: Delete test file.

**RunFromStart Impact**: ✅ None (test-only)

---

## 4. Execution Order & Dependencies

```
Phase P1 ──────→ Phase P3 ──────→ Phase P4
(post-trim)      (AST raise)      (regression)
    │
    ▼
Phase P2
(load precheck, independent)
```

- **P1 and P2 are independent** — can deploy in either order
- **P3 depends on P1** — P3's raise mode needs P1's `TemplateSyntaxError` class
- **P4 depends on P1+P3** — tests assert both compile() and AST raise

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | False positive on valid trimmed code | Test all 6 flow sub-actions before deploy | Revert single file | 🟢 |
| P2 | Server won't start if template has latent issue | Run precheck on all 11 templates first | Remove precheck call | 🟢 |
| P3 | Hidden placeholder bugs surface as failures | Full RunFromStart regression before enable | warning mode | 🟡 |
| P4 | Test matrix incomplete | Enumerate from `ACTION_BLOCKS` keys | Delete test | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] `TemplateSyntaxError` class defined in `base_executor.py`
- [ ] `ExecutorBase.build()` calls `_validate_trimmed_code()` before return
- [ ] Deliberate indent error raises with line number
- [ ] All 6 flow_page sub-actions compile clean
- [ ] `test_ptrim_verify.py` section 4 passes

### Phase P2 Verification
- [ ] `precheck_template()` static method in `BaseExecutor`
- [ ] `__init_subclass__` calls precheck
- [ ] All 11 `.tpl` files load clean
- [ ] Bad template → server startup fails with clear message

### Phase P3 Verification
- [ ] `_validate_generated_script` raises on true undefined names
- [ ] Scope-analysis gaps still warn (no false positive)
- [ ] `test_encode_custom_code.py` has raise-mode assertions
- [ ] RunFromStart regression: 0 new failures

### Phase P4 Verification
- [ ] `test_trim_safety_regression.py` created
- [ ] Matrix covers all (context, action) from `ACTION_BLOCKS`
- [ ] Each case: compile() OK + no AST_WARNING + placeholder replaced
- [ ] Test runtime <5s

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/template_base.py` | P1, P2 | Add validate + precheck |
| `src/mcp_server/base_executor.py` | P1, P2 | Add `TemplateSyntaxError` + `precheck_template` |
| `src/mcp_server/nl_tools_registry.py` | P3 | Upgrade AST warning → raise |
| `tests/test_ptrim_verify.py` | P1 | Extend compile assertions |
| `tests/test_encode_custom_code.py` | P3 | Extend raise assertions |

### Created
| File | Phase |
|------|-------|
| `tests/test_template_load_precheck.py` | P2 |
| `tests/test_trim_safety_regression.py` | P4 |

### Deleted
None.

---

## 8. Design Decisions

### 8.1 Why compile() over ast.parse()?

`compile()` catches both syntax errors AND some semantic issues (e.g. `return` outside
function). `ast.parse()` only catches syntax. Since the trimmed code runs inside
`async def __exec__()`, `compile('exec')` is the right probe.

### 8.2 Why not validate in `compose_action_sample_code_v2`?

`compose_action_sample_code_v2` is a pure string utility in `BaseExecutor` (no class state).
Adding validation there couples it to the error class. Better to validate in `ExecutorBase.build()`
which has context (CONTEXT name) for error messages.

### 8.3 Why keep warning mode for scope gaps?

AST scope analysis is incomplete for:
- Variables assigned in `try/except` blocks (AST sees the assignment but flow analysis is hard)
- Comprehension variables in nested scopes
- Walrus operator targets

Raising on these would cause false positives on valid code. The tradeoff: true placeholder
residue (top-level undefined names) raises; ambiguous scope gaps warn.

### 8.4 Placeholder replacement in precheck

`precheck_template()` replaces `{FAST_TIMEOUT}` etc. with dummy values so `compile()` succeeds.
This validates **syntax**, not **placeholder correctness**. Placeholder residue is caught by
P3 (AST raise) at execution time. Two-layer defense.

---

*End of Document — Status: Draft*
