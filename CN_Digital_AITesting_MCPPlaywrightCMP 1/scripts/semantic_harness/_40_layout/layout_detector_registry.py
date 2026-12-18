"""Extensible layout-detector registry (M7).

Provides the registry pattern for DOM/runtime component-layout detectors.

A *layout detector* is a small object that implements::

    detect(page_html: str, semantic_layer: Optional[dict] = None)
        -> Optional[LayoutIssue]

The registry runs every registered detector against the same input and
collects the issues. New detectors are registered at import time (or
lazily) without touching existing ones — the harness can grow layout
awareness incrementally.

Usage::

    from semantic_harness._40_layout.layout_detector_registry import (
        get_default_registry,
    )

    issues = get_default_registry().detect_all(page_html, semantic_layer)
    for issue in issues:
        logger.warning("[layout] %s: %s", issue.issue_type, issue.message)

Idempotency:
    Detectors are pure read functions — the same input yields the same
    output. ``detect_all`` does not mutate its arguments.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class LayoutIssue:
    """A single layout quirk found by a detector.

    Attributes:
        issue_type: Stable machine-readable id (e.g. ``"antd_split_table"``).
            Mirrors the layout strings already stamped by the source-level
            ``snapshot_builder.detect_component_layout`` so consumers can
            switch on one vocabulary.
        message: Human-readable summary of the quirk.
        detector_name: Name of the detector that produced the issue (for
            logging / attribution).
        evidence: Free-form dict of supporting details (counts, selectors,
            page name, etc.). Detectors are free to populate this.
    """

    issue_type: str
    message: str
    detector_name: str
    evidence: Dict[str, Any] = field(default_factory=dict)


class LayoutDetector(ABC):
    """Base class / interface for all layout detectors."""

    #: Stable name used for attribution in :class:`LayoutIssue.detector_name`.
    name: str = "layout_detector"

    @abstractmethod
    def detect(
        self,
        page_html: str,
        semantic_layer: Optional[Dict[str, Any]] = None,
    ) -> Optional[LayoutIssue]:
        """Inspect ``page_html`` for this detector's layout quirk.

        Args:
            page_html: Rendered (runtime) HTML of the page. May be empty;
                detectors should return ``None`` on empty/missing input.
            semantic_layer: Optional snapshot/semantic-layer dict for extra
                context (e.g. page name, container selector). Detectors may
                ignore it.

        Returns:
            A :class:`LayoutIssue` when the quirk is present, else ``None``.
        """
        raise NotImplementedError


class LayoutDetectorRegistry:
    """Ordered registry of layout detectors.

    Detectors are run in registration order. The first detector that
    reports an issue for a given quirk "owns" that issue; later detectors
    are still run so multiple distinct quirks can surface together.
    """

    def __init__(self) -> None:
        self._detectors: List[LayoutDetector] = []

    def register(self, detector: LayoutDetector) -> None:
        """Append a detector to the end of the run order."""
        if not isinstance(detector, LayoutDetector):
            raise TypeError(
                f"detector must be a LayoutDetector, got {type(detector).__name__}"
            )
        logger.debug("[layout-registry] registered detector: %s", detector.name)
        self._detectors.append(detector)

    @property
    def detectors(self) -> List[LayoutDetector]:
        """Return a shallow copy of the registered detectors (read-only)."""
        return list(self._detectors)

    def detect_all(
        self,
        page_html: str,
        semantic_layer: Optional[Dict[str, Any]] = None,
    ) -> List[LayoutIssue]:
        """Run every registered detector and collect non-``None`` issues.

        A detector raising is logged and skipped (one bad detector must not
        break the whole layout pass). Returns issues in detector order.
        """
        issues: List[LayoutIssue] = []
        if not page_html:
            return issues
        for detector in self._detectors:
            try:
                issue = detector.detect(page_html, semantic_layer)
            except Exception as exc:  # noqa: BLE001 — defensive isolation
                logger.warning(
                    "[layout-registry] detector %s raised: %s",
                    getattr(detector, "name", type(detector).__name__),
                    exc,
                )
                continue
            if issue is not None:
                issues.append(issue)
        return issues


# ── Default registry (lazily pre-registered with the antd detector) ──────
#
# Lazy import breaks the import cycle: antd_split_table_detector imports
# LayoutIssue/LayoutDetector from this module, so this module must not
# import it at module load time.
_default_registry: Optional[LayoutDetectorRegistry] = None


def get_default_registry() -> LayoutDetectorRegistry:
    """Return the shared default registry, creating it on first use.

    The antd split-table detector is registered first (matches the source-
    level precedence in ``snapshot_builder.detect_component_layout``, where
    ``antd_split_table`` takes precedence over ``virtualized_table``).
    """
    global _default_registry
    if _default_registry is None:
        _default_registry = LayoutDetectorRegistry()
        from semantic_harness._40_layout.antd_split_table_detector import (
            AntdSplitTableDetector,
        )

        _default_registry.register(AntdSplitTableDetector())
    return _default_registry
