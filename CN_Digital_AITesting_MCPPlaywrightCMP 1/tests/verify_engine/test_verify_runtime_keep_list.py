"""Static closure test for the verify inline keep-list (R4b).

Guards the recurring NameError class fixed by P-Fix-FindInContextNameError:
the helpers in VERIFY_INLINE_KEEP_HELPERS stay INLINE in the verify
sample_code (injection-independent), so the keep-list must be CLOSED under
their callees. History: keeping only ``_find_in_context`` still produced
``name '_text_candidates' is not defined`` because the dispatch builds its
candidate list via ``_text_candidates`` — a callee got stripped.

Single source of truth: src/mcp_server/verify_engine/verify_keep_list.py.
Template: src/mcp_server/verify_engine/templates/verify_runtime.py.tpl.
"""
import ast
from pathlib import Path

from src.mcp_server.verify_engine.verify_keep_list import VERIFY_INLINE_KEEP_HELPERS

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_PATH = (
    REPO_ROOT / "src" / "mcp_server" / "verify_engine"
    / "templates" / "verify_runtime.py.tpl"
)


def _wrap_in_async(source: str) -> str:
    """Wrap template text in an async def so ast.parse/compile accept its
    top-level await/return — mirrors verify_executor's ``__verify_slicer__``
    wrapping (see docstring at the top of verify_executor.py) and
    scripts/_tmp_tpl_syntax_check.py."""
    indented = "\n".join(
        ("    " + line) if line.strip() else line for line in source.splitlines()
    )
    return "async def _keep_list_wrapper():\n" + indented


def _load_template_and_wrapper():
    """Parse the raw template wrapped in an async def.

    Returns (tree, wrapper). Top-level (column-0) statements of the template
    become direct children of the wrapper AsyncFunctionDef.
    """
    source = TEMPLATE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(_wrap_in_async(source))
    wrapper = tree.body[0]
    assert isinstance(wrapper, ast.AsyncFunctionDef), (
        "expected the template to be wrapped in a single async def"
    )
    return tree, wrapper


def _top_level_helper_defs(wrapper):
    """Column-0 helper defs of the template = FunctionDef/AsyncFunctionDef
    nodes that are direct children of the async wrapper and whose name starts
    with '_' (only ``def _*`` / ``async def _*`` get stripped by
    verify_executor._strip_verify_helpers)."""
    return {
        node.name: node
        for node in wrapper.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("_")
    }


def test_keep_list_helpers_exist_in_template():
    _, wrapper = _load_template_and_wrapper()
    helpers = _top_level_helper_defs(wrapper)
    missing = sorted(VERIFY_INLINE_KEEP_HELPERS - set(helpers))
    assert not missing, (
        f"VERIFY_INLINE_KEEP_HELPERS names not found as top-level helpers in "
        f"{TEMPLATE_PATH.name}: {missing}"
    )


def test_keep_list_is_closed_under_helper_callees():
    """CLOSURE: every top-level (strippable) helper called from inside a kept
    helper must itself be kept. Violations are exactly the NameError class:
    a kept inline helper (or the dispatch code it serves) would reference a
    helper that _strip_verify_helpers removed."""
    _, wrapper = _load_template_and_wrapper()
    helpers = _top_level_helper_defs(wrapper)
    for kept_name in sorted(VERIFY_INLINE_KEEP_HELPERS):
        kept_node = helpers[kept_name]
        for node in ast.walk(kept_node):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                callee = node.func.id
                if callee in helpers and callee not in VERIFY_INLINE_KEEP_HELPERS:
                    raise AssertionError(
                        f"keep-list not closed: kept helper '{kept_name}' calls "
                        f"top-level helper '{callee}' which is NOT in "
                        f"VERIFY_INLINE_KEEP_HELPERS (would be stripped -> "
                        f"NameError). Add '{callee}' to "
                        f"src/mcp_server/verify_engine/verify_keep_list.py."
                    )


def test_keep_list_has_no_dead_entries():
    """NO-DEAD-ENTRIES: each kept helper must actually be called somewhere in
    the template OUTSIDE its own definition (otherwise it needlessly bloats
    every stripped sample)."""
    tree, wrapper = _load_template_and_wrapper()
    helpers = _top_level_helper_defs(wrapper)
    for kept_name in sorted(VERIFY_INLINE_KEEP_HELPERS):
        own_ids = {id(n) for n in ast.walk(helpers[kept_name])}
        used_elsewhere = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == kept_name
            and id(node) not in own_ids
            for node in ast.walk(tree)
        )
        assert used_elsewhere, (
            f"dead keep-list entry: '{kept_name}' is never called outside its "
            f"own definition in {TEMPLATE_PATH.name}"
        )


def test_strip_verify_helpers_keeps_and_compiles():
    """STRIP-SANITY: run _strip_verify_helpers on the full raw template
    (shared helpers + verify_runtime.py.tpl, as the executor builds it) and
    prove (1) every kept helper survives stripping and (2) the stripped
    sample is syntactically valid (compiles when wrapped in an async def)."""
    from src.mcp_server.verify_engine import verify_executor as ve

    stripped = ve._strip_verify_helpers(ve._RAW_TEMPLATE_CONTENT)
    assert stripped.strip(), "stripping the raw template produced empty output"
    for name in sorted(VERIFY_INLINE_KEEP_HELPERS):
        assert (
            f"async def {name}(" in stripped or f"def {name}(" in stripped
        ), f"kept helper '{name}' was stripped out of the sample_code"
    compile(_wrap_in_async(stripped), str(TEMPLATE_PATH) + ".stripped", "exec")
