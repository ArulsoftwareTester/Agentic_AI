"""B4-CommentSelfTrip: generated upload scripts must contain ZERO forbidden literals.

Regression evidence (batch 713f5d4b, 2026-09-25, 3 upload steps):
  - Step failed with "Script blocked by B4 static security check
    (pattern=os.remove); IntentDirect fallback unavailable"
  - Engine log: [StepExecutor-ScriptBlocked] pattern=os.remove, source=intent_direct
    then "IntentDirect fallback did not produce a safe script" — the reroute
    regenerated the SAME deterministic template output, which got blocked again
    (self-deadloop).
  - Local rebuild of FlowFormExecutor.build("upload", ...): 4 hits, ALL inside
    the P-Fix-GenExecConsistency COMMENT (lines 94/96) — zero in code body.

Root cause: OrchestratorStepExecutor.IsScriptBlocked (L3551-3568) matches
plain substring (OrdinalIgnoreCase) — template COMMENTS hit the gate too.
The P-Fix-GenExecConsistency comment spelled out the literal dotted removal
call names it was warning about.

Fix (P-Fix-CommentSelfTrip, 2026-09-26): reworded the comment in all 4
project form templates to describe the calls without the literal dotted
spellings.

This test mirrors IsScriptBlocked exactly: plain substring, case-insensitive,
over the FULL generated script (comments included). The forbidden list is
hardcoded from OrchestratorConstants.ForbiddenScriptPatterns
(OrchestratorConstants.cs L44-59).
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logging.disable(logging.CRITICAL)

# OrchestratorConstants.ForbiddenScriptPatterns (OrchestratorConstants.cs L44-59)
FORBIDDEN_PATTERNS = [
    "import subprocess",
    "__import__",
    "eval(",
    "exec(",
    " open(",
    "os.system",
    "os.popen",
    "os.exec",
    "os.remove",
    "os.unlink",
    "os.rmdir",
    "subprocess.Popen",
    "subprocess.run",
]

# The 4 projects whose form templates carried the self-tripping comment.
# (grep over src/mcp_server/**/*.tpl shows zero forbidden literals anywhere;
# these 4 are the incident scope and get the full runtime rebuild sweep.)
UPLOAD_EXECUTORS = [
    ("flow", "src.mcp_server.projects.flow.form_executor", "FlowFormExecutor"),
    ("oneforma", "src.mcp_server.projects.oneforma.form_executor", "OneFormaFormExecutor"),
    ("ups", "src.mcp_server.projects.ups.form_executor", "UpsFormExecutor"),
    ("testing_coworker", "src.mcp_server.projects.testing_coworker.form_executor", "TestingCoworkerFormExecutor"),
]


def _scan_forbidden(script: str) -> list[tuple[str, int, str]]:
    """Mirror IsScriptBlocked: plain substring, OrdinalIgnoreCase, whole script."""
    low = script.lower()
    hits = []
    for pat in FORBIDDEN_PATTERNS:
        idx = low.find(pat.lower())
        while idx != -1:
            line_no = script.count("\n", 0, idx) + 1
            line = script.splitlines()[line_no - 1].strip()
            hits.append((pat, line_no, line[:150]))
            idx = low.find(pat.lower(), idx + 1)
    return hits


@pytest.mark.parametrize("project,module_name,class_name", UPLOAD_EXECUTORS)
def test_upload_script_has_zero_forbidden_literals(project, module_name, class_name):
    """build('upload', ...) output must pass the B4 substring gate, comments included."""
    import importlib

    mod = importlib.import_module(module_name)
    executor_cls = getattr(mod, class_name)

    intent = {
        "context": "form",
        "action": "upload",
        "target_type": "input",
        "label": "Select / drag file to upload",
        "value": "TBImport.xlsx",
        "project": project,
    }
    script = executor_cls.build("upload", json.dumps(intent))

    hits = _scan_forbidden(script)
    assert hits == [], (
        f"Generated upload script for project={project} contains B4 forbidden "
        f"literals — the step would be blocked at runtime and IntentDirect "
        f"reroute regenerates the same script (self-deadloop). "
        f"Keep forbidden literals OUT of template comments AND code: {hits[:10]}"
    )


@pytest.mark.parametrize(
    "template_relpath",
    [
        "src/mcp_server/projects/flow/templates/form_template.py.tpl",
        "src/mcp_server/projects/oneforma/templates/form_template.py.tpl",
        "src/mcp_server/projects/ups/templates/form_template.py.tpl",
        "src/mcp_server/projects/testing_coworker/templates/form_template.py.tpl",
    ],
)
def test_comment_selftrip_marker_present(template_relpath):
    """Each incident template must carry the P-Fix-CommentSelfTrip marker."""
    tpl = PROJECT_ROOT / template_relpath
    src = tpl.read_text(encoding="utf-8")
    assert "P-Fix-CommentSelfTrip" in src, (
        f"P-Fix-CommentSelfTrip marker missing from {template_relpath}. "
        "This marker documents why forbidden literals must stay out of "
        "template comments."
    )
