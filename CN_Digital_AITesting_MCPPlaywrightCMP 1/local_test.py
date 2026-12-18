#!/usr/bin/env python3
"""
本地测试模式切换脚本。

使用方式：
1. 切换到本地测试模式（显示浏览器窗口）：
   python local_test.py on

2. 切换到生产模式（无头模式）：
   python local_test.py off

3. 查看当前模式：
   python local_test.py status
"""

import sys
import os

# 配置项定义
CONFIG_FILE = os.path.join(os.path.dirname(__file__), "src/config/app_config.py")

def update_config_file(mode: str):
    """更新配置文件中的 HEADLESS 设置"""
    headless_value = "True" if mode == "off" else "False"
    
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 更新 HEADLESS 直接赋值（兼容旧代码）
    import re
    content = re.sub(
        r'HEADLESS\s*=\s*(True|False)',
        f'HEADLESS = {headless_value}',
        content
    )
    
    # 更新环境变量判断逻辑中的默认值
    content = re.sub(
        r'HEADLESS = os\.environ\.get\("LOCAL_TEST", ""\)\.lower\(\)\s*not in \("true", "1", "yes"\)',
        f'HEADLESS = {headless_value}',
        content
    )
    
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print(f"[Config] 已更新配置文件: HEADLESS={headless_value}")

def show_status():
    """显示当前配置状态"""
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        content = f.read()
    
    if 'HEADLESS = False' in content:
        print("当前模式: 本地测试模式 (HEADLESS=False)")
        print("浏览器将以可视化窗口运行")
    else:
        print("当前模式: 生产模式 (HEADLESS=True)")
        print("浏览器将以无头模式运行")
    
    # 检查环境变量
    local_test_env = os.environ.get("LOCAL_TEST", "未设置")
    print(f"环境变量 LOCAL_TEST: {local_test_env}")

def main():
    if len(sys.argv) < 2:
        print("使用方式:")
        print("  python local_test.py on    - 切换到本地测试模式")
        print("  python local_test.py off   - 切换到生产模式")
        print("  python local_test.py status - 查看当前模式")
        sys.exit(1)
    
    command = sys.argv[1].lower()
    
    if command == "on":
        update_config_file("on")
        os.environ["LOCAL_TEST"] = "true"
        print("\n✅ 已切换到本地测试模式")
        print("   - 浏览器将显示窗口")
        print("   - 方便调试和观察测试过程")
    
    elif command == "off":
        update_config_file("off")
        os.environ["LOCAL_TEST"] = "false"
        print("\n✅ 已切换到生产模式")
        print("   - 浏览器将以无头模式运行")
        print("   - 适合自动化测试环境")
    
    elif command == "status":
        show_status()
    
    else:
        print(f"未知命令: {command}")
        sys.exit(1)

if __name__ == "__main__":
    main()