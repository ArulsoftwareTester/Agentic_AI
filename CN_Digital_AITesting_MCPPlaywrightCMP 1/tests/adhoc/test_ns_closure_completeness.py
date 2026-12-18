"""Regression tests: helper-namespace closure completeness (NameError class guard).

Background (2026-08-29/30 batch failures):
  Externalized helpers run with ``__globals__ = ns`` (the helper-bundle
  namespace). Two NameError incidents occurred when a helper referenced a
  module-level name that was never compiled into ns:
    1. ``_SEMANTIC_OP_RE is not defined`` — verify helpers referenced a
       compiled-regex constant stripped from sample code but not injected
       (fixed by P-Fix-FuncCallConstants: _VERIFY_EXTERNALIZE_CONSTANTS).
    2. ``_container_first_column is not defined`` — shared helpers read
       verify-context variables only defined in verify_runtime.py.tpl
       (fixed by P-Fix-VerifyCtxVars: ns.setdefault seeds).

Both fixes are point fixes. This test closes the bug CLASS: for every
callable in the built namespace (both verify and non-verify paths), every
underscore-prefixed global reference must resolve in ns or builtins.

Run: python -m pytest tests/adhoc/test_ns_closure_completeness.py -v
"""
from __future__ import annotations

import builtins
import functools
import os
import re
import sys
from pathlib import Path

import pytest

# Make src/ importable
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.helper_bundle import (  # noqa: E402
    inject_helpers_to_exec_env,
    clear_cache,
)
from src.mcp_server import probes as _probes_mod  # noqa: E402

_BUILTIN_NAMES = frozenset(dir(builtins))

# Top-level definition corpus: all template files + PROBES_CODE. A name
# defined here renders into sample_code, is exec'd into loc, then bridged
# loc→ns by inject_helpers_to_exec_env — so it resolves at helper CALL time
# even though a static ns snapshot doesn't contain it.
_TPL_GLOB = [
    "shared_ui_helpers.py.tpl",
    "verify_engine/templates/verify_runtime.py.tpl",
    "projects/*/templates/*_template.py.tpl",
]


@functools.lru_cache(maxsize=1)
def _renderable_definition_corpus() -> frozenset:
    """Names with a top-level (column-0) def/assignment/import in templates
    or PROBES_CODE — i.e. names a rendered script will define in loc."""
    base = Path(_REPO_ROOT) / "src" / "mcp_server"
    names: set = set()
    files = [base / g for g in _TPL_GLOB for g in sorted(__import__("glob").glob(str(base / g)))]
    sources = [p.read_text(encoding="utf-8", errors="ignore") for p in files if Path(p).exists()]
    sources.append(_probes_mod.PROBES_CODE)
    def_re = re.compile(r"^(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
    assign_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?::[^=\n]+)?=")
    import_re = re.compile(r"^from\s+\S+\s+import\s+(.+)$|^import\s+(.+)$")
    for src in sources:
        for line in src.split("\n"):
            m = def_re.match(line) or assign_re.match(line)
            if m:
                names.add(m.group(1))
                continue
            m = import_re.match(line)
            if m:
                parts = (m.group(1) or m.group(2) or "").replace("(", "").replace(")", "")
                for item in parts.split(","):
                    item = item.strip()
                    if not item:
                        continue
                    # ``x`` / ``x as y`` / ``a.b`` module path
                    if " as " in item:
                        item = item.split(" as ")[-1].strip()
                    names.add(item.split(".")[0])
    return frozenset(names)


def _unresolved_refs(ns: dict) -> dict:
    """Map each underscore-prefixed unresolved global ref -> referencing helpers.

    A ref is resolved when it is: in ns/builtins, OR defined at top level of
    a renderable template / PROBES_CODE (production resolves it via the
    script-exec → loc→ns bridge). Anything else is a true orphan and a
    guaranteed NameError (the bug class this test guards).
    """
    corpus = _renderable_definition_corpus()
    unresolved: dict = {}
    for name, obj in ns.items():
        code = getattr(obj, "__code__", None)
        if code is None:
            continue
        for ref in code.co_names:
            if not ref.startswith("_"):
                continue
            if ref in ns or ref in _BUILTIN_NAMES or ref in corpus:
                continue
            unresolved.setdefault(ref, set()).add(name)
    return unresolved


@pytest.fixture(autouse=True)
def _clean_cache_and_env():
    saved = os.environ.pop("INLINE_HELPERS", None)
    clear_cache()
    yield
    clear_cache()
    if saved is not None:
        os.environ["INLINE_HELPERS"] = saved


def _production_like_loc() -> dict:
    """Mirror production exec env: sample_code embeds PROBES_CODE (a plain
    string in probes.py), exec() defines those probe functions in loc, then
    inject_helpers_to_exec_env bridges loc→ns so ns-compiled helpers can
    reference them via __globals__. Probe bodies reference `page` only at
    CALL time, so defining them without a page binding is safe."""
    loc: dict = {}
    exec(compile(_probes_mod.PROBES_CODE, "<probes_code>", "exec"), loc)
    return loc


class TestSharedNamespaceClosure:
    """Non-verify path (page/form/table sample code) via inject (production)."""

    def test_all_helper_global_refs_resolve(self):
        loc = inject_helpers_to_exec_env(_production_like_loc(), "testing_coworker", verify=False)
        assert loc, "namespace build failed (empty)"
        unresolved = _unresolved_refs(loc)
        assert not unresolved, (
            f"Unresolved global refs in shared ns (NameError class): "
            f"{ {k: sorted(v) for k, v in unresolved.items()} }"
        )

    def test_regression_verify_ctx_vars_seeded(self):
        """P-Fix-VerifyCtxVars: verify-context vars must exist in shared ns."""
        loc = inject_helpers_to_exec_env(_production_like_loc(), "testing_coworker", verify=False)
        for var in (
            "_highlight",
            "_container_anchor",
            "_container_heading",
            "_container_type",
            "_container_first_column",
            "_CSS_PREFIX_DEFAULT",
        ):
            assert var in loc, f"{var} missing from shared ns (NameError regression)"


class TestVerifyNamespaceClosure:
    """Verify path (verify_engine namespace, project key '__verify__')."""

    def test_all_helper_global_refs_resolve(self):
        ns = inject_helpers_to_exec_env({}, "testing_coworker", verify=True)
        assert ns, "verify namespace build failed (empty)"
        unresolved = _unresolved_refs(ns)
        assert not unresolved, (
            f"Unresolved global refs in verify ns (NameError class): "
            f"{ {k: sorted(v) for k, v in unresolved.items()} }"
        )

    def test_regression_semantic_op_re_injected(self):
        """P-Fix-FuncCallConstants: compiled regexes must exist in verify ns."""
        ns = inject_helpers_to_exec_env({}, "testing_coworker", verify=True)
        for const in ("_SEMANTIC_OP_RE", "_ACTUAL_NUM_RE"):
            assert const in ns, f"{const} missing from verify ns (NameError regression)"
            assert hasattr(ns[const], "search"), f"{const} not a compiled pattern"

    def test_regression_no_project_verify_injection(self):
        """P-Fix-VerifyNamespaceProjectIndependent (2026-09-10): a verify script
        whose project detection failed must still get its helpers — the
        __verify__ namespace is project-independent. Evidence: P8 step 3
        (dealforce) — after the external RFP tab took focus, script/URL/session
        detectors all failed → injection skipped → NameError '_compare'.
        playwright_manager now calls inject(loc, '', verify=True); this test
        locks that contract: empty project + verify=True must inject the verify
        helpers without raising."""
        ns = inject_helpers_to_exec_env({}, "", verify=True)
        assert ns, "verify namespace build failed for project=''"
        for helper in ("_compare", "_compare_numeric",
                       "_try_semantic_numeric_compare"):
            assert helper in ns, (
                f"{helper} missing from verify ns with project='' "
                "(NameError regression)"
            )
