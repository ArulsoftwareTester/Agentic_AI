"""Ontology inference — Phase 0 degradation strategy.

When a project has no `ontology.yaml`, this module infers a best-effort Ontology
from source code. The result is functional but degraded (incomplete).

4 inference rules (per spec §0 "Degradation when ontology absent"):
  1. page_dependencies: parse FE `useParams<{suiteId}>()` calls → infer parent-child
  2. entities: parse BLL entity classes (BaseEntity inheritance + Field attribute)
  3. test_data_naming: default prefix="AutoTest", unique_strategy="timestamp",
     format="{prefix}-{timestamp}"
  4. core_flows: default all pages equal-weight P3

Document-assisted inference (SubTask 0.3a):
  - `infer_ontology_with_documents()` parses uploaded docs to improve accuracy
  - Doc-derived info wins on conflict (user docs > source inference)
  - No LLM — pure regex/keyword extraction

Per spec §0 "Document-Assisted Inference".
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore

from semantic_harness._05_ontology.ontology_schema import (
    CoreFlow,
    CrossObjectFlow,
    EntityDef,
    EntityHierarchy,
    Ontology,
    PageDependency,
    TestDataNaming,
)

logger = logging.getLogger(__name__)


# ── Rule 1: page_dependencies from useParams<T> calls ─────────────────────

# Matches: useParams<{ suiteId: string }>, useParams<{ caseId }>, useParams<{suiteId}>()
# Captures the param name(s) inside the braces.
_USEPARAMS_RE = re.compile(
    r"useParams\s*<\s*\{?\s*([^>}]+)\}?\s*>",
    re.MULTILINE,
)
# Match a single identifier (possibly with type annotation) from the captured group.
# Stop type-annotation consumption at ; or , or } so multiple params are captured.
_PARAM_NAME_RE = re.compile(r"(\w+)\s*(?::[^,};]+)?", re.MULTILINE)

# Also capture `searchParams.get('xxxId')` patterns — the dominant param-access
# pattern in this codebase (vs the rarer useParams<{xxxId}>() TypeScript generics).
# Matches: searchParams.get('suiteId'), url.searchParams.get('caseId'), etc.
_SEARCHPARAMS_GET_RE = re.compile(
    r"(?:searchParams|url\.searchParams|url)\.get\s*\(\s*['\"](\w+[Ii]d)['\"]\s*\)",
    re.MULTILINE,
)


def _infer_page_dependencies(fe_source_dir: Path) -> List[PageDependency]:
    """Infer page dependencies from `useParams<{paramId}>()` and
    `searchParams.get('paramId')` calls in FE source.

    Heuristic: a page that reads `useParams<{suiteId}>()` or
    `searchParams.get('suiteId')` depends on a "Suite" page (the param name
    without "Id" suffix, capitalized). This is incomplete (source cannot
    express the full dependency graph) but provides a starting point that
    the user confirms via Mode 1 UI.

    Both param-access patterns are scanned in a single pass:
      - useParams<{suiteId}>() — TypeScript generics
      - searchParams.get('suiteId') — string-key access (dominant pattern)

    Args:
        fe_source_dir: frontend source root (e.g., ../Web/src)

    Returns:
        List of PageDependency entries. Empty if FE source not found.
    """
    if not fe_source_dir.exists():
        logger.debug("FE source dir not found: %s", fe_source_dir)
        return []

    # page_name → set of parent entity names (e.g., "Suite" from "suiteId")
    page_parents: Dict[str, set] = {}

    # Scan .tsx and .ts files (skip .test/.spec and node_modules)
    for src_file in fe_source_dir.rglob("*.tsx"):
        if "node_modules" in src_file.parts:
            continue
        if src_file.name.endswith((".test.tsx", ".spec.tsx")):
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        # Derive page name from file path (parent dir or filename)
        # e.g., src/pages/SuiteDetail/index.tsx → "SuiteDetail"
        page_name = src_file.stem
        if page_name in ("index", "Index"):
            page_name = src_file.parent.name

        parents = set()

        # Pattern 1: useParams<{ suiteId: string }>() — TypeScript generics
        matches = _USEPARAMS_RE.findall(text)
        for match_group in matches:
            for param_match in _PARAM_NAME_RE.finditer(match_group):
                param = param_match.group(1)
                # Strip trailing "Id"/"ID" to get parent entity name.
                # Preserve camelCase (testCase → TestCase, not Testcase).
                parent = re.sub(r"[Ii]d$", "", param)
                if parent and parent != param:  # only if something was stripped
                    parents.add(parent[0].upper() + parent[1:])

        # Pattern 2: searchParams.get('suiteId') — string-key access
        # (dominant pattern in this codebase — yields 10+ more page_deps)
        for m in _SEARCHPARAMS_GET_RE.finditer(text):
            param = m.group(1)
            parent = re.sub(r"[Ii]d$", "", param)
            if parent and parent != param:
                parents.add(parent[0].upper() + parent[1:])

        if parents:
            page_parents.setdefault(page_name, set()).update(parents)

    # Build PageDependency list — page depends on its parent entity's list page
    deps: List[PageDependency] = []
    for page, parents in sorted(page_parents.items()):
        # Heuristic: parent entity "Suite" → depends on "SuiteList" page
        depends_on = [f"{p}List" for p in sorted(parents)]
        deps.append(PageDependency(page=page, depends_on=depends_on))

    return deps


# ── Rule 2: entities from BLL entity classes ──────────────────────────────

# TS: class Foo extends BaseEntity { @Field() bar: string; }
_TS_CLASS_RE = re.compile(
    r"class\s+(\w+)\s+extends\s+BaseEntity", re.MULTILINE
)
_TS_FIELD_RE = re.compile(
    r"(?:@Field\(\)|@Field)\s*(?:\([^)]*\)\s*)?(\w+)\s*[:?]"
)
# C#: class Foo : BaseExtensionEntity { ... } — match all BaseEntity descendants.
# Entities in this codebase inherit from BaseExtensionEntity (which inherits
# from BaseEntity → BaseCreateEntity → BaseModifyEntity → BaseExtensionEntity).
# Match all four base classes so every descendant is scanned.
_CS_CLASS_RE = re.compile(
    r"class\s+(\w+)\s*:\s*(?:BaseExtensionEntity|BaseModifyEntity|BaseCreateEntity|BaseEntity)\s*(?:,\s*[^{]+)?\s*\{",
    re.MULTILINE,
)
# C# field extraction: match `public <type> <Name> { get; set; }` patterns.
# Entities use plain C# properties with [MaxLength], [JsonConverter], etc.
# attributes — not [Field]. Extract property names from `public <type> <Name> {`.
_CS_FIELD_RE = re.compile(
    r"public\s+(?:virtual\s+)?(?:\w+\<[^>]+\>|\w+)\s+(\w+)\s*\{\s*get;", re.MULTILINE
)

# Python: pydantic / SQLAlchemy entity classes. Supports qualified bases
# (e.g., `sqlalchemy.orm.Base`, `pydantic.BaseModel`) and plain `Base`.
# DealForce (React + FastAPI) defines its entities as pydantic BaseModel
# DTOs in packages/application/src/dealforce/application/*/dto.py.
_PY_CLASS_RE = re.compile(
    r"class\s+(\w+)\s*\(\s*(?:[\w]+\.)?(BaseModel|SQLModel|Base)\b[^)]*\)\s*:",
    re.MULTILINE,
)
# Python annotated class-body fields: `    quote_id: str | None = None`.
# Requires leading indentation (class-body member) + annotation after colon.
_PY_FIELD_RE = re.compile(
    r"^[ \t]+(\w+)\s*:\s*[^\s=]", re.MULTILINE
)


def _scan_python_raw_entities(
    source_dir: Path,
) -> List[Tuple[str, List[str]]]:
    """Scan .py files for pydantic/SQLAlchemy entity classes + annotated fields.

    Used by both `_infer_entities` (entity inference) and
    `_detect_foreign_key_relationships` (cross-object flow detection) so
    Python-based backends (DealForce FastAPI) get the same ontology
    treatment as the TS/C# platforms.

    Returns raw (class_name, field_names) pairs; caller dedups by name.
    """
    raw: List[Tuple[str, List[str]]] = []
    for src_file in source_dir.rglob("*.py"):
        if any(part in src_file.parts for part in ("node_modules", ".venv", "__pycache__")):
            continue
        if src_file.name.startswith("test_") or src_file.name.endswith("_test.py"):
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for class_match in _PY_CLASS_RE.finditer(text):
            name = class_match.group(1)
            # Field window: class body up to the next top-level statement.
            field_section = text[class_match.end():class_match.end() + 2000]
            fields = _PY_FIELD_RE.findall(field_section)
            # Keep fields whose indentation matches the class body (best
            # effort — nested blocks are filtered by requiring the field to
            # appear before a dedent below class level is impossible to check
            # cheaply; 2000-char window keeps false positives low).
            if not fields:
                continue
            raw.append((name, fields))
    return raw


def _pick_id_label_fields_python(fields: List[str]) -> Tuple[str, str]:
    """Pick id_field / label_field from snake_case Python field names.

    id_field: exact "id" (SQLAlchemy PK convention); falls back to "uuid"
    or the first "<entity>_id"-style field is NOT used (those are FKs).
    label_field: "name" → "project_name" → "*_name" → "*_title".
    """
    id_field = "id"
    label_field = "name"
    for f in fields:
        if f == "id":
            id_field = f
            break
        if f in ("uuid", "pk") and id_field == "id":
            id_field = f
    for f in fields:
        if f == "name":
            label_field = f
            break
        if f.endswith("_name") or f.endswith("_title"):
            label_field = f
            break
    return id_field, label_field


def _infer_entities(be_source_dir: Optional[Path]) -> List[EntityDef]:
    """Infer entity definitions from BLL entity classes.

    Scans both TypeScript (.ts) and C# (.cs) entity files for class definitions
    inheriting from BaseEntity. Extracts id_field (field ending with "Id" or
    named "Id") and label_field (field ending with "Name" or named "Name").

    Parent entity is resolved via a two-pass scan:
      1. Collect all entity class names into a registry
      2. For each entity, resolve FK fields (ending in "Id", not "Id" itself)
         against the registry — "{Candidate}Entity" must exist in the registry

    This correctly resolves both prefix-match FKs (TestCaseRunHistory.TestCaseId
    → TestCaseEntity) and non-prefix FKs (EnvironmentEntity.ProjectId →
    ProjectEntity, where "Project" is not a prefix of "Environment").

    Args:
        be_source_dir: backend source root. None → return empty list.

    Returns:
        List of EntityDef entries. Empty if BE source not found or no matches.
    """
    if be_source_dir is None or not be_source_dir.exists():
        logger.debug("BE source dir not found: %s", be_source_dir)
        return []

    # Pass 1: collect raw entity records (name + fields, parent unresolved)
    raw_entities: List[Tuple[str, List[str]]] = []  # (name, fields)

    # Scan .ts files (TS entity classes)
    for src_file in be_source_dir.rglob("*.ts"):
        if "node_modules" in src_file.parts:
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for class_match in _TS_CLASS_RE.finditer(text):
            name = class_match.group(1)
            field_section = text[class_match.end():class_match.end() + 2000]
            fields = _TS_FIELD_RE.findall(field_section)
            raw_entities.append((name, fields))

    # Scan .cs files (C# entity classes) — also match classes inheriting BaseEntity
    for src_file in be_source_dir.rglob("*.cs"):
        if "obj" in src_file.parts:  # skip build artifacts
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for class_match in _CS_CLASS_RE.finditer(text):
            name = class_match.group(1)
            field_section = text[class_match.end():class_match.end() + 2000]
            fields = _CS_FIELD_RE.findall(field_section)
            if not fields:
                continue
            raw_entities.append((name, fields))

    # Scan .py files (pydantic BaseModel / SQLAlchemy Base) — Python-based
    # backends (e.g., DealForce FastAPI). Track which names came from Python
    # so _pick_id_label_fields uses the snake_case convention for them.
    py_names: set = set()
    for name, fields in _scan_python_raw_entities(be_source_dir):
        py_names.add(name)
        raw_entities.append((name, fields))

    # Dedup raw records by name (keep first occurrence)
    seen_names: set = set()
    unique_raw: List[Tuple[str, List[str]]] = []
    for name, fields in raw_entities:
        if name not in seen_names:
            seen_names.add(name)
            unique_raw.append((name, fields))

    # Pass 2: resolve parent for each entity using the entity-name registry.
    # Registry = set of all scanned entity names (e.g., {"ProjectEntity",
    # "EnvironmentEntity", "TestCaseEntity", ...}).
    entity_registry = {name for name, _ in unique_raw}
    # Also register common BaseEntity descendants that may not be scanned
    # (e.g., ProjectEntity might live in a different namespace). Add bare
    # names without "Entity" suffix for FK-based lookup.
    bare_names = {n[:-len("Entity")] for n in entity_registry if n.endswith("Entity")}

    entities: List[EntityDef] = []
    for name, fields in unique_raw:
        if name in py_names:
            id_field, label_field = _pick_id_label_fields_python(fields)
            parent = _resolve_parent_from_registry_python(
                name, fields, entity_registry
            )
        else:
            id_field, label_field = _pick_id_label_fields(fields)
            parent = _resolve_parent_from_registry(name, fields, entity_registry, bare_names)
        entities.append(
            EntityDef(name=name, parent=parent, id_field=id_field, label_field=label_field)
        )

    return entities


def _resolve_parent_from_registry(
    entity_name: str,
    fields: List[str],
    entity_registry: set,
    bare_names: set,
) -> Optional[str]:
    """Resolve parent entity by checking FK fields against the entity registry.

    Checks EVERY FK field (ends with "Id", not "Id" itself) against the
    registry of all scanned entity class names:

      1. Strip "Id" suffix → candidate (e.g., "ProjectId" → "Project")
      2. Check if "{Candidate}Entity" exists in registry → parent
      3. Also check if candidate (bare) exists in bare_names → parent
      4. If multiple FKs match, pick the longest candidate name (most specific)

    This correctly resolves:
      - EnvironmentEntity.ProjectId → ProjectEntity (Project is NOT a prefix
        of Environment, but ProjectEntity exists in the registry)
      - TestCaseRunResultEntity.TestCaseId → TestCaseEntity
      - TestCaseRunResultEntity.SuiteId → SuiteEntity (if scanned)

    Args:
        entity_name: e.g., "EnvironmentEntity"
        fields: list of field names scanned from the class body
        entity_registry: set of all scanned entity class names
        bare_names: set of entity names without "Entity" suffix

    Returns:
        Parent entity class name (e.g., "ProjectEntity"), or None if no FK
        field resolves to a known entity.
    """
    base_name = entity_name
    if base_name.endswith("Entity"):
        base_name = base_name[: -len("Entity")]

    candidates: List[Tuple[int, str]] = []  # (len(candidate), parent_class)
    for f in fields:
        if f == "Id" or not f.endswith("Id"):
            continue
        candidate = f[:-2]  # strip "Id"
        if not candidate or candidate == base_name:
            continue  # skip self-reference
        # Check registry: "{Candidate}Entity"
        candidate_entity = f"{candidate}Entity"
        if candidate_entity in entity_registry and candidate_entity != entity_name:
            candidates.append((len(candidate), candidate_entity))
            continue
        # Check bare names (entity scanned without "Entity" suffix, or FK
        # refers to an entity in a different namespace)
        if candidate in bare_names:
            candidates.append((len(candidate), candidate_entity))

    if not candidates:
        return None
    # Pick the longest candidate name (most specific parent).
    # E.g., if entity has both SuiteId and TestCaseId, and both resolve,
    # prefer TestCaseId (longer = more specific) — but this is heuristic.
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


def _resolve_parent_from_registry_python(
    entity_name: str,
    fields: List[str],
    entity_registry: set,
) -> Optional[str]:
    """Resolve parent entity for a Python (snake_case) entity class.

    FK convention: ``<parent>_id`` (e.g., ``quote_id`` → parent ``Quote``,
    ``workspace_id`` → parent ``Workspace``). The parent must exist in the
    scanned class registry (bare name, no "Entity" suffix) to avoid
    inventing entities for infrastructure FKs (user_id / team_id etc. when
    no corresponding DTO class was scanned).
    """
    base_name = entity_name
    candidates: List[Tuple[int, str]] = []
    for f in fields:
        if f == "id" or not f.endswith("_id"):
            continue
        candidate = f[:-3]  # strip "_id"
        if not candidate or candidate == base_name:
            continue  # skip self-reference
        candidate_cls = candidate[0].upper() + candidate[1:]
        # Exact class match first; then common DTO suffixes (DealForce uses
        # *View DTOs: DealView.workspace_id → WorkspaceView).
        for cls in (
            candidate_cls,
            f"{candidate_cls}View",
            f"{candidate_cls}Entity",
            f"{candidate_cls}Item",
        ):
            if cls in entity_registry and cls != entity_name:
                candidates.append((len(cls), cls))
                break
    if not candidates:
        return None
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


def _pick_id_label_fields(fields: List[str]) -> Tuple[str, str]:
    """Pick id_field and label_field from a list of field names.

    id_field is ALWAYS "Id" (inherited from BaseEntity in this codebase —
    never redeclared in the class body). FK fields ending with "Id" (e.g.,
    ProjectId) are foreign keys, NOT primary keys. label_field is heuristic
    (first field named "Name" or ending with "Name").
    """
    id_field = "Id"  # Always inherited from BaseEntity — never a FK field
    label_field = "Name"
    for f in fields:
        # Only exact "Id" match counts as PK (FK fields like "ProjectId" are NOT PK)
        if id_field == "Id" and f == "Id":
            id_field = f
        if label_field == "Name" and (f == "Name" or f.endswith("Name")):
            label_field = f
    return id_field, label_field


def _pick_id_label_fields_with_parent(
    entity_name: str, fields: List[str]
) -> Tuple[str, str, Optional[str]]:
    """DEPRECATED: Use `_resolve_parent_from_registry` (two-pass) instead.

    Kept only for backward compatibility with any external callers. The
    single-pass prefix-match heuristic here misses non-prefix FK parents
    (e.g., EnvironmentEntity.ProjectId → parent should be ProjectEntity,
    but "Project" is not a prefix of "Environment").
    """
    id_field = "Id"
    label_field = "Name"
    for f in fields:
        if label_field == "Name" and (f == "Name" or f.endswith("Name")):
            label_field = f
            break
    parent: Optional[str] = None
    base_name = entity_name[:-len("Entity")] if entity_name.endswith("Entity") else entity_name
    for f in fields:
        if f == "Id" or not f.endswith("Id"):
            continue
        candidate = f[:-2]
        if candidate and base_name.startswith(candidate) and len(candidate) < len(base_name):
            parent = f"{candidate}Entity"
            break
    return id_field, label_field, parent


# ── Rule 3 & 4: test_data_naming + core_flows defaults ────────────────────

def _default_test_data_naming() -> TestDataNaming:
    """Return default test data naming (degraded mode)."""
    return TestDataNaming(
        prefix="AutoTest",
        unique_strategy="timestamp",
        format="{prefix}-{timestamp}",
    )


def _default_core_flows(pages: List[str]) -> List[CoreFlow]:
    """Return default core flows — all pages equal-weight P3.

    One flow per page, all P3. This provides no Pareto weighting (degraded).
    """
    return [
        CoreFlow(name=f"{page} flow", pages=[page], priority="P3")
        for page in pages
    ]


def _collect_page_names(fe_source_dir: Path) -> List[str]:
    """Collect page names from FE source directory structure.

    Scans for page directories under common page roots (pages/, views/).

    On Windows (case-insensitive FS), `pages` and `Pages` resolve to the
    SAME directory. Without dedup, the same children were scanned twice →
    core_flows list had 66 entries instead of 33 (each flow duplicated).
    Evidence: ontology inference output showed "Account flow" appearing
    twice in a row. Fix: dedupe page_roots by resolved absolute path
    before scanning.
    """
    if not fe_source_dir.exists():
        return []

    pages: List[str] = []
    seen_roots: set = set()
    page_roots: List[Path] = []
    for candidate in ("pages", "views", "Pages"):
        root = fe_source_dir / candidate
        if root.is_dir():
            # Dedupe by resolved path (Windows is case-insensitive)
            resolved = str(root.resolve()).lower()
            if resolved in seen_roots:
                continue
            seen_roots.add(resolved)
            page_roots.append(root)

    for root in page_roots:
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            if child.name.startswith(("_", ".")):
                continue
            if child.name in pages:
                continue  # belt-and-suspenders dedup
            pages.append(child.name)

    return pages


# ── Main inference entry point ────────────────────────────────────────────

def infer_ontology(
    project_name: str,
    fe_source_dir: str,
    be_source_dir: Optional[str] = None,
) -> Ontology:
    """Infer an Ontology from source code (degradation strategy).

    Args:
        project_name: e.g., "testing_coworker"
        fe_source_dir: frontend source root path
        be_source_dir: backend source root path (None = skip entity inference)

    Returns:
        Ontology object with inferred values. Always valid (degraded but
        functional). Logs WARNING that ontology is recommended for better
        coverage.
    """
    logger.warning(
        "Ontology not provided for project '%s' — using inferred ontology "
        "(degraded mode). Ontology recommended for better coverage.",
        project_name,
    )

    fe_path = Path(fe_source_dir)
    be_path = Path(be_source_dir) if be_source_dir else None

    page_deps = _infer_page_dependencies(fe_path)
    entities = _infer_entities(be_path)
    pages = _collect_page_names(fe_path)
    core_flows = _default_core_flows(pages)

    return Ontology(
        project=project_name,
        entity_hierarchy=EntityHierarchy(
            page_dependencies=page_deps,
            entities=entities,
        ),
        test_data_naming=_default_test_data_naming(),
        core_flows=core_flows,
    )


# ── Document-Assisted Inference (SubTask 0.3a) ────────────────────────────

def infer_ontology_with_documents(
    project_name: str,
    fe_source_dir: str,
    be_source_dir: str,
    documents_dir: str,
) -> Ontology:
    """Infer ontology with document-assisted enhancement.

    Parses uploaded business documents to improve inference accuracy. Doc-derived
    info wins on conflict (user docs > source inference).

    Supported document types (pure regex/keyword extraction, no LLM):
      - .md / .txt: PRD/spec → entity relationships + core flows
      - .yaml / .json: OpenAPI schema → entities + id_field
      - .csv: test case docs → naming conventions + core flows
      - .docx: Word docs → entities (headings) + flows (tables/lists)
      - .xlsx: Excel workbooks → entities (sheets) + naming patterns
      - .png / .drawio: logged as unsupported (visual formats), skipped

    Args:
        project_name: e.g., "testing_coworker"
        fe_source_dir: frontend source root
        be_source_dir: backend source root
        documents_dir: directory containing uploaded business documents

    Returns:
        Ontology with doc-enhanced values merged over source-inferred baseline.
    """
    # Start with source-code-inferred baseline
    base = infer_ontology(project_name, fe_source_dir, be_source_dir)

    docs_path = Path(documents_dir)
    if not docs_path.exists():
        logger.warning(
            "Documents dir not found: %s — using source-inferred ontology only",
            docs_path,
        )
        return base

    doc_entities: List[EntityDef] = []
    doc_flows: List[CoreFlow] = []
    doc_naming: Optional[TestDataNaming] = None
    doc_page_deps: List[PageDependency] = []

    for doc_file in sorted(docs_path.iterdir()):
        if not doc_file.is_file():
            continue
        suffix = doc_file.suffix.lower()

        if suffix in (".md", ".txt"):
            ents, flows = _parse_markdown_doc(doc_file)
            doc_entities.extend(ents)
            doc_flows.extend(flows)
        elif suffix in (".yaml", ".yml"):
            ents = _parse_openapi_yaml_doc(doc_file)
            doc_entities.extend(ents)
        elif suffix == ".json":
            ents = _parse_openapi_json_doc(doc_file)
            doc_entities.extend(ents)
        elif suffix == ".csv":
            naming, flows = _parse_csv_doc(doc_file)
            if naming:
                doc_naming = naming
            doc_flows.extend(flows)
        elif suffix == ".docx":
            ents, flows = _parse_docx_doc(doc_file)
            doc_entities.extend(ents)
            doc_flows.extend(flows)
        elif suffix == ".xlsx":
            ents, flows, naming = _parse_xlsx_doc(doc_file)
            doc_entities.extend(ents)
            doc_flows.extend(flows)
            if naming:
                doc_naming = naming
        else:
            # .png, .drawio — binary/visual formats not parsed
            logger.info(
                "Document %s skipped (format %s not supported — "
                "display-only reference)",
                doc_file.name,
                suffix,
            )

    # Merge: doc-derived info wins on conflict (user docs > source inference)
    if doc_entities:
        base.entity_hierarchy.entities = _merge_entities(
            base.entity_hierarchy.entities, doc_entities
        )
    if doc_page_deps:
        base.entity_hierarchy.page_dependencies = _merge_page_deps(
            base.entity_hierarchy.page_dependencies, doc_page_deps
        )
    if doc_flows:
        base.core_flows = _merge_flows(base.core_flows, doc_flows)
    if doc_naming:
        base.test_data_naming = doc_naming

    logger.info(
        "Document-assisted inference complete for '%s': "
        "+%d entities, +%d flows from docs",
        project_name,
        len(doc_entities),
        len(doc_flows),
    )
    return base


# ── Document parsers (pure regex/keyword, no LLM) ─────────────────────────

# Markdown: "## Entity: Foo" or "### Entity: Foo"
_MD_ENTITY_RE = re.compile(r"^#+\s*Entity:\s*(\w+)", re.MULTILINE | re.IGNORECASE)
# Markdown: "## Flow: Bar" or "### Flow: Bar"
_MD_FLOW_RE = re.compile(r"^#+\s*Flow:\s*(.+)$", re.MULTILINE | re.IGNORECASE)
# Markdown: "Foo contains Bar" / "Foo has Bar" / "Foo belongs to Bar"
_MD_RELATION_RE = re.compile(
    r"(\w+)\s+(?:contains|has|owns|includes)\s+(\w+)", re.IGNORECASE
)
_MD_BELONGS_RE = re.compile(
    r"(\w+)\s+belongs to\s+(\w+)", re.IGNORECASE
)


def _parse_markdown_doc(doc_path: Path) -> Tuple[List[EntityDef], List[CoreFlow]]:
    """Extract entities and flows from a markdown/text PRD or spec document.

    Patterns recognized:
      - `## Entity: Foo` → entity named Foo
      - `## Flow: Bar` → core flow named Bar (default P3)
      - `Foo contains Bar` → Bar's parent is Foo
      - `Bar belongs to Foo` → Bar's parent is Foo
    """
    try:
        text = doc_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return [], []

    entities: List[EntityDef] = []
    flows: List[CoreFlow] = []

    # Extract entity names
    entity_names = [m.group(1) for m in _MD_ENTITY_RE.finditer(text)]

    # Extract parent relationships
    parent_map: Dict[str, str] = {}
    for m in _MD_RELATION_RE.finditer(text):
        parent, child = m.group(1), m.group(2)
        parent_map[child] = parent
    for m in _MD_BELONGS_RE.finditer(text):
        child, parent = m.group(1), m.group(2)
        parent_map[child] = parent

    # Build entities
    for name in entity_names:
        entities.append(
            EntityDef(
                name=name,
                parent=parent_map.get(name),
                id_field="Id",
                label_field="Name",
            )
        )

    # Extract flows (default P3, no page list — doc text rarely lists pages)
    for m in _MD_FLOW_RE.finditer(text):
        flow_name = m.group(1).strip()
        flows.append(CoreFlow(name=flow_name, pages=[], priority="P3"))

    return entities, flows


def _parse_openapi_yaml_doc(doc_path: Path) -> List[EntityDef]:
    """Extract entities from an OpenAPI YAML schema document.

    Looks for `components.schemas.<Name>` with `type: object` and extracts
    id_field (property named "id" or ending with "Id") and label_field
    (property named "name" or ending with "Name").
    """
    if yaml is None:
        return []
    try:
        raw = yaml.safe_load(doc_path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError):
        return []
    if not isinstance(raw, dict):
        return []
    return _extract_openapi_entities(raw)


def _parse_openapi_json_doc(doc_path: Path) -> List[EntityDef]:
    """Extract entities from an OpenAPI JSON schema document."""
    try:
        raw = json.loads(doc_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(raw, dict):
        return []
    return _extract_openapi_entities(raw)


def _extract_openapi_entities(raw: dict) -> List[EntityDef]:
    """Extract entity definitions from a parsed OpenAPI document.

    Scans `components.schemas` (OpenAPI 3) or top-level `definitions`
    (Swagger 2) for object schemas.
    """
    schemas = {}
    components = raw.get("components", {})
    if isinstance(components, dict):
        schemas = components.get("schemas", {}) or {}
    if not schemas:
        schemas = raw.get("definitions", {}) or {}

    if not isinstance(schemas, dict):
        return []

    entities: List[EntityDef] = []
    for name, schema in schemas.items():
        if not isinstance(schema, dict):
            continue
        if schema.get("type") != "object":
            continue
        props = schema.get("properties", {})
        if not isinstance(props, dict):
            continue
        field_names = list(props.keys())
        id_field, label_field = _pick_id_label_fields(field_names)
        entities.append(
            EntityDef(name=name, parent=None, id_field=id_field, label_field=label_field)
        )

    return entities


# CSV: look for naming prefix pattern in any cell (e.g., "AutoTest-20260730")
_CSV_PREFIX_RE = re.compile(r"\b([A-Z][a-zA-Z]+)-\d{6,}\b")


def _parse_csv_doc(doc_path: Path) -> Tuple[Optional[TestDataNaming], List[CoreFlow]]:
    """Extract naming conventions and flows from a CSV test case document.

    Heuristic:
      - Scan all cells for a naming prefix pattern (e.g., "AutoTest-20260730")
      - Most common prefix becomes the test_data_naming.prefix
      - Distinct values in a "flow" or "module" column (if present) become core flows
    """
    import csv

    try:
        text = doc_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None, []

    # Find most common prefix
    prefixes: Dict[str, int] = {}
    for m in _CSV_PREFIX_RE.finditer(text):
        prefixes[m.group(1)] = prefixes.get(m.group(1), 0) + 1

    naming: Optional[TestDataNaming] = None
    if prefixes:
        best_prefix = max(prefixes, key=prefixes.get)
        naming = TestDataNaming(
            prefix=best_prefix,
            unique_strategy="timestamp",
            format="{prefix}-{timestamp}",
        )

    # Try to extract flow names from header columns named "flow"/"module"/"feature"
    flows: List[CoreFlow] = []
    try:
        reader = csv.reader(text.splitlines())
        rows = list(reader)
        if rows:
            header = [h.strip().lower() for h in rows[0]]
            flow_col = -1
            for i, h in enumerate(header):
                if h in ("flow", "module", "feature", "category"):
                    flow_col = i
                    break
            if flow_col >= 0:
                seen = set()
                for row in rows[1:]:
                    if flow_col < len(row) and row[flow_col].strip():
                        name = row[flow_col].strip()
                        if name not in seen:
                            seen.add(name)
                            flows.append(
                                CoreFlow(name=name, pages=[], priority="P3")
                            )
    except csv.Error:
        pass

    return naming, flows


def _parse_docx_doc(doc_path: Path) -> Tuple[List[EntityDef], List[CoreFlow]]:
    """Extract entities and flows from a .docx Word document.

    Uses python-docx (imported lazily inside the function so the module
    still loads when the dependency is absent).

    Heuristics:
      - Headings (style "Heading 1/2/3/...") → EntityDef. The heading text
        becomes the entity name; the parent is the most recent heading at
        the previous level (Heading 1 → parent=None, Heading 2 → parent =
        last Heading 1, etc.).
      - Tables → CoreFlow. The first row's non-empty cells are joined with
        " | " to form the flow name (used as a name hint).
      - List items (styles starting with "List") → CoreFlow. Each list item
        becomes one flow entry (one step per flow).
    """
    try:
        from docx import Document  # type: ignore[import-untyped]
    except ImportError:
        logger.warning(
            "python-docx not installed — skipping .docx parse for %s",
            doc_path.name,
        )
        return [], []

    try:
        doc = Document(str(doc_path))  # type: ignore[call-arg]
    except Exception as e:
        logger.warning("Failed to read .docx %s: %s", doc_path.name, e)
        return [], []

    entities: List[EntityDef] = []
    flows: List[CoreFlow] = []

    # Most recent heading text at each level — used for parent lookup.
    # Cleared for deeper levels when a new heading at a shallower level starts.
    last_heading_by_level: Dict[int, str] = {}

    for para in doc.paragraphs:
        style_name = ""
        try:
            style_name = para.style.name if para.style is not None else ""
        except Exception:
            style_name = ""
        text = (para.text or "").strip()
        if not text:
            continue

        # Heading → EntityDef. Style names look like "Heading 1", "Heading 2", ...
        if style_name.startswith("Heading"):
            level_str = style_name.split()[-1] if " " in style_name else ""
            try:
                level = int(level_str)
            except ValueError:
                continue  # Not a numbered heading style (e.g., "Heading Title")
            parent = last_heading_by_level.get(level - 1)
            entities.append(
                EntityDef(
                    name=text,
                    parent=parent,
                    id_field="Id",
                    label_field="Name",
                )
            )
            last_heading_by_level[level] = text
            # Clear deeper levels — entering a new section
            for deeper in list(last_heading_by_level.keys()):
                if deeper > level:
                    del last_heading_by_level[deeper]
            continue

        # List items → CoreFlow (each item = one flow step)
        if style_name.startswith("List"):
            flows.append(CoreFlow(name=text, pages=[], priority="P3"))

    # Tables → CoreFlow (first row joined as flow name hint)
    for table in doc.tables:
        first_row_cells: List[str] = []
        if table.rows:
            for cell in table.rows[0].cells:
                cell_text = (cell.text or "").strip()
                if cell_text:
                    first_row_cells.append(cell_text)
        if not first_row_cells:
            continue
        flows.append(CoreFlow(name=" | ".join(first_row_cells), pages=[], priority="P3"))

    return entities, flows


def _parse_xlsx_doc(
    doc_path: Path,
) -> Tuple[List[EntityDef], List[CoreFlow], Optional[TestDataNaming]]:
    """Extract entities, flows, and naming conventions from an .xlsx workbook.

    Uses openpyxl (imported lazily inside the function for consistency with
    the other doc parsers).

    Heuristics:
      - Each Worksheet → EntityDef (name = sheet title).
      - The sheet's first row is treated as the header. id_field defaults to
        "Id" (matched against the header); label_field is set to the first
        header column named "Name" or "Title" (or ending with "Name").
      - Scans all cells for the test-data naming prefix pattern (e.g.,
        "AutoTest-20260730"); the first match becomes the TestDataNaming.

    Returns:
        (entities, flows, naming). entities is one EntityDef per sheet;
        flows is always empty (xlsx tables aren't flows in this heuristic);
        naming is None when no naming pattern is detected.
    """
    try:
        from openpyxl import load_workbook  # type: ignore[import-untyped]
    except ImportError:
        logger.warning(
            "openpyxl not installed — skipping .xlsx parse for %s",
            doc_path.name,
        )
        return [], [], None

    try:
        wb = load_workbook(  # type: ignore[call-arg]
            filename=str(doc_path), read_only=True, data_only=True,
        )
    except Exception as e:
        logger.warning("Failed to read .xlsx %s: %s", doc_path.name, e)
        return [], [], None

    entities: List[EntityDef] = []
    flows: List[CoreFlow] = []
    naming: Optional[TestDataNaming] = None

    for sheet in wb.worksheets:
        sheet_name = sheet.title or "Sheet"

        # First row → header
        header: List[str] = []
        try:
            first_row = next(sheet.iter_rows(values_only=True))
        except StopIteration:
            first_row = []
        if first_row:
            header = [str(c).strip() for c in first_row if c is not None]

        # Determine id_field / label_field from header columns
        id_field = "Id"
        label_field = "Name"
        for col in header:
            if col == "Id":
                id_field = col
            elif col in ("Name", "Title") or col.endswith("Name"):
                label_field = col

        entities.append(
            EntityDef(
                name=sheet_name,
                parent=None,
                id_field=id_field,
                label_field=label_field,
            )
        )

        # Scan cells for naming prefix pattern (first match wins)
        if naming is None:
            for row in sheet.iter_rows(values_only=True):
                for cell in row:
                    if cell is None:
                        continue
                    m = _CSV_PREFIX_RE.search(str(cell))
                    if m:
                        naming = TestDataNaming(
                            prefix=m.group(1),
                            unique_strategy="timestamp",
                            format="{prefix}-{timestamp}",
                        )
                        break
                if naming is not None:
                    break

    try:
        wb.close()
    except Exception:
        pass

    return entities, flows, naming


# ── Merge helpers (doc-derived wins on conflict) ──────────────────────────

def _merge_entities(
    base: List[EntityDef], doc: List[EntityDef]
) -> List[EntityDef]:
    """Merge entity lists — doc-derived entries win on name conflict."""
    by_name: Dict[str, EntityDef] = {e.name: e for e in base}
    for ent in doc:
        by_name[ent.name] = ent  # doc wins
    return list(by_name.values())


def _merge_page_deps(
    base: List[PageDependency], doc: List[PageDependency]
) -> List[PageDependency]:
    """Merge page dependency lists — doc-derived entries win on page conflict."""
    by_page: Dict[str, PageDependency] = {d.page: d for d in base}
    for dep in doc:
        by_page[dep.page] = dep  # doc wins
    return list(by_page.values())


def _merge_flows(base: List[CoreFlow], doc: List[CoreFlow]) -> List[CoreFlow]:
    """Merge core flow lists — doc-derived entries win on name conflict."""
    by_name: Dict[str, CoreFlow] = {f.name: f for f in base}
    for flow in doc:
        by_name[flow.name] = flow  # doc wins
    return list(by_name.values())


# ── Cross-Object Flow Detection (Phase 1 Task 2) ──────────────────────────
#
# Three detection strategies for parent-child entity relationships, each
# returning List[CrossObjectFlow]. The ontology_manager.analyze_and_generate
# orchestrator calls all three and merges the results (same parent-child pair
# from different sources → single entry with detection_source as a list).
#
# Detection sources:
#   - route_param: useParams<{XId}>() in .tsx → X is parent entity
#   - foreign_key: C# Entity class with FK property (e.g., SuiteId) → Suite is parent
#   - navigation_chain: navigate('/path', { state: { XId } }) in .tsx → X is parent

# Common page-name suffixes that should be stripped to derive the entity name.
# E.g., "TestCaseDetail" → "TestCase", "SuiteList" → "Suite".
_PAGE_SUFFIX_RE = re.compile(
    r"(Detail|List|Edit|Create|New|View|Page|Form|Index|Manager|Management)$"
)


def _derive_entity_from_page(page_name: str) -> str:
    """Derive an entity name from a page name by stripping common suffixes.

    Heuristic: strip trailing Detail/List/Edit/Create/New/View/Page/Form/Index/
    Manager/Management. "TestCaseDetail" → "TestCase", "SuiteList" → "Suite".
    If nothing is stripped, return the original name.
    """
    stripped = _PAGE_SUFFIX_RE.sub("", page_name)
    return stripped if stripped else page_name


def _make_flow_id(parent_entity: str, child_entity: str) -> str:
    """Build a deterministic flow ID from parent + child entity names.

    Lowercase + snake_case. E.g., ("Suite", "TestCase") → "suite_to_testcase".
    Used as the merge key when the same pair is detected from multiple sources.
    """
    p = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", parent_entity).lower()
    c = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", child_entity).lower()
    return f"{p}_to_{c}"


def _normalize_detection_source(source: Any) -> List[str]:
    """Normalize detection_source to a list of strings for merging.

    Accepts: "", "route_param", ["route_param", "foreign_key"], etc.
    Returns: [] for empty/None, otherwise a list of non-empty strings.
    """
    if not source:
        return []
    if isinstance(source, str):
        return [source]
    if isinstance(source, list):
        return [s for s in source if isinstance(s, str) and s]
    return []


def _detect_route_param_relationships(
    fe_src_path: Path,
) -> List[CrossObjectFlow]:
    """Detect cross-object relationships from `useParams<{XId}>()` calls.

    Scans .tsx/.ts files for `useParams<{suiteId}>()` and
    `searchParams.get('suiteId')` patterns. The param name (suiteId) → parent
    entity (Suite). The page containing the param is the child page; the child
    entity is derived by stripping common page suffixes (Detail/List/etc.).

    Args:
        fe_src_path: frontend source root (e.g., ../Web/src)

    Returns:
        List of CrossObjectFlow entries with detection_source="route_param".
        Empty if FE source not found or no matches.
    """
    if not fe_src_path.exists():
        logger.debug("FE source dir not found: %s", fe_src_path)
        return []

    flows: List[CrossObjectFlow] = []

    for src_file in fe_src_path.rglob("*.tsx"):
        if "node_modules" in src_file.parts:
            continue
        if src_file.name.endswith((".test.tsx", ".spec.tsx")):
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        # Derive page name from file path (parent dir or filename)
        page_name = src_file.stem
        if page_name in ("index", "Index"):
            page_name = src_file.parent.name
        child_entity = _derive_entity_from_page(page_name)

        parents: set = set()
        details: List[str] = []

        # Pattern 1: useParams<{ suiteId: string }>() — TypeScript generics
        for match_group in _USEPARAMS_RE.findall(text):
            for param_match in _PARAM_NAME_RE.finditer(match_group):
                param = param_match.group(1)
                parent = re.sub(r"[Ii]d$", "", param)
                if parent and parent != param:
                    parent_entity = parent[0].upper() + parent[1:]
                    parents.add(parent_entity)
                    details.append(
                        f"useParams<{param}>() in {src_file.name}"
                    )

        # Pattern 2: searchParams.get('suiteId') — string-key access
        for m in _SEARCHPARAMS_GET_RE.finditer(text):
            param = m.group(1)
            parent = re.sub(r"[Ii]d$", "", param)
            if parent and parent != param:
                parent_entity = parent[0].upper() + parent[1:]
                parents.add(parent_entity)
                details.append(
                    f"searchParams.get('{param}') in {src_file.name}"
                )

        if not parents:
            continue

        # One flow per parent-child pair (child = this page's entity)
        for parent_entity in sorted(parents):
            # Skip self-references (e.g., SuiteList reads suiteId → parent=Suite,
            # child=Suite → self-reference, not a cross-object flow)
            if parent_entity == child_entity:
                continue
            flow_id = _make_flow_id(parent_entity, child_entity)
            flows.append(CrossObjectFlow(
                id=flow_id,
                parent_entity=parent_entity,
                child_entity=child_entity,
                relationship_type="one_to_many",
                detection_source="route_param",
                detection_detail="; ".join(details),
                parent_page=f"{parent_entity}List",
                child_page=page_name,
            ))

    return flows


def _detect_foreign_key_relationships(
    entity_src_path: Path,
) -> List[CrossObjectFlow]:
    """Detect cross-object relationships from C# Entity class FK properties.

    Scans .cs files for entity classes inheriting from BaseEntity (or its
    descendants). For each FK property (ending in "Id", not "Id" itself),
    infers the parent entity. Uses the two-pass registry approach from
    `_infer_entities` to resolve FK names against the entity-name registry.

    Args:
        entity_src_path: backend entity source root (e.g., YiSha.Entity/)

    Returns:
        List of CrossObjectFlow entries with detection_source="foreign_key".
        Empty if BE source not found or no matches.
    """
    if not entity_src_path.exists():
        logger.debug("Entity source dir not found: %s", entity_src_path)
        return []

    # Pass 1: collect raw entity records (name + fields)
    raw_entities: List[Tuple[str, List[str]]] = []
    for src_file in entity_src_path.rglob("*.cs"):
        if "obj" in src_file.parts:
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for class_match in _CS_CLASS_RE.finditer(text):
            name = class_match.group(1)
            field_section = text[class_match.end():class_match.end() + 2000]
            fields = _CS_FIELD_RE.findall(field_section)
            if not fields:
                continue
            raw_entities.append((name, fields))

    # Python entities (pydantic BaseModel / SQLAlchemy Base) — same two-pass
    # FK resolution below handles both naming conventions.
    raw_entities.extend(_scan_python_raw_entities(entity_src_path))

    # Dedup raw records by name (keep first occurrence)
    seen_names: set = set()
    unique_raw: List[Tuple[str, List[str]]] = []
    for name, fields in raw_entities:
        if name not in seen_names:
            seen_names.add(name)
            unique_raw.append((name, fields))

    # Build entity registry for FK resolution
    entity_registry = {name for name, _ in unique_raw}
    bare_names = {n[:-len("Entity")] for n in entity_registry if n.endswith("Entity")}

    # Pass 2: for each entity, resolve FK fields → parent entities
    flows: List[CrossObjectFlow] = []
    for name, fields in unique_raw:
        base_name = name[:-len("Entity")] if name.endswith("Entity") else name
        # Collect all FK-derived parents for this entity
        fk_parents: List[Tuple[str, str]] = []  # (parent_entity, fk_field)
        for f in fields:
            # Python snake_case FK: <parent>_id → parent class name (with
            # common DTO suffix fallbacks — DealForce: DealView.workspace_id
            # → WorkspaceView)
            if f.endswith("_id") and f != "id":
                candidate_cls = f[:-3][0].upper() + f[:-3][1:]
                if not candidate_cls or candidate_cls == base_name:
                    continue
                for cls in (
                    candidate_cls,
                    f"{candidate_cls}View",
                    f"{candidate_cls}Entity",
                    f"{candidate_cls}Item",
                ):
                    if cls in entity_registry and cls != name:
                        fk_parents.append((cls, f))
                        break
                continue
            if f == "Id" or not f.endswith("Id"):
                continue
            candidate = f[:-2]  # strip "Id"
            if not candidate or candidate == base_name:
                continue  # skip self-reference
            candidate_entity = f"{candidate}Entity"
            if candidate_entity in entity_registry and candidate_entity != name:
                fk_parents.append((candidate_entity, f))
                continue
            if candidate in bare_names:
                fk_parents.append((candidate_entity, f))

        if not fk_parents:
            continue

        # Pick the longest candidate name (most specific parent) — same
        # heuristic as _resolve_parent_from_registry
        fk_parents.sort(key=lambda x: -len(x[0]))
        parent_entity_raw, fk_field = fk_parents[0]

        # Strip "Entity" suffix for consistency with route_param and
        # navigation_chain detection (which use bare entity names like
        # "Suite" rather than class names like "SuiteEntity"). This enables
        # merge across detection sources when the same parent-child pair is
        # detected from both FK and route params.
        parent_entity = (
            parent_entity_raw[:-len("Entity")]
            if parent_entity_raw.endswith("Entity")
            else parent_entity_raw
        )
        child_entity = name[:-len("Entity")] if name.endswith("Entity") else name

        flow_id = _make_flow_id(parent_entity, child_entity)
        flows.append(CrossObjectFlow(
            id=flow_id,
            parent_entity=parent_entity,
            child_entity=child_entity,
            relationship_type="one_to_many",
            detection_source="foreign_key",
            detection_detail=f"FK field '{fk_field}' in {name}",
            parent_page="",  # FK detection has no page info
            child_page="",
        ))

    return flows


# navigate('/path', { state: { suiteId } }) — React Router v6 useNavigate
# Captures: path + state param names. Supports single + double quotes.
_NAV_STATE_RE = re.compile(
    r"navigate\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*\{\s*state\s*:\s*\{([^}]*)\}\s*\}",
    re.MULTILINE,
)
# Extract identifier names from inside { state: { XId, YId } }
_STATE_PARAM_RE = re.compile(r"(\w+[Ii]d)")


def _detect_navigation_chain_relationships(
    fe_src_path: Path,
) -> List[CrossObjectFlow]:
    """Detect cross-object relationships from `navigate(path, { state })` calls.

    Scans .tsx/.ts files for `navigate('/path', { state: { suiteId } })` calls
    (React Router v6 useNavigate API). The state param (suiteId) → parent
    entity (Suite). The page containing the navigate call is the source page;
    the navigation target path is used to infer the child page.

    Args:
        fe_src_path: frontend source root (e.g., ../Web/src)

    Returns:
        List of CrossObjectFlow entries with detection_source="navigation_chain".
        Empty if FE source not found or no matches.
    """
    if not fe_src_path.exists():
        logger.debug("FE source dir not found: %s", fe_src_path)
        return []

    flows: List[CrossObjectFlow] = []

    for src_file in fe_src_path.rglob("*.tsx"):
        if "node_modules" in src_file.parts:
            continue
        if src_file.name.endswith((".test.tsx", ".spec.tsx")):
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        # Derive source page name from file path
        source_page = src_file.stem
        if source_page in ("index", "Index"):
            source_page = src_file.parent.name

        for m in _NAV_STATE_RE.finditer(text):
            target_path = m.group(1)
            state_body = m.group(2)
            # Extract param names (XId) from the state object
            params = _STATE_PARAM_RE.findall(state_body)
            if not params:
                continue

            # Derive child page from the target path (last segment)
            # e.g., "/cases/detail" → "detail" → child page "Detail"
            path_segments = [s for s in target_path.split("/") if s]
            child_page = path_segments[-1] if path_segments else ""
            child_entity = _derive_entity_from_page(
                child_page[0].upper() + child_page[1:] if child_page else source_page
            )

            for param in params:
                parent = re.sub(r"[Ii]d$", "", param)
                if not parent or parent == param:
                    continue
                parent_entity = parent[0].upper() + parent[1:]
                if parent_entity == child_entity:
                    continue  # skip self-reference
                flow_id = _make_flow_id(parent_entity, child_entity)
                flows.append(CrossObjectFlow(
                    id=flow_id,
                    parent_entity=parent_entity,
                    child_entity=child_entity,
                    relationship_type="one_to_many",
                    detection_source="navigation_chain",
                    detection_detail=(
                        f"navigate('{target_path}', {{ state: {{ {param} }} }}) "
                        f"in {src_file.name}"
                    ),
                    parent_page=f"{parent_entity}List",
                    child_page=child_page or source_page,
                ))

    return flows


def merge_cross_object_flows(
    *flow_lists: List[CrossObjectFlow],
) -> List[CrossObjectFlow]:
    """Merge multiple cross-object flow lists, deduplicating by parent-child pair.

    Same parent-child pair from different sources → single entry with
    detection_source as a sorted list of sources. detection_detail is
    concatenated with " | " separator. parent_page/child_page prefer the
    first non-empty value across merged entries.

    Args:
        *flow_lists: variable number of CrossObjectFlow lists to merge

    Returns:
        Deduplicated list of CrossObjectFlow entries, sorted by id for
        deterministic output.
    """
    # Key: (parent_entity, child_entity) → merged CrossObjectFlow
    merged: Dict[Tuple[str, str], CrossObjectFlow] = {}

    for flow_list in flow_lists:
        for flow in flow_list:
            key = (flow.parent_entity, flow.child_entity)
            if key not in merged:
                # First occurrence — store a copy. Keep detection_source as-is
                # (string for single source, per spec 2.4).
                merged[key] = flow.model_copy(deep=True)
                continue

            # Merge into existing entry
            existing = merged[key]
            existing_sources = _normalize_detection_source(existing.detection_source)
            new_sources = _normalize_detection_source(flow.detection_source)
            combined_sources = sorted(set(existing_sources) | set(new_sources))

            # Per spec 2.4: single source → string, multiple → list
            if len(combined_sources) == 1:
                existing.detection_source = combined_sources[0]
            else:
                existing.detection_source = combined_sources

            # Concatenate detection_detail
            if flow.detection_detail and flow.detection_detail not in existing.detection_detail:
                if existing.detection_detail:
                    existing.detection_detail = (
                        f"{existing.detection_detail} | {flow.detection_detail}"
                    )
                else:
                    existing.detection_detail = flow.detection_detail

            # Prefer first non-empty parent_page / child_page
            if not existing.parent_page and flow.parent_page:
                existing.parent_page = flow.parent_page
            if not existing.child_page and flow.child_page:
                existing.child_page = flow.child_page

    # Sort by id for deterministic output
    return sorted(merged.values(), key=lambda f: f.id)


# ── Core Flow Detection from Action Buttons (Phase 1 Task 1) ──────────────
#
# Scans frontend page components (.tsx) for action buttons (Create/Edit/Delete/
# Search/Filter/Export) in a SINGLE PASS and maps each to a core_flow entry:
#   {name, pages, priority, entity, action, ui_selector}
#
# This consolidates the 3 eliminated ontology patch markers into one clean
# scan. The detected core_flows drive scenario routing (P1-P7) in
# scenario_router.py via the `action` field.

# Button label patterns in TSX/JSX. Matches text content inside <Button> and
# <button> elements, including components with props (e.g., Ant Design Button).
# Captures the visible label text, skipping icon-only and whitespace-only labels.
#
# P-Fix-LabelLeak (Pattern D v1, 2026-08-04): Original regex `[^>]*` for
# attributes failed on `icon={<DeleteOutlined />}` — the `>` inside the `{...}`
# block prematurely closed the opening tag, causing the lazy `([^<]+?)` to
# capture the rest of the JSX as the label (e.g., `} onClick={handleDelete}>Remove`
# instead of just `Remove`). This leaked JSX into ontology.ui_selector, which
# then propagated to scenario_router params and case action text, causing 23
# dry_run failures.
#
# Fix: Use the same attribute pattern as fe_probe.py `_BUTTON_TEXT_RE`:
#   `(?:[^>{}]|{[^}]*})*` — allows `>` inside `{...}` blocks.
# Extended (Pattern D v2): support ONE level of nested braces to handle
#   `style={{ marginRight: 20 }}` (Ant Design inline style). Pattern:
#   `{(?:[^{}]|{[^{}]*})*}` matches `{...}` with one level of nesting.
# Also add `<CommonButton>` (custom wrapper) and post-process to strip inline
# JSX tags (icons) from the captured inner content, matching fe_probe behavior.
_BUTTON_LABEL_RE = re.compile(
    r"<(?:[Bb]utton|CommonButton)(?:[^>{}]|{(?:[^{}]|{[^{}]*})*})*>(.*?)</(?:[Bb]utton|CommonButton)>",
    re.DOTALL,
)
# Strip inline/leading JSX tags (icons) from captured button inner content.
_INLINE_JSX_TAG_RE = re.compile(r"<[^>]+/>")
_LEADING_JSX_TAG_RE = re.compile(r"^\s*<[^>]+>\s*")

# Action verb classification by keyword (case-insensitive substring match).
# Order matters: more specific keywords checked first. "Save"/"Submit" are
# treated as create-action submit buttons (P1) when paired with "Add"/"New"
# on the same page; standalone "Save" without an "Add" button is treated as
# edit (P2). This classification is resolved at scenario_router level, not here
# — here we emit one core_flow per detected action button.
_ACTION_KEYWORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("create", ("new", "add", "create")),
    ("edit", ("edit", "modify", "update")),
    ("delete", ("delete", "remove")),
    ("search", ("search", "find")),
    ("filter", ("filter", "refine")),
    ("export", ("export", "download")),
]


def _classify_action(label: str) -> Optional[str]:
    """Classify a button label into an action verb.

    Returns one of: create, edit, delete, search, filter, export.
    Returns None for labels that don't match any action keyword (e.g.,
    "Cancel", "Close", "Save", "OK" — these are not CRUD action triggers
    and don't produce a core_flow entry).
    """
    text = (label or "").lower().strip()
    if not text:
        return None
    for action, keywords in _ACTION_KEYWORDS:
        if any(k in text for k in keywords):
            return action
    return None


def _detect_core_flows_from_buttons(
    fe_src_path: Path,
) -> List[CoreFlow]:
    """Detect core flows from frontend action buttons in a single pass.

    Scans .tsx files for <Button>label</Button> patterns, classifies each
    button label by action keyword (Create/Edit/Delete/Search/Filter/Export),
    and maps each detected action button to a CoreFlow entry with:
      - name: "{Action} {Entity}" (e.g., "Create TestCase")
      - pages: [page_name] (the page containing the button)
      - priority: "P3" (default; scenario_router may re-rank)
      - entity: derived from page name (strip List/Detail/Edit/Create suffixes)
      - action: the classified action verb
      - ui_selector: the button label text (used by scenario_router for params)

    Deduplicates by (entity, action, page) so the same button detected
    multiple times in one page produces a single core_flow entry.

    Args:
        fe_src_path: frontend source root (e.g., ../Web/src)

    Returns:
        List of CoreFlow entries with action/ui_selector populated.
        Empty if FE source not found or no action buttons detected.
    """
    if not fe_src_path.exists():
        logger.debug("FE source dir not found: %s", fe_src_path)
        return []

    # Key: (entity, action, page) → CoreFlow (dedup)
    seen: Dict[Tuple[str, str, str], CoreFlow] = {}

    for src_file in fe_src_path.rglob("*.tsx"):
        if "node_modules" in src_file.parts:
            continue
        if src_file.name.endswith((".test.tsx", ".spec.tsx")):
            continue
        try:
            text = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        # Derive page name from file path (parent dir or filename)
        page_name = src_file.stem
        if page_name in ("index", "Index"):
            page_name = src_file.parent.name
        entity = _derive_entity_from_page(page_name)

        # Single-pass scan: extract all button labels and classify
        for m in _BUTTON_LABEL_RE.finditer(text):
            raw_inner = m.group(1)
            # Strip leading JSX tags like <PlusOutlined className="mr-1" />
            # and inline self-closing JSX tags (icons) from inner content.
            # This mirrors fe_probe.py's post-processing so ontology and
            # element_registry agree on button labels.
            raw_label = _LEADING_JSX_TAG_RE.sub("", raw_inner).strip()
            raw_label = _INLINE_JSX_TAG_RE.sub("", raw_label).strip()
            if not raw_label:
                continue
            # Skip labels that still contain JSX block (e.g. {expression})
            # or any JSX tag — these are not clean visible labels.
            if "<" in raw_label or "{" in raw_label:
                continue
            # Also skip non-ASCII labels (English-only rule).
            try:
                raw_label.encode("ascii")
            except UnicodeEncodeError:
                continue

            action = _classify_action(raw_label)
            if action is None:
                continue  # not an action button (Cancel/Save/OK/etc.)

            dedup_key = (entity, action, page_name)
            if dedup_key in seen:
                continue  # same (entity, action, page) already detected

            flow_name = f"{action.capitalize()} {entity}"
            seen[dedup_key] = CoreFlow(
                name=flow_name,
                pages=[page_name],
                priority="P3",
                entity=entity,
                action=action,  # type: ignore[arg-type]
                ui_selector=raw_label,
            )

    flows = sorted(seen.values(), key=lambda f: (f.entity or "", f.action or "", f.name))
    logger.info(
        "[ontology_inference] Detected %d core_flows from action buttons "
        "(%d pages scanned)",
        len(flows),
        len({f.pages[0] for f in flows if f.pages}),
    )
    return flows


# ── L2 LLM Ontology Inference (Phase 1 — spec §0.4 L2) ────────────────────
#
# LLM-based document→ontology extraction. When --llm-augmented is on AND
# AzureOpenAIClient is configured, this function calls LLM to extract
# cross_object_flows and core_flows from PRD/user-story documents.
#
# Per spec §0.6.1: output goes to inferred_ontology.json (per-run file,
# NOT canonical ontology.yaml). Per spec §0.6.2: all LLM artifacts tagged
# source:"llm" for auto-merge revert.
#
# When llm_client is None or not configured → returns empty dict (rule-based
# path unaffected, per spec §4 Principle 1).

def infer_from_documents(
    doc_path: str,
    llm_client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Infer ontology triples from documents via LLM (L2 plugin).

    Per spec §0.4 L2: LLM parses PRD/user-story documents → extract
    cross_object_flows and core_flows that regex/AST cannot parse.

    Args:
        doc_path: Path to documents directory (PRD, user stories, etc.).
            If empty or doesn't exist, returns empty dict.
        llm_client: AzureOpenAIClient instance. If None or not configured,
            returns empty dict (rule-based path unaffected, per spec
            §4 Principle 1).

    Returns:
        Dict with keys:
          - cross_object_flows: List of flow dicts (parent_entity,
            child_entity, relationship_type)
          - core_flows: List of flow dicts (name, pages, priority)
          - source: "llm" (per spec §0.6.2 — for auto-merge revert)
          - confidence: 0.0-1.0 (LLM confidence estimate)
          - doc_count: Number of documents processed

        Empty dict when llm_client is None or not configured.
    """
    # Per spec §4 Principle 1: when LLM is unavailable, return empty dict
    # (rule-based path unaffected — no regression).
    if llm_client is None:
        logger.debug(
            "[L2] infer_from_documents — llm_client is None, returning "
            "empty dict (rule-based path)"
        )
        return {}

    # Check if the client is configured (has env vars set)
    if hasattr(llm_client, "is_configured") and not llm_client.is_configured():
        logger.debug(
            "[L2] infer_from_documents — llm_client not configured, "
            "returning empty dict (rule-based path)"
        )
        return {}

    # Validate doc_path
    if not doc_path:
        logger.warning(
            "[L2] infer_from_documents — doc_path is empty, returning "
            "empty dict"
        )
        return {}

    docs_dir = Path(doc_path)
    if not docs_dir.exists():
        logger.warning(
            "[L2] infer_from_documents — doc_path does not exist: %s",
            doc_path,
        )
        return {}

    # Collect document texts (markdown, txt)
    doc_texts: List[str] = []
    for doc_file in sorted(docs_dir.rglob("*.md")):
        if "node_modules" in doc_file.parts:
            continue
        try:
            text = doc_file.read_text(encoding="utf-8", errors="ignore")
            if len(text) > 50:
                doc_texts.append(f"--- {doc_file.name} ---\n{text}")
        except OSError:
            continue
    for doc_file in sorted(docs_dir.rglob("*.txt")):
        if "node_modules" in doc_file.parts:
            continue
        try:
            text = doc_file.read_text(encoding="utf-8", errors="ignore")
            if len(text) > 50:
                doc_texts.append(f"--- {doc_file.name} ---\n{text}")
        except OSError:
            continue

    if not doc_texts:
        logger.info(
            "[L2] infer_from_documents — no documents found in %s, "
            "returning empty flows", doc_path,
        )
        return {
            "cross_object_flows": [],
            "core_flows": [],
            "source": "llm",
            "confidence": 0.0,
            "doc_count": 0,
        }

    # Build LLM prompt for ontology extraction
    combined_docs = "\n\n".join(doc_texts[:10])  # limit to 10 docs
    prompt = (
        "Analyze the following business documents and extract ontology "
        "information. Return a JSON object with two keys:\n"
        "1. \"cross_object_flows\": array of objects with keys "
        "parent_entity, child_entity, relationship_type (one_to_many or "
        "one_to_one).\n"
        "2. \"core_flows\": array of objects with keys name, pages (array "
        "of page names), priority (P1-P5).\n\n"
        f"Documents:\n{combined_docs}"
    )

    # Call LLM (per spec §4 Principle 6: never raises — returns "" on failure)
    response = llm_client(prompt, context="ontology_inference")
    if not response:
        logger.warning(
            "[L2] infer_from_documents — LLM returned empty response, "
            "returning empty flows"
        )
        return {
            "cross_object_flows": [],
            "core_flows": [],
            "source": "llm",
            "confidence": 0.0,
            "doc_count": len(doc_texts),
        }

    # Parse LLM response as JSON
    try:
        parsed = json.loads(response)
        cross_object_flows = parsed.get("cross_object_flows", [])
        core_flows = parsed.get("core_flows", [])
        if not isinstance(cross_object_flows, list):
            cross_object_flows = []
        if not isinstance(core_flows, list):
            core_flows = []
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(
            "[L2] infer_from_documents — failed to parse LLM response as "
            "JSON: %s. Returning empty flows.", e,
        )
        return {
            "cross_object_flows": [],
            "core_flows": [],
            "source": "llm",
            "confidence": 0.0,
            "doc_count": len(doc_texts),
        }

    # Rule-based post-validation: filter out entries with empty required fields
    valid_cross_flows = [
        f for f in cross_object_flows
        if isinstance(f, dict)
        and f.get("parent_entity")
        and f.get("child_entity")
    ]
    valid_core_flows = [
        f for f in core_flows
        if isinstance(f, dict) and f.get("name")
    ]

    logger.info(
        "[L2] infer_from_documents — extracted %d cross_object_flows, "
        "%d core_flows from %d documents",
        len(valid_cross_flows), len(valid_core_flows), len(doc_texts),
    )

    return {
        "cross_object_flows": valid_cross_flows,
        "core_flows": valid_core_flows,
        "source": "llm",  # per spec §0.6.2 — for auto-merge revert
        "confidence": 0.7,  # medium confidence (LLM output, rule-validated)
        "doc_count": len(doc_texts),
    }
