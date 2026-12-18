"""P-Task3: BatchStandardizer + RateLimiter + StandardizeCache unit tests.

Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 3).

Test coverage:
    1. StandardizeCache: HIT / MISS / put+get / prompt-hash invalidation /
       deep-copy isolation / action normalization / file-based + content-based
       invalidation.
    2. RateLimiter: sync acquire within quota / blocks when full / timeout
       raises RateLimitExceeded / sliding window evicts / singleton.
    3. BatchStandardizer: batch reduction (500→25 calls) / cache HIT skips
       LLM / index-based dispatch / batch fallback to single / single-case
       mode skips batch / markdown fence stripping / response parsing /
       LLM not configured graceful skip.
    4. batch_standardize_cases: auto-detect single-case / API load+persist
       mock / empty case_ids / backend unreachable.
    5. Dispatcher integration: _run_standardize_substage imports from
       _65_dryrun.batch_standardizer.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_task3_batch_standardizer.py -v --tb=short
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    LLM_RPM_QUOTA,
    RateLimitExceeded,
    RateLimiter,
    get_rate_limiter,
    reset_rate_limiter,
)
from semantic_harness._65_dryrun.standardize_cache import (  # noqa: E402
    StandardizeCache,
    get_standardize_cache,
    reset_standardize_cache,
    _make_cache_key,
    _normalize_action,
)
from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    BatchResult,
    BatchStandardizer,
    DEFAULT_BATCH_SIZE,
    batch_standardize_cases,
    _reconstruct_action_text,
)
import semantic_harness._65_dryrun.batch_standardizer as bs_module  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


class FakeLLMClient:
    """Fake LLM client for testing — records calls and returns canned responses.

    Mimics AzureOpenAIClient's interface: is_configured() + __call__() +
    the diagnostic attributes (endpoint, deployment, api_key) accessed by
    BatchStandardizer.__init__ for logging.
    """

    def __init__(self, responses=None, *, configured=True):
        """Initialize with a list of responses (returned in order) or a single
        response string. When configured=False, is_configured() returns False.
        """
        self._configured = configured
        self._call_log = []
        # Diagnostic attributes accessed by BatchStandardizer.__init__ logging.
        self.endpoint = "https://fake.test"
        self.deployment = "fake-deployment"
        self.api_key = "fake-key" if configured else ""
        if responses is None:
            self._responses = []
        elif isinstance(responses, str):
            self._responses = [responses]
        else:
            self._responses = list(responses)

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self._call_log.append({"prompt": prompt, "context": context})
        if self._responses:
            return self._responses.pop(0)
        return ""

    @property
    def call_count(self):
        return len(self._call_log)

    @property
    def call_log(self):
        return list(self._call_log)


def _make_intent_hint(label="Save", action="click", target_type="button"):
    """Build a minimal IntentHint dict for testing."""
    return {
        "context": "form",
        "action": action,
        "target_type": target_type,
        "label": label,
        "wait_navigation": False,
        "llm_fallback_eligible": False,
    }


def _make_batch_response(steps):
    """Build a JSON array of IntentHints matching the given steps."""
    hints = [_make_intent_hint(label=f"Label{i}") for i in range(len(steps))]
    return json.dumps(hints)


def _mock_post_side_effect(case_details):
    """Build a side_effect for requests.post that differentiates endpoints.

    P-Fix-TestCaseDetailMock (2026-08-27): _load_case_steps_from_api now uses
    POST /TestCase/GetTestCasePageList (not GET /GetIntentHints) and expects
    Data items with Id + TestCaseDetail (text string), not StepNo/Action/Target.
    The old mock returned the same response for all POST requests, causing
    GetTestCasePageList to receive {"Tag": 1} (no Data list) → 0 steps loaded.

    Args:
        case_details: Dict[int, str] mapping case_id to TestCaseDetail text.

    Returns:
        A function suitable as side_effect for mock_requests.post.
    """
    def side_effect(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if "/User/Login" in url or "/login" in url.lower():
            resp.json.return_value = {"Tag": 1}
        elif "GetTestCasePageList" in url:
            data = [
                {"Id": cid, "TestCaseDetail": detail}
                for cid, detail in case_details.items()
            ]
            resp.json.return_value = {"Tag": 1, "Data": data}
        else:
            # UpdateIntentHints / UpdateTestStepComplete
            resp.json.return_value = {"Tag": 1}
        return resp
    return side_effect


# ─────────────────────────────────────────────────────────────────────────────
# 1. StandardizeCache tests
# ─────────────────────────────────────────────────────────────────────────────


class TestStandardizeCache:
    """StandardizeCache: HIT / MISS / put+get / invalidation / isolation."""

    def test_miss_on_empty_cache(self):
        """Empty cache returns None for any action."""
        cache = StandardizeCache()
        assert cache.get("Click 'Save' button") is None

    def test_put_then_get_returns_cached_value(self):
        """put() stores the IntentHint; get() returns it."""
        cache = StandardizeCache()
        hint = _make_intent_hint()
        cache.put("Click 'Save' button", hint)
        result = cache.get("Click 'Save' button")
        assert result is not None
        assert result["action"] == "click"
        assert result["label"] == "Save"

    def test_get_returns_deep_copy(self):
        """get() returns a deep copy — mutating it doesn't affect the cache."""
        cache = StandardizeCache()
        original = _make_intent_hint(label="Original")
        cache.put("Click 'X' button", original)

        retrieved = cache.get("Click 'X' button")
        assert retrieved is not None
        retrieved["label"] = "Mutated"

        # Cache should still have the original value.
        again = cache.get("Click 'X' button")
        assert again["label"] == "Original"

    def test_case_insensitive_key(self):
        """Action text is lowercased for the cache key."""
        cache = StandardizeCache()
        cache.put("Click 'Save' Button", _make_intent_hint())
        # Different case → same key → HIT.
        assert cache.get("click 'save' button") is not None

    def test_whitespace_normalization(self):
        """Extra whitespace is collapsed for the cache key."""
        cache = StandardizeCache()
        cache.put("Click   'Save'    button", _make_intent_hint())
        assert cache.get("Click 'Save' button") is not None

    def test_has_method(self):
        """has() returns True for cached, False for uncached (no logging)."""
        cache = StandardizeCache()
        cache.put("Click 'Save' button", _make_intent_hint())
        assert cache.has("Click 'Save' button") is True
        assert cache.has("Click 'Delete' button") is False

    def test_len_returns_entry_count(self):
        """__len__ returns the number of cached entries."""
        cache = StandardizeCache()
        assert len(cache) == 0
        cache.put("action1", _make_intent_hint())
        cache.put("action2", _make_intent_hint())
        assert len(cache) == 2

    def test_clear_empties_cache(self):
        """clear() removes all entries."""
        cache = StandardizeCache()
        cache.put("action1", _make_intent_hint())
        cache.clear()
        assert len(cache) == 0
        assert cache.get("action1") is None

    def test_prompt_content_invalidation(self):
        """When prompt content changes, cache is cleared."""
        cache = StandardizeCache(prompt_content_override="prompt-v1")
        cache.put("action1", _make_intent_hint())
        assert len(cache) == 1

        # Same prompt → no invalidation.
        cache.set_prompt_content("prompt-v1")
        assert len(cache) == 1

        # Different prompt → invalidation.
        cache.set_prompt_content("prompt-v2")
        assert len(cache) == 0

    def test_prompt_hash_invalidation_on_get(self):
        """get() triggers lazy invalidation when prompt hash changes."""
        cache = StandardizeCache(prompt_content_override="v1")
        cache.put("action1", _make_intent_hint())
        assert cache.get("action1") is not None

        cache.set_prompt_hash("new-hash-value")
        # After hash change, the old entry is gone.
        assert cache.get("action1") is None

    def test_prompt_hash_invalidation_on_put(self):
        """put() triggers lazy invalidation when prompt hash changes."""
        cache = StandardizeCache(prompt_content_override="v1")
        cache.put("action1", _make_intent_hint())

        cache.set_prompt_hash("changed")
        cache.put("action2", _make_intent_hint())
        # action1 was cleared by invalidation; only action2 remains.
        assert cache.has("action2") is True
        assert cache.has("action1") is False

    def test_file_based_prompt_hash_invalidation(self, tmp_path):
        """When prompt_file_path is set, file content change clears cache."""
        prompt_file = tmp_path / "prompt.txt"
        prompt_file.write_text("prompt-v1", encoding="utf-8")

        cache = StandardizeCache(prompt_file_path=prompt_file)
        cache.put("action1", _make_intent_hint())
        assert len(cache) == 1

        # Change the file content.
        prompt_file.write_text("prompt-v2", encoding="utf-8")

        # Next get() detects the change and clears the cache.
        result = cache.get("action1")
        assert result is None
        assert len(cache) == 0

    def test_file_based_no_invalidation_when_unchanged(self, tmp_path):
        """When file content hasn't changed, cache is NOT cleared."""
        prompt_file = tmp_path / "prompt.txt"
        prompt_file.write_text("same-content", encoding="utf-8")

        cache = StandardizeCache(prompt_file_path=prompt_file)
        cache.put("action1", _make_intent_hint())

        result = cache.get("action1")
        assert result is not None

    def test_make_cache_key_deterministic(self):
        """_make_cache_key is deterministic across calls (sha256-based)."""
        key1 = _make_cache_key("Click 'Save' button")
        key2 = _make_cache_key("Click 'Save' button")
        assert key1 == key2

    def test_make_cache_key_different_for_different_actions(self):
        """Different action texts produce different cache keys."""
        key1 = _make_cache_key("Click 'Save' button")
        key2 = _make_cache_key("Click 'Delete' button")
        assert key1 != key2

    def test_normalize_action_collapses_whitespace(self):
        """_normalize_action collapses internal whitespace runs."""
        assert _normalize_action("Click   'Save'  button") == "click 'save' button"

    def test_normalize_action_handles_non_string(self):
        """_normalize_action returns empty string for non-string input."""
        assert _normalize_action(None) == ""
        assert _normalize_action(123) == ""
        assert _normalize_action([]) == ""


# ─────────────────────────────────────────────────────────────────────────────
# 2. RateLimiter tests
# ─────────────────────────────────────────────────────────────────────────────


class TestRateLimiter:
    """RateLimiter: sync acquire / block / timeout / sliding window."""

    def test_acquire_within_quota(self):
        """Acquiring within quota succeeds immediately."""
        limiter = RateLimiter(quota=5, window_sec=60, wait_timeout_sec=1)
        for _ in range(5):
            limiter.acquire_sync()  # Should not block or raise.
        assert limiter.current_window_size() == 5

    def test_acquire_blocks_when_quota_full(self):
        """Acquiring beyond quota blocks until a slot frees (or timeout)."""
        limiter = RateLimiter(quota=2, window_sec=60, wait_timeout_sec=0.2)
        limiter.acquire_sync()
        limiter.acquire_sync()
        # Third acquire should timeout (quota full).
        with pytest.raises(RateLimitExceeded):
            limiter.acquire_sync()

    def test_acquire_timeout_raises_rate_limit_exceeded(self):
        """When wait_timeout is exceeded, RateLimitExceeded is raised."""
        limiter = RateLimiter(quota=1, window_sec=60, wait_timeout_sec=0.1)
        limiter.acquire_sync()
        with pytest.raises(RateLimitExceeded) as exc_info:
            limiter.acquire_sync()
        assert "rate limit exceeded" in str(exc_info.value).lower()

    def test_sliding_window_evicts_old_timestamps(self):
        """After window_sec, old timestamps are evicted and new calls succeed."""
        limiter = RateLimiter(quota=1, window_sec=0.3, wait_timeout_sec=1)
        limiter.acquire_sync()
        # Wait for the window to expire.
        time.sleep(0.4)
        # After eviction, a new call should succeed.
        limiter.acquire_sync()
        assert limiter.current_window_size() == 1

    def test_reset_clears_window(self):
        """reset() clears all timestamps."""
        limiter = RateLimiter(quota=5, window_sec=60, wait_timeout_sec=1)
        limiter.acquire_sync()
        limiter.acquire_sync()
        assert limiter.current_window_size() == 2
        limiter.reset()
        assert limiter.current_window_size() == 0

    def test_invalid_quota_raises(self):
        """Quota <= 0 raises ValueError."""
        with pytest.raises(ValueError):
            RateLimiter(quota=0)

    def test_invalid_window_raises(self):
        """Window <= 0 raises ValueError."""
        with pytest.raises(ValueError):
            RateLimiter(quota=1, window_sec=0)

    def test_singleton_get_and_reset(self):
        """get_rate_limiter() returns same instance; reset drops it."""
        reset_rate_limiter()
        limiter1 = get_rate_limiter()
        limiter2 = get_rate_limiter()
        assert limiter1 is limiter2
        reset_rate_limiter()
        limiter3 = get_rate_limiter()
        assert limiter3 is not limiter1
        reset_rate_limiter()

    def test_acquire_async_within_quota(self):
        """Async acquire within quota succeeds."""
        import asyncio

        limiter = RateLimiter(quota=3, window_sec=60, wait_timeout_sec=1)

        async def _run():
            await limiter.acquire_async()
            await limiter.acquire_async()

        asyncio.run(_run())
        assert limiter.current_window_size() == 2

    def test_acquire_async_timeout_raises(self):
        """Async acquire beyond quota raises RateLimitExceeded on timeout."""
        import asyncio

        limiter = RateLimiter(quota=1, window_sec=60, wait_timeout_sec=0.1)
        limiter.acquire_sync()

        async def _run():
            await limiter.acquire_async()

        with pytest.raises(RateLimitExceeded):
            asyncio.run(_run())


class TestSharedWindowCrossProcess:
    """P-Fix-GlobalLlmRateCoordinator (2026-09-10): limiters pointing at the
    same LLM_RATE_COORDINATION_FILE share ONE sliding window.

    The backend spawns every harness job as a separate python process; with
    private windows N concurrent jobs meant N × quota against the same Azure
    deployment (the 429 storm). These tests prove the shared file actually
    divides the quota — including across a REAL second OS process.
    """

    @staticmethod
    def _limiter(coord_file, quota, *, window_sec=60, wait_timeout=0.2):
        """Build a shared-mode limiter (env is read in __init__)."""
        with patch.dict(
            os.environ, {"LLM_RATE_COORDINATION_FILE": str(coord_file)}
        ):
            return RateLimiter(
                quota=quota,
                window_sec=window_sec,
                wait_timeout_sec=wait_timeout,
            )

    @staticmethod
    def _run_child_acquire(coord_file, quota, *, window_sec, wait_timeout):
        """Spawn a REAL second OS process that tries to acquire from the
        shared window; return its stdout verdict ('acquired' / 'timeout')."""
        code = (
            "import os, sys\n"
            f"sys.path.insert(0, r'{_SCRIPTS}')\n"
            f"os.environ['LLM_RATE_COORDINATION_FILE'] = r'{coord_file}'\n"
            "from semantic_harness._00_common.llm_rate_limiter import (\n"
            "    RateLimiter, RateLimitExceeded)\n"
            f"lim = RateLimiter(quota={quota}, window_sec={window_sec},\n"
            f"                  wait_timeout_sec={wait_timeout})\n"
            "try:\n"
            "    lim.acquire_sync()\n"
            "    print('acquired')\n"
            "except RateLimitExceeded:\n"
            "    print('timeout')\n"
        )
        result = subprocess.run(
            [sys.executable, "-"],
            input=code,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
        verdict = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
        assert verdict in ("acquired", "timeout"), result.stdout
        return verdict

    def test_two_limiters_same_file_share_one_window(self, tmp_path):
        """Same-process, two limiter instances, one file → combined 3rd
        acquire exceeds quota=2 (private windows would have allowed 4)."""
        coord_file = tmp_path / "llm_rate_window.json"
        lim_a = self._limiter(coord_file, quota=2)
        lim_b = self._limiter(coord_file, quota=2)

        lim_a.acquire_sync()
        lim_a.acquire_sync()
        assert json.loads(coord_file.read_text(encoding="utf-8"))["timestamps"]
        # lim_b sees lim_a's timestamps — the window is full.
        with pytest.raises(RateLimitExceeded):
            lim_b.acquire_sync()

    def test_real_second_process_blocked_by_full_window(self, tmp_path):
        """Child OS process cannot acquire when the parent filled the quota."""
        coord_file = tmp_path / "llm_rate_window.json"
        parent = self._limiter(coord_file, quota=1)
        parent.acquire_sync()

        verdict = self._run_child_acquire(
            coord_file, quota=1, window_sec=60, wait_timeout=0.8
        )
        assert verdict == "timeout"

    def test_real_second_process_admitted_after_eviction(self, tmp_path):
        """Child OS process waits out the parent's short window, then is
        admitted — cross-process blocking + eventual admission both work."""
        coord_file = tmp_path / "llm_rate_window.json"
        parent = self._limiter(coord_file, quota=1, window_sec=0.5)
        parent.acquire_sync()

        verdict = self._run_child_acquire(
            coord_file, quota=1, window_sec=0.5, wait_timeout=3.0
        )
        assert verdict == "acquired"

    def test_env_var_unset_keeps_inprocess_window(self, tmp_path):
        """Without LLM_RATE_COORDINATION_FILE the limiter stays in-process —
        two instances do NOT share state (backward compatibility)."""
        saved = os.environ.pop("LLM_RATE_COORDINATION_FILE", None)
        try:
            lim_a = RateLimiter(quota=1, window_sec=60, wait_timeout_sec=0.1)
            lim_b = RateLimiter(quota=1, window_sec=60, wait_timeout_sec=0.1)
        finally:
            if saved is not None:
                os.environ["LLM_RATE_COORDINATION_FILE"] = saved
        assert lim_a._shared is None and lim_b._shared is None

        lim_a.acquire_sync()
        lim_b.acquire_sync()  # Private windows — no contention.
        assert lim_a.current_window_size() == 1
        assert lim_b.current_window_size() == 1


class TestRateLimiterDefaults:
    """Verify default LLM_RPM_QUOTA=30 and env var override behavior.

    SubTask 2.4: default RPM changed from 10 to 30; LLM_RPM_QUOTA env var
    must override the default.
    """

    def test_default_rpm_quota_is_30(self):
        """Without LLM_RPM_QUOTA env var, the default quota is 30."""
        import importlib

        import semantic_harness._00_common.llm_rate_limiter as mod

        saved = os.environ.pop("LLM_RPM_QUOTA", None)
        try:
            importlib.reload(mod)
            assert mod.LLM_RPM_QUOTA == 30
            limiter = mod.RateLimiter()
            assert limiter.quota == 30
        finally:
            if saved is not None:
                os.environ["LLM_RPM_QUOTA"] = saved
            importlib.reload(mod)

    def test_env_var_overrides_default(self):
        """LLM_RPM_QUOTA env var overrides the default of 30."""
        import importlib

        import semantic_harness._00_common.llm_rate_limiter as mod

        saved = os.environ.get("LLM_RPM_QUOTA")
        os.environ["LLM_RPM_QUOTA"] = "50"
        try:
            importlib.reload(mod)
            assert mod.LLM_RPM_QUOTA == 50
            limiter = mod.RateLimiter()
            assert limiter.quota == 50
        finally:
            if saved is None:
                os.environ.pop("LLM_RPM_QUOTA", None)
            else:
                os.environ["LLM_RPM_QUOTA"] = saved
            importlib.reload(mod)

    def test_invalid_env_var_falls_back_to_default(self):
        """Non-integer LLM_RPM_QUOTA env var falls back to the default of 30."""
        import importlib

        import semantic_harness._00_common.llm_rate_limiter as mod

        saved = os.environ.get("LLM_RPM_QUOTA")
        os.environ["LLM_RPM_QUOTA"] = "not_a_number"
        try:
            importlib.reload(mod)
            assert mod.LLM_RPM_QUOTA == 30
        finally:
            if saved is None:
                os.environ.pop("LLM_RPM_QUOTA", None)
            else:
                os.environ["LLM_RPM_QUOTA"] = saved
            importlib.reload(mod)

    def test_rate_limiting_works_at_30_rpm(self):
        """Rate limiter allows 30 calls then blocks the 31st at quota=30."""
        # Use mod.RateLimiter / mod.RateLimitExceeded (not the top-level
        # imports) so the exception class matches what acquire_sync raises
        # after any importlib.reload in sibling tests.
        import semantic_harness._00_common.llm_rate_limiter as mod

        limiter = mod.RateLimiter(quota=30, window_sec=60, wait_timeout_sec=0.1)
        for _ in range(30):
            limiter.acquire_sync()
        assert limiter.current_window_size() == 30
        # 31st call should time out (quota full).
        with pytest.raises(mod.RateLimitExceeded):
            limiter.acquire_sync()


# ─────────────────────────────────────────────────────────────────────────────
# 3. BatchStandardizer tests
# ─────────────────────────────────────────────────────────────────────────────


class TestBatchStandardizer:
    """BatchStandardizer: batch reduction / cache / dispatch / fallback / single."""

    def _make_steps(self, count, case_id=1):
        """Build a list of StepRef dicts."""
        return [
            {"case_id": case_id, "step_no": i + 1, "action": f"Click 'Button{i}' button"}
            for i in range(count)
        ]

    def test_batch_reduction_500_steps_to_25_calls(self):
        """500 steps with batch_size=20 → 25 LLM calls (not 500)."""
        steps = self._make_steps(500)
        # Each LLM call returns 20 IntentHints.
        responses = [
            _make_batch_response(steps[i:i + 20])
            for i in range(0, 500, 20)
        ]
        llm = FakeLLMClient(responses=responses)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        assert result.total_steps == 500
        assert result.llm_call_count == 25
        assert result.failed_count == 0
        assert len(result.intent_hints) == 500

    def test_batch_size_respected(self):
        """Steps are batched in groups of batch_size."""
        steps = self._make_steps(45)
        responses = [
            _make_batch_response(steps[i:i + 20])
            for i in range(0, 45, 20)
        ]
        llm = FakeLLMClient(responses=responses)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        # 45 steps / 20 per batch = 3 batches (20, 20, 5).
        assert result.llm_call_count == 3

    def test_cache_hit_skips_llm(self):
        """Steps with cached action text don't enter a batch (no LLM call)."""
        cache = StandardizeCache()
        # Pre-populate cache for the first 10 steps.
        for i in range(10):
            cache.put(f"Click 'Button{i}' button", _make_intent_hint(label=f"Btn{i}"))

        steps = self._make_steps(20)
        responses = [_make_batch_response(steps[10:])]
        llm = FakeLLMClient(responses=responses)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=cache)
        result = std.standardize_steps(steps)

        # 10 cached + 10 uncached → 1 batch call for the 10 uncached.
        assert result.cached_count == 10
        assert result.llm_call_count == 1

    def test_all_cached_zero_llm_calls(self):
        """When all steps are cached, no LLM calls are made."""
        cache = StandardizeCache()
        steps = self._make_steps(5)
        for step in steps:
            cache.put(step["action"], _make_intent_hint())

        llm = FakeLLMClient(responses=[])
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=cache)
        result = std.standardize_steps(steps)

        assert result.cached_count == 5
        assert result.llm_call_count == 0
        assert len(result.intent_hints) == 5

    def test_index_based_dispatch(self):
        """IntentHints are dispatched by index: response[i] → step[i]."""
        steps = [
            {"case_id": 1, "step_no": 1, "action": "Click 'Save' button"},
            {"case_id": 1, "step_no": 2, "action": "Click 'Delete' button"},
            {"case_id": 2, "step_no": 1, "action": "Verify table"},
        ]
        response = json.dumps([
            {"action": "click", "label": "Save", "target_type": "button"},
            {"action": "click", "label": "Delete", "target_type": "button"},
            {"action": "verify", "label": "table", "target_type": "table"},
        ])
        llm = FakeLLMClient(responses=response)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        assert result.intent_hints[(1, 1)]["label"] == "Save"
        assert result.intent_hints[(1, 2)]["label"] == "Delete"
        assert result.intent_hints[(2, 1)]["label"] == "table"

    def test_batch_fallback_to_single_on_failure(self):
        """When batch LLM call fails, falls back to per-step calls."""
        steps = self._make_steps(3)
        # Batch response is malformed → fallback to single.
        # Then 3 single responses.
        llm = FakeLLMClient(
            responses=[
                "NOT JSON",  # batch fails
                json.dumps(_make_intent_hint(label="Btn0")),  # single 1
                json.dumps(_make_intent_hint(label="Btn1")),  # single 2
                json.dumps(_make_intent_hint(label="Btn2")),  # single 3
            ]
        )
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        # Batch failed (1 call) + 3 single calls = 4 LLM calls total.
        assert result.llm_call_count == 4
        assert len(result.intent_hints) == 3

    def test_single_case_mode_skips_batch(self):
        """Single-case mode calls LLM per-step (no batching)."""
        steps = self._make_steps(3)
        responses = [
            json.dumps(_make_intent_hint(label=f"Btn{i}"))
            for i in range(3)
        ]
        llm = FakeLLMClient(responses=responses)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps, single_case=True)

        # 3 steps → 3 single LLM calls (not 1 batch).
        assert result.llm_call_count == 3
        assert len(result.intent_hints) == 3

    def test_llm_not_configured_graceful_skip(self):
        """When LLM is not configured, standardize is a no-op."""
        steps = self._make_steps(5)
        llm = FakeLLMClient(configured=False)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        assert result.llm_call_count == 0
        assert result.failed_count == 5
        assert len(result.intent_hints) == 0

    def test_markdown_fence_stripping(self):
        """LLM responses wrapped in ```json fences are parsed correctly."""
        steps = self._make_steps(2)
        response = '```json\n' + _make_batch_response(steps) + '\n```'
        llm = FakeLLMClient(responses=response)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        assert len(result.intent_hints) == 2

    def test_response_wrapped_in_steps_key(self):
        """LLM response wrapped in {"steps": [...]} is unwrapped."""
        steps = self._make_steps(2)
        hints = [_make_intent_hint(label=f"Label{i}") for i in range(2)]
        response = json.dumps({"steps": hints})
        llm = FakeLLMClient(responses=response)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        assert len(result.intent_hints) == 2

    def test_response_length_mismatch_logs_warning(self):
        """When response length != input length, missing steps are counted as failed."""
        steps = self._make_steps(5)
        # Only return 3 IntentHints (missing 2).
        response = json.dumps([_make_intent_hint() for _ in range(3)])
        llm = FakeLLMClient(responses=response)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps(steps)

        assert len(result.intent_hints) == 3
        assert result.failed_count == 2

    def test_empty_steps_returns_empty_result(self):
        """Empty step list returns empty result with no LLM calls."""
        llm = FakeLLMClient()
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        result = std.standardize_steps([])

        assert result.total_steps == 0
        assert result.llm_call_count == 0
        assert len(result.intent_hints) == 0

    def test_cache_populated_after_batch(self):
        """After a batch, results are cached by action text."""
        cache = StandardizeCache()
        steps = self._make_steps(3)
        response = _make_batch_response(steps)
        llm = FakeLLMClient(responses=response)
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=cache)
        std.standardize_steps(steps)

        # All 3 actions should now be in the cache.
        assert len(cache) == 3
        for step in steps:
            assert cache.has(step["action"])

    def test_batch_prompt_contains_json_array(self):
        """The batch prompt includes a JSON array of steps."""
        steps = self._make_steps(3)
        llm = FakeLLMClient(responses=_make_batch_response(steps))
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        std.standardize_steps(steps)

        prompt = llm.call_log[0]["prompt"]
        assert "INPUT STEPS:" in prompt
        assert "index" in prompt
        assert "case_id" in prompt
        assert "step_no" in prompt

    def test_single_prompt_contains_action_text(self):
        """The single-step prompt includes the step's action text."""
        steps = [{"case_id": 1, "step_no": 1, "action": "Click 'Save' button"}]
        llm = FakeLLMClient(responses=json.dumps(_make_intent_hint()))
        std = BatchStandardizer(llm_client=llm, batch_size=20, cache=StandardizeCache())
        std.standardize_steps(steps, single_case=True)

        prompt = llm.call_log[0]["prompt"]
        assert "Click 'Save' button" in prompt


# ─────────────────────────────────────────────────────────────────────────────
# 4. batch_standardize_cases integration tests
# ─────────────────────────────────────────────────────────────────────────────


class TestBatchStandardizeCases:
    """batch_standardize_cases: auto-detect single / API mock / empty / unreachable."""

    def setup_method(self, method):
        """Reset the cache singleton: the cache key is the ACTION TEXT only
        (no project), so any earlier test in the same process that
        standardized e.g. "Click 'Save' button" (different project) would
        otherwise make the LLM a no-op here (call_count 0)."""
        reset_standardize_cache()

    def test_empty_case_ids_returns_zero(self):
        """Empty case_ids returns standardized_count=0."""
        result = batch_standardize_cases(
            project="testing_coworker",
            case_ids=[],
            backend_api_url="http://localhost:5001",
            cases_json_path="/nonexistent/generated_cases_v2.json",
        )
        assert result["standardized_count"] == 0
        assert result["total_steps"] == 0

    def test_no_backend_url_returns_zero(self):
        """When backend_api_url is empty, returns 0 (cannot load cases)."""
        result = batch_standardize_cases(
            project="testing_coworker",
            case_ids=[1, 2],
            backend_api_url="",
            cases_json_path="/nonexistent/generated_cases_v2.json",
        )
        assert result["standardized_count"] == 0

    def test_auto_detect_single_case_mode(self):
        """When len(case_ids)==1, single_case mode is auto-detected."""
        with patch("semantic_harness._65_dryrun.batch_standardizer.requests") as mock_requests:
            mock_requests.post.side_effect = _mock_post_side_effect(
                {42: "1.Click 'Save' button"}
            )

            llm = FakeLLMClient(responses=json.dumps(_make_intent_hint()))
            result = batch_standardize_cases(
                project="testing_coworker",
                case_ids=[42],
                backend_api_url="http://localhost:5001",
                llm_client=llm,
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            # Single case → 1 LLM call (per-step mode).
            assert llm.call_count == 1
            assert result["standardized_count"] == 1

    def test_multi_case_uses_batch_mode(self):
        """When len(case_ids)>1, batch mode is used."""
        with patch("semantic_harness._65_dryrun.batch_standardizer.requests") as mock_requests:
            mock_requests.post.side_effect = _mock_post_side_effect({
                1: "1.Click 'Save' button",
                2: "1.Click 'Submit' button",
            })

            llm = FakeLLMClient(responses=json.dumps([
                _make_intent_hint(),
                _make_intent_hint(label="Submit"),
            ]))
            result = batch_standardize_cases(
                project="testing_coworker",
                case_ids=[1, 2],
                backend_api_url="http://localhost:5001",
                llm_client=llm,
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            # 2 cases → 1 batch (both steps fit in one batch of 20).
            # P1-B: the response must cover BOTH steps — a length mismatch
            # now force-retries the unmatched step as a single LLM call.
            assert llm.call_count == 1
            assert result["standardized_count"] == 2

    def test_legacy_case_skipped(self):
        """When IntentHints is NULL (legacy case), the case is skipped."""
        with patch("semantic_harness._65_dryrun.batch_standardizer.requests") as mock_requests:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"Tag": 1, "Data": None}
            mock_requests.get.return_value = mock_resp

            llm = FakeLLMClient()
            result = batch_standardize_cases(
                project="testing_coworker",
                case_ids=[1],
                backend_api_url="http://localhost:5001",
                llm_client=llm,
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            assert llm.call_count == 0
            assert result["standardized_count"] == 0

    def test_backend_unreachable_returns_zero(self):
        """When backend is unreachable, returns 0 gracefully."""
        with patch("semantic_harness._65_dryrun.batch_standardizer.requests") as mock_requests:
            # The code catches `requests.RequestException` (top-level alias).
            # Set it to Exception so the except clause catches the side_effect.
            mock_requests.RequestException = Exception
            mock_requests.exceptions.RequestException = Exception
            mock_requests.get.side_effect = Exception("connection refused")

            llm = FakeLLMClient()
            result = batch_standardize_cases(
                project="testing_coworker",
                case_ids=[1],
                backend_api_url="http://localhost:5001",
                llm_client=llm,
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            assert result["standardized_count"] == 0


# ─────────────────────────────────────────────────────────────────────────────
# 4b. Source-level empty-result guard (Task 3 — unify-harness-update-flow)
# ─────────────────────────────────────────────────────────────────────────────


class TestSourceLevelEmptyResultGuard:
    """Verify the source-level guard skips persistence on LLM failure.

    Spec: unify-harness-update-flow-and-promote-intenthint (Task 3, Decision 3).

    When the LLM produces zero standardized entries, ALL persistence is
    skipped to preserve existing IntentHints + TestStepComplete in DB.
    """

    def setup_method(self, method):
        """Reset singleton caches to prevent cross-test contamination.

        P-Fix-CacheIsolation (2026-08-27): StandardizeCache and _API_TOKEN_CACHE
        are module-level singletons. Prior tests (e.g., test_auto_detect_single_case_mode)
        populate the cache with LLM responses. When TestSourceLevelEmptyResultGuard
        tests expect empty LLM output, cache HITs from prior tests produce non-empty
        results, causing assertions like standardized_count==0 to fail (gets 1).
        """
        reset_standardize_cache()
        bs_module._API_TOKEN_CACHE.clear()

    def test_llm_not_configured_returns_skipped_llm_failure(self):
        """LLM not configured → guard triggers, _persist_to_db NOT called."""
        with patch("semantic_harness._65_dryrun.batch_standardizer.requests") as mock_requests:
            mock_requests.post.side_effect = _mock_post_side_effect(
                {42: "1.Click 'Save' button"}
            )

            llm = FakeLLMClient(configured=False)
            result = batch_standardize_cases(
                project="testing_coworker",
                case_ids=[42],
                backend_api_url="http://localhost:5001",
                llm_client=llm,
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            assert result["status"] == "skipped_llm_failure"
            assert result["standardized_count"] == 0
            assert result["llm_call_count"] == 0
            # No persist POST calls (UpdateIntentHints / UpdateTestStepComplete).
            persist_post_calls = [
                c for c in mock_requests.post.call_args_list
                if "UpdateIntentHints" in str(c) or "UpdateTestStepComplete" in str(c)
            ]
            assert len(persist_post_calls) == 0

    def test_llm_returns_empty_no_db_writes(self):
        """LLM configured but returns empty → no DB writes (defensive check).

        When the LLM is configured and called but produces zero entries,
        the source-level guard does not trigger (llm_call_count > 0), but
        _persist_to_db's defensive empty-input check prevents any POST calls.
        """
        with patch("semantic_harness._65_dryrun.batch_standardizer.requests") as mock_requests:
            mock_requests.post.side_effect = _mock_post_side_effect(
                {42: "1.Click 'Save' button"}
            )

            llm = FakeLLMClient(configured=True, responses="")
            result = batch_standardize_cases(
                project="testing_coworker",
                case_ids=[42],
                backend_api_url="http://localhost:5001",
                llm_client=llm,
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            # LLM was called but produced 0 entries. _persist_to_db is called
            # with empty intent_hints → defensive check → no DB writes.
            assert result["standardized_count"] == 0
            assert result["intent_hints_persisted"] == 0
            assert result["tsc_persisted"] == 0
            persist_post_calls = [
                c for c in mock_requests.post.call_args_list
                if "UpdateIntentHints" in str(c) or "UpdateTestStepComplete" in str(c)
            ]
            assert len(persist_post_calls) == 0

    def test_llm_returns_entries_persists(self):
        """LLM returns valid entries → _persist_to_db is called and persists."""
        with patch("semantic_harness._65_dryrun.batch_standardizer.requests") as mock_requests:
            mock_requests.post.side_effect = _mock_post_side_effect(
                {42: "1.Click 'Save' button"}
            )

            llm = FakeLLMClient(responses=json.dumps([_make_intent_hint()]))
            result = batch_standardize_cases(
                project="testing_coworker",
                case_ids=[42],
                backend_api_url="http://localhost:5001",
                llm_client=llm,
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            # LLM produced entries → _persist_to_db called and persisted.
            assert result["standardized_count"] == 1
            assert result["intent_hints_persisted"] == 1
            assert result["tsc_persisted"] == 1
            persist_post_calls = [
                c for c in mock_requests.post.call_args_list
                if "UpdateIntentHints" in str(c) or "UpdateTestStepComplete" in str(c)
            ]
            assert len(persist_post_calls) >= 2  # 1 UpdateIntentHints + 1 UpdateTestStepComplete


# ─────────────────────────────────────────────────────────────────────────────
# 5. _reconstruct_action_text tests
# ─────────────────────────────────────────────────────────────────────────────


class TestReconstructActionText:
    """_reconstruct_action_text: build action text from IntentHintEntry."""

    def test_with_label_and_type(self):
        """Action text includes verb + label + type."""
        entry = {
            "Action": "click",
            "Target": {
                "type": "button",
                "semantic_locator": {"label": "Save"},
            },
        }
        result = _reconstruct_action_text(entry)
        assert "click" in result
        assert "Save" in result
        assert "button" in result

    def test_with_value_for_fill(self):
        """Fill action includes the value."""
        entry = {
            "Action": "fill",
            "Target": {
                "type": "input",
                "semantic_locator": {"label": "Name"},
                "value": "John",
            },
        }
        result = _reconstruct_action_text(entry)
        assert "fill" in result
        assert "John" in result

    def test_empty_action_returns_empty(self):
        """Empty Action field returns empty string."""
        entry = {"Action": "", "Target": {}}
        assert _reconstruct_action_text(entry) == ""

    def test_no_target_returns_verb_only(self):
        """When Target is missing, returns just the verb."""
        entry = {"Action": "verify"}
        assert _reconstruct_action_text(entry) == "verify"

    def test_uses_text_fallback_when_label_absent(self):
        """When label is absent, uses text as fallback."""
        entry = {
            "Action": "verify",
            "Target": {
                "type": "text",
                "semantic_locator": {"text": "success message"},
            },
        }
        result = _reconstruct_action_text(entry)
        assert "verify" in result
        assert "success message" in result


# ─────────────────────────────────────────────────────────────────────────────
# 6. Dispatcher integration test
# ─────────────────────────────────────────────────────────────────────────────


class TestDispatcherIntegration:
    """Verify _run_standardize_substage imports from _65_dryrun.batch_standardizer."""

    def test_import_succeeds(self):
        """The batch_standardizer module is importable from _65_dryrun."""
        from semantic_harness._65_dryrun.batch_standardizer import (
            batch_standardize_cases as _fn,
        )
        assert callable(_fn)

    def test_dispatcher_imports_correct_module(self):
        """The dispatcher's import path matches the new module location."""
        # Read the source of _run_standardize_substage and check the import.
        import inspect
        from semantic_harness._90_pipeline.run_pipeline import _run_standardize_substage
        source = inspect.getsource(_run_standardize_substage)
        assert "_65_dryrun.batch_standardizer" in source
        assert "batch_standardize_cases" in source

    def test_dispatcher_does_not_import_old_location(self):
        """The dispatcher no longer imports from _55_semantic_layer."""
        import inspect
        from semantic_harness._90_pipeline.run_pipeline import _run_standardize_substage
        source = inspect.getsource(_run_standardize_substage)
        # The old import path should NOT be present (only the new one).
        assert "_55_semantic_layer.batch_standardizer" not in source

    def test_batch_standardize_cases_signature_matches_dispatcher_call(self):
        """The function signature accepts the keyword args the dispatcher uses."""
        import inspect
        sig = inspect.signature(batch_standardize_cases)
        params = sig.parameters
        # The dispatcher calls with: project, case_ids, backend_api_url, conn_str.
        assert "project" in params
        assert "case_ids" in params
        assert "backend_api_url" in params
        assert "conn_str" in params
        # conn_str has a default (optional).
        assert params["conn_str"].default == ""


# ─────────────────────────────────────────────────────────────────────────────
# 7. Singleton tests
# ─────────────────────────────────────────────────────────────────────────────


class TestSingletons:
    """Process-wide singletons: get/reset for cache and rate limiter."""

    def test_cache_singleton_get_and_reset(self):
        """get_standardize_cache returns same instance; reset drops it."""
        reset_standardize_cache()
        c1 = get_standardize_cache()
        c2 = get_standardize_cache()
        assert c1 is c2
        reset_standardize_cache()
        c3 = get_standardize_cache()
        assert c3 is not c1
        reset_standardize_cache()

    def test_rate_limiter_singleton_get_and_reset(self):
        """get_rate_limiter returns same instance; reset drops it."""
        reset_rate_limiter()
        r1 = get_rate_limiter()
        r2 = get_rate_limiter()
        assert r1 is r2
        reset_rate_limiter()
        r3 = get_rate_limiter()
        assert r3 is not r1
        reset_rate_limiter()


# ─────────────────────────────────────────────────────────────────────────────
# 8. BatchResult tests
# ─────────────────────────────────────────────────────────────────────────────


class TestBatchResult:
    """BatchResult: as_dict / defaults."""

    def test_default_empty(self):
        """Default BatchResult has all zeros."""
        result = BatchResult()
        assert result.total_steps == 0
        assert result.cached_count == 0
        assert result.llm_call_count == 0
        assert result.failed_count == 0
        assert len(result.intent_hints) == 0

    def test_as_dict(self):
        """as_dict returns all fields for logging/API response."""
        result = BatchResult(
            total_steps=100,
            cached_count=20,
            llm_call_count=4,
            failed_count=1,
        )
        d = result.as_dict()
        assert d["total_steps"] == 100
        assert d["cached_count"] == 20
        assert d["llm_call_count"] == 4
        assert d["failed_count"] == 1
        assert d["intent_hint_count"] == 0
