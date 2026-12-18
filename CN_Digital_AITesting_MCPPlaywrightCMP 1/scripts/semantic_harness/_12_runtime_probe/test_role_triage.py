"""Unit tests for the role-permission-triage skill probe (spec Task 3).

Covers the pure logic of ``semantic_harness._12_runtime_probe.role_triage``
plus an end-to-end triage over a synthetic SUT source tree — NO real DB and
NO real project source:

  - action/object derivation: verb→write/read class, api-path→permission
    objects (synonyms + plurals), cache-key normalization
  - scanners: Casbin ``p, role, obj, act`` policy rows, ``require(...)``
    guard call-sites, comment hints, FE guards
  - role mapping: minimal-privilege source role wins, domain hit/miss, the
    mandatory low-downgrade on a domain miss (spec: 角色 ∉ 角色域)
  - confidence tiers: high (guard + matrix), medium (one side / comments),
    low (no evidence)
  - cache: confirmed-only writes (high auto, medium via --confirm, low
    never), cache-hit short-circuits the re-scan, malformed cache tolerated
  - role-domain lookup is DB-free in tests (explicit role_domain argument)

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_12_runtime_probe/test_role_triage.py -q
    python -m semantic_harness._12_runtime_probe.test_role_triage
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import semantic_harness._12_runtime_probe.role_triage as rt
from semantic_harness._12_runtime_probe.role_triage import (
    action_class,
    cache_key,
    load_cache,
    map_to_role_domain,
    normalize_api_path,
    object_candidates,
    scan_comment_hints,
    scan_fe_guards,
    scan_guard_calls,
    scan_permission_matrix,
    store_cache_entry,
    triage_permission_failure,
)


# ── Action / object derivation ───────────────────────────────────────────────

class TestActionClass(unittest.TestCase):

    def test_write_verbs(self):
        for verb in ("create", "delete", "fill", "submit", "import", "write"):
            self.assertEqual(action_class(verb), "write", verb)

    def test_read_verbs(self):
        for verb in ("read", "list", "view", "search", "export"):
            self.assertEqual(action_class(verb), "read", verb)

    def test_unknown_defaults_to_write(self):
        # A failing interaction is a state change until proven read.
        self.assertEqual(action_class("click"), "write")
        self.assertEqual(action_class(""), "write")

    def test_multi_word_action_uses_first_known_verb(self):
        self.assertEqual(action_class("fill form value"), "write")
        self.assertEqual(action_class("verify row visible"), "read")


class TestObjectCandidates(unittest.TestCase):

    def test_api_path_with_synonym(self):
        # dictionaries → dictionary (singular) → config (canonical synonym)
        tokens = object_candidates("/api/v1/dictionaries/client")
        self.assertIn("dictionary", tokens)
        self.assertIn("config", tokens)
        self.assertNotIn("dictionarie", tokens)  # no naive rstrip("s")

    def test_plural_and_singular_kept(self):
        tokens = object_candidates("/api/v1/quotes")
        self.assertIn("quote", tokens)
        self.assertIn("quotes", tokens)

    def test_target_words_included(self):
        tokens = object_candidates("", "Dictionary name field")
        self.assertIn("dictionary", tokens)
        self.assertIn("config", tokens)

    def test_empty_inputs(self):
        self.assertEqual(object_candidates("", ""), [])

    def test_non_api_path_first_segment(self):
        tokens = object_candidates("workspaces/42")
        self.assertIn("workspace", tokens)


class TestCacheKey(unittest.TestCase):

    def test_normalizes_scheme_host_query_case(self):
        self.assertEqual(
            cache_key("E1", "Write", "https://Host/api/v1/Config/?x=1"),
            cache_key("e1", "write", "/api/v1/config"),
        )

    def test_environment_isolated(self):
        self.assertNotEqual(
            cache_key("1", "write", "/api/v1/config"),
            cache_key("2", "write", "/api/v1/config"),
        )


# ── Role mapping ─────────────────────────────────────────────────────────────

class TestMapToRoleDomain(unittest.TestCase):

    def test_minimal_privilege_wins(self):
        # owner (rank 1) grants the op too → preferred over platform_admin.
        role, matched, ok = map_to_role_domain(
            ["platform_admin", "owner"], ["Admin", "PM", "SuperAdmin"],
        )
        self.assertEqual((role, matched, ok), ("Admin", "owner", True))

    def test_domain_miss_returns_false(self):
        role, matched, ok = map_to_role_domain(["owner"], ["PM"])
        self.assertEqual((role, matched, ok), ("", "", False))

    def test_no_domain_skips_validation(self):
        role, matched, ok = map_to_role_domain(["owner"], None)
        self.assertEqual((role, matched), ("Admin", "owner"))
        self.assertIsNone(ok)

    def test_alias_order_respected(self):
        role, _, ok = map_to_role_domain(["member"], ["PM", "Admin"])
        self.assertEqual((role, ok), ("PM", True))


# ── Scanners (real DealForce-shaped text) ────────────────────────────────────

_POLICY_TEXT = (
    "# Permission matrix — three default system roles\n"
    "p, platform_admin, *, *\n"
    "p, owner, config, write\n"
    "p, member, config, read\n"
    "g, owner, member\n"
)
_GUARD_TEXT = (
    "def upsert(self, session, auth, payload):\n"
    "    self._authz.require(auth, \"config\", \"write\")\n"
    "    return self._repo.upsert(session, payload)\n"
)


class TestScanPermissionMatrix(unittest.TestCase):

    def test_matching_rows_found(self):
        rows = scan_permission_matrix(
            _POLICY_TEXT, "policy.csv", ["write", "*"], ["config"],
        )
        self.assertEqual(
            [(r["role"], r["obj"], r["act"]) for r in rows],
            [("platform_admin", "*", "*"), ("owner", "config", "write")],
        )
        self.assertEqual(rows[1]["line"], 3)  # file:line evidence

    def test_inheritance_rows_ignored(self):
        rows = scan_permission_matrix(
            _POLICY_TEXT, "policy.csv", ["write"], ["config"],
        )
        self.assertFalse(any(r["role"] == "g" for r in rows))

    def test_comment_lines_skipped(self):
        rows = scan_permission_matrix(
            "# p, owner, config, write\n", "policy.csv", ["write"], ["config"],
        )
        self.assertEqual(rows, [])


class TestScanGuardCalls(unittest.TestCase):

    def test_exact_guard_call(self):
        hits = scan_guard_calls(
            _GUARD_TEXT, "service.py", ["write"], ["config"],
        )
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0]["exact"])
        self.assertEqual((hits[0]["obj"], hits[0]["act"]), ("config", "write"))
        self.assertEqual(hits[0]["line"], 2)

    def test_action_mismatch_not_exact(self):
        hits = scan_guard_calls(
            _GUARD_TEXT, "service.py", ["delete"], ["config"],
        )
        self.assertEqual(len(hits), 1)
        self.assertFalse(hits[0]["exact"])


class TestCommentAndFeScanners(unittest.TestCase):

    def test_comment_hint_needs_role_word(self):
        hits = scan_comment_hints(
            "# only admins may edit config\n# config table here\n",
            "a.py", ["config"],
        )
        self.assertEqual(len(hits), 1)

    def test_fe_guard_detected_in_ts(self):
        hits = scan_fe_guards(
            "export const canEdit = hasPermission(user, 'config');\n",
            "App.tsx",
        )
        self.assertEqual(len(hits), 1)


# ── Cache ────────────────────────────────────────────────────────────────────

class TestCache(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        patcher = mock.patch.object(
            rt, "cache_path",
            side_effect=lambda project: self.tmp / f"{project}.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_round_trip(self):
        store_cache_entry(
            "dealforce", "1", "write", "/api/v1/config", "Admin",
            [{"file": "a", "line": 1, "kind": "policy_row", "text": "t"}],
            "high",
        )
        entries = load_cache("dealforce")
        key = cache_key("1", "write", "/api/v1/config")
        self.assertIn(key, entries)
        self.assertEqual(entries[key]["role"], "Admin")
        self.assertIn("confirmed_at", entries[key])

    def test_missing_or_malformed_cache_tolerated(self):
        self.assertEqual(load_cache("nope"), {})
        (self.tmp / "bad.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(load_cache("bad"), {})

    def test_missing_project_isolated_files(self):
        store_cache_entry("projA", "1", "write", "/a", "Admin", [], "high")
        store_cache_entry("projB", "1", "write", "/a", "PM", [], "high")
        self.assertNotEqual(
            load_cache("projA")[cache_key("1", "write", "/a")]["role"],
            load_cache("projB")[cache_key("1", "write", "/a")]["role"],
        )


# ── End-to-end triage (synthetic SUT tree, no DB) ────────────────────────────

_DOMAIN = ["Admin", "PM", "SuperAdmin"]


class TestTriageEndToEnd(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Synthetic DealForce-shaped source tree.
        policy = self.root / "packages/platform/src/x/authz/policy.csv"
        policy.parent.mkdir(parents=True)
        policy.write_text(_POLICY_TEXT, encoding="utf-8")
        service = self.root / "packages/application/src/x/config/service.py"
        service.parent.mkdir(parents=True)
        service.write_text(_GUARD_TEXT, encoding="utf-8")
        # Isolated cache file.
        self.cache_dir = self.root / "_00_config/role_evidence_cache"
        cache_patcher = mock.patch.object(
            rt, "cache_path",
            side_effect=lambda project: self.cache_dir / f"{project}.json",
        )
        cache_patcher.start()
        self.addCleanup(cache_patcher.stop)

    def _triage(self, **kwargs):
        kwargs.setdefault("source_root", str(self.root))
        kwargs.setdefault("role_domain", _DOMAIN)
        return triage_permission_failure("testproj", **kwargs)

    def test_high_confidence_full_evidence_and_cached(self):
        triage = self._triage(
            action="fill", api_path="/api/v1/config", environment_id="1",
        )
        self.assertEqual(triage.confidence, "high")
        self.assertEqual(triage.required_role, "Admin")
        self.assertEqual(triage.matched_source_role, "owner")
        self.assertTrue(triage.domain_ok)
        kinds = {e["kind"] for e in triage.evidence}
        self.assertIn("policy_row", kinds)
        self.assertIn("guard_call", kinds)
        # High auto-confirms → cache written for incremental automation.
        entries = load_cache("testproj")
        self.assertIn(cache_key("1", "fill", "/api/v1/config"), entries)

    def test_cache_hit_skips_rescan(self):
        self._triage(action="fill", api_path="/api/v1/config",
                     environment_id="1")
        with mock.patch.object(
            rt, "_scan_sources", side_effect=AssertionError("must not rescan"),
        ):
            triage = self._triage(action="fill", api_path="/api/v1/config",
                                  environment_id="1")
        self.assertTrue(triage.cache_hit)
        self.assertEqual(triage.confidence, "high")
        self.assertEqual(triage.required_role, "Admin")

    def _seed_disconfirmed_cache(self):
        """Store a confirmed entry, then mark it runtime-disconfirmed the way
        matrix forensics does (live 403 evidence outranks the static scan)."""
        store_cache_entry("testproj", "1", "fill", "/api/v1/config",
                          "Admin", [], "high")
        key = cache_key("1", "fill", "/api/v1/config")
        entries = load_cache("testproj")
        entries[key]["runtime_disconfirmed"] = {
            "date": "2026-09-11",
            "summary": "403 under all known roles (live write probes)",
        }
        rt.cache_path("testproj").write_text(
            json.dumps({"project": "testproj", "updated_at": "x",
                        "entries": entries}), encoding="utf-8",
        )
        return key

    def test_runtime_disconfirmed_cache_forces_low(self):
        key = self._seed_disconfirmed_cache()
        triage = self._triage(action="fill", api_path="/api/v1/config",
                              environment_id="1")
        self.assertEqual(triage.confidence, "low")
        self.assertFalse(triage.cache_hit)
        self.assertIn("RUNTIME-DISCONFIRMED", triage.reason)
        # The derived forensics role is preserved for the human reviewer.
        self.assertEqual(triage.required_role, "Admin")
        # low is never cached → the disconfirmation marker survives.
        self.assertIn("runtime_disconfirmed", load_cache("testproj")[key])

    def test_runtime_disconfirmed_cache_not_overwritten_by_rescan(self):
        key = self._seed_disconfirmed_cache()
        before = load_cache("testproj")[key]["runtime_disconfirmed"]
        # A fresh re-scan re-derives the static "writable" answer; the
        # forced-low must prevent the auto-store from wiping the marker.
        self._triage(action="fill", api_path="/api/v1/config",
                     environment_id="1")
        after = load_cache("testproj")[key]
        self.assertEqual(after.get("runtime_disconfirmed"), before)

    def test_domain_miss_forces_low(self):
        triage = self._triage(
            action="fill", api_path="/api/v1/config", environment_id="1",
            role_domain=["PM"],  # owner→Admin NOT in domain; no alias fits
        )
        self.assertEqual(triage.confidence, "low")
        self.assertEqual(triage.required_role, "")
        self.assertFalse(triage.domain_ok)
        # low is NEVER cached.
        self.assertEqual(load_cache("testproj"), {})

    def test_guard_without_matrix_is_medium_and_not_cached(self):
        policy = self.root / "packages/platform/src/x/authz/policy.csv"
        policy.unlink()
        triage = self._triage(action="fill", api_path="/api/v1/config")
        self.assertEqual(triage.confidence, "medium")
        self.assertEqual(triage.required_role, "")  # no source role names it
        # Medium without explicit confirmation is not cached either.
        self.assertEqual(load_cache("testproj"), {})

    def test_medium_confirm_writes_cache(self):
        # Matrix-only (guard file removed) → medium WITH a derivable role —
        # the human --confirm then caches the finding for future runs.
        service = self.root / "packages/application/src/x/config/service.py"
        service.unlink()
        triage = self._triage(action="fill", api_path="/api/v1/config",
                              confirm=True, role_domain=None)
        self.assertEqual(triage.confidence, "medium")
        self.assertEqual(triage.required_role, "Admin")
        self.assertEqual(
            load_cache("testproj")[cache_key("", "fill", "/api/v1/config")][
                "confidence"], "medium",
        )

    def test_no_derivable_object_is_low(self):
        triage = self._triage(action="fill", api_path="", target="")
        self.assertEqual(triage.confidence, "low")
        self.assertIn("no permission-object", triage.reason)

    def test_no_evidence_is_low(self):
        empty = self.root / "empty_src"
        empty.mkdir()
        triage = triage_permission_failure(
            "testproj", action="fill", api_path="/api/v1/unknowns/thing",
            role_domain=_DOMAIN, source_root=str(empty),
        )
        self.assertEqual(triage.confidence, "low")
        self.assertIn("no RBAC evidence", triage.reason)


class TestFetchRoleDomain(unittest.TestCase):

    def test_uses_injected_connection(self):
        conn = mock.Mock()
        cursor = mock.Mock()
        cursor.fetchall.return_value = [("Admin",), ("PM",), (None,), ("",)]
        conn.cursor.return_value = cursor
        with mock.patch.object(rt, "__package__", rt.__package__):
            domain = rt.fetch_role_domain("123", conn=conn)
        self.assertEqual(domain, ["Admin", "PM"])
        self.assertFalse(conn.close.called)  # injected conn is not closed

    def test_no_environment_no_db(self):
        self.assertEqual(rt.fetch_role_domain(""), [])

    def test_db_failure_returns_empty(self):
        conn = mock.Mock()
        conn.cursor.side_effect = RuntimeError("boom")
        self.assertEqual(rt.fetch_role_domain("123", conn=conn), [])


if __name__ == "__main__":
    unittest.main()
