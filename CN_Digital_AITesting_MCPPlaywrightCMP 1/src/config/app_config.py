"""配置文件 - 部署时只需修改此文件中的默认值

环境变量覆盖 (可选):
  WEB_API_URL     - 后端 WebAPI 地址 (覆盖 UPLOAD_SERVER_URL)
  MCP_PORT        - MCP Server 端口 (覆盖 TC_PORT)
  CHROME_PATH     - Chrome 路径 (覆盖 EXECUTABLE_PATH)
  HEADLESS_MODE   - 无头模式 true/false (覆盖 HEADLESS)
  SCAN_ENGINE_ENABLED - audit_dom 使用 scan_profiles 配置驱动扫描 true/false (默认见下方)

本地开发: 不需要做任何修改
部署服务器: 直接修改下面的默认值即可
"""

import os
from dotenv import load_dotenv

load_dotenv()  # load environment variables from .env

def _env(key: str, default: str) -> str:
    """从环境变量读取，没有则用默认值"""
    val = os.environ.get(key, "").strip()
    return val if val else default


class AppConfig:
    # ── 后端 WebAPI URL (用于上传文件) ──
    # 本地开发: http://localhost:5001/
    # 部署服务器: http://localhost:5001/ (MCP 和 WebAPI 在同一服务器，用 localhost)
    UPLOAD_SERVER_URL = _env("WEB_API_URL", "http://localhost:5001/")

    # ── Chrome 路径 ──
    # None = 使用 channel="chrome" 连接系统 Chrome（兼容 Chrome 149+）
    # 具体路径 = 使用 executable_path（旧方式，Chrome 149+ 与 Playwright 1.60 不兼容）
    EXECUTABLE_PATH = _env("CHROME_PATH", "") or None

    # ── MCP 服务器端口 ──
    TC_PORT = int(_env("MCP_PORT", "8002"))

    # ── 是否无头模式 ──
    # 本地开发: False (显示浏览器窗口，方便调试)
    # 部署服务器: False (有头模式，GPU 加速，更快；如果服务器无显示器则改为 True)
    HEADLESS = _env("HEADLESS_MODE", "false").lower() in ("true", "1", "yes")

    # ── 浏览器大小 ──
    VIEW_SIZE = None

    # ── 视频录制目录 (DebugMode=1 时启用视频录制) ──
    # 空 = 不录制；非空 = 录制到该目录下，按 runGuid 分子目录
    VIDEO_DIR = _env("MCP_VIDEO_DIR", "videos")

    # ── Playwright trace 录制目录 (DebugMode=1 时启用 trace 录制) ──
    # P-Fix-BrowserContention: trace 比 video 更有用 — 含 DOM 快照、network、console log
    # 用 `playwright show-trace <path>` 打开 .zip 文件查看
    # 空 = 不录制；非空 = 录制到该目录下，按 runGuid 分子目录
    TRACE_DIR = _env("MCP_TRACE_DIR", "traces")

    # ── audit_dom 扫描引擎 ──
    # False = 使用内置 inline JS（通用，legacy 框架计数）
    # True  = 按 URL 自动加载 config/scan_profiles/{project}.yaml（Centrifuge 等推荐开启）
    # 本地 Centrifuge 测试：直接改为 _env("SCAN_ENGINE_ENABLED", "1") 即可，无需每次设环境变量
    SCAN_ENGINE_ENABLED = _env("SCAN_ENGINE_ENABLED", "0").lower() in ("true", "1", "yes")

    # ── 云服务配置 ──
    CLOUD_SERVER_URL = "http://159.27.51.86/CloudService/GetContainerGroup"
    SERVICE_LIST = {}
    DELETEE_SERVICE_SECOND = 12000


def set_local_test_mode(enable: bool = True):
    """设置本地测试模式。

    Args:
        enable: True=本地测试模式（显示浏览器），False=生产模式（无头）
    """
    if enable:
        os.environ["LOCAL_TEST"] = "true"
        AppConfig.HEADLESS = False
        print("[Config] Local test mode: HEADLESS = False")
    else:
        os.environ["LOCAL_TEST"] = "false"
        AppConfig.HEADLESS = True
        print("[Config] Production mode: HEADLESS = True")
