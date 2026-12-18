"""Overlay Chain Guard — 承上启下的选择浮层清扫模块。

在 structured_intent_executor 解析完 intent 后、dispatch 到 executor 前，
清扫上一步遗留的选择辅助浮层。

设计决策（V4.0）：
  每步都清扫，不做关联性判断。理由：
  1. select_option 工具内部已有 already_open 检测，外部保留 dropdown 无意义
  2. ant-design 多选已选值在组件 state，关 dropdown 不清空已选
  3. 不依赖"框架自动关旧行为"的不确定假设
  4. 不怕自然语言描述模糊

只管 4 类浮层（管得了 + 该管）：
  Select Dropdown / DatePicker / Cascader / TreeSelect
"""
import asyncio
from loguru import logger

# === 纳入管理的选择浮层（4 类）===
_OVERLAY_SELECTORS = [
    # 1. Select Dropdown
    ".ant-select-dropdown:visible",
    ".el-select-dropdown:visible",
    "[role='listbox']:visible",
    # 2. DatePicker/TimePicker
    ".ant-picker-dropdown:visible",
    ".el-picker-panel:visible",
    # 3. Cascader
    ".ant-cascader-menus:visible",
    ".el-cascader-menu:visible",
    # 4. TreeSelect
    ".ant-select-tree-dropdown:visible",
    ".ant-tree-select-dropdown:visible",
]

# 合并为单查询字符串（减少 round-trip）
_OVERLAY_QUERY = ", ".join(_OVERLAY_SELECTORS)

# modal 容器选择器（用于 modal 安全判断）
_MODAL_QUERY = ".ant-modal-content:visible, .el-dialog:visible"


async def _cleanup_leftover_select_overlays(page):
    """承上启下清扫：检查并关闭上一步遗留的选择浮层。

    策略：
    1. 检测是否有遗留浮层（合并查询，无遗留时快速返回）
    2. modal 安全：modal 开着时不按 Escape，只等待自然关闭（1s）
    3. modal 没开：Escape + 等待 detached
    """
    # 检测是否有遗留浮层
    try:
        _overlay = page.locator(_OVERLAY_QUERY).first
        if not await _overlay.is_visible(timeout=200):
            return  # 无遗留，快速返回
    except Exception:
        return

    # 检测 modal 是否打开
    _modal_open = False
    try:
        if await page.locator(_MODAL_QUERY).first.is_visible(timeout=200):
            _modal_open = True
    except Exception:
        pass

    _cleaned = []

    if _modal_open:
        # modal 开着：只等待自然关闭（1s），不按 Escape（避免关 modal）
        for _ in range(10):
            try:
                if not await _overlay.is_visible(timeout=100):
                    _cleaned.append("natural_close")
                    break
            except Exception:
                break
            await asyncio.sleep(0.1)
    else:
        # modal 没开：Escape + 等待 detached
        try:
            await page.keyboard.press("Escape")
            await _overlay.wait_for(state="detached", timeout=1000)
            _cleaned.append("escape")
        except Exception:
            pass

    if _cleaned:
        logger.info(f"[OverlayGuard] cleaned leftover select overlays: {_cleaned}")
