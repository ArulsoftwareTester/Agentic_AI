"""Unit tests for the yield snapshot archive (visualize-complex-scenario-
process Task 1 / ADD 5).

Covers:
  - every scenario_yield_matrix.json write also appends a snapshot copy to
    harness/yield_history/<UTCtimestamp>.json with byte-identical content.
  - rolling cleanup keeps the newest YIELD_HISTORY_KEEP snapshots ordered by
    the UTC timestamp parsed from the FILENAME — mtimes are SHUFFLED to
    contradict filename order, proving cleanup does NOT rely on mtime for
    pattern-matching snapshots.
  - *.json files whose name does not match the snapshot pattern fall back to
    filesystem mtime for cleanup ordering (spec: rolling-cleanup scenario).
  - non-matching files (not *.json, e.g. readme.txt) are left untouched.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._90_pipeline.run_pipeline import (
    YIELD_HISTORY_KEEP,
    _archive_yield_snapshot,
)

_SNAPSHOT_NAME_RE = re.compile(r"^\d{8}T\d{6}Z\.json$")


def _write_matrix(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )


def _snapshot_name(base: datetime, offset_sec: int) -> str:
    ts = (base + timedelta(seconds=offset_sec)).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}.json"


def test_snapshot_created_with_correct_name_and_content(tmp_path: Path):
    harness_dir = tmp_path / "harness"
    harness_dir.mkdir()
    matrix_path = harness_dir / "scenario_yield_matrix.json"
    matrix = {"rows": {"P1": {"generated": 2, "routed": 3}}, "summary": {}}
    _write_matrix(matrix_path, matrix)

    now = datetime(2026, 9, 13, 0, 48, 12, tzinfo=timezone.utc)
    snap = _archive_yield_snapshot(matrix_path, harness_dir, now=now)

    assert snap is not None
    assert snap.parent == harness_dir / "yield_history"
    assert _SNAPSHOT_NAME_RE.match(snap.name)
    assert snap.name == "20260913T004812Z.json"
    # content equals the matrix JSON exactly (byte-identical copy)
    assert snap.read_text(encoding="utf-8") == matrix_path.read_text(
        encoding="utf-8",
    )
    assert json.loads(snap.read_text(encoding="utf-8")) == matrix


def test_cleanup_keeps_newest_20_by_filename_timestamp_not_mtime(tmp_path: Path):
    harness_dir = tmp_path / "harness"
    history = harness_dir / "yield_history"
    history.mkdir(parents=True)

    # 21 pre-existing snapshots with INCREASING filename timestamps; mtimes
    # are REVERSED so the filename-oldest file has the NEWEST mtime and vice
    # versa. Together with the archived snapshot (22nd, newest) the dir is
    # over the limit by 2.
    base = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
    pre_existing = [
        _snapshot_name(base, i) for i in range(YIELD_HISTORY_KEEP + 1)
    ]
    for i, name in enumerate(pre_existing):
        p = history / name
        p.write_text("{}", encoding="utf-8")
        stamp = (base + timedelta(seconds=(len(pre_existing) - 1 - i) * 10))
        epoch = stamp.timestamp()
        os.utime(p, (epoch, epoch))

    matrix_path = harness_dir / "scenario_yield_matrix.json"
    _write_matrix(matrix_path, {"ok": True})
    snap = _archive_yield_snapshot(
        matrix_path, harness_dir,
        now=datetime(2026, 9, 13, tzinfo=timezone.utc),
    )

    remaining = {p.name for p in history.glob("*.json")}
    assert len(remaining) == YIELD_HISTORY_KEEP
    # deleted exactly the two OLDEST-FILENAME snapshots (not the mtime-oldest
    # ones, which are the newest-named files under the reversed mtimes)
    assert pre_existing[0] not in remaining
    assert pre_existing[1] not in remaining
    assert pre_existing[-1] in remaining
    assert pre_existing[-2] in remaining
    # the freshly archived (newest) snapshot survives
    assert snap is not None and snap.name in remaining


def test_non_matching_files_left_untouched(tmp_path: Path):
    harness_dir = tmp_path / "harness"
    history = harness_dir / "yield_history"
    history.mkdir(parents=True)

    readme = history / "readme.txt"
    readme.write_text("keep me", encoding="utf-8")

    # over the limit: YIELD_HISTORY_KEEP pattern snapshots pre-existing, so
    # archiving one more forces pruning of 1 *.json file
    base = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
    for i in range(YIELD_HISTORY_KEEP):
        (history / _snapshot_name(base, i)).write_text("{}", encoding="utf-8")

    matrix_path = harness_dir / "scenario_yield_matrix.json"
    _write_matrix(matrix_path, {"ok": True})
    _archive_yield_snapshot(
        matrix_path, harness_dir,
        now=datetime(2026, 9, 13, tzinfo=timezone.utc),
    )

    # readme.txt untouched; only *.json files were counted and pruned
    assert readme.exists()
    assert readme.read_text(encoding="utf-8") == "keep me"
    assert len(list(history.glob("*.json"))) == YIELD_HISTORY_KEEP


def test_non_pattern_json_falls_back_to_mtime_for_cleanup(tmp_path: Path):
    harness_dir = tmp_path / "harness"
    history = harness_dir / "yield_history"
    history.mkdir(parents=True)

    base = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
    # YIELD_HISTORY_KEEP - 1 pattern snapshots + 1 odd-named *.json with a
    # very OLD mtime. Archiving one more makes the total over the limit by 1
    # and the odd-named file must be the one pruned (mtime fallback ordering).
    for i in range(YIELD_HISTORY_KEEP - 1):
        p = history / _snapshot_name(base, i)
        p.write_text("{}", encoding="utf-8")
        epoch = (base + timedelta(seconds=i)).timestamp()
        os.utime(p, (epoch, epoch))
    odd = history / "notes_copy.json"
    odd.write_text("{}", encoding="utf-8")
    old_epoch = (base - timedelta(days=30)).timestamp()
    os.utime(odd, (old_epoch, old_epoch))

    matrix_path = harness_dir / "scenario_yield_matrix.json"
    _write_matrix(matrix_path, {"ok": True})
    _archive_yield_snapshot(
        matrix_path, harness_dir,
        now=datetime(2026, 9, 13, tzinfo=timezone.utc),
    )

    remaining = {p.name for p in history.glob("*.json")}
    assert len(remaining) == YIELD_HISTORY_KEEP
    assert not odd.exists()  # pruned via mtime fallback (oldest)
