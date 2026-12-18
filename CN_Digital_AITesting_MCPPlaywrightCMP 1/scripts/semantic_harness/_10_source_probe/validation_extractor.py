"""Source-code validation-rule extractor (P-ValidatorsFromSource, 2026-09-05).

Root cause this fixes: element_registry.json ``validators=[]`` was sampled
from DOM (antd Form.Item rules) — for React/Tailwind apps (dealforce) there
are NO Form.Item rules, and the BE is FastAPI/Python while the old
``extract_bll_validation`` only scanned C# ``*BLL.cs`` files → 0 validation
rules → the dry-resolve P19 rule could never discriminate (75% false-block
at the generation funnel).

Validation truth actually lives in SOURCE CODE, per stack:

  1. React/TSX forms — required semantics are in code:
     - a module-level array like ``const REQUIRED: [string, string][] =
       [["crm_id", "CRM ID"], ...]`` (field, LABEL) pairs enforced at submit;
     - label props carrying a star suffix: ``label="Opportunity Name *"``;
     - JSX ``<label>Strategic Context *</label>`` text;
     - ``required`` attribute on input/select/textarea (paired with the
       nearest preceding label in the same block).
     → rules are LABEL-keyed (join directly to registry labels).

  2. Pydantic DTOs — a bare annotation (no default) is a required field:
     ``class SaveQuoteInput(BaseModel): quote_id: str | None = None  # optional``
     ``name: str                                                # required``
     → rules are FIELD-keyed (joined via entry.field_name, then label
       containment fallback).

  3. Python guard checks — ``if not project_name: raise ValueError("...")``
     / ``raise HTTPException(status_code=400, detail="...")``.
     → FIELD-keyed, message attached when present.

Rules are CONSERVATIVE: a field with no source evidence keeps
``validators=[]`` (absence of evidence is not evidence of absence — but it
is also exactly the signal the dry-resolve P19 rule needs: page-level
filters / search boxes have no validation ANYWHERE in source, and that is
true).

This module is dependency-free (stdlib only) and fail-open by design:
callers wrap it in try/except and proceed with empty rules on any error.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

# ── label normalization (shared with the registry-builder join) ────────────

def normalize_label_key(s: str) -> str:
    """Normalization for label joining: lowercase, collapse whitespace,
    strip a trailing ``*`` (required-marker) and surrounding punctuation."""
    s = str(s or "")
    s = s.strip().rstrip("*").strip()
    return " ".join(s.split()).lower()


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _read(p: Path) -> str:
    try:
        if p.exists() and p.is_file():
            return p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        pass
    return ""


# ── 1. TSX/React form extraction (LABEL-keyed) ─────────────────────────────

# const REQUIRED ... = [ ["k", "Label"], ... ]  (variable name hints required;
# both camelCase requiredX / xRequired and SCREAMING REQUIRED are covered).
# The body is terminated by `]` + optional `as const` + optional `;` at a line
# end — a plain lazy `\[(.*?)\]` would stop at the FIRST inner `]` (a pair's
# own closing bracket), truncating the body so no pair can ever match.
_TSX_REQUIRED_ARRAY_RE = re.compile(
    r"(?:const|let|var)\s+\w*(?:[Rr]equired|REQUIRED)\w*\s*(?::[^=]+)?="
    r"\s*\[(.*?)\][ \t]*(?:as\s+const)?[ \t]*;?[ \t]*(?:\r?\n|$)",
    re.DOTALL,
)  # group(1) = array body
# [k, "Label"] / ['k', 'Label'] pairs inside such arrays
_TSX_PAIR_RE = re.compile(
    r"\[\s*['\"]([\w$.-]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\]",
)
# label="X *" / label={'X *'} / title="X *" props (brace optional literal)
_TSX_LABEL_STAR_PROP_RE = re.compile(
    r"\b(?:label|title|heading)\s*=\s*\{?\s*['\"`]([^'\"`\n]+?)\s*\*\s*['\"`]",
)
# <label ...>X *</label> — plain text content only (no {expr})
_TSX_LABEL_ELEMENT_RE = re.compile(
    r"<label\b[^>]*>([^<>{}]*?)\s*\*\s*</label>",
    re.DOTALL,
)
# required attribute on an input-ish tag: <input ... required ... />
_TSX_INPUT_REQUIRED_RE = re.compile(
    r"<(?:input|select|textarea)\b[^>]*?\brequired\b[^>]*>",
    re.DOTALL,
)
_TSX_LABEL_ATTR_RE = re.compile(
    r"\b(?:label|title)\s*=\s*['\"`]([^'\"`\n]+)['\"`]",
)
_TSX_LABEL_ELEM_NEAR_RE = re.compile(
    r"<label\b[^>]*>([^<>{}]+?)</label>",
    re.DOTALL,
)
_CODE_EXT = frozenset({".tsx", ".ts", ".jsx", ".js"})


def _scan_tree(src: Path, exts: frozenset) -> List[Path]:
    files: List[Path] = []
    if not src or not src.exists():
        return files
    try:
        for p in src.rglob("*"):
            if p.is_file() and p.suffix.lower() in exts:
                files.append(p)
    except Exception:
        pass
    return files


def _clean_label(raw: str) -> str:
    """Strip required-marker stars and trailing punctuation from a label."""
    return normalize_label_key(raw) and str(raw).strip().rstrip("*").strip() or ""


def extract_tsx_required_labels(fe_src_path: Path) -> List[Dict[str, Any]]:
    """LABEL-keyed required rules from React/TSX form source."""
    rules: List[Dict[str, Any]] = []
    seen: set = set()

    def _add(label: str, evidence: str) -> None:
        label = _clean_label(label)
        key = normalize_label_key(label)
        if not key or key in seen:
            return
        seen.add(key)
        rules.append({
            "label": label,
            "field": "",
            "rule": "required",
            "value": "",
            "message": f"{label} is required",
            "source": f"tsx:{evidence}",
        })

    for p in _scan_tree(fe_src_path, _CODE_EXT):
        content = _read(p)
        if not content:
            continue
        # 1) REQUIRED-style arrays of (field, label) pairs — strongest signal
        for m in _TSX_REQUIRED_ARRAY_RE.finditer(content):
            for pair in _TSX_PAIR_RE.finditer(m.group(1)):
                _add(pair.group(2), f"required-array@{p.name}")
        # 2) label props with a trailing star
        for m in _TSX_LABEL_STAR_PROP_RE.finditer(content):
            _add(m.group(1), f"label-star-prop@{p.name}")
        # 3) <label>X *</label> JSX text
        for m in _TSX_LABEL_ELEMENT_RE.finditer(content):
            _add(m.group(1), f"label-star-element@{p.name}")
        # 4) required attribute on an input-ish tag → nearest preceding label
        for m in _TSX_INPUT_REQUIRED_RE.finditer(content):
            window = content[max(0, m.start() - 400):m.start()]
            lab = ""
            attrs = list(_TSX_LABEL_ATTR_RE.finditer(window))
            if attrs:
                lab = attrs[-1].group(1)
            else:
                elems = list(_TSX_LABEL_ELEM_NEAR_RE.finditer(window))
                if elems:
                    lab = elems[-1].group(1)
            if lab:
                _add(lab, f"required-attr@{p.name}")
    return rules


# ── 2. Pydantic DTO extraction (FIELD-keyed) ───────────────────────────────

_PY_CLASS_RE = re.compile(r"^class\s+(\w+)\s*\(([^)]*)\)\s*:", re.MULTILINE)
# bare annotation line inside a class body: `    name: str` (no '=' default)
_PY_BARE_FIELD_RE = re.compile(
    r"^[ \t]+(\w+)\s*:\s*([^\n=]+?)\s*$",
    re.MULTILINE,
)


def _pydantic_is_required(ann: str) -> bool:
    ann = ann.strip()
    if not ann or ann.startswith("#"):
        return False
    if "Optional[" in ann or "| None" in ann or "None |" in ann:
        return False
    if ann.startswith(("dict[", "list[", "Dict[", "List[")):
        return False
    return True


def extract_pydantic_required(entity_src_path: Path) -> List[Dict[str, Any]]:
    """FIELD-keyed required rules from pydantic BaseModel DTOs."""
    rules: List[Dict[str, Any]] = []
    seen: set = set()
    for p in _scan_tree(entity_src_path, frozenset({".py"})):
        content = _read(p)
        if "BaseModel" not in content:
            continue
        classes = list(_PY_CLASS_RE.finditer(content))
        for i, cm in enumerate(classes):
            if "BaseModel" not in cm.group(2) and "BaseModel" not in cm.group(1):
                continue
            body_start = cm.end()
            body_end = classes[i + 1].start() if i + 1 < len(classes) else len(content)
            body = content[body_start:body_end]
            for fm in _PY_BARE_FIELD_RE.finditer(body):
                name, ann = fm.group(1), fm.group(2)
                if name.startswith("_") or name in ("model_config", "Config"):
                    continue
                if not _pydantic_is_required(ann):
                    continue
                key = name.lower()
                if key in seen:
                    continue
                seen.add(key)
                rules.append({
                    "label": "",
                    "field": name,
                    "rule": "required",
                    "value": "",
                    "message": f"{name} is required",
                    "source": f"pydantic@{p.name}",
                })
    return rules


# ── 3. Python guard checks (FIELD-keyed + message) ─────────────────────────

# `if not X:` / `elif not X.get("y"):` — the optional call-arg group captures
# the dict key for ``params.get("field")`` guards.
_PY_GUARD_RE = re.compile(
    r"(?:^|\n)[ \t]*(?:el)?if\s+not\s+"
    r"(\w[\w.]*)\s*(?:\(\s*['\"](\w+)['\"]\s*\))?\s*[:(]",
)
_PY_RAISE_RE = re.compile(
    r"raise\s+(?:ValueError|HTTPException|ValidationError)\s*\(([^)]*)\)",
    re.DOTALL,
)
_PY_STR_LIT_RE = re.compile(r"['\"]([^'\"]{3,})['\"]")


def extract_python_guard_rules(be_src_path: Path) -> List[Dict[str, Any]]:
    """FIELD-keyed required rules from Python guard clauses.

    Pattern: ``if not <expr>:`` within 8 lines of a ``raise ValueError(...)
    / HTTPException(status_code=4xx, ...)`` — the guard variable's last path
    segment becomes the field name, the raise argument's first string literal
    becomes the message. Conservative: no message-based label guessing.
    """
    rules: List[Dict[str, Any]] = []
    seen: set = set()
    for p in _scan_tree(be_src_path, frozenset({".py"})):
        content = _read(p)
        if "raise" not in content:
            continue
        lines = content.split("\n")
        for i, line in enumerate(lines):
            if "raise" not in line:
                continue
            raise_m = _PY_RAISE_RE.search(line)
            if not raise_m:
                continue
            # Look back up to 8 lines for the guarding `if not X:`
            field = ""
            for back in range(i - 1, max(-1, i - 9), -1):
                gm = _PY_GUARD_RE.match(lines[back] + "\n")
                if gm:
                    # ``params.get("project_name")`` → the dict key is the
                    # field; otherwise the last path segment of the expr.
                    field = gm.group(2) or gm.group(1).split(".")[-1]
                    break
            if not field:
                continue
            if field in ("isinstance", "len"):
                # Type/length checks are not required-field guards
                # (e.g. `if not isinstance(data, list): raise ...`).
                continue
            args = raise_m.group(1)
            msg_m = _PY_STR_LIT_RE.search(args)
            message = msg_m.group(1) if msg_m else ""
            key = field.lower()
            if key in seen:
                continue
            seen.add(key)
            rules.append({
                "label": "",
                "field": field,
                "rule": "required",
                "value": "",
                "message": message,
                "source": f"py_guard@{p.name}",
            })
    return rules


# ── Aggregate entry point ───────────────────────────────────────────────────

def extract_source_validation_rules(
    fe_src_path: Path, be_src_path: Path, entity_src_path: Path,
) -> Dict[str, Any]:
    """Extract validation rules from all supported source shapes.

    Returns ``{"rules": [...], "stats": {...}}``. Never raises for
    missing paths — each extractor returns [] for them.
    """
    tsx = extract_tsx_required_labels(Path(fe_src_path))
    pyd = extract_pydantic_required(Path(entity_src_path))
    guards = extract_python_guard_rules(Path(be_src_path))
    rules = tsx + pyd + guards
    return {
        "rules": rules,
        "stats": {
            "tsx_required_labels": len(tsx),
            "pydantic_required_fields": len(pyd),
            "py_guard_rules": len(guards),
            "total": len(rules),
        },
    }
