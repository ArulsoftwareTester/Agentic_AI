"""Verify-template fingerprint — single source of truth for template freshness.

Spec: P-Fix-PrecheckSameSource (2026-09-05).

Root cause this fixes:
  verify_executor.py read verify_runtime.py.tpl ONCE at module import, and
  helper_bundle.py compiled the helper namespace ONCE per process. When the
  template was edited while a long-lived process (MCP server / pipeline)
  kept running, precheck kept validating against the OLD template while a
  fresh process (batch runtime) picked up the NEW one → precheck verdicts
  and runtime behavior diverged ("初心不一致": the precheck no longer told
  the truth about what runtime would do).

Consumers:
  - verify_executor._refresh_template_if_changed(): mtime-based self-heal
    of the in-process template caches (_SLICE_CACHE / _STRIPPED_CACHE).
  - helper_bundle.build_helper_namespace(): rebuild the namespace when the
    underlying template sources change (instead of caching forever).
  - runtime_executability_precheck._write_results(): stamps the fingerprint
    into precheck_results.json so downstream consumers can verify that the
    precheck verdicts were produced by the CURRENT template.
  - run_pipeline --from-stage gate: refuses to REUSE precheck results whose
    fingerprint no longer matches (same-source gate).

The fingerprint covers the two files that feed BOTH the verify executor's
template content and the helper_bundle verify/shared namespaces:
  - verify_engine/templates/verify_runtime.py.tpl
  - mcp_server/shared_ui_helpers.py.tpl
Fingerprint = sha1 over "path:size:mtime_ns" lines → stable across runs on
the same machine, changes whenever any file is touched. Empty string on
error (callers treat "" as "unknown / legacy artifact" and degrade to a
warning instead of a hard gate).
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_VERIFY_ENGINE_DIR = Path(__file__).parent
_VERIFY_TEMPLATE_PATH = _VERIFY_ENGINE_DIR / "templates" / "verify_runtime.py.tpl"
_SHARED_HELPERS_PATH = _VERIFY_ENGINE_DIR.parent / "shared_ui_helpers.py.tpl"

#: The files whose (size, mtime_ns) make up the verify-template fingerprint.
#: verify_runtime.py.tpl + shared_ui_helpers.py.tpl are the inputs of BOTH
#: verify_executor._TEMPLATE_CONTENT and the helper_bundle namespaces.
VERIFY_TEMPLATE_FILES: Tuple[Path, ...] = (
    _VERIFY_TEMPLATE_PATH,
    _SHARED_HELPERS_PATH,
)


def stat_files(paths: List[Path]) -> Dict[str, Tuple[int, int]]:
    """Return {path_str: (size, mtime_ns)} for every EXISTING file.

    Missing files are silently skipped (a missing optional override must not
    break fingerprinting; its absence is itself part of the fingerprint via
    the other files' stat lines — good enough for staleness detection).
    """
    out: Dict[str, Tuple[int, int]] = {}
    for p in paths:
        try:
            st = p.stat()
        except OSError:
            continue
        out[str(p)] = (st.st_size, st.st_mtime_ns)
    return out


def fingerprint_files(paths: List[Path]) -> str:
    """sha1 fingerprint (16 hex chars) over path:size:mtime_ns lines.

    Returns "" when NO path could be stat'ed (defensive — callers treat ""
    as 'fingerprint unknown' and fall back to warnings, never to a hard
    gate on a broken filesystem read).
    """
    stats = stat_files(paths)
    if not stats:
        return ""
    joined = "\n".join(f"{p}:{s}:{m}" for p, (s, m) in sorted(stats.items()))
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:16]


def get_verify_template_fingerprint() -> str:
    """Fingerprint of the verify template + shared helpers (see module doc).

    Never raises — returns "" on unexpected errors so gate consumers can
    degrade to a warning (an unavailable fingerprint must not crash the
    pipeline; it just cannot prove same-source).
    """
    try:
        return fingerprint_files(list(VERIFY_TEMPLATE_FILES))
    except Exception as e:  # noqa: BLE001 — defensive, fingerprint is advisory
        logger.warning("template_fingerprint: failed to compute fingerprint: %s", e)
        return ""
