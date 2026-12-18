"""Tests for the G9 template gate bypass (spec adapt-appium-to-harness Task 3).

Covers the ``require_template`` parameter added to
``semantic_harness._55_semantic_layer.finalizer.finalize``:

- App project (require_template=False): a missing ``page_template.py.tpl``
  is EXPECTED — finalize() completes without raising. Only the template
  check is waived; intent_hints + snapshot gates stay BLOCKING.
- Web project (require_template=True default): a missing template still
  BLOCKS (zero behavior change for the web path).
- Web project with an existing template file: still passes (regression
  anchor for the untouched default path).
"""

import logging
from pathlib import Path

import pytest

from semantic_harness._55_semantic_layer import finalizer as finalizer_mod
from semantic_harness._55_semantic_layer.finalizer import (
    FinalizeResult,
    SemanticLayerIncompleteError,
    finalize,
)

FINALIZER_LOGGER = "semantic_harness._55_semantic_layer.finalizer"

# Unique project names so cleanup never collides with real project artifacts.
# finalize() → build_and_write_snapshot() writes config/scan_profiles/{p}.gen.yaml
# under the CMP repo root as a side effect; the autouse fixture removes it.
_APP_PROJECT = "gate_test_app_project"
_WEB_PROJECT = "gate_test_web_project"

_REPO_ROOT = Path(finalizer_mod.__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def _cleanup_gen_yaml():
    yield
    for name in (_APP_PROJECT, _WEB_PROJECT):
        gen_yaml = _REPO_ROOT / "config" / "scan_profiles" / f"{name}.gen.yaml"
        gen_yaml.unlink(missing_ok=True)


def _make_semantic_layers(
    output_dir: Path,
    *,
    intent_hints=None,
    element_registry=None,
    template_path: str = "",
):
    """Build a minimal semantic_layers dict for finalize()."""
    return {
        "output_dir": str(output_dir),
        "nav_menu_inventory": {},
        "intent_hints": intent_hints if intent_hints is not None else {},
        "element_registry": element_registry if element_registry is not None else [],
        "handler_logic": [],
        "template_path": template_path,
        "context": "page",
    }


def _two_pages() -> tuple:
    """(element_registry, intent_hints) covering pages P1 + P2."""
    element_registry = [{"page": "P1"}, {"page": "P2"}]
    intent_hints = {
        "P1": [{"label": "Save", "action": "click"}],
        "P2": [{"label": "Delete", "action": "click"}],
    }
    return element_registry, intent_hints


class TestAppProjectTemplateGateBypass:
    """App project: require_template=False — missing template is expected."""

    def test_missing_template_does_not_raise(self, tmp_path):
        element_registry, intent_hints = _two_pages()
        layers = _make_semantic_layers(
            tmp_path,
            intent_hints=intent_hints,
            element_registry=element_registry,
            template_path=str(tmp_path / "nonexistent" / "page_template.py.tpl"),
        )
        result = finalize(_APP_PROJECT, layers, require_template=False)

        assert isinstance(result, FinalizeResult)
        assert result.total_pages == 2
        assert result.complete_pages == 2
        assert result.incomplete_pages == 0

    def test_no_gap_report_written_on_bypass(self, tmp_path):
        element_registry, intent_hints = _two_pages()
        layers = _make_semantic_layers(
            tmp_path,
            intent_hints=intent_hints,
            element_registry=element_registry,
            template_path="",
        )
        result = finalize(_APP_PROJECT, layers, require_template=False)

        assert not (tmp_path / "semantic_layer_gap_report.json").exists()
        assert Path(result.manifest_path).exists()

    def test_bypass_logs_expected_marker(self, tmp_path, caplog):
        element_registry, intent_hints = _two_pages()
        layers = _make_semantic_layers(
            tmp_path,
            intent_hints=intent_hints,
            element_registry=element_registry,
            template_path="",
        )
        with caplog.at_level(logging.INFO, logger=FINALIZER_LOGGER):
            finalize(_APP_PROJECT, layers, require_template=False)

        assert "mobile page 无模板（预期）" in caplog.text
        assert "template gate bypassed" in caplog.text

    def test_intent_hints_gate_stays_blocking(self, tmp_path):
        # require_template=False waives ONLY the template check — a page
        # without intent_hints must still raise (BLOCKING untouched).
        element_registry = [{"page": "P1"}, {"page": "P2"}]
        intent_hints = {"P1": [{"label": "Save", "action": "click"}]}  # P2 missing
        layers = _make_semantic_layers(
            tmp_path,
            intent_hints=intent_hints,
            element_registry=element_registry,
            template_path="",
        )
        with pytest.raises(SemanticLayerIncompleteError) as exc_info:
            finalize(_APP_PROJECT, layers, require_template=False)

        gap_report = finalizer_mod.json.loads(
            Path(exc_info.value.gap_report_path).read_text(encoding="utf-8")
        )
        assert gap_report["missing_intent_hints"] == ["P2"]
        assert gap_report["missing_template"] == []

    def test_snapshot_gate_stays_blocking(self, tmp_path, monkeypatch):
        # require_template=False waives ONLY the template check — if snapshot
        # building yields an empty snapshot, pages must still raise.
        element_registry, intent_hints = _two_pages()
        layers = _make_semantic_layers(
            tmp_path,
            intent_hints=intent_hints,
            element_registry=element_registry,
            template_path="",
        )

        import semantic_harness._55_semantic_layer.finalizer as fin

        real_finalize_snapshot = fin._finalize_snapshot

        def _empty_snapshot(element_registry_arg, project, output_dir):
            snap = real_finalize_snapshot(element_registry_arg, project, output_dir)
            snap.snapshot = {}
            return snap

        monkeypatch.setattr(fin, "_finalize_snapshot", _empty_snapshot)
        with pytest.raises(SemanticLayerIncompleteError) as exc_info:
            finalize(_APP_PROJECT, layers, require_template=False)

        gap_report = finalizer_mod.json.loads(
            Path(exc_info.value.gap_report_path).read_text(encoding="utf-8")
        )
        assert gap_report["missing_snapshot"] == ["P1", "P2"]
        assert gap_report["missing_template"] == []


class TestWebProjectTemplateGateUnchanged:
    """Web project: default require_template=True — zero behavior change."""

    def test_missing_template_still_blocks(self, tmp_path, caplog):
        element_registry, intent_hints = _two_pages()
        layers = _make_semantic_layers(
            tmp_path,
            intent_hints=intent_hints,
            element_registry=element_registry,
            template_path=str(tmp_path / "nonexistent" / "page_template.py.tpl"),
        )
        # Default kwarg omitted — must behave exactly like require_template=True.
        with caplog.at_level(logging.INFO, logger=FINALIZER_LOGGER):
            with pytest.raises(SemanticLayerIncompleteError) as exc_info:
                finalize(_WEB_PROJECT, layers)

        assert exc_info.value.total_pages == 2
        assert exc_info.value.incomplete_pages == 2
        gap_report = finalizer_mod.json.loads(
            Path(exc_info.value.gap_report_path).read_text(encoding="utf-8")
        )
        assert gap_report["missing_template"] == ["P1", "P2"]
        # The bypass marker must NEVER appear on the web path.
        assert "mobile page 无模板（预期）" not in caplog.text
        assert "template gate bypassed" not in caplog.text

    def test_existing_template_passes(self, tmp_path):
        element_registry, intent_hints = _two_pages()
        template_file = tmp_path / "page_template.py.tpl"
        template_file.write_text("# minimal web template\n", encoding="utf-8")
        layers = _make_semantic_layers(
            tmp_path,
            intent_hints=intent_hints,
            element_registry=element_registry,
            template_path=str(template_file),
        )
        result = finalize(_WEB_PROJECT, layers)

        assert isinstance(result, FinalizeResult)
        assert result.complete_pages == 2
        assert result.incomplete_pages == 0
