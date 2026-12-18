"""
Phase P2 验证单元测试 — Flow/OneForma/UPS 项目文件夹重构。

测试目标：
    1. 新路径 `src.mcp_server.projects.{flow,oneforma,ups}.*` 可导入
    2. 旧路径 `src.mcp_server.{flow,oneforma,ups}_*.py` 已删除
    3. FastMCP 实例名称正确（flow_mcp/oneforma_mcp/ups_mcp）
    4. re-export 链完整

运行方式：
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_project_restructure_others.py -v
"""

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


PROJECTS = ['flow', 'oneforma', 'ups']


# ============================================================
# 1. 新路径可导入（tools + business_tools）
# ============================================================

@pytest.mark.parametrize('project', PROJECTS)
def test_project_tools_importable(project):
    """新路径 projects/{project}/tools.py 可导入。"""
    mod = importlib.import_module(f'src.mcp_server.projects.{project}.tools')
    assert mod is not None


@pytest.mark.parametrize('project', PROJECTS)
def test_project_business_tools_importable(project):
    """新路径 projects/{project}/business_tools.py 可导入。"""
    mod = importlib.import_module(f'src.mcp_server.projects.{project}.business_tools')
    assert mod is not None


# ============================================================
# 2. FastMCP 实例名称正确
# ============================================================

def test_flow_mcp_instance():
    """flow_mcp 实例存在且名称正确。"""
    from src.mcp_server.projects.flow.tools import flow_mcp
    assert flow_mcp.name == 'flow_tools'


def test_oneforma_mcp_instance():
    """oneforma_mcp 实例存在且名称正确。"""
    from src.mcp_server.projects.oneforma.tools import oneforma_mcp
    assert oneforma_mcp.name == 'oneforma_tools'


def test_ups_mcp_instance():
    """ups_mcp 实例存在且名称正确。"""
    from src.mcp_server.projects.ups.tools import ups_mcp
    assert ups_mcp.name == 'ups_tools'


# ============================================================
# 3. 旧路径已删除
# ============================================================

OLD_MODULES = [
    'src.mcp_server.flow_tools',
    'src.mcp_server.flow_business_tools',
    'src.mcp_server.oneforma_tools',
    'src.mcp_server.oneforma_business_tools',
    'src.mcp_server.ups_tools',
    'src.mcp_server.ups_business_tools',
]


@pytest.mark.parametrize('mod_name', OLD_MODULES)
def test_old_paths_removed(mod_name):
    """旧路径已删除。"""
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(mod_name)


# ============================================================
# 4. 旧源文件已删除
# ============================================================

OLD_FILES = [
    'flow_tools.py',
    'flow_business_tools.py',
    'oneforma_tools.py',
    'oneforma_business_tools.py',
    'ups_tools.py',
    'ups_business_tools.py',
]


@pytest.mark.parametrize('filename', OLD_FILES)
def test_old_source_files_removed(filename):
    """旧源文件已从 mcp_server/ 根目录删除。"""
    mcp_server_dir = ROOT / 'src' / 'mcp_server'
    assert not (mcp_server_dir / filename).exists(), \
        f"旧文件仍存在: {filename}"


# ============================================================
# 5. 新路径下文件存在
# ============================================================

@pytest.mark.parametrize('project', PROJECTS)
def test_new_files_exist(project):
    """新路径下 tools.py 和 business_tools.py 已就位。"""
    project_dir = ROOT / 'src' / 'mcp_server' / 'projects' / project
    assert (project_dir / 'tools.py').exists()
    assert (project_dir / 'business_tools.py').exists()
    assert (project_dir / '__init__.py').exists()


# ============================================================
# 6. re-export 链完整
# ============================================================

def test_mcp_server_star_import_unchanged():
    """`from src.mcp_server import *` re-export 链未断。"""
    import src.mcp_server as mcp_server
    public_names = [name for name in dir(mcp_server) if not name.startswith('_')]
    assert len(public_names) > 0


# ============================================================
# 7. 集成验证 — intune 仍正常（P1 没被破坏）
# ============================================================

def test_intune_still_works():
    """P1 迁移的 intune 模块仍可导入（P2 未破坏 P1）。"""
    from src.mcp_server.projects.intune.page_executor import IntunePageExecutor
    assert IntunePageExecutor.CONTEXT == 'intune_page'


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
