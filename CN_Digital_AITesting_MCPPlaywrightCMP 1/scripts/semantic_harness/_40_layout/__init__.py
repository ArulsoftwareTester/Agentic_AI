"""Layer 4.0: Extensible component-layout detector registry (M7).

DOM/runtime-level layout-quirk detection. Each detector inspects the
rendered page HTML (and optionally the semantic layer) for a specific
component-library layout pattern that affects selector strategies, and
returns a :class:`LayoutIssue` describing the quirk so the harness can
pick the right fallback (e.g. ``antd_split_table`` → ``_locate_cell``
fix territory).

Contrast with ``_65_dryrun/snapshot_builder.detect_component_layout``,
which is a *source-level* scan (reads ``.tsx`` for ``scroll={{ y }}``).
The registry here operates on *rendered* HTML and is extensible: new
detectors are added via :meth:`LayoutDetectorRegistry.register` without
modifying existing detectors (open/closed principle).

Default registry: :func:`get_default_registry` lazily pre-registers the
antd split-table detector as the first detector.
"""
