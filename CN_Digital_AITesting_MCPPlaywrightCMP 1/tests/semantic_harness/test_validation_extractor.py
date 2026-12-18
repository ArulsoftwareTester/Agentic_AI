"""Unit tests for validation_extractor.py (P-ValidatorsFromSource).

Covers:
  - TSX required-array extraction (field, label) pairs
  - TSX label star props / <label>X *</label> elements / required attributes
  - Pydantic bare-annotation required fields (Optional / defaults excluded)
  - Python guard clauses (if not X: raise) with message capture
  - Aggregate extract_source_validation_rules stats + fail-open behavior
  - normalize_label_key (shared with the registry join)
"""
from __future__ import annotations

from pathlib import Path

from semantic_harness._10_source_probe.validation_extractor import (
    extract_pydantic_required,
    extract_python_guard_rules,
    extract_source_validation_rules,
    extract_tsx_required_labels,
    normalize_label_key,
)


# ── normalize_label_key ─────────────────────────────────────────────────────

class TestNormalizeLabelKey:
    def test_strips_star_and_collapses_whitespace(self):
        assert normalize_label_key("Opportunity Name *") == "opportunity name"
        assert normalize_label_key("  Client   Tier * ") == "client tier"

    def test_empty(self):
        assert normalize_label_key("") == ""
        assert normalize_label_key(None) == ""


# ── TSX extraction ──────────────────────────────────────────────────────────

def _write(tmp_path: Path, rel: str, content: str) -> Path:
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


class TestTsxRequiredLabels:
    def test_required_array_pairs(self, tmp_path):
        _write(tmp_path, "NewDeal.tsx", """
const REQUIRED: [string, string][] = [
  ["crm_id", "CRM ID"], ["name", "Opportunity Name"],
  ["client", "Client *"],
];
export default function Page() { return null; }
""")
        rules = extract_tsx_required_labels(tmp_path)
        labels = {r["label"] for r in rules}
        assert labels == {"CRM ID", "Opportunity Name", "Client"}
        assert all(r["rule"] == "required" for r in rules)
        assert all(r["source"].startswith("tsx:required-array@") for r in rules)

    def test_label_star_prop(self, tmp_path):
        _write(tmp_path, "Form.tsx", """
<div>
  <Field label="Strategic Context *" k="ctx" />
  <Field label={'Geo Scope *'} k="geo" />
</div>
""")
        rules = extract_tsx_required_labels(tmp_path)
        labels = {r["label"] for r in rules}
        assert labels == {"Strategic Context", "Geo Scope"}

    def test_label_element_star(self, tmp_path):
        _write(tmp_path, "Page.tsx", """
<label className="x">Deadline *</label>
<input id="deadline" required />
""")
        rules = extract_tsx_required_labels(tmp_path)
        labels = {r["label"] for r in rules}
        assert "Deadline" in labels

    def test_required_attr_nearest_label(self, tmp_path):
        _write(tmp_path, "Page.tsx", """
<div>
  <label>Title</label>
  <input required />
</div>
""")
        rules = extract_tsx_required_labels(tmp_path)
        assert any(r["label"] == "Title" for r in rules)

    def test_dedup_across_evidence_kinds(self, tmp_path):
        _write(tmp_path, "Page.tsx", """
const REQUIRED: [string, string][] = [["name", "Opportunity Name"]];
<label>Opportunity Name *</label>
""")
        rules = extract_tsx_required_labels(tmp_path)
        assert len([r for r in rules if r["label"] == "Opportunity Name"]) == 1

    def test_missing_path_returns_empty(self, tmp_path):
        assert extract_tsx_required_labels(tmp_path / "nope") == []


# ── Pydantic extraction ─────────────────────────────────────────────────────

class TestPydanticRequired:
    def test_bare_annotation_is_required(self, tmp_path):
        _write(tmp_path, "dto.py", """
from pydantic import BaseModel

class SaveQuoteInput(BaseModel):
    quote_id: str | None = None
    project_name: str = "Unnamed Quote"
    scope_text: str
    params: dict[str, Any] = {}
    overhead_pct: float = 10
""")
        rules = extract_pydantic_required(tmp_path)
        fields = {r["field"] for r in rules}
        # Only bare annotations (no default) are required; Optional / dict /
        # list annotations are excluded even when bare.
        assert fields == {"scope_text"}
        assert all(r["rule"] == "required" for r in rules)

    def test_optional_and_containers_excluded(self, tmp_path):
        _write(tmp_path, "dto.py", """
from typing import Optional
from pydantic import BaseModel

class M(BaseModel):
    a: Optional[str]
    b: str | None
    c: None | int
    d: list[str]
    e: Dict[str, int]
""")
        assert extract_pydantic_required(tmp_path) == []

    def test_non_pydantic_class_ignored(self, tmp_path):
        _write(tmp_path, "m.py", """
class Plain:
    name: str
""")
        assert extract_pydantic_required(tmp_path) == []

    def test_missing_path_returns_empty(self, tmp_path):
        assert extract_pydantic_required(tmp_path / "nope") == []


# ── Python guard extraction ────────────────────────────────────────────────

class TestPythonGuardRules:
    def test_guard_with_valueerror(self, tmp_path):
        _write(tmp_path, "svc.py", """
def assess(params: dict) -> dict:
    if not params.get("project_name"):
        raise ValueError("project_name is required for assessment")
    return {}
""")
        rules = extract_python_guard_rules(tmp_path)
        assert len(rules) == 1
        assert rules[0]["field"] == "project_name"
        assert rules[0]["message"] == "project_name is required for assessment"
        assert rules[0]["rule"] == "required"

    def test_guard_with_httpexception(self, tmp_path):
        _write(tmp_path, "router.py", """
@router.post("/quotes")
def save(payload: SaveQuoteInput):
    if not payload.scope_text:
        raise HTTPException(status_code=400, detail="scope_text required")
""")
        rules = extract_python_guard_rules(tmp_path)
        assert len(rules) == 1
        assert rules[0]["field"] == "scope_text"
        assert "scope_text required" in rules[0]["message"]

    def test_raise_without_guard_ignored(self, tmp_path):
        _write(tmp_path, "svc.py", """
def f(x):
    raise ValueError("boom")
""")
        assert extract_python_guard_rules(tmp_path) == []

    def test_isinstance_check_not_a_field_guard(self, tmp_path):
        _write(tmp_path, "svc.py", """
def load(path):
    if not isinstance(data, list):
        raise ValueError("all_data.json must be a JSON array of deals")
""")
        assert extract_python_guard_rules(tmp_path) == []

    def test_missing_path_returns_empty(self, tmp_path):
        assert extract_python_guard_rules(tmp_path / "nope") == []


# ── Aggregate ───────────────────────────────────────────────────────────────

class TestAggregate:
    def test_stats_and_merge(self, tmp_path):
        _write(tmp_path, "web/src/NewDeal.tsx",
               'const REQUIRED: [string, string][] = [["client", "Client"]];')
        _write(tmp_path, "api/routers/quotes.py",
               'if not q.scope_text:\n    raise HTTPException(400, "scope_text required")')
        _write(tmp_path, "pkg/dto.py",
               "from pydantic import BaseModel\nclass In(BaseModel):\n    scope_text: str\n")
        result = extract_source_validation_rules(
            tmp_path / "web/src", tmp_path / "api/routers", tmp_path / "pkg",
        )
        assert result["stats"]["tsx_required_labels"] == 1
        assert result["stats"]["pydantic_required_fields"] == 1
        assert result["stats"]["py_guard_rules"] == 1
        assert result["stats"]["total"] == 3
        assert len(result["rules"]) == 3

    def test_missing_paths_fail_open(self, tmp_path):
        result = extract_source_validation_rules(
            tmp_path / "a", tmp_path / "b", tmp_path / "c",
        )
        assert result["rules"] == []
        assert result["stats"]["total"] == 0
