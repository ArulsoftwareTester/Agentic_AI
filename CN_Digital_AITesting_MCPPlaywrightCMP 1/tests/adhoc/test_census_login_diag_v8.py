"""Diagnostic v8: simplified — just hook XHR and fill+submit, see what
axios actually sends and what response comes back.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))

from playwright.sync_api import sync_playwright


def test():
    login_url = "http://localhost:5173/login"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_context().new_page()

        page.goto(login_url, wait_until="networkidle", timeout=20000)
        page.wait_for_timeout(2000)

        # Hook XHR
        page.evaluate("""() => {
            window.__xhr = [];
            const O = XMLHttpRequest.prototype.open;
            const S = XMLHttpRequest.prototype.send;
            XMLHttpRequest.prototype.open = function(m, u) {
                this.__m = m; this.__u = u;
                return O.apply(this, arguments);
            };
            XMLHttpRequest.prototype.send = function(b) {
                const entry = { method: this.__m, url: this.__u, body: b ? String(b).substring(0,100) : null };
                window.__xhr.push({type:'send', ...entry});
                this.addEventListener('loadend', () => {
                    window.__xhr.push({type:'loadend', status: this.status, resp: this.responseText ? this.responseText.substring(0,300) : null});
                });
                this.addEventListener('error', () => window.__xhr.push({type:'error'}));
                this.addEventListener('abort', () => window.__xhr.push({type:'abort'}));
                return S.apply(this, arguments);
            };
        }""")

        # Fill
        u = page.locator("input[placeholder*=Account]").first
        u.click(); u.type("admin", delay=30); u.blur()
        page.wait_for_timeout(300)
        pw = page.locator("input[type=password]").first
        pw.click(); pw.type("123456", delay=30)
        page.wait_for_timeout(300)

        page.locator("button[type=submit]").first.click()
        time.sleep(8)

        print(f"URL: {page.url}")
        xhr = page.evaluate("window.__xhr")
        print(f"\nXHR entries: {len(xhr)}")
        for e in xhr:
            print(f"  {e}")

        ls = page.evaluate("JSON.stringify(Object.keys(localStorage))")
        print(f"\nlocalStorage keys: {ls}")
        token = page.evaluate("localStorage.getItem('ai-testing-user-token')")
        print(f"ai-testing-user-token: {token[:80] if token else None}")

        browser.close()


if __name__ == "__main__":
    test()
