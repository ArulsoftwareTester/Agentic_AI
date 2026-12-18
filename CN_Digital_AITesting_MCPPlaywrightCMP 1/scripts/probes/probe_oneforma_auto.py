"""OneForma 全自动语义抓取脚本。

复用 MCP 的 OneFormaLoginStrategy 自动登录（email+password+TOTP OTP），
登录成功后遍历 17 个关键页面抓取 DOM 语义数据，写入 oneforma.gen.yaml + DB。

凭证来源：scriptTest.py（ai_test@centific.com + TOTP secret）。
登录态缓存在 .probe_auth/oneforma/，后续运行免登录。

Usage:
    python scripts/probes/probe_oneforma_auto.py            # 抓全部 17 页
    python scripts/probes/probe_oneforma_auto.py --current   # 只抓当前页
"""
import argparse
import asyncio
import logging
import sys
from pathlib import Path

# ── sys.path: 加入 src/ 以便导入 OneFormaLoginStrategy ──
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from playwright.async_api import async_playwright  # noqa: E402

# 复用 probe_lib 的抓取/合并/写入函数
sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_lib import (  # noqa: E402
    DOM_PROBE_JS, run_probe_on_page, merge_snapshots, write_gen_yaml, _write_to_db,
)
from probe_oneforma_semantic import ONEFORMA_PAGES, ONEFORMA_LOGIN_URL  # noqa: E402

# ── OneForma 登录凭证（SuperAdmin，来自 DB AgentAccountSecret UAT 环境） ──
ONEFORMA_CREDENTIALS = {
    "name": "test_superadmin@centific.com",
    "password": "Aa@1234567",
    "extensionSecret": "HFSWMYRUMU2TIMBZGIYDIMRZHFSTCN3FGJQTSNLEGVQWIMZUGUZTAMTCHBRTSY3FGA2DIOLFGA3WKYRYGE4TGNBTGVRTCZLDMU4TGMY",
}

# 配置 logging（OneFormaLoginStrategy 内部用 logger）
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("probe_oneforma_auto")


async def auto_login(page) -> bool:
    """用 OneFormaLoginStrategy 自动登录。返回 True 表示已登录/登录成功。

    注意：do_login 内部 _wait_for_dashboard 等旧版 ofb-* 类选择器，
    但 OneForma 改版后用 ofmain-* 类，可能判定"未到 dashboard"但实际已登录。
    所以 do_login 异常后，只要 URL 离开 login/mfa 就算成功。
    """
    current_url = page.url
    # 如果不在登录页，说明已登录（缓存生效）
    if "login" not in current_url and "mfa" not in current_url:
        logger.info(f"[AutoLogin] 已登录（缓存生效），当前页: {current_url}")
        return True

    logger.info("[AutoLogin] 检测到登录页，开始自动登录...")
    try:
        from playwright_server.login.oneforma_login import OneFormaLoginStrategy
        strategy = OneFormaLoginStrategy()
        await strategy.do_login(
            page=page,
            config_data=ONEFORMA_CREDENTIALS,
            isMonitor=0,
            browser_id="probe-auto",
            img_urls=[],
            manager=None,
        )
        logger.info(f"[AutoLogin] 登录成功，当前页: {page.url}")
        return True
    except Exception as e:
        logger.warning(f"[AutoLogin] do_login 异常: {e}")
        # 关键修复：do_login 可能因 DASHBOARD_INDICATORS 过时误判失败，
        # 但实际已登录（URL 离开 login/mfa）。检查 URL 确认。
        await asyncio.sleep(3)  # 等页面跳转完成
        current_url = page.url
        if "login" not in current_url and "mfa" not in current_url:
            logger.info(f"[AutoLogin] do_login 异常但 URL 已离开登录页，视为登录成功: {current_url}")
            return True
        logger.error(f"[AutoLogin] 登录失败，仍在登录/MFA 页: {current_url}")
        return False


async def main():
    parser = argparse.ArgumentParser(description="OneForma 全自动语义抓取")
    parser.add_argument("--current", action="store_true", help="只抓当前页（不遍历所有页面）")
    parser.add_argument("--all", action="store_true", default=True, help="抓所有 17 页（默认）")
    args = parser.parse_args()

    auth_dir = ROOT / ".probe_auth" / "oneforma"
    auth_dir.mkdir(parents=True, exist_ok=True)
    logger.info(f"[probe] Auth state dir: {auth_dir}")
    logger.info(f"[probe] Pages to capture: {len(ONEFORMA_PAGES)}")

    snapshots = []

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(auth_dir),
            headless=False,
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else await context.new_page()

        # 1. 导航到登录页（domcontentloaded，避免 load 超时）
        logger.info(f"[probe] 导航到: {ONEFORMA_LOGIN_URL}")
        try:
            await page.goto(ONEFORMA_LOGIN_URL, timeout=60000, wait_until="domcontentloaded")
        except Exception as e:
            logger.warning(f"[probe] goto domcontentloaded 失败，尝试 commit: {e}")
            try:
                await page.goto(ONEFORMA_LOGIN_URL, timeout=60000, wait_until="commit")
            except Exception:
                pass
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            pass

        # 2. 自动登录（或检测已登录）
        logged_in = await auto_login(page)
        if not logged_in:
            logger.error("[probe] 登录失败，退出。请检查凭证或网络。")
            await context.close()
            return

        # 3. 遍历页面抓取语义数据
        pages_to_probe = ONEFORMA_PAGES if not args.current else [(ONEFORMA_PAGES[0][0], page.url)]
        for name, url in pages_to_probe:
            logger.info(f"[probe] 抓取 {name}: {url}")
            snap = await run_probe_on_page(page, target_url=url)
            status = snap.get("status", "unknown")
            data = snap.get("data", {})
            fw = data.get("framework", "?")
            has_form = "yes" if data.get("form", {}).get("container") else "no"
            has_table = "yes" if data.get("table", {}).get("container") else "no"
            err = snap.get("error", "")
            logger.info(f"  -> {status} framework={fw} form={has_form} table={has_table}" + (f" error={err}" if err else ""))
            snapshots.append(snap)

        await context.close()

    # 4. 合并 + 写 yaml + 写 DB
    if not snapshots:
        logger.error("[probe] 无有效抓取结果，退出。")
        return

    merged = merge_snapshots(snapshots)
    logger.info(f"\n[probe] 合并结果:")
    logger.info(f"  framework: {merged.get('framework')}")
    logger.info(f"  form: {merged.get('form')}")
    logger.info(f"  table: {merged.get('table')}")
    logger.info(f"  icon: {merged.get('icon')}")

    # 写 DB（非致命，失败不影响 yaml）
    try:
        _write_to_db("oneforma", snapshots)
        logger.info("[probe] DB 写入完成")
    except Exception as e:
        logger.warning(f"[probe] DB 写入失败（非致命，yaml 仍会写入）: {e}")

    # 写 gen.yaml
    path = write_gen_yaml("oneforma", merged)
    logger.info(f"\n[probe] 已写入: {path}")
    logger.info(f"[probe] 手动覆盖 → config/scan_profiles/oneforma.yaml（运行时深合并）")
    logger.info(f"[probe] 完成！成功抓取 {sum(1 for s in snapshots if s.get('status') == 'passed')}/{len(snapshots)} 页")


if __name__ == "__main__":
    asyncio.run(main())
