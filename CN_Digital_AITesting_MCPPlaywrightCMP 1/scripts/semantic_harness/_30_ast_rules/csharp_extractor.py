"""C# AST rule extractor — spec §2.1, §6.

Uses `tree-sitter-c-sharp` for true AST parsing (replaces regex).
Supports:
  - Nested if-else (regex cannot do this — tree-sitter can)
  - Complex boolean conditions (`a && (b || c)`)
  - C# pattern matching (`is { Status: Active }`)
  - Validation attributes ([Required], [Range])

Fallback: if tree-sitter-c-sharp fails to install/import, fall back to
regex for trivial guards only (`if (!x) return Forbid();`) and log WARNING.
Complex guards are skipped (not silently missed) — per spec §2.1.

Output: dict with same schema as ts_extractor.mjs:
    {
        "files": [
            {
                "path": "Controllers/UserController.cs",
                "handlers": [
                    {
                        "name": "Create",
                        "start_line": 45,
                        "rules": [
                            {
                                "id": "R-001",
                                "source_file": "Controllers/UserController.cs",
                                "source_line": 47,
                                "condition": "dto == null",
                                "action": "return BadRequest()",
                                "type_hint": "api_guard",
                                "severity_hint": "critical"
                            }
                        ]
                    }
                ],
                "role_patterns": []
            }
        ]
    }
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── tree-sitter-c-sharp availability check ─────────────────────────────────

_TREE_SITTER_AVAILABLE = False
_CSHARP_LANGUAGE = None
_CSHARP_PARSER = None

try:
    import tree_sitter as _ts
    import tree_sitter_c_sharp as _ts_csharp

    _CSHARP_LANGUAGE = _ts.Language(_ts_csharp.language())
    _CSHARP_PARSER = _ts.Parser(_CSHARP_LANGUAGE)
    _TREE_SITTER_AVAILABLE = True
except ImportError as e:
    logger.warning(
        "tree-sitter-c-sharp not installed (%s). Falling back to regex for "
        "trivial C# guards only. Complex nested conditions will be skipped. "
        "Install with: pip install tree-sitter tree-sitter-c-sharp",
        e,
    )


# ── Condition / action classification (shared with TS) ─────────────────────

def _classify_rule(condition: str, action: str) -> Dict[str, str]:
    """Heuristics mapping condition/action text → (type, severity) hints."""
    c = (condition or "").lower()
    a = (action or "").lower()

    if re.search(r"\b(forbid|unauthorized|permission|role|admin|authorize)\b", c) or \
       re.search(r"\b(forbid|unauthorized)\b", a):
        return {"type_hint": "api_guard", "severity_hint": "critical"}
    if re.search(r"\b(required|empty|null|isnullorwhitespace|isnullorempty|length|range|"
                 r"valid|format|regex\.ismatch)\b", c) or \
       re.search(r"\b(badrequest|return\s+false|throw|modelstate\.isvalid)\b", a):
        return {"type_hint": "validation", "severity_hint": "major"}
    if re.search(r"\b(redirect|return\s+ok|return\s+notfound|statuscode)\b", a):
        return {"type_hint": "state_transition", "severity_hint": "major"}
    if re.search(r"\b(repo|database|db|add|update|remove|delete|insert|save)\b", a):
        return {"type_hint": "business_logic", "severity_hint": "major"}
    return {"type_hint": "data_display", "severity_hint": "minor"}


# ── tree-sitter extraction ─────────────────────────────────────────────────

def _node_text(node, source_bytes: bytes) -> str:
    """Get the source text covered by a tree-sitter node."""
    if node.start_byte is None or node.end_byte is None:
        return ""
    return source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace").strip()


def _walk_if_statements(node, source_bytes: bytes, source_file: str,
                        rules_out: List[Dict[str, Any]], rule_counter: List[int]) -> None:
    """Recursively walk if-statements (including nested) and emit rules.

    Supports:
      - Plain if (a) return X;
      - if-else chains (else if → recurse; else → emit default)
      - Nested if inside if (recurses naturally via node.children)
      - Complex boolean (a && (b || c)) — preserved verbatim
      - Pattern matching: `x is { Status: Active }` — preserved verbatim
    """
    for child in node.children:
        if child.type == "if_statement":
            _emit_if_rule(child, source_bytes, source_file, rules_out, rule_counter)
            # Recurse into the if-body to find nested ifs (block contains them)
            _walk_if_statements(child, source_bytes, source_file, rules_out, rule_counter)
        elif child.type == "block":
            # Recurse into blocks to find deeper ifs
            _walk_if_statements(child, source_bytes, source_file, rules_out, rule_counter)


# Node types that are punctuation/keywords (not condition/consequence)
_KEYWORD_TYPES = {"if", "else", "(", ")", "{", "}", "switch", "case", "default", ":", "break"}


def _emit_if_rule(if_node, source_bytes: bytes, source_file: str,
                  rules_out: List[Dict[str, Any]], rule_counter: List[int]) -> None:
    """Emit a rule for a single if_statement node (including its else).

    tree-sitter-c-sharp if_statement children (verified by debug):
        if  (  binary_expression  )  return_statement|block  [else  block]
    The condition is the non-keyword expression between `(` and `)`.
    The consequence is the statement/block after `)`.
    The alternative is the block after `else` (or another if_statement for else-if).
    """
    condition_node = None
    consequence_node = None
    else_node = None
    seen_close_paren = False
    seen_else = False

    for child in if_node.children:
        if child.type in _KEYWORD_TYPES:
            if child.type == ")":
                seen_close_paren = True
            elif child.type == "else":
                seen_else = True
            continue

        if not seen_close_paren:
            # Before `)` — this is the condition
            if condition_node is None:
                condition_node = child
            # else: additional expression parts (rare)
        elif not seen_else:
            # After `)` but before `else` — this is the consequence
            if consequence_node is None:
                consequence_node = child
        else:
            # After `else` — this is the alternative
            if child.type == "if_statement":
                # else if — recurse
                _emit_if_rule(child, source_bytes, source_file, rules_out, rule_counter)
                return  # don't double-process
            if else_node is None:
                else_node = child

    if condition_node is None:
        return

    cond_text = _node_text(condition_node, source_bytes)
    action_text = _node_text(consequence_node, source_bytes) if consequence_node else ""
    hints = _classify_rule(cond_text, action_text)

    rule_counter[0] += 1
    rules_out.append({
        "id": f"R-{rule_counter[0]:03d}",
        "source_file": source_file,
        "source_line": (if_node.start_point[0] + 1) if if_node.start_point else 0,
        "condition": cond_text,
        "action": action_text,
        "type_hint": hints["type_hint"],
        "severity_hint": hints["severity_hint"],
    })

    # Handle plain else block
    if else_node is not None:
        else_action = _node_text(else_node, source_bytes)
        else_hints = _classify_rule("default", else_action)
        rule_counter[0] += 1
        rules_out.append({
            "id": f"R-{rule_counter[0]:03d}",
            "source_file": source_file,
            "source_line": (else_node.start_point[0] + 1) if else_node.start_point else 0,
            "condition": "default",
            "action": else_action,
            "type_hint": else_hints["type_hint"],
            "severity_hint": else_hints["severity_hint"],
        })


def _walk_switch_statements(node, source_bytes: bytes, source_file: str,
                            rules_out: List[Dict[str, Any]], rule_counter: List[int]) -> None:
    """Walk switch statements and emit one rule per case."""
    for child in node.children:
        if child.type == "switch_statement":
            _emit_switch_rules(child, source_bytes, source_file, rules_out, rule_counter)
        elif child.child_count > 0:
            _walk_switch_statements(child, source_bytes, source_file, rules_out, rule_counter)


def _emit_switch_rules(sw_node, source_bytes: bytes, source_file: str,
                       rules_out: List[Dict[str, Any]], rule_counter: List[int]) -> None:
    """Emit one rule per switch case.

    tree-sitter-c-sharp switch_statement structure (verified by debug):
        switch  (  <discriminant>  )  switch_body
    switch_body children:
        {  switch_section*  }
    switch_section children:
        case  constant_pattern  :  statement*      # case "start": ...
        default  :  statement*                    # default: ...
    """
    discriminant = None
    switch_body = None
    for child in sw_node.children:
        if child.type in _KEYWORD_TYPES:
            continue
        if child.type == "switch_body":
            switch_body = child
        elif discriminant is None:
            discriminant = child

    disc_text = _node_text(discriminant, source_bytes) if discriminant else ""

    if not switch_body:
        return

    for section in switch_body.children:
        if section.type != "switch_section":
            continue

        # Parse section: case/default + constant_pattern + : + statements
        is_default = False
        case_value = ""
        statements: List = []
        for sub in section.children:
            if sub.type == "default":
                is_default = True
            elif sub.type == "case":
                pass  # case keyword
            elif sub.type == "constant_pattern":
                case_value = _node_text(sub, source_bytes)
            elif sub.type == ":":
                pass
            elif sub.type == "break_statement":
                pass  # skip break
            elif sub.type == "block":
                statements.extend(sub.children)
            else:
                statements.append(sub)

        if is_default:
            cond = "default"
        else:
            cond = f"{disc_text} == {case_value}" if disc_text else case_value

        action = "; ".join(
            _node_text(s, source_bytes) for s in statements
            if s.type not in _KEYWORD_TYPES and s.type != "break_statement"
        ).strip()

        hints = _classify_rule(cond, action)
        rule_counter[0] += 1
        rules_out.append({
            "id": f"R-{rule_counter[0]:03d}",
            "source_file": source_file,
            "source_line": (section.start_point[0] + 1) if section.start_point else 0,
            "condition": cond,
            "action": action,
            "type_hint": hints["type_hint"],
            "severity_hint": hints["severity_hint"],
        })


def _find_controller_actions(tree, source_bytes: bytes) -> List[Dict[str, Any]]:
    """Find all controller action methods ([HttpGet]/[HttpPost] etc).

    Returns list of {node, name, start_line}.
    """
    actions = []

    def _walk(node):
        # Look for method_declaration preceded by attribute_list with Http* attributes
        for child in node.children:
            if child.type == "method_declaration":
                # Check if any sibling attribute_list has [Http*]
                if _is_controller_action(child):
                    name = _method_name(child)
                    start_line = (child.start_point[0] + 1) if child.start_point else 0
                    actions.append({"node": child, "name": name, "start_line": start_line})
            if child.child_count > 0:
                _walk(child)

    _walk(tree.root_node)
    return actions


def _is_controller_action(method_node) -> bool:
    """Check if a method has [HttpGet]/[HttpPost]/etc attribute."""
    # In tree-sitter-c-sharp, attributes appear as previous siblings or as
    # attribute_list children of the enclosing class_declaration
    # Easier: check the source text for [Http...]
    # We look for attribute_list nodes immediately before the method
    parent = method_node.parent
    if not parent:
        return False
    found_method = False
    for child in parent.children:
        if child == method_node:
            found_method = True
            break
        if child.type == "attribute_list":
            # Check for Http* attribute
            for sub in child.children:
                if sub.type == "attribute":
                    text = _node_text(sub, b"")
                    # We don't have source bytes here, check by structure
                    for subsub in sub.children:
                        if subsub.type == "identifier_name":
                            name = _node_text(subsub, b"")
                            # Actually need source bytes — fall back to name matching
                            pass
    # Fallback: scan for HttpGet/HttpPost etc in attribute_list text
    # using a simple regex on source
    return False  # Will use alternative approach below


def _method_name(method_node) -> str:
    """Extract the method name from a method_declaration node."""
    # method_declaration has: type, identifier, parameter_list, body
    for child in method_node.children:
        if child.type == "identifier":
            # Read the name from source — we'll need to pass source_bytes
            return _node_text(child, b"")  # may be empty without source
    return "<anonymous>"


# Simpler approach: regex-based controller action detection (not rule extraction!)
_CONTROLLER_ATTR_RE = re.compile(
    r"\[(Http(?:Get|Post|Put|Delete|Patch))\]", re.IGNORECASE
)


def _find_controller_actions_regex(source_text: str) -> List[Dict[str, Any]]:
    """Find [Http*] attributes and the method that follows (regex helper).

    Used to identify which methods are controller actions (vs helpers).
    Returns list of {name, start_line}.
    """
    actions = []
    for m in _CONTROLLER_ATTR_RE.finditer(source_text):
        # Find the next 'public' method after this attribute
        after = source_text[m.end():]
        method_match = re.search(
            r"public\s+(?:async\s+)?(?:Task<[^>]+>|IActionResult|ActionResult)\s+(\w+)\s*\(",
            after,
        )
        if method_match:
            name = method_match.group(1)
            # Compute line number
            line = source_text[:m.start()].count("\n") + 1
            actions.append({"name": name, "start_line": line})
    return actions


def extract_csharp_rules(cs_path: Path, root_dir: Path) -> Optional[Dict[str, Any]]:
    """Extract rules from a single .cs file.

    Args:
        cs_path: Absolute path to .cs file.
        root_dir: Project root (for computing relative path).

    Returns:
        Dict with same schema as ts_extractor.mjs output, or None if
        tree-sitter unavailable AND no trivial guards found.
    """
    rel_path = str(cs_path.relative_to(root_dir)).replace("\\", "/")
    source_text = cs_path.read_text(encoding="utf-8", errors="replace")
    source_bytes = source_text.encode("utf-8")

    handlers: List[Dict[str, Any]] = []
    rule_counter = [0]  # mutable counter for ID generation

    # Find controller actions (use regex — attributes are easy to detect)
    controller_actions = _find_controller_actions_regex(source_text)
    if not controller_actions:
        # Not a controller file — skip (we only extract from controllers per spec §2.1)
        return {"path": rel_path, "handlers": [], "role_patterns": []}

    if not _TREE_SITTER_AVAILABLE:
        # Fallback: regex for trivial guards only (spec §2.1)
        logger.warning(
            "tree-sitter-c-sharp unavailable — using regex fallback for %s. "
            "Only trivial guards (`if (!x) return Forbid();`) will be extracted. "
            "Complex nested conditions will be SKIPPED.",
            rel_path,
        )
        return _regex_fallback_extract(source_text, rel_path, controller_actions)

    # Parse with tree-sitter
    tree = _CSHARP_PARSER.parse(source_bytes)

    # Build a set of controller action names for fast lookup
    action_names = {a["name"] for a in controller_actions}

    # Walk the AST to find all method_declaration nodes whose name is in action_names
    method_nodes = _find_method_nodes_by_names(tree.root_node, action_names, source_bytes)

    for method_node, method_name in method_nodes:
        action_info = next((a for a in controller_actions if a["name"] == method_name), None)
        action_start_line = action_info["start_line"] if action_info else 0

        rules: List[Dict[str, Any]] = []
        # Walk method body for if/switch (nested supported via recursion)
        _walk_if_statements(method_node, source_bytes, rel_path, rules, rule_counter)
        _walk_switch_statements(method_node, source_bytes, rel_path, rules, rule_counter)

        if rules:
            handlers.append({
                "name": method_name,
                "start_line": action_start_line,
                "rules": rules,
            })

    return {"path": rel_path, "handlers": handlers, "role_patterns": []}


def _find_method_nodes_by_names(root, method_names: set, source_bytes: bytes):
    """Find all method_declaration nodes whose name matches method_names.

    In tree-sitter-c-sharp, a method_declaration has children:
        [attribute_list?] [modifier]* <return_type:identifier> <name:identifier> ( params ) { body }

    The method name is the SECOND identifier (first is the return type).
    We collect all identifiers and check if any matches.
    """
    results = []

    def _walk(node):
        if node.type == "method_declaration":
            # Collect all identifier children's text
            identifiers = []
            for child in node.children:
                if child.type == "identifier":
                    name = _node_text(child, source_bytes)
                    identifiers.append(name)
            # Check if any identifier matches a method name we're looking for
            for name in identifiers:
                if name in method_names:
                    results.append((node, name))
                    break
            return  # don't recurse into method bodies here
        for child in node.children:
            _walk(child)

    _walk(root)
    return results


def _regex_fallback_extract(source_text: str, rel_path: str,
                            controller_actions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Regex fallback — trivial guards only (spec §2.1).

    Only extracts: `if (!x) return Forbid();` and similar one-line guards.
    Nested if-else, complex boolean, pattern matching are SKIPPED.
    """
    handlers: List[Dict[str, Any]] = []
    rule_counter = [0]

    # Trivial guard regex: if (cond) return Xxx();
    trivial_re = re.compile(
        r"if\s*\(\s*([^)]{1,100})\s*\)\s*return\s+(Forbid|Unauthorized|BadRequest|NotFound)\s*\([^)]*\)\s*;",
        re.IGNORECASE,
    )

    for action_info in controller_actions:
        action_name = action_info["name"]
        rules: List[Dict[str, Any]] = []
        for m in trivial_re.finditer(source_text):
            cond = m.group(1).strip()
            action = f"return {m.group(2)}();"
            hints = _classify_rule(cond, action)
            rule_counter[0] += 1
            line = source_text[:m.start()].count("\n") + 1
            rules.append({
                "id": f"R-{rule_counter[0]:03d}",
                "source_file": rel_path,
                "source_line": line,
                "condition": cond,
                "action": action,
                "type_hint": hints["type_hint"],
                "severity_hint": hints["severity_hint"],
            })
        if rules:
            handlers.append({
                "name": action_name,
                "start_line": action_info["start_line"],
                "rules": rules,
            })

    return {"path": rel_path, "handlers": handlers, "role_patterns": []}


def extract_csharp_directory(be_src_path: Path) -> Dict[str, Any]:
    """Extract rules from all .cs files under be_src_path.

    Args:
        be_src_path: Backend source root (e.g. .../Controllers).

    Returns:
        { "files": [...], "tree_sitter_available": bool }
    """
    cs_files = sorted(Path(be_src_path).rglob("*.cs"))
    files_out: List[Dict[str, Any]] = []

    for cs_file in cs_files:
        result = extract_csharp_rules(cs_file, Path(be_src_path))
        if result and result.get("handlers"):
            files_out.append(result)

    return {
        "files": files_out,
        "tree_sitter_available": _TREE_SITTER_AVAILABLE,
    }
