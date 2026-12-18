"""Dispatch + provider behavior tests for census_auth (spec Task 2.3 / 4.1).

Pins the census auth seam BEFORE run_census is rewired onto it (Task 4.3):
  - resolve_provider dispatch: adapter_login opt-in -> AdapterLoginProvider;
    missing field / "legacy" / config load failure -> LegacyAuthProvider
    (conservative); UNRECOGNIZED value -> LegacyAuthProvider + WARNING naming
    the value (silent fallback is forbidden by spec).
  - AuthOutcome -> skip_reason mapping: failed -> "auth_failed".
  - LegacyAuthProvider branch behavior (context storage-state precedence,
    ensure_authenticated outcome + storage save) without a real browser.
  - AdapterLoginProvider.ensure_authenticated three outcomes against a mocked
    harness_login.login_page (success / False / exception).

All page-touching collaborators are patched at their lazy-import home
modules (census_probe / harness_login), so no Playwright browser is needed.
"""
import asyncio
import inspect
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import semantic_harness._12_runtime_probe.census_auth as census_auth
import semantic_harness._12_runtime_probe.census_probe as census_probe
import semantic_harness._12_runtime_probe.harness_login as harness_login
from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe.census_auth import (
    AUTH_FAILED_SKIP_REASON,
    AdapterLoginProvider,
    AuthOutcome,
    LegacyAuthProvider,
    census_skip_reason,
    resolve_provider,
)


def _run(coro_fn, *args, **kwargs):
    """Drive an async provider method from sync unittest code."""
    return asyncio.run(coro_fn(*args, **kwargs))


class _FakeContext:
    """Minimal async browser context recording storage_state(path) calls."""

    def __init__(self, save_error: Exception | None = None):
        self.storage_state_paths: list = []
        self._save_error = save_error

    async def storage_state(self, path=None):
        if self._save_error is not None:
            raise self._save_error
        self.storage_state_paths.append(path)


class TestAuthOutcome(unittest.TestCase):
    """AuthOutcome semantics + the frozen skip_reason mapping."""

    def test_ok_property_true_for_success_states(self):
        self.assertTrue(AuthOutcome(status="logged_in").ok)
        self.assertTrue(AuthOutcome(status="already_authenticated").ok)

    def test_ok_property_false_for_failed(self):
        self.assertFalse(AuthOutcome(status="failed", reason="login_failed").ok)

    def test_failed_maps_to_auth_failed_skip_reason(self):
        outcome = AuthOutcome(status="failed", reason="login_failed")
        self.assertEqual(census_skip_reason(outcome), "auth_failed")
        self.assertEqual(census_skip_reason(outcome), AUTH_FAILED_SKIP_REASON)

    def test_success_states_map_to_empty_skip_reason(self):
        self.assertEqual(census_skip_reason(AuthOutcome(status="logged_in")), "")
        self.assertEqual(
            census_skip_reason(AuthOutcome(status="already_authenticated")), ""
        )


class TestResolveProviderDispatch(unittest.TestCase):
    """Config-driven dispatch with conservative fallback (no heuristics)."""

    def _load_patch(self, config):
        return patch.object(ProjectConfig, "load", return_value=config)

    def test_adapter_login_opt_in_selects_adapter_provider(self):
        config = SimpleNamespace(census_auth_mode="adapter_login", project_id=42)
        with self._load_patch(config):
            provider = resolve_provider("some_project", 0)
        self.assertIsInstance(provider, AdapterLoginProvider)
        self.assertEqual(provider.project, "some_project")
        self.assertEqual(provider.project_id, 42)

    def test_explicit_legacy_selects_legacy_provider(self):
        config = SimpleNamespace(census_auth_mode="legacy", project_id=7)
        with self._load_patch(config):
            provider = resolve_provider("legacy_project", 0)
        self.assertIsInstance(provider, LegacyAuthProvider)
        self.assertEqual(provider.project_id, 7)

    def test_missing_field_selects_legacy_provider(self):
        # ProjectConfig instances from before the census_auth_mode field
        # existed (and empty values) must keep the legacy default.
        config = SimpleNamespace(project_id=7)
        with self._load_patch(config):
            provider = resolve_provider("old_project", 0)
        self.assertIsInstance(provider, LegacyAuthProvider)

    def test_config_load_failure_selects_legacy_provider(self):
        with patch.object(
            ProjectConfig, "load", side_effect=FileNotFoundError("no config.yaml")
        ):
            with self.assertLogs(
                "semantic_harness._12_runtime_probe.census_auth", level="INFO"
            ) as captured:
                provider = resolve_provider("ghost_project", 3)
        self.assertIsInstance(provider, LegacyAuthProvider)
        self.assertEqual(provider.project, "ghost_project")
        self.assertEqual(provider.project_id, 3)
        self.assertIn("config load failed", " ".join(captured.output))
        self.assertIn("legacy", " ".join(captured.output))

    def test_unrecognized_value_selects_legacy_provider_with_warning(self):
        # Silent fallback is forbidden: the WARNING must name the value so the
        # operator learns adapter login is NOT active.
        config = SimpleNamespace(census_auth_mode="adpter_login", project_id=9)
        with self._load_patch(config):
            with self.assertLogs(
                "semantic_harness._12_runtime_probe.census_auth", level="WARNING"
            ) as captured:
                provider = resolve_provider("typo_project", 0)
        self.assertIsInstance(provider, LegacyAuthProvider)
        joined = " ".join(captured.output)
        self.assertIn("unrecognized census_auth_mode value 'adpter_login'", joined)
        self.assertIn("falling back to legacy", joined)

    def test_project_id_derived_from_config_when_arg_is_zero(self):
        config = SimpleNamespace(census_auth_mode="adapter_login", project_id=123)
        with self._load_patch(config):
            provider = resolve_provider("derived_project", 0)
        self.assertEqual(provider.project_id, 123)


class TestProviderContract(unittest.TestCase):
    """Pin the minimal seam shape: ONE async method, nothing more."""

    def test_both_providers_expose_single_async_ensure_authenticated(self):
        for provider_cls in (LegacyAuthProvider, AdapterLoginProvider):
            provider = provider_cls("pin_project")
            self.assertTrue(
                inspect.iscoroutinefunction(provider.ensure_authenticated),
                f"{provider_cls.__name__}.ensure_authenticated must be async",
            )

    def test_legacy_provider_has_context_storage_state_hook(self):
        provider = LegacyAuthProvider("pin_project")
        self.assertTrue(callable(provider.context_storage_state))
        self.assertTrue(callable(provider.configure))

    def test_adapter_provider_storage_state_is_no_injection(self):
        provider = AdapterLoginProvider("pin_project")
        self.assertIsNone(provider.context_storage_state())
        # configure() is a no-op that must not raise.
        provider.configure(base_url="http://x", output_dir=Path("."))


class TestLegacyContextStorageState(unittest.TestCase):
    """Legacy branches 1+2: adapter state wins, then saved storage_state.json."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_dir = Path(self._tmp.name)

    def test_adapter_state_wins_when_available(self):
        adapter_state = {"cookies": [{"name": "session"}], "origins": []}
        with patch.object(
            harness_login, "login_storage_state_sync", return_value=adapter_state
        ) as mock_adapter:
            provider = LegacyAuthProvider("branch_project")
            provider.configure(output_dir=self.tmp_dir)
            state = provider.context_storage_state()
        self.assertIs(state, adapter_state)
        mock_adapter.assert_called_once_with("branch_project")

    def test_saved_storage_state_reused_when_no_adapter_state(self):
        saved_path = self.tmp_dir / "storage_state.json"
        saved_path.write_text("{}", encoding="utf-8")
        with patch.object(harness_login, "login_storage_state_sync", return_value=None):
            with self.assertLogs(
                "semantic_harness._12_runtime_probe.census_auth", level="INFO"
            ) as captured:
                provider = LegacyAuthProvider("saved_project")
                provider.configure(output_dir=self.tmp_dir)
                state = provider.context_storage_state()
        self.assertEqual(state, str(saved_path))
        self.assertIn("reusing saved storage state", " ".join(captured.output))

    def test_returns_none_when_no_state_anywhere(self):
        with patch.object(harness_login, "login_storage_state_sync", return_value=None):
            provider = LegacyAuthProvider("empty_project")
            provider.configure(output_dir=self.tmp_dir)
            state = provider.context_storage_state()
        self.assertIsNone(state)

    def test_adapter_failure_falls_through_to_saved_state(self):
        saved_path = self.tmp_dir / "storage_state.json"
        saved_path.write_text("{}", encoding="utf-8")
        with patch.object(
            harness_login,
            "login_storage_state_sync",
            side_effect=RuntimeError("adapter boom"),
        ):
            with self.assertLogs(
                "semantic_harness._12_runtime_probe.census_auth", level="WARNING"
            ) as captured:
                provider = LegacyAuthProvider("fallback_project")
                provider.configure(output_dir=self.tmp_dir)
                state = provider.context_storage_state()
        self.assertEqual(state, str(saved_path))
        self.assertIn("harness_login adapter failed", " ".join(captured.output))


class TestLegacyEnsureAuthenticated(unittest.TestCase):
    """Legacy branch 3 (page-touching login) driven via mocked census_probe._login."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_dir = Path(self._tmp.name)

    def test_login_failure_maps_to_failed_outcome_without_storage_save(self):
        context = _FakeContext()
        # AsyncMock explicitly: census_auth awaits _login across the seam both
        # pre- (no real wiring) and post-migration (Task 3 flips it async).
        with patch.object(
            census_probe, "_login", new=AsyncMock(return_value=False)
        ) as mock_login:
            provider = LegacyAuthProvider("login_project")
            provider.configure(base_url="http://sut", static_probe_results={"k": "v"})
            outcome = _run(
                provider.ensure_authenticated, None, context,
            )
        self.assertEqual(outcome.status, "failed")
        self.assertEqual(outcome.reason, "login_failed")
        self.assertEqual(mock_login.call_args.args, (None, "http://sut", {"k": "v"}))
        self.assertEqual(context.storage_state_paths, [])

    def test_login_success_saves_storage_state_and_reports_logged_in(self):
        context = _FakeContext()
        with patch.object(
            census_probe, "_login", new=AsyncMock(return_value=True)
        ):
            provider = LegacyAuthProvider("login_project")
            provider.configure(output_dir=self.tmp_dir)
            outcome = _run(provider.ensure_authenticated, None, context)
        self.assertEqual(outcome.status, "logged_in")
        self.assertEqual(len(context.storage_state_paths), 1)
        self.assertEqual(
            context.storage_state_paths[0], str(self.tmp_dir / "storage_state.json")
        )

    def test_storage_state_save_error_keeps_logged_in_outcome(self):
        # A failed storage save must not flip a successful login into a skip.
        context = _FakeContext(save_error=census_auth.PlaywrightError("save boom"))
        with patch.object(
            census_probe, "_login", new=AsyncMock(return_value=True)
        ):
            with self.assertLogs(
                "semantic_harness._12_runtime_probe.census_auth", level="WARNING"
            ):
                provider = LegacyAuthProvider("login_project")
                provider.configure(output_dir=self.tmp_dir)
                outcome = _run(provider.ensure_authenticated, None, context)
        self.assertEqual(outcome.status, "logged_in")


class TestAdapterEnsureAuthenticated(unittest.TestCase):
    """AdapterLoginProvider three outcomes against a mocked login_page."""

    def test_login_page_success_reports_logged_in(self):
        with patch.object(
            harness_login, "login_page", new=AsyncMock(return_value=True)
        ) as mock_login:
            provider = AdapterLoginProvider("adapter_project", project_id=99)
            outcome = _run(provider.ensure_authenticated, None, None)
        self.assertEqual(outcome.status, "logged_in")
        mock_login.assert_awaited_once_with(None, "adapter_project", 99)

    def test_login_page_false_reports_adapter_login_failed(self):
        with patch.object(
            harness_login, "login_page", new=AsyncMock(return_value=False)
        ):
            provider = AdapterLoginProvider("adapter_project", project_id=99)
            outcome = _run(provider.ensure_authenticated, None, None)
        self.assertEqual(outcome.status, "failed")
        self.assertEqual(outcome.reason, "adapter_login_failed")

    def test_login_page_exception_maps_to_failed_outcome(self):
        with patch.object(
            harness_login, "login_page", new=AsyncMock(side_effect=RuntimeError("otp timeout"))
        ):
            with self.assertLogs(
                "semantic_harness._12_runtime_probe.census_auth", level="WARNING"
            ) as captured:
                provider = AdapterLoginProvider("adapter_project", project_id=99)
                outcome = _run(provider.ensure_authenticated, None, None)
        self.assertEqual(outcome.status, "failed")
        self.assertTrue(outcome.reason.startswith("adapter_login_error:"))
        self.assertIn("otp timeout", outcome.reason)
        self.assertIn("adapter in-context login failed", " ".join(captured.output))


if __name__ == "__main__":
    unittest.main()
