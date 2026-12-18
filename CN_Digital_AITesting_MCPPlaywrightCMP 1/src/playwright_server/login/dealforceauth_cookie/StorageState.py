import os
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)  # 显示浏览器让你手动操作
    context = browser.new_context()
    page = context.new_page()

    # 访问你的 SSO 网站
    page.goto("https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard")
    # 手动点击登录，选账号，完成登录（此时你会看到选账号界面）
    # 自动等待：登录成功后 header 里出现账号名元素（最多等 10 分钟）
    print("请在浏览器中手动完成登录，登录成功后脚本会自动继续...")
    page.wait_for_selector(
        'header div[class~="text-[10px]"][class~="text-slate-500"]',
        timeout=600_000,
    )
    headerElement = page.locator("header")
    accountName = headerElement.locator('div[class~="text-[10px]"][class~="text-slate-500"]').inner_text().split("·", 1)[0].strip()
    # 目标授权文件路径
    auth_file = f"dealforceauth_{accountName}.json"
    # 若同名授权文件已存在，先删除，避免旧状态残留
    if os.path.exists(auth_file):
        os.remove(auth_file)
        print(f"[StorageState] 已删除旧授权文件: {auth_file}")
    # 保存登录态（包含 Cookie 和本地存储）
    storage = context.storage_state(path=auth_file)
    print(f"[StorageState] 已保存新授权文件: {auth_file}")
    browser.close()