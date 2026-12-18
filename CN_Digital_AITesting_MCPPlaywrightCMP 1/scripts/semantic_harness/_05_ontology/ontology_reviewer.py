"""Ontology reviewer — spec `ontology-llm-augmentation-and-scale` Phase 1
SubTask 1.3.

Human review gate for LLM-inferred ontology proposals. The LLM filler
(``ontology_llm_filler.write_pending_proposals``) writes proposals to
``<project>.ontology_updates_pending.yaml``. This module loads those
proposals, presents them for human review, accepts approve/reject/modify
decisions, and merges approved proposals into the canonical
``<project>.ontology.yaml`` — NEVER overwriting it without explicit approval
(defense in depth, per spec §横切原则).

Contract (per spec Phase 1 checklist):
  - Manual entries (``llm_inferred: false``) take priority over LLM proposals
    (``llm_inferred: true``) on key conflicts — manual fills are never lost.
  - ``ontology.yaml`` is backed up to ``<project>.ontology.yaml.bak`` before
    any merge.
  - All canonical-file writes use atomic semantics (write to a temp file in
    the same directory, then ``os.replace`` to the target path).
  - Approved/modified proposals are removed from the pending file; rejected
    and deferred (undecided) proposals remain for later review.
  - An audit log (``<project>.ontology_review_audit.log``) records every
    approve/reject/modify decision with an ISO-8601 timestamp and the proposal
    value that was considered.

Per spec §4 "横切原则": the human review gate is the explicit guard that
prevents LLM output from silently overwriting manual ontology fills — the
LLM proposes, the human disposes.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

logger = logging.getLogger(__name__)


# ── Public data classes ───────────────────────────────────────────────────


@dataclass
class Proposal:
    """A single pending proposal awaiting human review.

    Attributes:
        section: top-level ontology.yaml section this proposal targets
            (``entity_properties`` / ``scenarios`` / ``runtime_states`` /
            ``navigation_preconditions``).
        key: unique merge key within the section (e.g.
            ``"Account/accountName"`` for entity_properties, ``"/account"``
            for scenarios).
        value: the proposal dict (matches the pending-file entry shape,
            including the ``llm_inferred`` flag).
        llm_inferred: True when the proposal came from the LLM, False when
            rule-based fallback. Manual entries in ontology.yaml with
            ``llm_inferred: false`` take priority over LLM proposals.
        source_evidence: human-readable provenance string for the review UI
            (e.g. ``"AccountForm.tsx:L42"`` or ``"llm"`` / ``"rule_fallback"``).
    """

    section: str
    key: str
    value: Dict[str, Any]
    llm_inferred: bool
    source_evidence: str = ""

    @property
    def decision_key(self) -> str:
        """The key used in the ``decisions`` dict for ``apply_decisions``.

        Format: ``"<section>:<key>"`` so proposals in different sections
        never collide (e.g. ``"scenarios:/account"`` vs
        ``"navigation_preconditions:/account"``).
        """
        return f"{self.section}:{self.key}"


@dataclass
class MergeResult:
    """Outcome of an ``apply_decisions`` call.

    Attributes:
        merged_path: path to the merged ``ontology.yaml`` (None when no
            proposals were approved, so no merge occurred).
        backup_path: path to the ``.bak`` backup created before merge
            (None when no merge occurred or no prior ontology.yaml existed).
        audit_log_path: path to the appended audit log (always set).
        approved_count: proposals approved as-is and actually merged.
        rejected_count: proposals rejected (kept in pending file, not merged).
        modified_count: proposals approved with a modified value and merged.
        skipped_count: approved/modified proposals skipped because a manual
            (``llm_inferred: false``) entry already exists at the same key
            (manual priority — the proposal did not overwrite the manual fill).
    """

    merged_path: Optional[Path] = None
    backup_path: Optional[Path] = None
    audit_log_path: Optional[Path] = None
    approved_count: int = 0
    rejected_count: int = 0
    modified_count: int = 0
    skipped_count: int = 0


# ── Path resolution ───────────────────────────────────────────────────────


def _default_config_dir() -> Path:
    """Return the default config/scan_profiles directory.

    Mirrors ``ontology_manager._default_config_dir``: resolves relative to
    this file (scripts/semantic_harness/_05_ontology/ontology_reviewer.py
    → ../../../../config/scan_profiles/).
    """
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # → CMP repo root
    return cmp_root / "config" / "scan_profiles"


def _project_slug(project_name: str) -> str:
    """Normalize a project name to slug form (lowercase + spaces→underscores).

    Mirrors ``ontology_manager.ontology_yaml_path`` slug normalization so
    display names like "Testing Coworker" map to the same file as
    "testing_coworker".
    """
    return project_name.strip().lower().replace(" ", "_")


def ontology_yaml_path(
    project_name: str, config_dir: Optional[Path] = None,
) -> Path:
    """Return ``<config_dir>/<project>.ontology.yaml``."""
    base = Path(config_dir) if config_dir is not None else _default_config_dir()
    return base / f"{_project_slug(project_name)}.ontology.yaml"


def pending_proposals_path(
    project_name: str, config_dir: Optional[Path] = None,
) -> Path:
    """Return ``<config_dir>/<project>.ontology_updates_pending.yaml``."""
    base = Path(config_dir) if config_dir is not None else _default_config_dir()
    return base / f"{_project_slug(project_name)}.ontology_updates_pending.yaml"


def backup_path(
    project_name: str, config_dir: Optional[Path] = None,
) -> Path:
    """Return ``<config_dir>/<project>.ontology.yaml.bak``.

    The ``.bak`` suffix is appended to the full filename (not ``with_suffix``
    which would replace the ``.yaml`` suffix).
    """
    onto = ontology_yaml_path(project_name, config_dir)
    return onto.parent / f"{onto.name}.bak"


def audit_log_path(
    project_name: str, config_dir: Optional[Path] = None,
) -> Path:
    """Return ``<config_dir>/<project>.ontology_review_audit.log``."""
    base = Path(config_dir) if config_dir is not None else _default_config_dir()
    return base / f"{_project_slug(project_name)}.ontology_review_audit.log"


# ── Section key derivation ────────────────────────────────────────────────


def _entry_key(section: str, entry: Dict[str, Any]) -> str:
    """Derive the merge key for an entry within a section.

    - ``entity_properties``: ``"<entity>/<name>"`` (or just ``"<name>"`` when
      the entity hint is blank).
    - ``scenarios`` / ``navigation_preconditions``: ``"<target_url>"``.
    - ``runtime_states``: ``"<page>/<name>"`` (or just ``"<name>"`` when page
      is blank).

    Returns ``""`` when the entry is missing the keying fields — such entries
    are skipped during merge (cannot be matched safely).
    """
    if section == "entity_properties":
        entity = str(entry.get("entity", "")).strip()
        name = str(entry.get("name", "")).strip()
        if not name:
            return ""
        return f"{entity}/{name}" if entity else name
    if section == "scenarios":
        return str(entry.get("target_url", "")).strip()
    if section == "navigation_preconditions":
        return str(entry.get("target_url", "")).strip()
    if section == "runtime_states":
        page = str(entry.get("page", "")).strip()
        name = str(entry.get("name", "")).strip()
        if not name:
            return ""
        return f"{page}/{name}" if page else name
    return ""


def _derive_source_evidence(
    entry: Dict[str, Any], llm_inferred: bool,
) -> str:
    """Build a human-readable provenance string for the review UI."""
    source_file = str(entry.get("source_file", "")).strip()
    line_no = entry.get("line_no", "")
    if source_file and line_no:
        return f"{source_file}:L{line_no}"
    if source_file:
        return source_file
    return "llm" if llm_inferred else "rule_fallback"


# ── Pending-file loading ──────────────────────────────────────────────────


_PENDING_SECTIONS = (
    "entity_properties",
    "scenarios",
    "runtime_states",
    "navigation_preconditions",
)


def _load_proposals_from_pending(
    pending_data: Dict[str, Any],
) -> List[Proposal]:
    """Parse the pending YAML dict into a list of Proposal objects.

    Iterates each known section, derives the merge key, and stamps the
    ``llm_inferred`` flag + ``source_evidence`` onto each Proposal. Entries
    missing the keying fields are skipped (logged at DEBUG).
    """
    proposals: List[Proposal] = []
    for section in _PENDING_SECTIONS:
        entries = pending_data.get(section, []) or []
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            key = _entry_key(section, entry)
            if not key:
                logger.debug(
                    "[ontology_reviewer] skipping unkeyable %s entry: %r",
                    section, entry,
                )
                continue
            llm_inferred = bool(entry.get("llm_inferred", False))
            proposals.append(Proposal(
                section=section,
                key=key,
                value=dict(entry),
                llm_inferred=llm_inferred,
                source_evidence=_derive_source_evidence(entry, llm_inferred),
            ))
    return proposals


# ── Deep-merge logic ──────────────────────────────────────────────────────


def _should_skip_for_manual_priority(
    existing_entry: Dict[str, Any], proposal: Proposal,
) -> bool:
    """True when the existing entry is manual and the proposal is LLM-inferred.

    Per spec: ``llm_inferred: false`` (manual) takes priority over
    ``llm_inferred: true`` (LLM) — manual fills are never lost when an LLM
    proposal targets the same key. Manual→manual and LLM→manual merges still
    proceed (the human explicitly approved them).
    """
    existing_is_manual = existing_entry.get("llm_inferred") is False
    proposal_is_llm = proposal.llm_inferred is True
    return existing_is_manual and proposal_is_llm


def _merge_section(
    ontology_data: Dict[str, Any],
    section: str,
    proposals: List[Proposal],
) -> List[Tuple[Proposal, str]]:
    """Deep-merge proposals into a section of the ontology dict.

    Returns a list of ``(proposal, outcome)`` tuples where outcome is
    ``"merged"`` (the proposal was written/updated) or
    ``"skipped_manual_priority"`` (an existing manual entry took priority).

    For each proposal:
      - If no existing entry at the same key: append a new entry.
      - If an existing entry exists and manual-priority applies: skip (keep
        the manual entry).
      - Otherwise: deep-merge the proposal's value over the existing entry,
        preserving extra fields the existing entry may carry. The
        ``llm_inferred`` flag is stamped from the proposal.
    """
    if not proposals:
        return []
    existing_list = ontology_data.get(section, [])
    if not isinstance(existing_list, list):
        # Section exists but isn't a list — leave it alone, start fresh.
        existing_list = []
    existing_by_key: Dict[str, Dict[str, Any]] = {}
    for entry in existing_list:
        if isinstance(entry, dict):
            k = _entry_key(section, entry)
            if k and k not in existing_by_key:
                existing_by_key[k] = entry

    outcomes: List[Tuple[Proposal, str]] = []
    for proposal in proposals:
        existing = existing_by_key.get(proposal.key)
        if existing is not None and _should_skip_for_manual_priority(
            existing, proposal,
        ):
            outcomes.append((proposal, "skipped_manual_priority"))
            continue
        new_entry: Dict[str, Any] = {}
        if existing is not None:
            # Preserve existing fields the proposal doesn't override.
            new_entry.update(existing)
        new_entry.update(proposal.value)
        new_entry["llm_inferred"] = proposal.llm_inferred
        if existing is not None:
            idx = existing_list.index(existing)
            existing_list[idx] = new_entry
        else:
            existing_list.append(new_entry)
            existing_by_key[proposal.key] = new_entry
        outcomes.append((proposal, "merged"))

    ontology_data[section] = existing_list
    return outcomes


# ── Atomic write helper ───────────────────────────────────────────────────


def _atomic_write_text(path: Path, content: str) -> None:
    """Atomically write text content to ``path``.

    Writes to a unique temp file in the same directory, then ``os.replace``
    renames it to the target path (atomic on the same filesystem). The temp
    file is cleaned up on any write failure so no partial state is left.

    This is the defense-in-depth contract: a crash during write never leaves
    ``ontology.yaml`` half-written — it either has the pre-write content or
    the post-write content, never a mix.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _append_audit_log(
    log_path: Path,
    proposal: Proposal,
    decision: str,
    outcome: str,
) -> None:
    """Append one decision record to the audit log.

    The audit log is append-only — a partial line on crash is recoverable
    (the next well-formed line re-anchors the parser). Each record carries
    the ISO-8601 timestamp, section, key, decision, outcome, and the proposal
    value that was considered.
    """
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record = (
        f"{timestamp} | section={proposal.section} key={proposal.key} "
        f"decision={decision} outcome={outcome} "
        f"value={json.dumps(proposal.value, ensure_ascii=False, sort_keys=True)}"
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(record + "\n")


# ── Public API ────────────────────────────────────────────────────────────


class OntologyReviewer:
    """Human review gate for LLM-inferred ontology proposals.

    Loads pending proposals from ``<project>.ontology_updates_pending.yaml``,
    presents them for review, and merges approved proposals into the
    canonical ``<project>.ontology.yaml`` — with explicit approval required
    for every merge (defense in depth, per spec §横切原则).

    Manual entries (``llm_inferred: false``) take priority over LLM proposals
    on key conflicts. ``ontology.yaml`` is backed up before every merge. All
    canonical-file writes are atomic (temp + ``os.replace``).
    """

    def __init__(
        self,
        project_name: str,
        config_dir: Optional[Path] = None,
    ) -> None:
        self.project_name = project_name
        self.config_dir = (
            Path(config_dir) if config_dir is not None else _default_config_dir()
        )
        self.ontology_path = ontology_yaml_path(project_name, self.config_dir)
        self.pending_path = pending_proposals_path(project_name, self.config_dir)
        self.backup_path = backup_path(project_name, self.config_dir)
        self.audit_log = audit_log_path(project_name, self.config_dir)

    # ── Listing ──────────────────────────────────────────────────────────

    def list_proposals(self) -> List[Proposal]:
        """Return all pending proposals awaiting review.

        Returns an empty list when the pending file is absent or empty (no
        proposals to review). Malformed YAML is logged at WARNING and returns
        an empty list (the reviewer never raises on bad pending input).
        """
        if not self.pending_path.exists():
            return []
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")
        try:
            text = self.pending_path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning(
                "[ontology_reviewer] failed to read pending file %s: %s",
                self.pending_path, exc,
            )
            return []
        try:
            data = yaml.safe_load(text) or {}
        except yaml.YAMLError as exc:
            logger.warning(
                "[ontology_reviewer] pending file %s is not valid YAML: %s",
                self.pending_path, exc,
            )
            return []
        if not isinstance(data, dict):
            return []
        return _load_proposals_from_pending(data)

    # ── Merge (low-level) ───────────────────────────────────────────────

    def _backup_ontology(self) -> Optional[Path]:
        """Copy ontology.yaml to .bak before a merge. Returns the backup path.

        Skipped (returns None) when ontology.yaml does not yet exist — there
        is nothing to back up. The backup itself uses an atomic write so a
        crash never leaves a half-written .bak file.
        """
        if not self.ontology_path.exists():
            return None
        try:
            content = self.ontology_path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning(
                "[ontology_reviewer] failed to read ontology for backup: %s",
                exc,
            )
            return None
        _atomic_write_text(self.backup_path, content)
        return self.backup_path

    def _load_ontology_dict(self) -> Dict[str, Any]:
        """Load ontology.yaml as a dict. Returns {} when absent/invalid.

        A malformed ontology.yaml is logged at WARNING and treated as an
        empty dict so the merge can still proceed (the human reviewer's
        decisions take precedence over a corrupt file).
        """
        if not self.ontology_path.exists():
            return {}
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")
        try:
            text = self.ontology_path.read_text(encoding="utf-8")
        except OSError:
            return {}
        try:
            data = yaml.safe_load(text) or {}
        except yaml.YAMLError as exc:
            logger.warning(
                "[ontology_reviewer] ontology.yaml is not valid YAML: %s — "
                "starting merge from empty dict", exc,
            )
            return {}
        if not isinstance(data, dict):
            return {}
        return data

    def _merge_proposals_into_ontology(
        self,
        approved: List[Proposal],
    ) -> Tuple[Optional[Path], List[Tuple[Proposal, str]]]:
        """Merge approved proposals into ontology.yaml.

        Returns ``(merged_path, outcomes)`` where ``merged_path`` is the
        path to the written ontology.yaml (None when ``approved`` is empty
        or no proposals were actually merged — e.g. all skipped due to
        manual priority), and ``outcomes`` is a list of
        ``(proposal, outcome_string)`` tuples.

        Always creates a backup first (when an ontology.yaml exists), then
        atomic-writes the merged dict. The backup is created even when all
        proposals end up skipped — the caller's intent was to merge, so the
        pre-merge state is preserved.
        """
        if not approved:
            return None, []
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")

        backup_created = self._backup_ontology()
        ontology_data = self._load_ontology_dict()

        by_section: Dict[str, List[Proposal]] = {}
        for p in approved:
            by_section.setdefault(p.section, []).append(p)

        outcomes: List[Tuple[Proposal, str]] = []
        for section in _PENDING_SECTIONS:
            section_proposals = by_section.get(section, [])
            if not section_proposals:
                continue
            outcomes.extend(
                _merge_section(ontology_data, section, section_proposals)
            )

        merged_text = yaml.safe_dump(
            ontology_data, sort_keys=False, allow_unicode=True,
        )
        _atomic_write_text(self.ontology_path, merged_text)

        any_merged = any(o == "merged" for _, o in outcomes)
        merged_path = self.ontology_path if any_merged else None
        # Stash the backup path on the result via instance state is avoided
        # (stateful). Caller (apply_decisions) re-derives it from the path.
        self._last_backup_path = backup_created
        return merged_path, outcomes

    # ── Public merge entry ──────────────────────────────────────────────

    def merge_approved(self, approved: List[Proposal]) -> Path:
        """Merge approved proposals into the canonical ontology.yaml.

        Convenience wrapper around the internal merge: backs up
        ontology.yaml to ``.bak``, deep-merges each approved proposal into
        its section (manual entries take priority on conflict), and
        atomic-writes the result. Returns the path to ontology.yaml
        (the canonical location, even when nothing was merged).

        Does NOT update the pending file or write the audit log — use
        ``apply_decisions`` for the full review workflow. This method is
        for programmatic callers that already hold a list of approved
        Proposal objects (e.g. a custom review UI).
        """
        if not approved:
            return self.ontology_path
        self._merge_proposals_into_ontology(approved)
        return self.ontology_path

    # ── Full review workflow ─────────────────────────────────────────────

    def apply_decisions(
        self,
        decisions: Dict[str, str],
    ) -> MergeResult:
        """Apply human review decisions and merge approved proposals.

        Args:
            decisions: mapping from ``proposal.decision_key`` (format
                ``"<section>:<key>"``) to one of:
                  - ``"approve"``: merge the proposal as-is.
                  - ``"reject"``: keep the proposal in the pending file; do
                    NOT merge it.
                  - ``"modify:<json>"``: merge the proposal with its value
                    replaced by the JSON dict (full replacement; the
                    ``llm_inferred`` flag is preserved from the proposal).
                Proposals absent from ``decisions`` are deferred (kept in
                the pending file for a later review pass).

        Returns:
            MergeResult with the merge/backup/audit paths and per-decision
            counts (approved / rejected / modified / skipped).

        Side effects:
          - Backs up ``ontology.yaml`` to ``.bak`` before any merge.
          - Atomic-writes the merged ``ontology.yaml``.
          - Appends one record per decision to the audit log.
          - Rewrites the pending file to keep only rejected + deferred
            proposals (approved/modified proposals are removed).
        """
        proposals = self.list_proposals()
        if not proposals:
            return MergeResult(audit_log_path=self.audit_log)

        to_merge: List[Proposal] = []
        # (proposal, decision_label) tracked for audit + count finalization.
        # For "modify", the proposal stored here is the modified Proposal
        # (carrying the new value); for "approve" it's the original.
        audit_queue: List[Tuple[Proposal, str]] = []
        kept_in_pending: List[Proposal] = []

        for proposal in proposals:
            decision = decisions.get(proposal.decision_key)
            if decision is None:
                kept_in_pending.append(proposal)
                continue
            decision = decision.strip()
            if decision == "approve":
                to_merge.append(proposal)
                audit_queue.append((proposal, "approve"))
            elif decision == "reject":
                kept_in_pending.append(proposal)
                audit_queue.append((proposal, "reject"))
            elif decision.startswith("modify:"):
                json_str = decision[len("modify:"):].strip()
                try:
                    new_value = json.loads(json_str)
                except json.JSONDecodeError as exc:
                    logger.warning(
                        "[ontology_reviewer] invalid modify JSON for %s: %s "
                        "— treating as deferred",
                        proposal.decision_key, exc,
                    )
                    kept_in_pending.append(proposal)
                    audit_queue.append((proposal, "modify:deferred_bad_json"))
                    continue
                if not isinstance(new_value, dict):
                    logger.warning(
                        "[ontology_reviewer] modify value for %s is not a "
                        "JSON object — treating as deferred",
                        proposal.decision_key,
                    )
                    kept_in_pending.append(proposal)
                    audit_queue.append((proposal, "modify:deferred_not_object"))
                    continue
                # Stamp the llm_inferred flag onto the modified value so the
                # merge writes it onto the ontology entry (the human edit
                # does not change the source provenance).
                new_value_with_flag = dict(new_value)
                new_value_with_flag["llm_inferred"] = proposal.llm_inferred
                modified_proposal = Proposal(
                    section=proposal.section,
                    key=proposal.key,
                    value=new_value_with_flag,
                    llm_inferred=proposal.llm_inferred,
                    source_evidence=proposal.source_evidence,
                )
                to_merge.append(modified_proposal)
                audit_queue.append((modified_proposal, "modify"))
            else:
                logger.warning(
                    "[ontology_reviewer] unknown decision %r for %s — "
                    "treating as deferred",
                    decision, proposal.decision_key,
                )
                kept_in_pending.append(proposal)
                audit_queue.append((proposal, decision))

        # Merge approved + modified proposals into ontology.yaml.
        merged_path, outcomes = self._merge_proposals_into_ontology(to_merge)
        backup_created = getattr(self, "_last_backup_path", None)

        outcome_by_key: Dict[str, str] = {}
        for proposal, outcome in outcomes:
            outcome_by_key[proposal.decision_key] = outcome

        # Finalize counts and audit records.
        approved_count = 0
        rejected_count = 0
        modified_count = 0
        skipped_count = 0
        for proposal, label in audit_queue:
            if label == "approve":
                outcome = outcome_by_key.get(
                    proposal.decision_key, "merged",
                )
                if outcome == "skipped_manual_priority":
                    skipped_count += 1
                else:
                    approved_count += 1
            elif label == "modify":
                outcome = outcome_by_key.get(
                    proposal.decision_key, "merged",
                )
                if outcome == "skipped_manual_priority":
                    skipped_count += 1
                else:
                    modified_count += 1
            elif label == "reject":
                outcome = "kept_pending"
                rejected_count += 1
            else:
                # Deferred (bad JSON / not object / unknown decision).
                outcome = "kept_pending"
            _append_audit_log(
                self.audit_log, proposal, label, outcome,
            )

        # Rewrite the pending file: keep only rejected + deferred proposals.
        self._write_pending_after_merge(kept_in_pending)

        return MergeResult(
            merged_path=merged_path,
            backup_path=backup_created if merged_path else None,
            audit_log_path=self.audit_log,
            approved_count=approved_count,
            rejected_count=rejected_count,
            modified_count=modified_count,
            skipped_count=skipped_count,
        )

    def _write_pending_after_merge(
        self,
        kept_proposals: List[Proposal],
    ) -> None:
        """Rewrite the pending file keeping only the given proposals.

        Preserves the original ``project`` / ``generated_at`` / ``source``
        header fields. Each section's list is filtered to entries whose
        decision_key matches a kept proposal. Sections with no kept entries
        are written as empty lists (the file structure is preserved).
        """
        if yaml is None:
            return
        if not self.pending_path.exists():
            return
        try:
            data = yaml.safe_load(
                self.pending_path.read_text(encoding="utf-8"),
            ) or {}
        except yaml.YAMLError as exc:
            logger.warning(
                "[ontology_reviewer] pending file %s is not valid YAML: %s "
                "— skipping pending rewrite", self.pending_path, exc,
            )
            return
        if not isinstance(data, dict):
            data = {}
        kept_keys = {p.decision_key for p in kept_proposals}
        for section in _PENDING_SECTIONS:
            entries = data.get(section, []) or []
            if not isinstance(entries, list):
                entries = []
            kept_entries = []
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                k = _entry_key(section, entry)
                if f"{section}:{k}" in kept_keys:
                    kept_entries.append(entry)
            data[section] = kept_entries
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
        _atomic_write_text(self.pending_path, text)


__all__ = [
    "MergeResult",
    "OntologyReviewer",
    "Proposal",
    "audit_log_path",
    "backup_path",
    "ontology_yaml_path",
    "pending_proposals_path",
]
