"""Documentation discovery — spec §13.20.4 (Layer 0.5).

Finds requirement documents (.md/.docx/.txt) in a project source tree.
NOT every .md is a requirement doc — apply strict inclusion/exclusion filters.

Include rules (any one matches → include):
  - File lives in a `docs/` folder (any depth)
  - Filename contains: spec|rule|business|feature|architecture|variable|workflow|process
    (case-insensitive)
  - File has > 50 lines AND contains "if|when|must|shall|rule|validate" keywords
  - File contains a markdown table (rules in tabular form)
  - File lives in `archive/old-versions/` (legacy rules still apply)

Exclude rules (any one matches → exclude, even if include matches):
  - File under node_modules/
  - File is README-only (project tagline, < 50 lines, no table, no keywords)
  - File is CHANGELOG.md / LICENSE
  - File looks auto-generated (header contains "auto-generated" / "do not edit")
  - File is a build config doc (vite.config.js, webpack.config.js comments, etc.)

Output: `doc_sources_index.json` listing every analyzed doc with reason.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── Filename keyword filter (spec §13.20.4) ────────────────────────────────
_FILENAME_KEYWORDS = (
    "spec", "rule", "business", "feature", "architecture",
    "variable", "workflow", "process",
)

# ── Content keyword filter (spec §13.20.4) ─────────────────────────────────
# Match if the doc contains normative language (if/when/must/shall/rule/validate)
_CONTENT_KEYWORDS = (
    "if", "when", "must", "shall", "rule", "validate",
)

# ── Excluded filenames (exact, case-insensitive) ───────────────────────────
_EXCLUDED_FILENAMES = {
    "changelog.md", "license", "license.md", "license.txt",
    "package.json", "package-lock.json",
}

# ── Excluded folder names ───────────────────────────────────────────────────
_EXCLUDED_FOLDER_NAMES = {
    "node_modules", ".git", ".vscode", ".idea", "dist", "build",
    "__pycache__", ".pytest_cache", ".trae",
}

# ── Auto-generated markers ──────────────────────────────────────────────────
_AUTO_GEN_MARKERS = (
    "auto-generated", "do not edit", "automatically generated",
    "this file was generated",
)

# ── Markdown table row regex (| col1 | col2 |) ─────────────────────────────
_MD_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)

# ── Minimum line count for content-keyword path ─────────────────────────────
_MIN_LINES = 50


@dataclass
class DocSourceEntry:
    """One entry in the doc_sources_index.json — one per analyzed file."""
    path: str
    included: bool
    reason: str
    line_count: int = 0
    has_table: bool = False
    has_content_keyword: bool = False
    filename_keyword_matched: Optional[str] = None
    in_docs_folder: bool = False
    in_archive_folder: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DocDiscoveryResult:
    """Result of `find_requirement_docs` — list of entries + included paths."""
    project_src_path: str
    total_scanned: int
    total_included: int
    total_excluded: int
    entries: List[DocSourceEntry] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_src_path": self.project_src_path,
            "total_scanned": self.total_scanned,
            "total_included": self.total_included,
            "total_excluded": self.total_excluded,
            "entries": [e.to_dict() for e in self.entries],
        }

    def included_paths(self) -> List[str]:
        return [e.path for e in self.entries if e.included]

    def save(self, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


# ── Helpers ─────────────────────────────────────────────────────────────────

def _is_excluded_folder(path: Path, root: Path) -> bool:
    """True if path lives under any _EXCLUDED_FOLDER_NAMES."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return False
    for part in rel.parts:
        if part.lower() in _EXCLUDED_FOLDER_NAMES:
            return True
    return False


def _is_in_docs_folder(path: Path, root: Path) -> bool:
    """True if any parent folder is named `docs` or `archive`."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return False
    for part in rel.parts[:-1]:
        if part.lower() == "docs":
            return True
    return False


def _is_in_archive_folder(path: Path, root: Path) -> bool:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return False
    parts_lower = [p.lower() for p in rel.parts[:-1]]
    return "archive" in parts_lower or "old-versions" in parts_lower


def _filename_keyword_match(filename: str) -> Optional[str]:
    name_lower = filename.lower()
    for kw in _FILENAME_KEYWORDS:
        if kw in name_lower:
            return kw
    return None


def _looks_auto_generated(text: str) -> bool:
    head = text[:500].lower()
    return any(marker in head for marker in _AUTO_GEN_MARKERS)


def _has_markdown_table(text: str) -> bool:
    # At least 2 consecutive table rows (header + separator + data)
    matches = _MD_TABLE_ROW_RE.findall(text)
    return len(matches) >= 2


def _has_content_keyword(text: str) -> bool:
    text_lower = text.lower()
    return any(kw in text_lower for kw in _CONTENT_KEYWORDS)


def _is_readme_only(path: Path, text: str) -> bool:
    """README.md is excluded IF: < 50 lines AND no table AND no normative keywords."""
    if path.name.lower() != "readme.md":
        return False
    line_count = text.count("\n") + 1
    if line_count >= _MIN_LINES:
        return False
    if _has_markdown_table(text):
        return False
    if _has_content_keyword(text):
        return False
    return True


# ── Main entry ──────────────────────────────────────────────────────────────

def find_requirement_docs(
    project_src_path: Path,
    *,
    extensions: tuple = (".md", ".docx", ".txt"),
) -> DocDiscoveryResult:
    """Scan project_src_path for requirement documents.

    Args:
        project_src_path: Root of the project source tree to scan.
        extensions: File extensions to consider (default: .md/.docx/.txt).

    Returns:
        DocDiscoveryResult with one entry per scanned file.
    """
    project_src_path = Path(project_src_path)
    result = DocDiscoveryResult(
        project_src_path=str(project_src_path),
        total_scanned=0,
        total_included=0,
        total_excluded=0,
    )

    if not project_src_path.exists():
        logger.warning("project_src_path does not exist: %s", project_src_path)
        return result

    for path in project_src_path.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in extensions:
            continue

        # Skip files in excluded folders
        if _is_excluded_folder(path, project_src_path):
            continue

        # Skip excluded filenames
        if path.name.lower() in _EXCLUDED_FILENAMES:
            continue

        result.total_scanned += 1

        entry = _classify_file(path, project_src_path)
        result.entries.append(entry)
        if entry.included:
            result.total_included += 1
        else:
            result.total_excluded += 1

    logger.info(
        "Doc discovery: scanned=%d, included=%d, excluded=%d",
        result.total_scanned, result.total_included, result.total_excluded,
    )
    return result


def _classify_file(path: Path, root: Path) -> DocSourceEntry:
    """Classify a single file as included or excluded with reason."""
    entry = DocSourceEntry(
        path=str(path),
        included=False,
        reason="",
    )

    # Read text (best effort — .docx is binary, skip for now)
    text = ""
    if path.suffix.lower() == ".docx":
        # .docx support requires python-docx — skip with note (Phase 2)
        entry.reason = "excluded: .docx not supported in Phase 1 (only .md/.txt)"
        return entry
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        entry.reason = f"excluded: read error ({e})"
        return entry

    entry.line_count = text.count("\n") + 1
    entry.has_table = _has_markdown_table(text)
    entry.has_content_keyword = _has_content_keyword(text)
    entry.filename_keyword_matched = _filename_keyword_match(path.name)
    entry.in_docs_folder = _is_in_docs_folder(path, root)
    entry.in_archive_folder = _is_in_archive_folder(path, root)

    # ── Exclusion rules (highest priority) ──────────────────────────────────
    if _is_readme_only(path, text):
        entry.reason = "excluded: README-only (< 50 lines, no table, no keywords)"
        return entry

    if _looks_auto_generated(text):
        entry.reason = "excluded: auto-generated (header marker)"
        return entry

    # ── Inclusion rules (any one match → include) ───────────────────────────
    if entry.in_docs_folder:
        entry.included = True
        entry.reason = "included: lives in docs/ folder"
        return entry

    if entry.in_archive_folder:
        entry.included = True
        entry.reason = "included: lives in archive/old-versions/ (legacy rules)"
        return entry

    if entry.filename_keyword_matched:
        entry.included = True
        entry.reason = (
            f"included: filename contains keyword "
            f"'{entry.filename_keyword_matched}'"
        )
        return entry

    if entry.has_table:
        entry.included = True
        entry.reason = "included: contains markdown table (rules in tabular form)"
        return entry

    if entry.line_count > _MIN_LINES and entry.has_content_keyword:
        entry.included = True
        entry.reason = (
            f"included: >{_MIN_LINES} lines AND contains normative keyword "
            f"(if/when/must/shall/rule/validate)"
        )
        return entry

    # ── Default: exclude ────────────────────────────────────────────────────
    entry.reason = (
        f"excluded: does not meet any inclusion rule "
        f"(lines={entry.line_count}, has_table={entry.has_table}, "
        f"has_keyword={entry.has_content_keyword})"
    )
    return entry


# ── CLI entry ───────────────────────────────────────────────────────────────

def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Find requirement docs in project source tree.")
    parser.add_argument("project_src_path", type=Path, help="Project source root to scan")
    parser.add_argument("--output", type=Path, default=Path("doc_sources_index.json"),
                        help="Output JSON path (default: doc_sources_index.json)")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    result = find_requirement_docs(args.project_src_path)
    result.save(args.output)
    print(f"Scanned: {result.total_scanned}")
    print(f"Included: {result.total_included}")
    print(f"Excluded: {result.total_excluded}")
    print(f"Index written to: {args.output}")


if __name__ == "__main__":
    main()
