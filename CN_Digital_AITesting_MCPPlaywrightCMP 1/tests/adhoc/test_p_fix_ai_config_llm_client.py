"""Unit tests for P-Fix-AIConfig: llm_client.py AzureOpenAIClient.

Test coverage:
1. is_configured() — True when both endpoint + api_key set, False otherwise
2. __call__ when not configured — returns "" without raising
3. __call__ when configured — calls AzureOpenAI client and returns text
4. __call__ when API raises — returns "" without raising (spec Principle 6)
5. extract_rules_from_doc — returns [] when not configured, calls __call__ when configured
6. _record_cost — accumulates cost correctly
7. get_cost_summary — returns correct structure
8. Config source: reads AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_KEY / AZURE_OPENAI_DEPLOYMENT

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_fix_ai_config_llm_client.py -v --tb=short
"""
import json
import os
import sys
from unittest.mock import MagicMock, patch, PropertyMock
from pathlib import Path

import pytest

# Add scripts/ to sys.path so we can import the llm_client module
_scripts_dir = Path(__file__).resolve().parent.parent.parent / "scripts"
sys.path.insert(0, str(_scripts_dir))

from semantic_harness._00_common.llm_client import AzureOpenAIClient


# ─── Test 1: is_configured() ──────────────────────────────────────────


def test_is_configured_true_when_both_set():
    """is_configured() returns True when endpoint + api_key are non-empty."""
    client = AzureOpenAIClient()
    client.endpoint = "https://example.openai.azure.com"
    client.api_key = "fake-key-123"
    assert client.is_configured() is True


def test_is_configured_false_when_endpoint_empty():
    """is_configured() returns False when endpoint is empty."""
    client = AzureOpenAIClient()
    client.endpoint = ""
    client.api_key = "fake-key-123"
    assert client.is_configured() is False


def test_is_configured_false_when_api_key_empty():
    """is_configured() returns False when api_key is empty."""
    client = AzureOpenAIClient()
    client.endpoint = "https://example.openai.azure.com"
    client.api_key = ""
    assert client.is_configured() is False


def test_is_configured_false_when_both_empty():
    """is_configured() returns False when both are empty (default)."""
    client = AzureOpenAIClient()
    assert client.is_configured() is False


def test_is_configured_false_when_none():
    """is_configured() returns False when both are None."""
    client = AzureOpenAIClient()
    client.endpoint = None
    client.api_key = None
    assert client.is_configured() is False


# ─── Test 2: __call__ when not configured ─────────────────────────────


def test_call_returns_empty_when_not_configured():
    """__call__ returns "" when not configured — no exception."""
    client = AzureOpenAIClient()
    client.endpoint = ""
    client.api_key = ""
    result = client("test prompt")
    assert result == ""


# ─── Test 3: __call__ when configured (mocked AzureOpenAI) ────────────


def test_call_returns_text_when_configured():
    """__call__ returns the LLM response text when configured."""
    client = AzureOpenAIClient()
    client.endpoint = "https://example.openai.azure.com"
    client.api_key = "fake-key-123"
    client.deployment = "gpt-5.2"

    # Mock the AzureOpenAI import inside __call__
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = "Extracted rule text"
    mock_response.usage.prompt_tokens = 100
    mock_response.usage.completion_tokens = 50

    mock_azure_client = MagicMock()
    mock_azure_client.chat.completions.create.return_value = mock_response

    # Patch 'openai.AzureOpenAI' at the module level inside __call__
    mock_openai_module = MagicMock()
    mock_openai_module.AzureOpenAI.return_value = mock_azure_client

    with patch.dict("sys.modules", {"openai": mock_openai_module}):
        result = client("Extract rules from: ...")

    assert result == "Extracted rule text"
    mock_azure_client.chat.completions.create.assert_called_once()
    # Verify the call args
    call_args = mock_azure_client.chat.completions.create.call_args
    assert call_args.kwargs["model"] == "gpt-5.2"
    assert call_args.kwargs["messages"] == [{"role": "user", "content": "Extract rules from: ..."}]


# ─── Test 4: __call__ when API raises ──────────────────────────────────


def test_call_returns_empty_on_api_error():
    """__call__ returns "" when the API raises an exception (spec Principle 6)."""
    client = AzureOpenAIClient()
    client.endpoint = "https://example.openai.azure.com"
    client.api_key = "fake-key-123"

    mock_azure_client = MagicMock()
    mock_azure_client.chat.completions.create.side_effect = Exception("API timeout")

    mock_openai_module = MagicMock()
    mock_openai_module.AzureOpenAI.return_value = mock_azure_client

    with patch.dict("sys.modules", {"openai": mock_openai_module}):
        result = client("test prompt")

    assert result == ""


def test_call_returns_empty_on_import_error():
    """__call__ returns "" when 'openai' package is not installed."""
    client = AzureOpenAIClient()
    client.endpoint = "https://example.openai.azure.com"
    client.api_key = "fake-key-123"

    # Simulate ImportError for the 'openai' module
    with patch.dict("sys.modules", {"openai": None}):
        result = client("test prompt")

    assert result == ""


# ─── Test 5: extract_rules_from_doc ──────────────────────────────────


def test_extract_rules_returns_empty_when_not_configured():
    """extract_rules_from_doc returns [] when not configured."""
    client = AzureOpenAIClient()
    client.endpoint = ""
    client.api_key = ""
    result = client.extract_rules_from_doc("some text", "/path/to/file.md")
    assert result == []


def test_extract_rules_parses_json_response():
    """extract_rules_from_doc parses JSON array from LLM response."""
    client = AzureOpenAIClient()
    client.endpoint = "https://example.openai.azure.com"
    client.api_key = "fake-key-123"

    rules_json = json.dumps([
        {"condition": "x > 0", "action": "validate", "type_hint": "validation"},
    ])

    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = rules_json
    mock_response.usage.prompt_tokens = 50
    mock_response.usage.completion_tokens = 30

    mock_azure_client = MagicMock()
    mock_azure_client.chat.completions.create.return_value = mock_response

    mock_openai_module = MagicMock()
    mock_openai_module.AzureOpenAI.return_value = mock_azure_client

    with patch.dict("sys.modules", {"openai": mock_openai_module}):
        rules = client.extract_rules_from_doc("paragraph text", "file.md")

    assert len(rules) == 1
    assert rules[0]["condition"] == "x > 0"


def test_extract_rules_returns_empty_on_invalid_json():
    """extract_rules_from_doc returns [] when LLM response is not valid JSON."""
    client = AzureOpenAIClient()
    client.endpoint = "https://example.openai.azure.com"
    client.api_key = "fake-key-123"

    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = "not valid json"
    mock_response.usage.prompt_tokens = 10
    mock_response.usage.completion_tokens = 5

    mock_azure_client = MagicMock()
    mock_azure_client.chat.completions.create.return_value = mock_response

    mock_openai_module = MagicMock()
    mock_openai_module.AzureOpenAI.return_value = mock_azure_client

    with patch.dict("sys.modules", {"openai": mock_openai_module}):
        rules = client.extract_rules_from_doc("text", "file.md")

    assert rules == []


# ─── Test 6: _record_cost ────────────────────────────────────────────


def test_record_cost_accumulates():
    """_record_cost accumulates total_cost and call_count."""
    client = AzureOpenAIClient()
    # Call 1: 1000 input + 500 output = 0.01 + 0.015 = 0.025
    client._record_cost(1000, 500)
    assert client.total_cost == pytest.approx(0.025)
    assert client.call_count == 1

    # Call 2: 2000 input + 1000 output = 0.02 + 0.03 = 0.05
    client._record_cost(2000, 1000)
    assert client.total_cost == pytest.approx(0.075)  # 0.025 + 0.05
    assert client.call_count == 2


# ─── Test 7: get_cost_summary ─────────────────────────────────────────


def test_cost_summary_structure():
    """get_cost_summary returns correct structure."""
    client = AzureOpenAIClient()
    client._record_cost(1000, 500)
    summary = client.get_cost_summary()
    assert "total_cost_usd" in summary
    assert "total_llm_calls" in summary
    assert "cost_threshold_usd" in summary
    assert "cost_exceeded" in summary
    assert summary["total_llm_calls"] == 1
    assert summary["cost_exceeded"] is False


# ─── Test 8: Env var reading ─────────────────────────────────────────


def test_reads_env_vars_on_init():
    """AzureOpenAIClient reads AZURE_OPENAI_* env vars on init."""
    with patch.dict(os.environ, {
        "AZURE_OPENAI_ENDPOINT": "https://test.openai.azure.com",
        "AZURE_OPENAI_API_KEY": "test-key-456",
        "AZURE_OPENAI_DEPLOYMENT": "gpt-4o",
    }):
        client = AzureOpenAIClient()
        assert client.endpoint == "https://test.openai.azure.com"
        assert client.api_key == "test-key-456"
        assert client.deployment == "gpt-4o"
        assert client.is_configured() is True


def test_default_deployment_is_gpt52():
    """AzureOpenAIClient defaults to gpt-5.2 deployment."""
    with patch.dict(os.environ, {}, clear=True):
        client = AzureOpenAIClient()
        assert client.deployment == "gpt-5.2"


# ─── Test 9: Cost threshold warning ───────────────────────────────────


def test_cost_threshold_warning():
    """_record_cost warns when total exceeds $5 threshold."""
    client = AzureOpenAIClient()
    # 501K input tokens = $5.01 (> $5 threshold)
    client._record_cost(501_000, 0)
    assert client.total_cost > 5.0
    assert client.get_cost_summary()["cost_exceeded"] is True


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
