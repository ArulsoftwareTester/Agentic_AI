"""Rewrite known-bad UPS AutoHeal scripts before execute_script runs."""

from ..log import logger

# Shared UPS filter checkbox click logic (JS bypasses el-scrollbar viewport limits)
_UPS_FILTER_CHECKBOX_BODY = """
        section_name = "ENABLEMENT STATUS"
        option_text = "Yes"
        panel = page.locator(".search-filter:visible").first
        try:
            await panel.wait_for(state="visible", timeout=10000)
        except Exception:
            return json.dumps({"status": "failed", "error": "UPS filter panel (.search-filter) not visible"})
        sections = panel.locator(".el-sub-menu")
        section = None
        for i in range(await sections.count()):
            sec = sections.nth(i)
            title_el = sec.locator(".el-sub-menu__title span").first
            if await title_el.count() == 0:
                title_el = sec.locator(".el-sub-menu__title").first
            title = (await title_el.inner_text(timeout=500) or "").strip().lower()
            if "enablement status" in title or title == "enablement status":
                cls = await sec.get_attribute("class") or ""
                if "is-opened" not in cls:
                    await sec.locator(".el-sub-menu__title").first.click(timeout=5000)
                    await asyncio.sleep(0.3)
                section = sec
                break
        if section is None:
            return json.dumps({"status": "failed", "error": "Filter section 'ENABLEMENT STATUS' not found"})
        cb = section.locator(".el-checkbox:has(.el-checkbox__label:text-is('Yes'))").first
        if await cb.count() == 0:
            cb = section.locator(".el-checkbox").filter(
                has=section.locator(".el-checkbox__label", has_text="Yes")
            ).first
        if await cb.count() == 0:
            return json.dumps({"status": "failed", "error": "Checkbox 'Yes' not found under ENABLEMENT STATUS"})
        inp = cb.locator("input[type='checkbox']").first
        checked = await inp.is_checked() if await inp.count() > 0 else False
        if not checked:
            await cb.evaluate('''(el) => {
                const root = el.closest('.el-checkbox') || el;
                const wrap = root.closest('.search-filter')?.querySelector('.el-scrollbar__wrap');
                const sec = root.closest('.el-sub-menu');
                if (wrap && sec) {
                    const sRect = sec.getBoundingClientRect();
                    const wRect = wrap.getBoundingClientRect();
                    wrap.scrollTop += (sRect.top - wRect.top) - 10;
                }
                const input = root.querySelector('input[type="checkbox"]');
                if (input && !input.checked) {
                    input.click();
                    input.dispatchEvent(new Event('change', { bubbles: true }));
                } else {
                    const inner = root.querySelector('.el-checkbox__inner');
                    if (inner) inner.click(); else root.click();
                }
            }''')
            await asyncio.sleep(0.3)
        return json.dumps({"status": "passed", "checked": {"section": section_name, "option": option_text}})
"""


def maybe_rewrite_ups_filter_heal_script(decoded_str: str) -> str:
    """Replace LLM heal scripts that wrongly use .el-form-item for UPS Filter panels."""
    if not decoded_str:
        return decoded_str

    if "_ups_click_filter_checkbox" in decoded_str:
        return decoded_str

    if "ENABLEMENT STATUS" not in decoded_str:
        return decoded_str

    if ".el-form-item" not in decoded_str and "Form item with label" not in decoded_str:
        return decoded_str

    logger.warning(
        "[UPS-HealRewrite] Replacing bad ENABLEMENT STATUS heal script "
        "with ups_filter_checkbox logic"
    )

    return (
        "import json\n"
        "import asyncio\n"
        "async def __exec__():\n"
        "    try:\n"
        f"{_UPS_FILTER_CHECKBOX_BODY}\n"
        "    except Exception as e:\n"
        '        return json.dumps({"status": "failed", "error": str(e)})\n'
    )
