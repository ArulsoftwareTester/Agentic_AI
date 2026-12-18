"""Azure OpenAI client wrapper for harness LLM plugins (L1-L7).

Per spec §4 Principle 6: Never raises — returns empty string on failure.
Per spec §0.6.2: Logs structured JSON for console badge parsing.

Config is read from env vars (unified with mcp_client.py / nl_converter.py):
  Primary (matches mcp_client.py / nl_converter.py / demo.py):
    - OPENAI_API_BASE: Azure OpenAI endpoint URL
    - OPENAI_API_KEY: API key
    - OPENAI_API_VERSION: API version (default: "2025-04-01-preview")
  Alias fallback (backward compatible with old AZURE_OPENAI_* names):
    - AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, AZURE_OPENAI_DEPLOYMENT

The .env file is auto-loaded via dotenv so the same config used by
mcp_client.py is visible to harness without extra setup.

Cost model (gpt-5.2, per spec §4 Principle 5):
  - Input: $0.01 per 1K tokens
  - Output: $0.03 per 1K tokens
  - Cost guard: warn if total > $5 per pipeline run
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

# Auto-load .env so harness sees the same config as mcp_client.py / nl_converter.py
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not installed — env vars must be set externally

logger = logging.getLogger(__name__)

# Default endpoint matches mcp_client.py / nl_converter.py / demo.py
_DEFAULT_ENDPOINT = "https://xiao-me6mfnnq-eastus2.services.ai.azure.com"


def _extract_retry_after(exc: Exception) -> float:
    """Best-effort Retry-After (seconds) from an OpenAI SDK exception."""
    try:
        response = getattr(exc, "response", None)
        if response is None:
            return 0.0
        headers = getattr(response, "headers", None) or {}
        raw = headers.get("retry-after") or headers.get("Retry-After")
        return float(raw) if raw else 0.0
    except (TypeError, ValueError):
        return 0.0


# ── Cost model (gpt-5.2) ────────────────────────────────────────────────────
# Per spec §4 Principle 5: every LLM call site logs estimated cost.
# Rates are per 1K tokens (USD).
_COST_PER_1K_INPUT = 0.01
_COST_PER_1K_OUTPUT = 0.03
_COST_WARN_THRESHOLD = 5.0  # spec §4 Principle 5 — warn if > $5/run


class AzureOpenAIClient:
    """Azure OpenAI client wrapper for harness LLM plugins.

    Per spec §4 Principle 6: Never raises — returns empty string on failure.
    Per spec §0.6.2: Logs structured JSON for console badge parsing.

    Usage:
        client = AzureOpenAIClient()
        if client.is_configured():
            result = client("Extract business rules from: ...")
        else:
            # fall back to rule-based
            ...

    As an LlmCallable (for doc_rule_extractor):
        # extract_rules_from_doc matches the LlmCallable signature
        # (text, md_file) -> List[dict]
        rules = client.extract_rules_from_doc(paragraph_text, md_file_path)
    """

    def __init__(self) -> None:
        # Primary env vars: OPENAI_API_BASE / OPENAI_API_KEY (matches mcp_client.py)
        # Alias fallback: AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_KEY (backward compat)
        self.endpoint = (
            os.environ.get("OPENAI_API_BASE", "")
            or os.environ.get("AZURE_OPENAI_ENDPOINT", "")
            or _DEFAULT_ENDPOINT
        )
        self.api_key = (
            os.environ.get("OPENAI_API_KEY", "")
            or os.environ.get("AZURE_OPENAI_API_KEY", "")
        )
        self.deployment = (
            os.environ.get("OPENAI_DEPLOYMENT", "")
            or os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-5.2")
        )
        self.api_version = os.environ.get("OPENAI_API_VERSION", "2025-04-01-preview")
        self.timeout = 60  # spec §4 Principle 6 — 60s timeout
        self.max_retries = 1  # spec §4 Principle 6 — 1 retry on transient failure
        self.retry_backoff_sec = 2  # spec §4 Principle 6 — 2s backoff
        # 429 (rate limit) is EXTERNAL quota exhaustion — the SDK's short
        # internal retry cannot outlast it, and giving up silently drops
        # steps (standardize persisted 1/6 hints). Retry with long backoff.
        self.rate_limit_retries = int(
            os.environ.get("LLM_RATE_LIMIT_RETRIES", "6"))
        self.rate_limit_backoff_sec = float(
            os.environ.get("LLM_RATE_LIMIT_BACKOFF_SEC", "20"))
        self.total_cost = 0.0
        self.call_count = 0

    # ── Configuration check ────────────────────────────────────────────────

    def is_configured(self) -> bool:
        """Return True if API key is set (endpoint has a default).

        Per spec §4 Principle 4: AI is opt-in. When env vars are missing,
        the pipeline falls back to rule-based (no regression).

        The endpoint defaults to the project's Azure OpenAI endpoint
        (matching mcp_client.py), so only the API key is required.
        """
        return bool(self.api_key)

    # ── Main LLM call ────────────────────────────────────────────────────

    def __call__(self, prompt: str, context: str = "") -> str:
        """Call Azure OpenAI with a prompt, return the response text.

        Per spec §4 Principle 6: NEVER raises. On any failure (timeout,
        API error, not configured), logs a warning and returns "".

        Args:
            prompt: The main prompt text to send to the LLM.
            context: Optional context string (e.g., file path, metadata).
                Logged for traceability but not sent as a separate message
                — callers should embed context into the prompt if needed.

        Returns:
            LLM response text, or "" on any failure.
        """
        if not self.is_configured():
            logger.warning(
                "AzureOpenAIClient not configured — returning empty string "
                "(set OPENAI_API_KEY or AZURE_OPENAI_API_KEY in .env to enable)"
            )
            return ""

        try:
            from openai import AzureOpenAI
        except ImportError:
            logger.warning(
                "AzureOpenAIClient: 'openai' package not installed — "
                "run: pip install openai"
            )
            return ""

        try:
            client = AzureOpenAI(
                azure_endpoint=self.endpoint,
                api_key=self.api_key,
                api_version=self.api_version,
                timeout=self.timeout,
                max_retries=self.max_retries,
            )
            response = self._create_with_rate_limit_retry(
                client, self.deployment, prompt, context)
            text = response.choices[0].message.content or ""
            input_tokens = response.usage.prompt_tokens if response.usage else 0
            output_tokens = response.usage.completion_tokens if response.usage else 0
            self._record_cost(input_tokens, output_tokens)
            logger.info(
                "AzureOpenAIClient call succeeded: %d input tokens, %d output tokens, "
                "cost $%.4f, context=%s",
                input_tokens, output_tokens,
                (input_tokens / 1000.0) * 0.01 + (output_tokens / 1000.0) * 0.03,
                context or "(none)",
            )
            return text
        except Exception as e:
            logger.warning(
                "AzureOpenAIClient call failed (returning empty string): %s — "
                "context=%s",
                e, context or "(none)",
            )
            return ""

    # ── 429 retry with long backoff ───────────────────────────────────────

    def _create_with_rate_limit_retry(self, client, deployment, prompt,
                                      context):
        """chat.completions.create with explicit 429 backoff loop.

        The SDK's max_retries=1 gives up in seconds; external quota
        exhaustion (other consumers on the same Azure deployment) can last
        minutes. Retry up to ``rate_limit_retries`` times, escalating
        backoff (20s, 40s, 60s, ...), honoring a server-provided Retry-After
        when present. All other exceptions propagate to the caller's
        existing never-raise handler.
        """
        import time as _time

        from openai import RateLimitError

        attempt = 0
        while True:
            try:
                return client.chat.completions.create(
                    model=deployment,
                    messages=[{"role": "user", "content": prompt}],
                )
            except RateLimitError as e:
                attempt += 1
                if attempt > self.rate_limit_retries:
                    raise
                wait = self.rate_limit_backoff_sec * attempt
                retry_after = _extract_retry_after(e)
                if retry_after:
                    wait = max(wait, min(retry_after, 120.0))
                logger.warning(
                    "AzureOpenAIClient 429 rate limited (attempt %d/%d) — "
                    "retrying in %.0fs, context=%s",
                    attempt, self.rate_limit_retries, wait, context or "(none)",
                )
                _time.sleep(wait)

    # ── LlmCallable adapter (for doc_rule_extractor) ──────────────────────

    def extract_rules_from_doc(
        self, text: str, md_file: str
    ) -> List[Dict[str, Any]]:
        """Extract business rules from document text via LLM.

        Matches the ``LlmCallable`` signature in
        ``doc_rule_extractor.py`` (text, md_file) -> List[dict].

        Each returned dict should have keys: condition, action, type_hint,
        severity_hint, doc_excerpt, dependencies (optional),
        precondition (optional), postcondition (optional).

        Per spec §4 Principle 6: NEVER raises. On any failure, returns [].

        Args:
            text: Paragraph text to extract rules from.
            md_file: Source markdown file path (for metadata/logging).

        Returns:
            List of rule dicts, or [] on failure / not configured.
        """
        if not self.is_configured():
            logger.warning(
                "AzureOpenAIClient not configured — extract_rules_from_doc "
                "returning [] for %s (set OPENAI_API_KEY in .env to enable)",
                md_file,
            )
            return []

        # Build a focused prompt for rule extraction
        prompt = (
            "Extract business rules from the following document text. "
            "Return a JSON array where each element has keys: "
            "condition, action, type_hint, severity_hint, doc_excerpt. "
            "type_hint must be one of: validation, computation, workflow, "
            "authorization, data_integrity. "
            "severity_hint must be one of: critical, high, medium, low.\n\n"
            f"Document: {md_file}\n"
            f"Text:\n{text}"
        )

        response = self.__call__(prompt, context=md_file)
        if not response:
            return []

        # Parse the LLM response as JSON
        try:
            rules = json.loads(response)
            if isinstance(rules, list):
                return rules
            if isinstance(rules, dict) and "rules" in rules:
                return rules["rules"]
            return []
        except (json.JSONDecodeError, TypeError) as e:
            logger.warning(
                "AzureOpenAIClient.extract_rules_from_doc — failed to parse "
                "LLM response as JSON for %s: %s", md_file, e,
            )
            return []

    # ── Cost tracking (spec §4 Principle 5) ───────────────────────────────

    def _record_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Record estimated cost for a single LLM call.

        Args:
            input_tokens: Number of input (prompt) tokens.
            output_tokens: Number of output (completion) tokens.

        Returns:
            Estimated cost in USD for this call.
        """
        cost = (
            (input_tokens / 1000.0) * _COST_PER_1K_INPUT
            + (output_tokens / 1000.0) * _COST_PER_1K_OUTPUT
        )
        self.total_cost += cost
        self.call_count += 1
        if self.total_cost > _COST_WARN_THRESHOLD:
            logger.warning(
                "[LLM] Cost guard: total cost $%.4f exceeded $%.2f threshold "
                "(%d calls). Pipeline continues — AI failure never breaks "
                "pipeline (spec §4 Principle 5).",
                self.total_cost, _COST_WARN_THRESHOLD, self.call_count,
            )
        return cost

    def _log_structured(
        self,
        status: str,
        *,
        plugin: str = "",
        stage: int = 0,
        artifact_count: int = 0,
        cost: float = 0.0,
    ) -> None:
        """Log a structured JSON line for console badge parsing (spec §0.6.2).

        The console parses these log lines to display AI plugin status in
        stage cards. Format:
            {"plugin": "L1", "stage": 3, "status": "succeeded",
             "artifact_count": 5, "cost": 0.02}
        """
        payload = {
            "plugin": plugin,
            "stage": stage,
            "status": status,
            "artifact_count": artifact_count,
            "cost": round(cost, 4),
        }
        logger.info("[LLM-Plugin] %s", json.dumps(payload, ensure_ascii=False))

    # ── Cost summary (for pipeline run report) ────────────────────────────

    def get_cost_summary(self) -> Dict[str, Any]:
        """Return cost summary for the pipeline run report.

        Per spec §4 Principle 5: pipeline run summary includes total cost
        + total LLM calls. Console displays this after pipeline completes.
        """
        return {
            "total_cost_usd": round(self.total_cost, 4),
            "total_llm_calls": self.call_count,
            "cost_threshold_usd": _COST_WARN_THRESHOLD,
            "cost_exceeded": self.total_cost > _COST_WARN_THRESHOLD,
        }
