"""P-Fix-GenExecConsistency (2026-09-01): templates must not contain B4
forbidden patterns.

Root cause (batch run 2026-09-01 06:26, 7/10 failures): the form templates'
upload branch cleaned up temp files with ``_os.remove`` / ``_os.rmdir``. The
C# runtime gate (OrchestratorStepExecutor.IsScriptBlocked, patterns sourced
from OrchestratorConstants.ForbiddenScriptPatterns) substring-blocks any
script containing "os.remove"/"os.rmdir" — so the harness's OWN full-template
render (fallback path for boundary expansion cases, source=intent_direct,
identical script_hash across cases) was rejected by its own execution gate.

The mirror of the C# single-source constant lives here as a test-level list.
If the C# list changes, this test list must change with it (they are the two
sides of the generation/execution consistency contract).

Fix: templates use pathlib (``_Path.unlink(missing_ok=True)`` /
``_Path.rmdir()``) for temp-file cleanup — semantically identical, not in the
forbidden list.
"""
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# Mirror of OrchestratorConstants.ForbiddenScriptPatterns (C# side).
# Keep in sync — see docstring above.
FORBIDDEN_PATTERNS = [
    "import subprocess",
    "__import__",
    "eval(",
    "exec(",
    " open(",
    "os.system",
    "os.popen",
    "os.exec",
    "os.remove(",
    "os.unlink(",
    "os.rmdir(",
    "subprocess.Popen",
    "subprocess.run",
]

TEMPLATE_FILES = sorted(
    REPO_ROOT.glob("src/mcp_server/projects/*/templates/*.tpl")
) + [REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"]


@pytest.mark.parametrize("tpl_path", TEMPLATE_FILES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_template_must_not_contain_b4_forbidden_patterns(tpl_path):
    """Any .tpl file that is spliced into generated sample_code must stay
    clean of the B4 forbidden patterns — otherwise the C# runtime gate blocks
    the harness's own deterministic codegen output (evidence: batch
    2026-09-01 06:26, 7/10 failures at Step 4, source=intent_direct)."""
    content = tpl_path.read_text(encoding="utf-8")
    for pattern in FORBIDDEN_PATTERNS:
        assert pattern not in content, (
            f"{tpl_path.relative_to(REPO_ROOT)} contains forbidden pattern "
            f"{pattern!r} — the C# B4 gate will block the generated script. "
            f"Use pathlib (Path.unlink / Path.rmdir) for file cleanup instead."
        )


def test_template_inventory_is_not_empty():
    """Guard against the glob silently matching nothing (path restructuring)."""
    assert len(TEMPLATE_FILES) > 0, "no templates found — check REPO_ROOT glob"
