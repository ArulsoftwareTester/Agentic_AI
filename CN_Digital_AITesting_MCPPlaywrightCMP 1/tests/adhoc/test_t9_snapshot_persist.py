"""Task 9 — DB persistence unit tests for semantic snapshot + canonical file mirror.

Covers the 3 DB dual-write call sites added by Task 9 of spec
`harness-business-content-persist-to-db`:

1. `semantic_harness._65_dryrun.snapshot_builder.write_snapshot_yaml`
   — after writing `{project}.gen.yaml`, calls
   `db_persistence.upsert_project_semantic_snapshot_to_db`.

2. `semantic_harness._30_probe.source_probe._save_snapshot`
   — after writing `snapshot.json`, calls
   `db_persistence.upsert_project_semantic_snapshot_to_db`.

3. `semantic_harness._05_ontology.ontology_manager.save_ontology`
   — after writing `{project}.ontology.yaml`, calls
   `quarantine_manager._upsert_canonical_file_to_db` (canonical file mirror).

Test strategy
-------------
Each call site is mocked: the DB write helper is patched, and the test
verifies it is called with the expected arguments (snapshot dict, file name,
content, source). The tests do NOT hit a real DB — they validate the *contract*
between the writer (snapshot_builder / source_probe / ontology_manager) and the
DB helper.

The tests also cover the **non-blocking** contract: when the DB helper raises,
the writer must NOT raise — the local file is still written successfully.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_t9_snapshot_persist.py -v --tb=short
"""
from __future__ import annotations

import sys
import tempfile
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# Test 1: snapshot_builder.write_snapshot_yaml calls DB upsert
# ─────────────────────────────────────────────────────────────────────────────

def test_snapshot_builder_calls_db_upsert_after_writing_yaml():
    """write_snapshot_yaml must call upsert_project_semantic_snapshot_to_db
    after writing the local .gen.yaml file."""
    # Arrange: import the module under test
    from semantic_harness._65_dryrun import snapshot_builder
    from semantic_harness._65_dryrun.snapshot_builder import SnapshotBuildResult

    # Build a minimal SnapshotBuildResult
    result = SnapshotBuildResult(
        project="test_project",
        framework=MagicMock(label="antd-test"),
        snapshot={
            "table": {"container": ".test-table"},
            "css_prefix": "test",
        },
        elements_used=["table"],
    )

    fake_db_upsert = MagicMock(return_value=True)

    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "test_project.gen.yaml"
        # Patch the DB upsert function (imported lazily inside write_snapshot_yaml)
        with patch(
            "semantic_harness._00_common.db_persistence.upsert_project_semantic_snapshot_to_db",
            fake_db_upsert,
        ):
            # Act
            returned_path = snapshot_builder.write_snapshot_yaml(
                result, output_path=str(out_path)
            )

        # Assert: local yaml is written
        assert Path(returned_path).exists()
        assert Path(returned_path).read_text(encoding="utf-8").startswith(
            "# Auto-generated"
        )

    # Assert: DB upsert was called with the snapshot dict + framework label
    fake_db_upsert.assert_called_once()
    call_kwargs = fake_db_upsert.call_args.kwargs
    assert call_kwargs["snapshot_dict"] == result.snapshot
    assert call_kwargs["framework_label"] == "antd-test"
    assert call_kwargs["project_slug"] == "test_project"


def test_snapshot_builder_does_not_raise_when_db_upsert_fails():
    """write_snapshot_yaml must NOT raise when the DB upsert fails —
    non-blocking contract: local yaml is still the source of truth for the
    current run."""
    from semantic_harness._65_dryrun import snapshot_builder
    from semantic_harness._65_dryrun.snapshot_builder import SnapshotBuildResult

    result = SnapshotBuildResult(
        project="test_project",
        framework=MagicMock(label="antd-test"),
        snapshot={"table": {"container": ".test-table"}},
        elements_used=["table"],
    )

    fake_db_upsert = MagicMock(side_effect=RuntimeError("DB connection refused"))

    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "test_project.gen.yaml"
        with patch(
            "semantic_harness._00_common.db_persistence.upsert_project_semantic_snapshot_to_db",
            fake_db_upsert,
        ):
            # Act — must NOT raise
            returned_path = snapshot_builder.write_snapshot_yaml(
                result, output_path=str(out_path)
            )

        # Assert: local yaml still written despite DB failure
        assert Path(returned_path).exists()
        assert fake_db_upsert.call_count == 1


def test_snapshot_builder_db_upsert_skipped_when_helper_import_fails():
    """write_snapshot_yaml must NOT raise when the db_persistence import fails
    (e.g., module not available in stripped-down environment)."""
    from semantic_harness._65_dryrun import snapshot_builder
    from semantic_harness._65_dryrun.snapshot_builder import SnapshotBuildResult

    result = SnapshotBuildResult(
        project="test_project",
        framework=MagicMock(label="antd-test"),
        snapshot={"css_prefix": "test"},
        elements_used=[],
    )

    # Patch import inside write_snapshot_yaml's try block to raise ImportError
    real_import = __import__

    def fake_import(name, *args, **kwargs):
        if name == "semantic_harness._00_common.db_persistence":
            raise ImportError("simulated missing module")
        return real_import(name, *args, **kwargs)

    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "test_project.gen.yaml"
        with patch("builtins.__import__", side_effect=fake_import):
            # Act — must NOT raise
            returned_path = snapshot_builder.write_snapshot_yaml(
                result, output_path=str(out_path)
            )
        assert Path(returned_path).exists()


# ─────────────────────────────────────────────────────────────────────────────
# Test 2: source_probe._save_snapshot calls DB upsert
# ─────────────────────────────────────────────────────────────────────────────

def test_source_probe_save_snapshot_calls_db_upsert():
    """_save_snapshot must call upsert_project_semantic_snapshot_to_db
    after writing the local snapshot.json file."""
    from semantic_harness._30_probe import source_probe

    snapshot_doc = {
        "project": "test_project",
        "framework": "antd-test",
        "snapshot": {
            "table": {"container": ".test-table"},
            "css_prefix": "test",
        },
    }

    fake_db_upsert = MagicMock(return_value=True)

    with tempfile.TemporaryDirectory() as tmp:
        snapshot_path = Path(tmp) / "snapshot.json"
        with patch(
            "semantic_harness._00_common.db_persistence.upsert_project_semantic_snapshot_to_db",
            fake_db_upsert,
        ):
            # Act
            ok = source_probe._save_snapshot(snapshot_doc, snapshot_path)

        # Assert: returns True, local file written
        assert ok is True
        assert snapshot_path.exists()
        content = snapshot_path.read_text(encoding="utf-8")
        assert '"snapshot"' in content

    # Assert: DB upsert called with inner snapshot dict + framework + project
    fake_db_upsert.assert_called_once()
    call_kwargs = fake_db_upsert.call_args.kwargs
    assert call_kwargs["snapshot_dict"] == snapshot_doc["snapshot"]
    assert call_kwargs["framework_label"] == "antd-test"
    assert call_kwargs["project_slug"] == "test_project"


def test_source_probe_save_snapshot_does_not_raise_when_db_upsert_fails():
    """_save_snapshot must NOT raise when the DB upsert fails —
    local snapshot.json is still written."""
    from semantic_harness._30_probe import source_probe

    snapshot_doc = {
        "project": "test_project",
        "framework": "antd-test",
        "snapshot": {"css_prefix": "test"},
    }

    fake_db_upsert = MagicMock(side_effect=RuntimeError("DB unreachable"))

    with tempfile.TemporaryDirectory() as tmp:
        snapshot_path = Path(tmp) / "snapshot.json"
        with patch(
            "semantic_harness._00_common.db_persistence.upsert_project_semantic_snapshot_to_db",
            fake_db_upsert,
        ):
            # Act — must NOT raise
            ok = source_probe._save_snapshot(snapshot_doc, snapshot_path)

        # Assert: still returns True (local write succeeded)
        assert ok is True
        assert snapshot_path.exists()


def test_source_probe_save_snapshot_returns_false_when_local_write_fails():
    """_save_snapshot must return False when the LOCAL file write fails
    (this is the one blocking condition — DB write is non-blocking, but local
    write failure is fatal because the snapshot is the source of truth)."""
    from semantic_harness._30_probe import source_probe

    snapshot_doc = {"project": "p", "framework": "f", "snapshot": {}}
    fake_db_upsert = MagicMock()

    # Mock Path.write_text to raise OSError (simulates disk full / permission
    # denied / locked file). Using a MagicMock on the snapshot_path instance
    # via patching the Path class is fragile, so we use a temp file then patch
    # write_text to raise.
    with tempfile.TemporaryDirectory() as tmp:
        snapshot_path = Path(tmp) / "snapshot.json"
        with patch.object(
            Path, "write_text", side_effect=OSError("disk full simulated")
        ):
            with patch(
                "semantic_harness._00_common.db_persistence.upsert_project_semantic_snapshot_to_db",
                fake_db_upsert,
            ):
                # Act
                ok = source_probe._save_snapshot(snapshot_doc, snapshot_path)

    # Assert: returns False, DB upsert NOT called (local write failed first)
    assert ok is False
    fake_db_upsert.assert_not_called()


# ─────────────────────────────────────────────────────────────────────────────
# Test 3: ontology_manager.save_ontology calls canonical file DB upsert
# ─────────────────────────────────────────────────────────────────────────────

def _make_fake_ontology():
    """Build a minimal fake Ontology object for save_ontology tests.
    Uses MagicMock to avoid depending on the real Ontology Pydantic schema
    (which may evolve independently of this test)."""
    fake = MagicMock()
    fake.project = "test_project"
    # model_dump(mode="json") returns a dict that yaml.safe_dump can serialize
    fake.model_dump.return_value = {
        "project": "test_project",
        "core_flows": [],
    }
    return fake


def test_save_ontology_calls_canonical_file_db_upsert():
    """save_ontology must call _upsert_canonical_file_to_db after writing the
    local {project}.ontology.yaml file."""
    from semantic_harness._05_ontology import ontology_manager

    fake_ontology = _make_fake_ontology()
    fake_db_upsert = MagicMock()

    with tempfile.TemporaryDirectory() as tmp:
        config_dir = tmp
        with patch(
            "semantic_harness._00_common.quarantine_manager._upsert_canonical_file_to_db",
            fake_db_upsert,
        ):
            # Act
            returned_path = ontology_manager.save_ontology(
                fake_ontology, config_dir=config_dir
            )

        # Assert: local yaml written
        assert Path(returned_path).exists()
        assert returned_path.name == "test_project.ontology.yaml"
        content = Path(returned_path).read_text(encoding="utf-8")
        assert "project: test_project" in content

    # Assert: DB upsert called with the yaml file name + content + source=rule
    fake_db_upsert.assert_called_once()
    call_kwargs = fake_db_upsert.call_args.kwargs
    assert call_kwargs["canonical_file"] == "test_project.ontology.yaml"
    assert "project: test_project" in call_kwargs["content"]
    assert call_kwargs["source"] == "rule"


def test_save_ontology_does_not_raise_when_db_upsert_fails():
    """save_ontology must NOT raise when the canonical file DB upsert fails —
    non-blocking contract."""
    from semantic_harness._05_ontology import ontology_manager

    fake_ontology = _make_fake_ontology()
    fake_db_upsert = MagicMock(side_effect=RuntimeError("DB connection refused"))

    with tempfile.TemporaryDirectory() as tmp:
        with patch(
            "semantic_harness._00_common.quarantine_manager._upsert_canonical_file_to_db",
            fake_db_upsert,
        ):
            # Act — must NOT raise
            returned_path = ontology_manager.save_ontology(
                fake_ontology, config_dir=tmp
            )

        # Assert: local yaml still written despite DB failure
        assert Path(returned_path).exists()


def test_save_ontology_db_upsert_skipped_when_import_fails():
    """save_ontology must NOT raise when quarantine_manager import fails."""
    from semantic_harness._05_ontology import ontology_manager

    fake_ontology = _make_fake_ontology()
    real_import = __import__

    def fake_import(name, *args, **kwargs):
        if name == "semantic_harness._00_common.quarantine_manager":
            raise ImportError("simulated missing module")
        return real_import(name, *args, **kwargs)

    with tempfile.TemporaryDirectory() as tmp:
        with patch("builtins.__import__", side_effect=fake_import):
            # Act — must NOT raise
            returned_path = ontology_manager.save_ontology(
                fake_ontology, config_dir=tmp
            )
        # Assert: local yaml still written
        assert Path(returned_path).exists()


# ─────────────────────────────────────────────────────────────────────────────
# Test 4: db_persistence.upsert_project_semantic_snapshot_to_db env-var gating
# ─────────────────────────────────────────────────────────────────────────────

def test_db_persistence_returns_false_when_project_id_env_not_set():
    """upsert_project_semantic_snapshot_to_db must return False (skip) when
    HARNESS_PROJECT_ID env var is not set — non-fatal, local yaml is the
    only source."""
    from semantic_harness._00_common import db_persistence

    with patch.dict("os.environ", {}, clear=False):
        # Ensure HARNESS_PROJECT_ID is not set
        import os
        os.environ.pop("HARNESS_PROJECT_ID", None)
        os.environ.pop("HARNESS_DB_CONN_STR", None)

        result = db_persistence.upsert_project_semantic_snapshot_to_db(
            snapshot_dict={"css_prefix": "test"},
            framework_label="antd-test",
            project_slug="test_project",
        )

    assert result is False


def test_db_persistence_returns_false_when_http_call_fails():
    """upsert_project_semantic_snapshot_to_db must return False (non-blocking)
    when the HTTP POST to the C# backend fails — caller should not crash.

    spec: harness-business-content-persist-to-db EF-migration
    Python no longer connects to DB directly; it POSTs to the C# backend
    (EF Core). When the backend is unreachable or returns non-200, the
    function catches the exception and returns False so the pipeline
    continues with the local yaml as fallback.
    """
    from semantic_harness._00_common import db_persistence

    with patch.dict(
        "os.environ",
        {"HARNESS_PROJECT_ID": "12345"},
        clear=False,
    ):
        # Mock httpx.Client to raise (simulates backend unreachable)
        with patch("httpx.Client", side_effect=Exception("connection refused")):
            result = db_persistence.upsert_project_semantic_snapshot_to_db(
                snapshot_dict={"css_prefix": "test"},
                framework_label="antd-test",
                project_slug="test_project",
            )

    assert result is False


def test_db_persistence_returns_false_for_non_serializable_snapshot():
    """upsert_project_semantic_snapshot_to_db must return False when the
    snapshot_dict is not JSON-serializable — non-fatal."""
    from semantic_harness._00_common import db_persistence

    # object() is not JSON-serializable
    non_serializable = {"bad": object()}

    with patch.dict(
        "os.environ",
        {"HARNESS_PROJECT_ID": "12345"},
        clear=False,
    ):
        result = db_persistence.upsert_project_semantic_snapshot_to_db(
            snapshot_dict=non_serializable,
            framework_label="antd-test",
            project_slug="test_project",
        )

    assert result is False


def test_db_persistence_returns_false_on_http_non_200():
    """upsert_project_semantic_snapshot_to_db must return False (non-blocking)
    when the C# backend returns a non-200 HTTP status — caller should not crash.

    spec: harness-business-content-persist-to-db EF-migration
    Python no longer connects to DB directly; it POSTs to the C# backend
    (EF Core). A non-200 response (e.g. 500 from a backend exception) is
    caught and the function returns False so the pipeline continues with
    the local yaml as fallback.
    """
    from semantic_harness._00_common import db_persistence

    fake_resp = MagicMock()
    fake_resp.status_code = 500
    fake_resp.json.return_value = {}

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = None
    fake_client.post.return_value = fake_resp

    with patch.dict(
        "os.environ",
        {"HARNESS_PROJECT_ID": "12345"},
        clear=False,
    ):
        with patch("httpx.Client", return_value=fake_client):
            result = db_persistence.upsert_project_semantic_snapshot_to_db(
                snapshot_dict={"css_prefix": "test"},
                framework_label="antd-test",
                project_slug="test_project",
            )

    assert result is False


# ─────────────────────────────────────────────────────────────────────────────
# Test 5: config_loader DB-first read (legacy path)
# ─────────────────────────────────────────────────────────────────────────────

def test_config_loader_fetches_snapshot_from_db_when_available():
    """get_semantic_snapshot must call _fetch_semantic_snapshot_from_db
    FIRST, and use the DB result as the base (before yaml fallback)."""
    from src.mcp_server import config_loader

    db_snapshot = {
        "table": {"container": ".db-table"},
        "css_prefix": "db-prefix",
    }
    manual_snapshot = {
        "css_prefix": "manual-override",  # manual wins on deep-merge
    }

    with patch(
        "src.mcp_server.config_loader._fetch_semantic_snapshot_from_db",
        return_value=db_snapshot,
    ):
        with patch(
            "src.mcp_server.config_loader.get_scan_profile",
            return_value={"semantic_snapshot": manual_snapshot},
        ):
            result = config_loader.get_semantic_snapshot(project="test_project")

    # DB snapshot is base, manual override wins on deep-merge
    assert result["table"]["container"] == ".db-table"
    assert result["css_prefix"] == "manual-override"


def test_config_loader_falls_back_to_yaml_when_db_misses():
    """get_semantic_snapshot must fall back to .gen.yaml when DB returns None."""
    from src.mcp_server import config_loader

    # DB miss
    with patch(
        "src.mcp_server.config_loader._fetch_semantic_snapshot_from_db",
        return_value=None,
    ):
        with patch(
            "src.mcp_server.config_loader.get_scan_profile",
            return_value={"semantic_snapshot": {"css_prefix": "yaml-only"}},
        ):
            result = config_loader.get_semantic_snapshot(project="test_project")

    assert result["css_prefix"] == "yaml-only"


def test_config_loader_db_fetch_returns_none_on_http_error():
    """_fetch_semantic_snapshot_from_db must return None (not raise) on any
    HTTP / parse error — non-blocking so the caller can fall back to yaml."""
    from src.mcp_server import config_loader

    # Mock httpx to raise
    with patch("httpx.Client", side_effect=Exception("network unreachable")):
        result = config_loader._fetch_semantic_snapshot_from_db("test_project")

    assert result is None


def test_config_loader_db_fetch_returns_none_for_default_project():
    """_fetch_semantic_snapshot_from_db must return None for the 'default'
    project (no DB row exists for it)."""
    from src.mcp_server import config_loader

    result = config_loader._fetch_semantic_snapshot_from_db("default")
    assert result is None

    result = config_loader._fetch_semantic_snapshot_from_db("")
    assert result is None


def test_config_loader_db_fetch_returns_none_when_tag_is_zero():
    """_fetch_semantic_snapshot_from_db must return None when the API returns
    Tag=0 (DB miss — project not found or SemanticSnapshotJson is null)."""
    from src.mcp_server import config_loader

    fake_response = MagicMock()
    fake_response.status_code = 200
    fake_response.json.return_value = {
        "Tag": 0,
        "Message": "No SemanticSnapshotJson for slug='missing_project'",
        "Data": None,
    }

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = None
    fake_client.get.return_value = fake_response

    with patch("httpx.Client", return_value=fake_client):
        result = config_loader._fetch_semantic_snapshot_from_db("missing_project")

    assert result is None


def test_config_loader_db_fetch_returns_snapshot_on_hit():
    """_fetch_semantic_snapshot_from_db must return the unwrapped snapshot dict
    when the API returns Tag=1 with a valid SemanticSnapshotJson."""
    from src.mcp_server import config_loader

    snapshot_payload = {
        "semantic_snapshot": {
            "table": {"container": ".db-table"},
            "css_prefix": "db-prefix",
        },
        "_probe_meta": {"framework": "antd-test"},
    }
    import json as _json
    fake_response = MagicMock()
    fake_response.status_code = 200
    fake_response.json.return_value = {
        "Tag": 1,
        "Data": {
            "SemanticSnapshotJson": _json.dumps(snapshot_payload),
            "SemanticSnapshotVersion": 5,
            "SemanticSnapshotUpdatedTime": "2026-08-11T10:00:00",
        },
    }

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = None
    fake_client.get.return_value = fake_response

    with patch("httpx.Client", return_value=fake_client):
        result = config_loader._fetch_semantic_snapshot_from_db("test_project")

    assert result == snapshot_payload["semantic_snapshot"]


# ─────────────────────────────────────────────────────────────────────────────
# Test 6: Source code contract — DB upsert call sites exist
# ─────────────────────────────────────────────────────────────────────────────

def test_snapshot_builder_source_has_db_upsert_call():
    """Source code contract: snapshot_builder.py must call
    upsert_project_semantic_snapshot_to_db after writing the yaml."""
    from semantic_harness._65_dryrun import snapshot_builder

    source = Path(snapshot_builder.__file__).read_text(encoding="utf-8")
    assert "upsert_project_semantic_snapshot_to_db" in source
    assert "Task9" in source or "task9" in source.lower()


def test_source_probe_source_has_db_upsert_call():
    """Source code contract: source_probe.py must call
    upsert_project_semantic_snapshot_to_db after writing snapshot.json."""
    from semantic_harness._30_probe import source_probe

    source = Path(source_probe.__file__).read_text(encoding="utf-8")
    assert "upsert_project_semantic_snapshot_to_db" in source


def test_ontology_manager_source_has_canonical_db_upsert_call():
    """Source code contract: ontology_manager.py must call
    _upsert_canonical_file_to_db after writing ontology.yaml."""
    from semantic_harness._05_ontology import ontology_manager

    source = Path(ontology_manager.__file__).read_text(encoding="utf-8")
    assert "_upsert_canonical_file_to_db" in source


def test_config_loader_source_has_db_first_read():
    """Source code contract: config_loader.py must call
    _fetch_semantic_snapshot_from_db as the first read path."""
    from src.mcp_server import config_loader

    source = Path(config_loader.__file__).read_text(encoding="utf-8")
    assert "_fetch_semantic_snapshot_from_db" in source
    assert "Task 9" in source or "task 9" in source.lower()


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Allow running as a script for quick local sanity check
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
