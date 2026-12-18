import asyncio
import json
import tkinter as tk
from playwright.async_api import async_playwright
import pyotp
import re
import uuid

def wait_for_user_login():
    """
    弹窗阻塞当前程序让用户人工登录
    """
    root = tk.Tk()
    root.title("Login confirmation")
    root.geometry("320x140")
    root.attributes("-topmost", True)
    label = tk.Label(root, text="Complete login in the browser.\n After completion, click the button below to continue", pady=15)
    label.pack()

    def on_confirm():
        root.destroy()

    btn = tk.Button(root, text="✅ I have completed the login process", command=on_confirm, width=40)
    btn.pack(pady=10)
    root.mainloop()

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)  
        page = await browser.new_page()

        #query#

        """
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto("http://playwright.dev")
        print(page.title())
        page.screenshot(path="example.png")
        browser.close()
        """
if __name__ == "__main__":
    asyncio.run(main())