"""Markdown parser — spec §13.20.3 (Stage 1 helper).

Parses markdown text into structured sections:
  - Headings (##/###) with hierarchy
  - Tables (| col1 | col2 |)
  - Numbered/bulleted lists
  - Code blocks (```...```)

No external dependencies — uses stdlib regex only.
(markdown-it-py is optional; we keep the harness dependency-free for Phase 1.)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


# ── Regexes ─────────────────────────────────────────────────────────────────

_HEADING_RE = re.compile(
    r"^(#{1,6})\s+(.+?)\s*$",
    re.MULTILINE,
)

_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?[\s\-:]+\|[\s\-:|\-]+\|?\s*$")

_LIST_ITEM_RE = re.compile(
    r"^\s*(?P<marker>\d+\.|[-*+])\s+(?P<text>.+?)\s*$",
    re.MULTILINE,
)

_CODE_FENCE_RE = re.compile(
    r"^```(?P<lang>[\w+-]*)\s*\n(?P<content>.*?)^```\s*$",
    re.MULTILINE | re.DOTALL,
)


@dataclass
class Heading:
    """A markdown heading."""
    level: int  # 1-6 (number of #)
    text: str
    line: int  # 1-based line number in source
    children: List["Heading"] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "level": self.level,
            "text": self.text,
            "line": self.line,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass
class Table:
    """A markdown table."""
    headers: List[str]
    rows: List[List[str]]
    line: int  # 1-based start line

    def to_dict(self) -> Dict[str, Any]:
        return {
            "headers": self.headers,
            "rows": self.rows,
            "line": self.line,
        }


@dataclass
class ListItem:
    """A list item (numbered or bulleted)."""
    text: str
    ordered: bool  # True if numbered, False if bulleted
    indent: int  # indent level (spaces/2)
    line: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "ordered": self.ordered,
            "indent": self.indent,
            "line": self.line,
        }


@dataclass
class ListBlock:
    """A contiguous list (consecutive list items)."""
    items: List[ListItem]
    ordered: bool
    line: int  # 1-based start line

    def to_dict(self) -> Dict[str, Any]:
        return {
            "items": [i.to_dict() for i in self.items],
            "ordered": self.ordered,
            "line": self.line,
        }


@dataclass
class CodeBlock:
    """A fenced code block."""
    lang: str  # language tag (empty if none)
    content: str
    line: int  # 1-based start line

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lang": self.lang,
            "content": self.content,
            "line": self.line,
        }


@dataclass
class ParsedMarkdown:
    """Result of parsing a markdown document."""
    headings: List[Heading] = field(default_factory=list)
    tables: List[Table] = field(default_factory=list)
    list_blocks: List[ListBlock] = field(default_factory=list)
    code_blocks: List[CodeBlock] = field(default_factory=list)
    paragraphs: List[str] = field(default_factory=list)  # plain text paragraphs

    def to_dict(self) -> Dict[str, Any]:
        return {
            "headings": [h.to_dict() for h in self.headings],
            "tables": [t.to_dict() for t in self.tables],
            "list_blocks": [l.to_dict() for l in self.list_blocks],
            "code_blocks": [c.to_dict() for c in self.code_blocks],
            "paragraphs": self.paragraphs,
        }


# ── Helpers ─────────────────────────────────────────────────────────────────

def _line_number_at(text: str, pos: int) -> int:
    """Return 1-based line number of byte/char position `pos` in text."""
    return text.count("\n", 0, pos) + 1


def _split_table_row(row: str) -> List[str]:
    """Split a table row `| a | b | c |` into ['a', 'b', 'c']."""
    # Strip leading/trailing pipe, then split on |
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [cell.strip() for cell in s.split("|")]


# ── Parsers ─────────────────────────────────────────────────────────────────

def parse_headings(text: str) -> List[Heading]:
    """Extract all markdown headings (##/### etc)."""
    headings: List[Heading] = []
    for match in _HEADING_RE.finditer(text):
        level = len(match.group(1))
        heading_text = match.group(2).strip()
        line = _line_number_at(text, match.start())
        headings.append(Heading(level=level, text=heading_text, line=line))
    return headings


def build_heading_tree(headings: List[Heading]) -> List[Heading]:
    """Build nested heading tree from flat list (assign children)."""
    roots: List[Heading] = []
    stack: List[Heading] = []  # current ancestor chain
    for h in headings:
        # Pop stack until we find a parent with strictly smaller level
        while stack and stack[-1].level >= h.level:
            stack.pop()
        if not stack:
            roots.append(h)
        else:
            stack[-1].children.append(h)
        stack.append(h)
    return roots


def parse_tables(text: str) -> List[Table]:
    """Extract markdown tables (header + separator + data rows)."""
    tables: List[Table] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not _TABLE_ROW_RE.match(line):
            i += 1
            continue
        # Possible table start — need header + separator + at least 1 data row
        if i + 1 >= len(lines):
            i += 1
            continue
        next_line = lines[i + 1]
        if not _TABLE_SEPARATOR_RE.match(next_line):
            i += 1
            continue
        # Found a table: header is line i, separator is i+1, data starts at i+2
        headers = _split_table_row(line)
        rows: List[List[str]] = []
        j = i + 2
        while j < len(lines) and _TABLE_ROW_RE.match(lines[j]):
            rows.append(_split_table_row(lines[j]))
            j += 1
        if rows:  # only count as table if there's at least 1 data row
            tables.append(Table(
                headers=headers,
                rows=rows,
                line=i + 1,  # 1-based
            ))
        i = j
    return tables


def parse_list_blocks(text: str) -> List[ListBlock]:
    """Extract contiguous list blocks (numbered or bulleted)."""
    blocks: List[ListBlock] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        match = _LIST_ITEM_RE.match(lines[i])
        if not match:
            i += 1
            continue
        # Found list start
        block_items: List[ListItem] = []
        block_ordered = match.group("marker").endswith(".")
        block_start_line = i + 1
        while i < len(lines):
            m = _LIST_ITEM_RE.match(lines[i])
            if not m:
                # Allow one blank line inside list, otherwise end block
                if lines[i].strip() == "" and i + 1 < len(lines) and _LIST_ITEM_RE.match(lines[i + 1]):
                    i += 1
                    continue
                break
            marker = m.group("marker")
            text_val = m.group("text")
            indent = len(lines[i]) - len(lines[i].lstrip())
            ordered = marker.endswith(".")
            block_items.append(ListItem(
                text=text_val,
                ordered=ordered,
                indent=indent,
                line=i + 1,
            ))
            i += 1
        if block_items:
            blocks.append(ListBlock(
                items=block_items,
                ordered=block_ordered,
                line=block_start_line,
            ))
    return blocks


def parse_code_blocks(text: str) -> List[CodeBlock]:
    """Extract fenced code blocks (```lang ... ```)."""
    blocks: List[CodeBlock] = []
    for match in _CODE_FENCE_RE.finditer(text):
        lang = match.group("lang") or ""
        content = match.group("content")
        line = _line_number_at(text, match.start())
        blocks.append(CodeBlock(lang=lang, content=content, line=line))
    return blocks


def parse_paragraphs(text: str) -> List[str]:
    """Extract plain-text paragraphs (text outside headings/tables/lists/code)."""
    # Remove code blocks first (so their content isn't treated as paragraphs)
    text_no_code = _CODE_FENCE_RE.sub("", text)
    # Remove table rows
    text_no_tables = _TABLE_ROW_RE.sub("", text_no_code)
    # Remove headings
    text_no_headings = _HEADING_RE.sub("", text_no_tables)
    # Remove list items
    text_no_lists = _LIST_ITEM_RE.sub("", text_no_headings)

    paragraphs: List[str] = []
    for block in re.split(r"\n\s*\n", text_no_lists):
        block = block.strip()
        if len(block) < 20:  # skip short fragments
            continue
        if not any(c.isalpha() for c in block):  # skip non-text
            continue
        paragraphs.append(block)
    return paragraphs


# ── Top-level entry ─────────────────────────────────────────────────────────

def parse_markdown(text: str) -> ParsedMarkdown:
    """Parse markdown text into structured sections."""
    return ParsedMarkdown(
        headings=parse_headings(text),
        tables=parse_tables(text),
        list_blocks=parse_list_blocks(text),
        code_blocks=parse_code_blocks(text),
        paragraphs=parse_paragraphs(text),
    )


def find_section_for_line(headings: List[Heading], line: int) -> str:
    """Find the heading text that governs a given line number.

    Returns the text of the most recent heading before `line`, or "" if none.
    """
    current = ""
    for h in headings:
        if h.line <= line:
            current = h.text
        else:
            break
    return current


# ── CLI entry ───────────────────────────────────────────────────────────────

def main() -> None:
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Parse a markdown file.")
    parser.add_argument("md_file", help="Path to .md file")
    parser.add_argument("--output", help="Output JSON path (default: stdout)")
    args = parser.parse_args()

    from pathlib import Path
    text = Path(args.md_file).read_text(encoding="utf-8", errors="replace")
    parsed = parse_markdown(text)

    out = parsed.to_dict()
    if args.output:
        Path(args.output).write_text(
            json.dumps(out, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Written to {args.output}")
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
