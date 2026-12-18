"""Antd split-table detector (M7, first registered detector).

Detects Ant Design tables that are split by horizontal/vertical scroll.
The runtime DOM signature: a single ``.ant-table-body`` container holds
*more than one* ``<table>`` element (antd emits a separate ``<table>``
per fixed/fluid column group when ``scroll.x`` is set, and a separate
header/body split when ``scroll.y`` is set).

This is the DOM/runtime counterpart of the source-level
``snapshot_builder.detect_component_layout`` scan (which reads
``scroll={{ y: N }}`` from ``.tsx``). When the source scan is unavailable
(e.g. third-party pages with no source access), this detector still
catches the quirk from the rendered HTML so the harness can route to the
``_locate_cell`` fallback (P-Fix-SplitTableCell territory) instead of
failing the selector.

Implementation:
    Uses the stdlib :mod:`html.parser` (no external dependency, consistent
    with the harness's dependency-free convention). A small state machine
    tracks when we are inside a ``.ant-table-body`` element and counts
    ``<table>`` start tags within it.
"""
from __future__ import annotations

import logging
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional

from semantic_harness._40_layout.layout_detector_registry import (
    LayoutDetector,
    LayoutIssue,
)

logger = logging.getLogger(__name__)


class _AntdTableBodyScanner(HTMLParser):
    """Single-pass HTML scanner that counts ``<table>`` tags inside each
    ``.ant-table-body`` container.

    Tracks the container's opening tag so the matching close tag is
    detected via a depth counter (only the same tag name affects depth,
    so non-container tags do not prematurely "close" the container).
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # Tag of the body container currently being scanned (e.g. "div"),
        # or None when not inside one.
        self._container_tag: Optional[str] = None
        # Nesting depth of the container's own tag (1 = the container
        # itself, >1 = nested same-tag elements).
        self._container_depth: int = 0
        # One table-count per body container encountered, in document order.
        self.table_counts: List[int] = []

    # -- HTMLParser hooks ------------------------------------------------

    def handle_starttag(self, tag: str, attrs: List[tuple]) -> None:
        if self._container_tag is not None:
            # Already inside a body container — count tables and track
            # nesting of the container's own tag so we can find its close.
            if tag == "table":
                self.table_counts[-1] += 1
            if tag == self._container_tag:
                self._container_depth += 1
            return

        # Not yet inside a body container — look for the .ant-table-body
        # class on the next opening tag.
        class_attr = dict(attrs).get("class") or ""
        if "ant-table-body" in class_attr.split():
            self._container_tag = tag
            self._container_depth = 1
            self.table_counts.append(0)

    def handle_startendtag(self, tag: str, attrs: List[tuple]) -> None:
        # XHTML-style self-closing tags (e.g. <table/>). Rare for real
        # antd output, but handle so a self-closed table is still counted.
        if self._container_tag is not None and tag == "table":
            self.table_counts[-1] += 1

    def handle_endtag(self, tag: str) -> None:
        if self._container_tag is None:
            return
        if tag == self._container_tag:
            self._container_depth -= 1
            if self._container_depth <= 0:
                # Container closed — ready to find the next one.
                self._container_tag = None
                self._container_depth = 0


class AntdSplitTableDetector(LayoutDetector):
    """Detect antd tables split by scroll (multiple ``<table>`` in one
    ``.ant-table-body``).

    Returns a single :class:`LayoutIssue` (``issue_type="antd_split_table"``)
    when at least one ``.ant-table-body`` container holds 2+ ``<table>``
    elements. The evidence dict reports per-container counts so the
    consumer knows how many split tables were found.
    """

    name = "antd_split_table_detector"

    #: Minimum number of <table> elements inside one .ant-table-body to
    #: count as a split-table quirk.
    _MIN_TABLES_FOR_SPLIT = 2

    def detect(
        self,
        page_html: str,
        semantic_layer: Optional[Dict[str, Any]] = None,
    ) -> Optional[LayoutIssue]:
        if not page_html:
            return None

        scanner = _AntdTableBodyScanner()
        try:
            scanner.feed(page_html)
            scanner.close()
        except Exception as exc:  # noqa: BLE001 — defensive, log + skip
            logger.debug(
                "[antd-split-table] HTML parse failed: %s", exc
            )
            return None

        # Only containers that actually held a split are interesting.
        split_counts = [
            c for c in scanner.table_counts if c >= self._MIN_TABLES_FOR_SPLIT
        ]
        if not split_counts:
            return None

        evidence: Dict[str, Any] = {
            "split_table_body_count": len(split_counts),
            "table_counts_per_body": scanner.table_counts,
            "max_tables_in_one_body": max(scanner.table_counts),
        }
        # Best-effort: surface the page name from the semantic layer if the
        # caller passed one. Not required — detectors stay decoupled from
        # the exact semantic-layer schema.
        if semantic_layer and isinstance(semantic_layer, dict):
            page = semantic_layer.get("page") or semantic_layer.get("page_name")
            if page:
                evidence["page"] = page

        return LayoutIssue(
            issue_type="antd_split_table",
            message=(
                f"antd split-table detected: {len(split_counts)} .ant-table-body "
                f"container(s) hold >= {self._MIN_TABLES_FOR_SPLIT} <table> elements "
                f"(max={max(scanner.table_counts)}); route to _locate_cell fallback"
            ),
            detector_name=self.name,
            evidence=evidence,
        )
