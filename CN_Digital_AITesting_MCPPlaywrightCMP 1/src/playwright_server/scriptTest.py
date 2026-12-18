from playwright.async_api import async_playwright
import asyncio
import pyotp
from textwrap import dedent

async def login_to_site(username, password,key):
        print('login_to_site')
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=False)  # headless=False 表示显示浏览器窗口
                context = await browser.new_context()
                page = await context.new_page()
                # 准备执行环境
                loc = {
                    'page': page,
                    'browser': browser,
                    'context': context,
                    'playwright': p
                }

                print("打开网页")
                # 导航到登录页面
                await page.goto("https://ch-prestg-web.oneforma2.com/center/login", timeout=60000)
                print("等待加载")
                # 等待页面加载完成
                await page.wait_for_selector("input[class='el-input__inner'][placeholder='Email Address']", state="visible")
                print("加载完成")
                print("开始输入")
                # 填写用户名和密码
                await page.fill("input[class='el-input__inner'][type='text']", username)
                await page.fill("input[class='el-input__inner'][type='password']", password)
                print('输入完成')
                # 点击登录按钮
                # 注意：选择器可能需要根据实际页面调整
                await page.click("div.justify-between>button")

                # 等待登录后的页面加载（这里假设登录后会跳转到dashboard）
                await page.wait_for_selector("input[class='el-input__inner'][type='text'][placeholder='Six digit code']", state="visible", timeout=10000)
                
                # 创建 TOTP 对象
                secret_key = key
                current_otp = pyotp.TOTP(secret_key).now()
                print("当前 OTP:", current_otp)
                await page.fill("input[class='el-input__inner'][type='text'][placeholder='Six digit code']", current_otp)
                
                await  page.click("div.justify-end>button")
                print("登录成功！")
                await page.wait_for_selector("div.ofb-header__icon", state="visible")
                
                print("检查网页")
                scrept='''
import json
import asyncio
async def __exec__():
    try:
        await page.goto("https://ch-prestg-web.oneforma2.com/webapp/pm/dashboardPage")
        try:
            await page.wait_for_load_state("networkidle")
        except Exception:
            return json.dumps({"status": "failed", "error": "Page did not finish loading (networkidle timeout)"})
        dashboard_title = page.locator('div.page-title:text-is("Dashboard")')
        try:
            await dashboard_title.wait_for(state="visible", timeout=15000)
        except Exception:
            return json.dumps({"status": "failed", "error": "Dashboard title not visible on home page"})
        assert await dashboard_title.is_visible()
        text = await dashboard_title.text_content()
        if text is None or "Dashboard" not in text:
            return json.dumps({"status": "failed", "error": "Text content does not match, expecting:Dashboard, The actual: {}".format(text)})
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})
'''
                wrapped_code = dedent(f"""{scrept}""")


                print("执行脚本代码：")
                # 执行脚本
                exec(wrapped_code,loc)
                try:
                    result = await loc["__exec__"]()
                    print(f"检查结束, {result}")
                except AssertionError as e:
                    print(f"断言失败2：{e}")
                except Exception as e:
                    print(f"其他错误：{e}")
                
                
            
        except Exception as e:
            
            print(f"exec() 执行出错：{e}")

# 示例使用
if __name__ == "__main__":
    name="ai_test@centific.com"
    pwd="Aa@1234567"
    key="GYZTKODCGYZTGZJZMNQWEZRVMZRWIYZZGA3TCZTGG5QWEM3BHA3TAZJYGY3WEZLDHEZTONJXGNTDGNRRGQ4DQMBTGM3GIMRQGM3DAMA"
    result=asyncio.run(login_to_site(name,pwd,key))
    print(result)
