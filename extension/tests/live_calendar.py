"""Read-only Taneda search inspection. Never selects a day or clicks Book."""
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome", headless=False)
        page = await b.new_page()
        response = await page.goto("https://www.exploretock.com/taneda/search?date=2027-01-31&size=3&time=17%3A30", wait_until="domcontentloaded")
        print(response.status, await page.title())
        await page.locator('button[aria-label^="2027-01-31"]:not(.is-out-of-month)').first.wait_for()
        print(await page.evaluate("""() => {
          const all = s => [...document.querySelectorAll(s)].filter(x=>x.getClientRects().length)
          const dates=all('button[data-testid="consumer-calendar-day"]:not(.is-out-of-month)[aria-label^="2027-01-"]')
          return {dates:dates.length, selected:dates.filter(x=>x.classList.contains('is-selected')).map(x=>x.ariaLabel),
          enabled:dates.filter(x=>x.matches('[aria-disabled=false]:enabled')).map(x=>x.ariaLabel),
          guests:all('[data-testid=guest-selector-text]').map(x=>x.innerText),
          cards:all('[data-testid=search-result]').length, buttons:all('[data-testid=booking-card-button]').map(x=>x.innerText)}
        }"""))
        await b.close()

if __name__ == "__main__":
    asyncio.run(main())
