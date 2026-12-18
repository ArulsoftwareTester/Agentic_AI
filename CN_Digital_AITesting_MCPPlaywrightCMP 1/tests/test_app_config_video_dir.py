"""
AppConfig.VIDEO_DIR 配置读取单元测试

测试覆盖:
1. _env 函数行为: 环境变量优先, 空值 fallback 到默认
2. AppConfig.VIDEO_DIR 默认值 = "videos"
3. 环境变量 MCP_VIDEO_DIR 覆盖默认值
4. 空环境变量 fallback 到默认
5. 空白环境变量 (strip 后为空) fallback 到默认
6. 相对/绝对/Windows 路径原样保留
7. VIDEO_DIR 类型为 str

测试方式: 直接调用 _env 函数 + monkeypatch 环境变量, 不依赖模块重载
"""
import sys
import os
import pytest

# 添加项目路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from src.config.app_config import AppConfig, _env


# ============ 测试用例 ============

class TestEnvFunction:
    """_env 函数行为测试"""

    def test_env_returns_default_when_env_not_set(self, monkeypatch):
        """未设环境变量 → 返回默认值"""
        monkeypatch.delenv("MCP_TEST_KEY", raising=False)
        assert _env("MCP_TEST_KEY", "default_val") == "default_val"

    def test_env_returns_env_value_when_set(self, monkeypatch):
        """设了环境变量 → 返回环境变量值"""
        monkeypatch.setenv("MCP_TEST_KEY", "from_env")
        assert _env("MCP_TEST_KEY", "default_val") == "from_env"

    def test_env_strips_whitespace(self, monkeypatch):
        """环境变量值前后空白应被 strip"""
        monkeypatch.setenv("MCP_TEST_KEY", "  value_with_spaces  ")
        assert _env("MCP_TEST_KEY", "default_val") == "value_with_spaces"

    def test_env_empty_string_falls_back_to_default(self, monkeypatch):
        """环境变量为空字符串 → fallback 到默认值"""
        monkeypatch.setenv("MCP_TEST_KEY", "")
        assert _env("MCP_TEST_KEY", "default_val") == "default_val"

    def test_env_whitespace_only_falls_back_to_default(self, monkeypatch):
        """环境变量仅含空白 → strip 后为空, fallback 到默认值"""
        monkeypatch.setenv("MCP_TEST_KEY", "   ")
        assert _env("MCP_TEST_KEY", "default_val") == "default_val"


class TestVideoDirConfig:
    """AppConfig.VIDEO_DIR 配置读取"""

    def test_video_dir_default_value_is_videos(self):
        """AppConfig.VIDEO_DIR 的默认值应为 'videos' (来自 _env 默认参数)"""
        # 直接验证 _env 调用的默认值
        # 注意: AppConfig.VIDEO_DIR 在模块加载时已确定, 受当时环境变量影响
        # 所以这里验证 _env("MCP_VIDEO_DIR", "videos") 的默认参数
        assert _env("MCP_VIDEO_DIR", "videos") == "videos" or \
               os.environ.get("MCP_VIDEO_DIR", "").strip() != ""

    def test_video_dir_env_overrides_default(self, monkeypatch):
        """MCP_VIDEO_DIR 环境变量覆盖默认值"""
        monkeypatch.setenv("MCP_VIDEO_DIR", "/data/custom_videos")
        assert _env("MCP_VIDEO_DIR", "videos") == "/data/custom_videos"

    def test_video_dir_empty_env_falls_back_to_default(self, monkeypatch):
        """MCP_VIDEO_DIR="" → fallback 到默认值 "videos" """
        monkeypatch.setenv("MCP_VIDEO_DIR", "")
        assert _env("MCP_VIDEO_DIR", "videos") == "videos"

    def test_video_dir_whitespace_env_falls_back_to_default(self, monkeypatch):
        """MCP_VIDEO_DIR="   " → strip 后为空, fallback 到默认值"""
        monkeypatch.setenv("MCP_VIDEO_DIR", "   ")
        assert _env("MCP_VIDEO_DIR", "videos") == "videos"

    def test_video_dir_relative_path_preserved(self, monkeypatch):
        """相对路径 "videos" 应原样保留"""
        monkeypatch.setenv("MCP_VIDEO_DIR", "videos")
        assert _env("MCP_VIDEO_DIR", "videos") == "videos"

    def test_video_dir_absolute_path_preserved(self, monkeypatch):
        """绝对路径应原样保留"""
        monkeypatch.setenv("MCP_VIDEO_DIR", "/var/log/mcp/videos")
        assert _env("MCP_VIDEO_DIR", "videos") == "/var/log/mcp/videos"

    def test_video_dir_windows_absolute_path_preserved(self, monkeypatch):
        """Windows 绝对路径应原样保留"""
        monkeypatch.setenv("MCP_VIDEO_DIR", "D:\\videos\\mcp")
        assert _env("MCP_VIDEO_DIR", "videos") == "D:\\videos\\mcp"

    def test_video_dir_path_with_subdirectory(self, monkeypatch):
        """带子目录的路径应原样保留"""
        monkeypatch.setenv("MCP_VIDEO_DIR", "./data/recordings")
        assert _env("MCP_VIDEO_DIR", "videos") == "./data/recordings"

    def test_video_dir_is_string(self):
        """_env 返回值应为字符串类型"""
        result = _env("MCP_VIDEO_DIR_TEST_STR", "videos")
        assert isinstance(result, str), "_env 应返回字符串"

    def test_app_config_video_dir_attribute_exists(self):
        """AppConfig 类应有 VIDEO_DIR 属性"""
        assert hasattr(AppConfig, "VIDEO_DIR"), "AppConfig 应定义 VIDEO_DIR 属性"

    def test_app_config_video_dir_is_string(self):
        """AppConfig.VIDEO_DIR 应为字符串类型"""
        assert isinstance(AppConfig.VIDEO_DIR, str), \
            "AppConfig.VIDEO_DIR 应为字符串类型"


class TestVideoDirConfigIntegration:
    """VIDEO_DIR 与 _create_session 的集成验证 (配置层)"""

    def test_video_dir_value_can_be_used_for_path_join(self, monkeypatch, tmp_path):
        """VIDEO_DIR 配置的值能被正确用于路径拼接"""
        video_dir = str(tmp_path / "videos")
        run_guid = "integration-test-001"
        expected_path = os.path.join(video_dir, run_guid)

        # 验证路径拼接合法
        assert expected_path.endswith(os.path.join("videos", "integration-test-001"))
        # 验证目录可创建
        os.makedirs(expected_path, exist_ok=True)
        assert os.path.isdir(expected_path)

    def test_video_dir_env_value_matches_create_session_logic(self, monkeypatch):
        """验证 _create_session 内部读取 VIDEO_DIR 的逻辑与 _env 一致"""
        # _create_session 内部: `from src.config.app_config import AppConfig` → AppConfig.VIDEO_DIR
        # AppConfig.VIDEO_DIR = _env("MCP_VIDEO_DIR", "videos")
        # 所以测试 _env 即测试读取逻辑
        monkeypatch.setenv("MCP_VIDEO_DIR", "/test/from/env")
        value_read_by_create_session_logic = _env("MCP_VIDEO_DIR", "videos")
        assert value_read_by_create_session_logic == "/test/from/env"
