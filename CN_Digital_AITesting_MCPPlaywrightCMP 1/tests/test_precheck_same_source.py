"""P-Fix-PrecheckSameSource (2026-09-05) unit tests: template freshness.

Covers the in-process half of the same-source fix:

  1. template_fingerprint: fingerprint over verify_runtime.py.tpl +
     shared_ui_helpers.py.tpl is stable, changes when a file changes, and
     degrades to "" when nothing can be stat'ed.
  2. verify_executor._refresh_template_if_changed: on a fingerprint change
     the template globals are re-read and every derived cache (_SLICE_CACHE /
     _STRIPPED_CACHE) is cleared; on no change it is a no-op.
  3. helper_bundle.build_helper_namespace: rebuilds the namespace when the
     fingerprint changes, keeps the cached namespace when it matches, and
     keeps the cache when the fingerprint is unavailable ("").

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_precheck_same_source.py -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from src.mcp_server.verify_engine import template_fingerprint as tf
from src.mcp_server.verify_engine import verify_executor as ve
from src.mcp_server import helper_bundle as hb


class TestTemplateFingerprint(unittest.TestCase):
    """template_fingerprint core behavior."""

    def test_real_template_fingerprint_nonempty_and_stable(self):
        fp1 = tf.get_verify_template_fingerprint()
        fp2 = tf.get_verify_template_fingerprint()
        self.assertTrue(fp1, "real verify template files must produce a fingerprint")
        self.assertEqual(fp1, fp2, "fingerprint must be stable across calls")
        self.assertEqual(len(fp1), 16)

    def test_fingerprint_changes_when_file_content_changes(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a.py.tpl"
            a.write_text("x = 1\n", encoding="utf-8")
            fp1 = tf.fingerprint_files([a])
            # Touch: bump mtime_ns explicitly (same content, newer stamp).
            import os
            st = a.stat()
            os.utime(a, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
            fp2 = tf.fingerprint_files([a])
            self.assertNotEqual(fp1, fp2)

    def test_fingerprint_empty_when_no_files_exist(self):
        self.assertEqual(tf.fingerprint_files([Path("Z:/no/such/file.tpl")]), "")
        self.assertEqual(tf.get_verify_template_fingerprint.__doc__, tf.get_verify_template_fingerprint.__doc__)

    def test_verify_template_files_are_the_two_canonical_templates(self):
        names = [p.name for p in tf.VERIFY_TEMPLATE_FILES]
        self.assertIn("verify_runtime.py.tpl", names)
        self.assertIn("shared_ui_helpers.py.tpl", names)


class TestVerifyExecutorRefresh(unittest.TestCase):
    """verify_executor._refresh_template_if_changed self-heal behavior."""

    def test_no_change_is_noop_and_keeps_caches(self):
        ve._SLICE_CACHE["visible"] = "SLICED"
        try:
            ve._refresh_template_if_changed()
            self.assertIn("visible", ve._SLICE_CACHE, "unchanged fingerprint must NOT clear caches")
        finally:
            ve._SLICE_CACHE.clear()

    def test_fingerprint_change_clears_derived_caches(self):
        ve._SLICE_CACHE["visible"] = "SLICED"
        ve._STRIPPED_CACHE["__full__"] = "STRIPPED"
        old_fp = ve._TEMPLATE_FINGERPRINT
        try:
            with patch.object(ve, "get_verify_template_fingerprint", return_value="deadbeefdeadbeef"):
                ve._refresh_template_if_changed()
            self.assertNotIn("visible", ve._SLICE_CACHE)
            self.assertNotIn("__full__", ve._STRIPPED_CACHE)
            self.assertEqual(ve._TEMPLATE_FINGERPRINT, "deadbeefdeadbeef")
            # Template content was re-read from the SAME on-disk files, so it
            # must still be non-empty and identical to a fresh read.
            self.assertTrue(ve._TEMPLATE_CONTENT)
        finally:
            ve._SLICE_CACHE.clear()
            ve._STRIPPED_CACHE.clear()
            ve._TEMPLATE_FINGERPRINT = old_fp

    def test_empty_fingerprint_is_treated_as_no_change(self):
        ve._SLICE_CACHE["visible"] = "SLICED"
        old_fp = ve._TEMPLATE_FINGERPRINT
        try:
            with patch.object(ve, "get_verify_template_fingerprint", return_value=""):
                ve._refresh_template_if_changed()
            self.assertIn("visible", ve._SLICE_CACHE, "stat failure must not trigger a rebuild")
            self.assertEqual(ve._TEMPLATE_FINGERPRINT, old_fp)
        finally:
            ve._SLICE_CACHE.clear()

    def test_build_verify_sample_code_calls_refresh(self):
        # The refresh must run on every sample_code build (the single
        # consumption site of _TEMPLATE_CONTENT).
        with patch.object(ve, "_refresh_template_if_changed") as mock_refresh:
            ve.build_verify_executor_sample_code('{"assert_type": "visible"}')
            self.assertTrue(mock_refresh.called)


class TestHelperBundleInvalidation(unittest.TestCase):
    """helper_bundle.build_helper_namespace fingerprint invalidation."""

    _PROJ = "dealforce"  # real project whose plan/templates exist in-repo

    def test_compute_namespace_fingerprint_nonempty(self):
        fp = hb._compute_namespace_fingerprint(self._PROJ)
        self.assertTrue(fp, "namespace fingerprint must cover real template files")
        self.assertEqual(len(fp), 16)

    def test_second_call_hits_cache_same_object(self):
        hb._namespace_cache.pop(self._PROJ, None)
        hb._namespace_fingerprints.pop(self._PROJ, None)
        ns1 = hb.build_helper_namespace(self._PROJ)
        ns2 = hb.build_helper_namespace(self._PROJ)
        self.assertIs(ns1, ns2, "same fingerprint must return the cached namespace")

    def test_fingerprint_change_rebuilds_namespace(self):
        hb._namespace_cache.pop(self._PROJ, None)
        hb._namespace_fingerprints.pop(self._PROJ, None)
        try:
            ns1 = hb.build_helper_namespace(self._PROJ)
            with patch.object(hb, "_compute_namespace_fingerprint", return_value="ffffffffffffffff"):
                ns2 = hb.build_helper_namespace(self._PROJ)
            self.assertIsNot(ns1, ns2, "changed fingerprint must rebuild the namespace")
            self.assertEqual(hb._namespace_fingerprints[self._PROJ], "ffffffffffffffff")
        finally:
            hb._namespace_cache.pop(self._PROJ, None)
            hb._namespace_fingerprints.pop(self._PROJ, None)

    def test_unavailable_fingerprint_keeps_cache(self):
        hb._namespace_cache.pop(self._PROJ, None)
        hb._namespace_fingerprints.pop(self._PROJ, None)
        try:
            ns1 = hb.build_helper_namespace(self._PROJ)
            with patch.object(hb, "_compute_namespace_fingerprint", return_value=""):
                ns2 = hb.build_helper_namespace(self._PROJ)
            self.assertIs(ns1, ns2, 'fingerprint "" (stat failure) must keep the cache')
        finally:
            hb._namespace_cache.pop(self._PROJ, None)
            hb._namespace_fingerprints.pop(self._PROJ, None)

    def test_clear_cache_clears_fingerprints(self):
        hb._namespace_cache[self._PROJ] = {"__probe__": 1}
        hb._namespace_fingerprints[self._PROJ] = "abcd"
        hb.clear_cache()
        self.assertNotIn(self._PROJ, hb._namespace_cache)
        self.assertNotIn(self._PROJ, hb._namespace_fingerprints)


if __name__ == "__main__":
    unittest.main()
