"""LLM locator: 推断 Appium 元素定位策略。

当规则链（accessibility_id → xpath → class_name → uiautomator/predicate）全部失败时，
抓取 page_source XML 喂给 LLM，让其根据 intent 与 XML 推断最佳 selector。

复用 nl_converter.py 中的 AzureOpenAI 三参数调用模式。
"""
import json
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


class LLMLocatorError(Exception):
    """LLM 推断 selector 失败。"""
    pass


def _build_prompt(intent: dict, page_source: str, platform: int) -> str:
    """构造 LLM prompt：传 intent + page_source XML + 要求严格 JSON 输出。"""
    platform_name = "Android (UiAutomator2)" if platform == 1 else "iOS (XCUITest)"
    intent_json = json.dumps(intent, ensure_ascii=False, indent=2)
    # 截断 page_source 避免超过 LLM 上下文限制（通常 100KB 足够）
    xml_snippet = page_source[:50000] if len(page_source) > 50000 else page_source

    return f"""You are an Appium test automation expert. Given a test intent and the current UI hierarchy XML, infer the best W3C selector to locate the target element.

Platform: {platform_name}

Intent JSON:
{intent_json}

UI Hierarchy XML:
{xml_snippet}

Analyze the XML structure and identify the element that best matches the intent's target. Return a STRICT JSON object with:
- "using": W3C locator strategy string (one of: "accessibility id", "xpath", "class name", "id", "-android uiautomator", "-ios predicate string", "name")
- "value": the locator expression
- "confidence": float between 0 and 1

Examples:
- Android button by text: {{"using": "xpath", "value": "//android.widget.Button[@text='Login']", "confidence": 0.95}}
- iOS by accessibility label: {{"using": "accessibility id", "value": "login_button", "confidence": 0.9}}
- Android by resource-id: {{"using": "id", "value": "com.example.app:id/login", "confidence": 0.85}}

Return ONLY the JSON object, no other text."""


async def infer_selector_from_page_source(
    intent: dict,
    page_source: str,
    platform: int,
) -> dict:
    """调用 AzureOpenAI 推断 selector。

    Args:
        intent: 原始 intent dict，含 action 与 selector 字段。
        page_source: page_source() 返回的 XML 字符串。
        platform: 1 (Android) / 2 (iOS)。

    Returns:
        dict: {{"using": str, "value": str, "confidence": float}}

    Raises:
        LLMLocatorError: 如果 LLM 调用失败、超时或返回非合法 JSON。
    """
    # 复用 nl_converter.py:1716-1734 的 AzureOpenAI 三参数模式
    api_base = os.getenv("OPENAI_API_BASE")
    api_key = os.getenv("OPENAI_API_KEY")
    api_version = os.getenv("OPENAI_API_VERSION", "2024-10-21")

    if not api_base or not api_key:
        raise LLMLocatorError(
            "Missing OPENAI_API_BASE or OPENAI_API_KEY environment variable"
        )

    try:
        # 延迟导入避免无 AzureOpenAI SDK 时影响其他模块
        from openai import AsyncAzureOpenAI
    except ImportError as e:
        raise LLMLocatorError(f"openai package not installed: {e}")

    client = AsyncAzureOpenAI(
        azure_endpoint=api_base,
        api_key=api_key,
        api_version=api_version,
    )

    prompt = _build_prompt(intent, page_source, platform)

    try:
        import asyncio
        response = await asyncio.wait_for(
            client.chat.completions.create(
                model="gpt-5.2",
                messages=[
                    {"role": "system", "content": "You are an Appium selector inference assistant. Return ONLY strict JSON."},
                    {"role": "user", "content": prompt},
                ],
                max_completion_tokens=4096,
                temperature=0,
                response_format={"type": "json_object"},
            ),
            timeout=15.0,
        )
    except asyncio.TimeoutError:
        raise LLMLocatorError("LLM timeout after 15s")
    except Exception as e:
        raise LLMLocatorError(f"LLM call failed: {e}")

    raw = response.choices[0].message.content or ""
    try:
        result = json.loads(raw)
    except json.JSONDecodeError as e:
        raise LLMLocatorError(f"invalid LLM response: {raw[:200]}")

    # 验证必需字段
    if "using" not in result or "value" not in result:
        raise LLMLocatorError(f"LLM response missing using/value: {result}")

    # 填充 confidence 默认值
    result.setdefault("confidence", 0.5)

    logger.info(
        "LLM inferred selector: using=%s value=%s confidence=%s",
        result["using"], result["value"], result["confidence"],
    )
    return result
