"""
站点适配器（Site Adapter）。

每个被测站点（OneForma、内部系统等）通过子类覆写钩子方法，
处理站点特定的语言切换、弹窗识别等行为差异。

命名：SiteAdapter 表达"适配不同站点差异"的业务含义，
     而非泛化的 Base/Handler。
"""

from typing import List, Tuple
import logging

logger = logging.getLogger(__name__)


class SiteAdapter:
    """站点适配器基类。定义各被测站点需要实现的钩子。"""

    # 子类覆写：站点域名匹配模式列表
    DOMAIN_PATTERNS: List[str] = []

    # ─── 语言切换 ───

    async def switch_language(self, page) -> bool:
        """登录后切换页面语言。返回 True 表示已处理。
        
        默认无操作。子类覆写以实现站点特定的语言切换。
        """
        return False

    # ─── 弹窗处理 ───

    def get_noise_patterns(self) -> List[str]:
        """返回该站点特定的噪音关键词列表。

        子类覆写以提供站点特定的干扰弹窗识别关键词。
        """
        return []

    def get_dialog_selectors(self) -> List[str]:
        """返回该站点的弹框 CSS 选择器列表。

        子类覆写以提供站点特定的弹框定位方式。
        """
        return []

    async def is_noise_popup(self, page, popup_locator) -> Tuple[bool, str, str]:
        """判断弹框是否为与测试无关的干扰弹框。

        Args:
            page: Playwright Page 对象
            popup_locator: 弹框的 Locator 对象

        Returns:
            (is_noise: bool, reason: str, text_snippet: str)
            
        默认保守策略：不关闭任何弹框。子类覆写以实现项目特定判断。
        """
        return False, "base_handler_conservative", ""

    # ─── 输入优化 ───

    async def pre_step_hook(self, page):
        """每个测试步骤执行前的钩子。

        可用于：弹窗预处理、等待页面稳定等。
        默认无操作。
        """
        pass

    async def post_step_hook(self, page, step_result: dict):
        """每个测试步骤执行后的钩子。

        可用于：清理残留状态、截图记录等。
        默认无操作。
        """
        pass