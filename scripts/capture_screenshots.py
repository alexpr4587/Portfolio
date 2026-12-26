import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

BASE_URL = "http://127.0.0.1:8001"
OUT_DIR = Path(__file__).resolve().parent.parent / "screenshots_ui"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SECTIONS = [
    ("overview", "#/overview"),
    ("portfolio", "#/portfolio"),
    ("analytics", "#/analytics"),
    ("risk", "#/risk"),
    ("research", "#/research"),
    ("construction", "#/construction"),
    ("journal", "#/journal"),
    ("quantlab", "#/quantlab"),
    ("data", "#/data"),
    ("settings", "#/settings"),
]


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            device_scale_factor=2,
        )
        page = await context.new_page()

        for name, route in SECTIONS:
            url = f"{BASE_URL}{route}"
            await page.goto(url, wait_until="networkidle")
            await page.wait_for_timeout(1500)
            await page.wait_for_selector("#content", state="visible", timeout=10000)
            await page.wait_for_timeout(500)
            out_path = OUT_DIR / f"{name}.png"
            await page.screenshot(path=str(out_path), full_page=True)
            print(f"Saved {out_path}")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
