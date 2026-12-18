"""Ontology template library manager — spec
`ontology-llm-augmentation-and-scale` Phase 4 SubTask 4.2.

Manages the template library produced by SubTask 4.1
(``ontology_template_extractor.write_template_library``). Adds
versioning + diff comparison on top of the flat YAML layout produced
by the extractor.

Capabilities:
  1. **Versioning** — every template carries a semantic version
     (``major.minor``). ``update_template`` bumps the version and
     archives the previous version under
     ``<library>/versions/<template_id>/<old_version>.yaml`` so the
     full history is preserved and any past version can be retrieved.
  2. **Diff comparison** — structured (not text) diffs:
       - ``diff_templates(template_id, version_a, version_b)``
         compares two versions of one template (added / removed /
         modified fields with dot-notation paths).
       - ``diff_projects(library_a, library_b)`` compares two project
         libraries and reports templates only in A, only in B, and
         per-template version + content differences for templates
         present in both.
  3. **Library operations**:
       - ``list_templates()`` — list every template's metadata.
       - ``get_template(template_id, version=None)`` — fetch a specific
         template (latest when ``version`` is None, archived otherwise).
       - ``update_template(template_id, changes)`` — apply a deep merge
         of ``changes``, bump the version, archive the previous.
       - ``list_versions(template_id)`` — list every archived + current
         version of a template (sorted ascending).

Version bump policy:
  - **major** bump (1.0 → 2.0) when ``changes`` removes a top-level
    field that existed in the current template (breaking change). The
    sentinel for "remove this field" is a ``None`` value in
    ``changes`` for that key.
  - **minor** bump (1.0 → 1.1) otherwise (added / modified fields,
    non-breaking).

This is a STANDALONE tool — it does NOT modify the extractor or the
existing pipeline files. It operates only on the YAML files written by
``write_template_library``.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

logger = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────


def _to_hashable(value: Any) -> str:
    """Convert a value to a hashable string for set operations.

    Dicts / lists become canonical JSON (sorted keys); scalars become
    their ``str()`` representation. Used by the list-diff helper to
    compare list items that may be dicts (e.g. ``entity_properties``).
    """
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, default=str)
    return str(value)


def _diff_values(a: Any, b: Any, path: str = "") -> Dict[str, Dict[str, Any]]:
    """Recursively diff two values.

    Returns a dict with three buckets: ``added``, ``removed``,
    ``modified``. Paths use dot notation (``a.b.c``); list items use
    ``<path>[]`` for the set-based diff (positional changes are not
    reported element-wise — only items present in one side but not
    the other).
    """
    result: Dict[str, Dict[str, Any]] = {
        "added": {},
        "removed": {},
        "modified": {},
    }
    if a == b:
        return result

    # Both dicts → recurse key by key.
    if isinstance(a, dict) and isinstance(b, dict):
        keys = set(a) | set(b)
        for k in keys:
            subpath = f"{path}.{k}" if path else str(k)
            if k not in a:
                result["added"][subpath] = b[k]
            elif k not in b:
                result["removed"][subpath] = a[k]
            else:
                sub = _diff_values(a[k], b[k], subpath)
                for bucket in ("added", "removed", "modified"):
                    result[bucket].update(sub[bucket])
        return result

    # Both lists → set-based diff (added / removed items).
    if isinstance(a, list) and isinstance(b, list):
        a_hashes = {_to_hashable(x): x for x in a}
        b_hashes = {_to_hashable(x): x for x in b}
        a_only_keys = set(a_hashes) - set(b_hashes)
        b_only_keys = set(b_hashes) - set(a_hashes)
        label = f"{path}[]" if path else "[]"
        if a_only_keys:
            result["removed"][label] = [a_hashes[h] for h in a_only_keys]
        if b_only_keys:
            result["added"][label] = [b_hashes[h] for h in b_only_keys]
        # Same items, different order → mark modified (order changed).
        if not a_only_keys and not b_only_keys and a != b:
            order_label = f"{path}_order" if path else "order"
            result["modified"][order_label] = {"from": a, "to": b}
        return result

    # Scalars differ.
    result["modified"][path] = {"from": a, "to": b}
    return result


def _bump_version(current: str, breaking: bool) -> str:
    """Bump a ``major.minor`` version string.

    ``breaking=True``  → major bump (1.0 → 2.0).
    ``breaking=False`` → minor bump (1.0 → 1.1).
    """
    parts = str(current).split(".")
    major = int(parts[0]) if parts and parts[0].isdigit() else 0
    minor = (
        int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    )
    if breaking:
        return f"{major + 1}.0"
    return f"{major}.{minor + 1}"


def _version_sort_key(v: str) -> Tuple[int, int]:
    """Sort key for ``major.minor`` version strings (numerical)."""
    parts = str(v).split(".")
    try:
        major = int(parts[0])
    except (ValueError, IndexError):
        major = 0
    try:
        minor = int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        minor = 0
    return (major, minor)


def _yaml_dump(payload: Dict[str, Any]) -> str:
    """Dump a payload as YAML (utf-8 + sort_keys=False)."""
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def _yaml_load(path: Path) -> Dict[str, Any]:
    """Load a YAML file, returning an empty dict on missing / empty."""
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        return {}
    return data


def _is_breaking_change(
    current: Dict[str, Any], changes: Dict[str, Any],
) -> bool:
    """Determine whether ``changes`` is a breaking change.

    Breaking (major bump) when ``changes`` contains a top-level field
    whose value is ``None`` (the sentinel for "remove this field") and
    that field exists in the current template. Removing fields is the
    only breaking change this module recognises — added / modified
    fields are non-breaking (minor bump).
    """
    for key, new_val in changes.items():
        if new_val is None and key in current:
            return True
    return False


def _deep_merge(
    base: Dict[str, Any], overlay: Dict[str, Any], *, remove_none: bool,
) -> Dict[str, Any]:
    """Deep-merge ``overlay`` into ``base`` (returns a new dict).

    - For dict values present in both, recurse.
    - For list / scalar values, ``overlay`` replaces ``base`` (lists
      are not merged element-wise — too ambiguous).
    - When ``remove_none=True``, keys whose overlay value is ``None``
      are removed from the result (sentinel for "delete field"). This
      applies at every nesting level so a caller can remove nested
      keys by passing ``{"parent": {"child": None}}``.
    """
    result = dict(base)
    for key, new_val in overlay.items():
        if remove_none and new_val is None:
            result.pop(key, None)
            continue
        old_val = result.get(key)
        if isinstance(old_val, dict) and isinstance(new_val, dict):
            result[key] = _deep_merge(
                old_val, new_val, remove_none=remove_none,
            )
        else:
            result[key] = new_val
    return result


# ── TemplateLibraryManager ────────────────────────────────────────────


class TemplateLibraryManager:
    """Manages the ontology template library (versioning + diffs).

    Operates on the directory layout produced by
    ``ontology_template_extractor.write_template_library``:

        <library_dir>/
          ├── index.yaml              # latest template index
          ├── named_entity.yaml       # latest version of each template
          ├── owned_entity.yaml
          └── versions/               # archived old versions
              ├── named_entity/
              │   ├── 1.0.yaml
              │   └── 1.1.yaml
              └── owned_entity/
                  └── 1.0.yaml
    """

    def __init__(self, library_dir: Union[str, Path]):
        self.library_dir = Path(library_dir)
        self.versions_dir = self.library_dir / "versions"

    # ── Path helpers ──────────────────────────────────────────────────

    def _template_path(self, template_id: str) -> Path:
        """Path to the latest ``<template_id>.yaml``."""
        return self.library_dir / f"{template_id}.yaml"

    def _archive_path(self, template_id: str, version: str) -> Path:
        """Path to an archived version under ``versions/<id>/<v>.yaml``."""
        return self.versions_dir / template_id / f"{version}.yaml"

    def _index_path(self) -> Path:
        """Path to the library's ``index.yaml``."""
        return self.library_dir / "index.yaml"

    # ── Public API: read ──────────────────────────────────────────────

    def list_templates(self) -> List[Dict[str, Any]]:
        """List every template in the library (latest version only).

        Reads ``index.yaml`` and returns the ``templates`` list. When
        the index is absent, falls back to scanning the directory for
        ``<template_id>.yaml`` files (excluding ``versions/``).
        """
        index_data = _yaml_load(self._index_path())
        if index_data and "templates" in index_data:
            return list(index_data["templates"])

        if not self.library_dir.exists():
            return []
        entries: List[Dict[str, Any]] = []
        for p in sorted(self.library_dir.glob("*.yaml")):
            if p.name == "index.yaml":
                continue
            tmpl = _yaml_load(p)
            if not tmpl:
                continue
            entries.append({
                "template_id": tmpl.get("template_id", p.stem),
                "version": tmpl.get("version", "1.0"),
                "kind": tmpl.get("kind", ""),
                "source_project": tmpl.get("source_project", ""),
                "file": p.name,
            })
        return entries

    def get_template(
        self, template_id: str, version: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch a template by id.

        Args:
            template_id: e.g. ``"named_entity"``.
            version: when ``None``, return the latest version (from
                ``<library>/<id>.yaml``). When a version string is
                given, return that version — first looking in the
                archive (``versions/<id>/<version>.yaml``), then
                falling back to the latest file if the requested
                version matches the current one (the latest is not
                archived until the next update).

        Returns:
            The template dict, or ``None`` when not found.
        """
        if version is None:
            data = _yaml_load(self._template_path(template_id))
            return data if data else None

        # Specific version: check the archive first.
        archive_path = self._archive_path(template_id, version)
        if archive_path.exists():
            data = _yaml_load(archive_path)
            if data:
                return data

        # Fall back to the latest — the requested version may BE the
        # current one (the latest is not archived until the next update).
        latest = _yaml_load(self._template_path(template_id))
        if latest and str(latest.get("version", "1.0")) == str(version):
            return latest
        return None

    def list_versions(self, template_id: str) -> List[str]:
        """Return every version of ``template_id`` (sorted ascending).

        Includes the current (latest) version plus every archived
        version under ``versions/<template_id>/``. Versions are sorted
        numerically by ``(major, minor)``.
        """
        versions: List[str] = []
        latest = self.get_template(template_id)
        if latest:
            versions.append(str(latest.get("version", "1.0")))
        archive_dir = self.versions_dir / template_id
        if archive_dir.exists():
            for p in archive_dir.glob("*.yaml"):
                v = p.stem
                if v not in versions:
                    versions.append(v)
        return sorted(versions, key=_version_sort_key)

    # ── Public API: update ────────────────────────────────────────────

    def update_template(
        self, template_id: str, changes: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Apply ``changes`` to ``template_id`` and bump the version.

        ``changes`` is a (possibly nested) dict merged into the current
        template. To remove a top-level field, set its value to
        ``None`` in ``changes`` — this triggers a major version bump
        (breaking change). Added / modified fields trigger a minor
        bump.

        Steps:
          1. Load the current template (latest). Raises ``KeyError`` if
             the template does not exist.
          2. Archive the current version under
             ``versions/<template_id>/<old_version>.yaml`` (skipped
             if that archive already exists — idempotent re-runs).
          3. Apply ``changes`` (deep merge; ``None`` removes a field).
             The original ``extracted_at`` timestamp (added by
             ``write_template_library``) is preserved by the merge.
          4. Bump the version (major if any field removed, else minor).
          5. Write the new ``<template_id>.yaml``.
          6. Refresh ``index.yaml``.
          7. Return the new template dict.
        """
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")

        current = self.get_template(template_id)
        if current is None:
            raise KeyError(
                f"Template not found: {template_id} "
                f"(library: {self.library_dir})"
            )
        old_version = str(current.get("version", "1.0"))

        # 2. Archive the current version (idempotent — skip if archived).
        archive_path = self._archive_path(template_id, old_version)
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        if not archive_path.exists():
            archive_path.write_text(
                _yaml_dump(current), encoding="utf-8",
            )

        # 3. Apply changes (deep merge; None removes a field).
        breaking = _is_breaking_change(current, changes)
        new_template = _deep_merge(current, changes, remove_none=True)

        # 4. Bump version.
        new_version = _bump_version(old_version, breaking=breaking)
        new_template["version"] = new_version

        # 5. Write the new latest version.
        path = self._template_path(template_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_yaml_dump(new_template), encoding="utf-8")

        # 6. Refresh the index.
        self._refresh_index()

        logger.info(
            "[template_manager] updated %s: %s → %s (breaking=%s)",
            template_id, old_version, new_version, breaking,
        )
        return new_template

    # ── Public API: diff ──────────────────────────────────────────────

    def diff_templates(
        self,
        template_id: str,
        version_a: str,
        version_b: str,
    ) -> Dict[str, Any]:
        """Structured diff between two versions of one template.

        Returns a dict with keys: ``template_id``, ``version_a``,
        ``version_b``, ``added``, ``removed``, ``modified``,
        ``has_changes``. Paths use dot notation; lists use
        ``<path>[]`` for added / removed items.

        The ``version`` field itself is excluded from the content diff
        (it always differs between two versions by definition — it is
        the version identifier, not content).

        Raises ``KeyError`` when either version is not found.
        """
        a = self.get_template(template_id, version_a)
        b = self.get_template(template_id, version_b)
        if a is None:
            raise KeyError(
                f"Template {template_id} v{version_a} not found"
            )
        if b is None:
            raise KeyError(
                f"Template {template_id} v{version_b} not found"
            )
        # Exclude the ``version`` field — it always differs between two
        # versions by definition (it IS the version identifier).
        a_content = {k: v for k, v in a.items() if k != "version"}
        b_content = {k: v for k, v in b.items() if k != "version"}
        diff = _diff_values(a_content, b_content)
        has_changes = bool(
            diff["added"] or diff["removed"] or diff["modified"]
        )
        return {
            "template_id": template_id,
            "version_a": version_a,
            "version_b": version_b,
            "added": diff["added"],
            "removed": diff["removed"],
            "modified": diff["modified"],
            "has_changes": has_changes,
        }

    @staticmethod
    def diff_projects(
        library_a: Union[str, Path],
        library_b: Union[str, Path],
    ) -> Dict[str, Any]:
        """Structured diff between two project template libraries.

        Args:
            library_a, library_b: directory paths to two template
                libraries (each produced by ``write_template_library``
                and managed by ``TemplateLibraryManager``).

        Returns a dict with keys:
          - ``library_a`` / ``library_b``: the input paths (str).
          - ``only_in_a`` / ``only_in_b``: lists of template metadata
            dicts (template_id, version, kind, source_project, file)
            for templates present only in that library.
          - ``in_both``: dict mapping ``template_id`` to a sub-dict
            with ``version_a``, ``version_b``, ``has_version_diff``
            and ``diff`` (the structured content diff).
        """
        mgr_a = TemplateLibraryManager(library_a)
        mgr_b = TemplateLibraryManager(library_b)
        list_a = mgr_a.list_templates()
        list_b = mgr_b.list_templates()
        map_a = {e["template_id"]: e for e in list_a}
        map_b = {e["template_id"]: e for e in list_b}
        ids_a = set(map_a)
        ids_b = set(map_b)

        only_in_a = [map_a[i] for i in sorted(ids_a - ids_b)]
        only_in_b = [map_b[i] for i in sorted(ids_b - ids_a)]

        in_both: Dict[str, Any] = {}
        for tid in sorted(ids_a & ids_b):
            v_a = map_a[tid]["version"]
            v_b = map_b[tid]["version"]
            tmpl_a = mgr_a.get_template(tid)
            tmpl_b = mgr_b.get_template(tid)
            # Exclude the ``version`` field — version differences are
            # already reported via ``has_version_diff`` above; including
            # it in the content diff would be redundant noise.
            a_content = (
                {k: v for k, v in tmpl_a.items() if k != "version"}
                if tmpl_a else {}
            )
            b_content = (
                {k: v for k, v in tmpl_b.items() if k != "version"}
                if tmpl_b else {}
            )
            diff = _diff_values(a_content, b_content)
            in_both[tid] = {
                "version_a": v_a,
                "version_b": v_b,
                "has_version_diff": v_a != v_b,
                "diff": {
                    "template_id": tid,
                    "version_a": v_a,
                    "version_b": v_b,
                    "added": diff["added"],
                    "removed": diff["removed"],
                    "modified": diff["modified"],
                    "has_changes": bool(
                        diff["added"] or diff["removed"]
                        or diff["modified"]
                    ),
                },
            }

        return {
            "library_a": str(library_a),
            "library_b": str(library_b),
            "only_in_a": only_in_a,
            "only_in_b": only_in_b,
            "in_both": in_both,
        }

    # ── Internal: index refresh ───────────────────────────────────────

    def _refresh_index(self) -> None:
        """Rebuild ``index.yaml`` from the templates on disk.

        Scans ``<library_dir>/*.yaml`` (excluding ``index.yaml``),
        rebuilds the ``templates`` list + ``by_kind`` counts, and writes
        a fresh ``index.yaml``. Mirrors the index format produced by
        ``write_template_library``.
        """
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")

        entries: List[Dict[str, Any]] = []
        by_kind: Dict[str, int] = {}
        for p in sorted(self.library_dir.glob("*.yaml")):
            if p.name == "index.yaml":
                continue
            tmpl = _yaml_load(p)
            if not tmpl:
                continue
            kind = tmpl.get("kind", "unknown")
            by_kind[kind] = by_kind.get(kind, 0) + 1
            entries.append({
                "template_id": tmpl.get("template_id", p.stem),
                "version": tmpl.get("version", "1.0"),
                "kind": kind,
                "source_project": tmpl.get("source_project", ""),
                "file": p.name,
            })
        index_payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "total_templates": len(entries),
            "by_kind": by_kind,
            "templates": entries,
        }
        self._index_path().write_text(
            _yaml_dump(index_payload), encoding="utf-8",
        )


__all__ = ["TemplateLibraryManager"]
