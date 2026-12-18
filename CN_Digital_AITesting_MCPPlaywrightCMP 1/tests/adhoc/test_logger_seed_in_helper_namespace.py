"""P-Fix-HelperNamespaceLogger: externalized-helper namespace must seed _logger.

Regression evidence (batch 713f5d4b, case 987406833729675264 Step3):
  - Engine log: [StepExecutor-IntentDirect] result=passed, then the generated
    script died with "NameError: name '_logger' is not defined"
    (source=intent_direct).
  - The failing call is _locate_table's failure path (table_template L81:
    _logger.info(...)).
  - Local rebuild proved the script TEXT contains `from loguru import logger
    as _logger` (P-LoggerImport) — the import exists but NEVER reaches the
    helper's globals:
      * P2 externalized helpers are extracted def-ONLY (_extract_helper_source
        does not carry top-level imports).
      * An externalized helper's __globals__ IS the helper namespace (ns), not
        the script exec's loc (helper_bundle.py L1537-1538 note).
      * P-Fix-NamespaceBridge seeded stdlib only (_json/_asyncio/_re/...) —
        _logger was missing.

Fix: seed ns["_logger"] with the same loguru logger the templates import.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.mcp_server.helper_bundle import build_helper_namespace


@pytest.mark.parametrize("project", ["flow", "testing_coworker", "oneforma", "ups"])
def test_namespace_seeds_logger(project):
    """build_helper_namespace must expose _logger for externalized helpers."""
    ns = build_helper_namespace(project)
    assert "_logger" in ns, (
        f"helper namespace for project={project} is missing '_logger'. "
        "Externalized helpers' __globals__ IS this namespace, and helpers "
        "like _locate_table call _logger.info on their failure path — "
        "without the seed they raise NameError "
        "(batch 713f5d4b, case 987406833729675264 Step3)."
    )
    logger_obj = ns["_logger"]
    # loguru Logger exposes .info/.warning/.error callables
    assert callable(getattr(logger_obj, "info", None)), (
        "ns['_logger'] must be a logger object with .info()"
    )
    assert callable(getattr(logger_obj, "warning", None)), (
        "ns['_logger'] must be a logger object with .warning()"
    )


@pytest.mark.parametrize("project", ["flow", "testing_coworker"])
def test_namespace_still_seeds_stdlib(project):
    """Guard the P-Fix-NamespaceBridge seed block — _logger must not displace it."""
    ns = build_helper_namespace(project)
    for key in ("_json", "_asyncio", "_re", "_logging", "json", "asyncio", "re",
                "logging", "datetime", "timezone", "timedelta"):
        assert key in ns, (
            f"stdlib seed key '{key}' missing from helper namespace "
            f"(project={project}) — P-Fix-NamespaceBridge regressed while "
            "adding the _logger seed."
        )
