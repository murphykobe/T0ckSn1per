"""Read-only selector checks for the two Seattle comparison venues. Never click Book."""
import asyncio
from playwright.async_api import async_playwright, TimeoutError

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel='chrome', headless=False)
        page = await browser.new_page()
        for slug in ('canlis','surrell'):
            url = f'https://www.exploretock.com/{slug}/search?date=2027-01-15&size=3&time=17%3A30'
            resp = await page.goto(url,wait_until='domcontentloaded')
            print(slug,resp.status,flush=True)
            if resp.status != 200: continue
            day = page.locator('button[data-testid="consumer-calendar-day"][aria-disabled="false"]:not(.is-out-of-month):enabled:visible')
            try:
                await day.first.wait_for(timeout=6000)
            except TimeoutError:
                print('no available dates')
                continue
            print('enabled',await day.count(), await day.first.get_attribute('aria-label'))
            await day.first.click(timeout=3000)
            try:
                await page.locator('[data-testid="search-result"]:visible').first.wait_for(timeout=4000)
            except TimeoutError:
                print('no result cards')
            print(page.url)
            print(await page.evaluate("""() => {
              const all=s=>[...document.querySelectorAll(s)].filter(x=>x.getClientRects().length)
              return {selected:all('button.is-selected').map(x=>x.ariaLabel),
                guests:all('[data-testid=guest-selector-text]').map(x=>x.innerText),
                cards:all('[data-testid=search-result]').slice(0,4).map(c=>({
                  text:c.innerText.slice(0,180),
                  time:c.querySelector('[data-testid=search-result-time]')?.innerText,
                  button:c.querySelector('button[data-testid=booking-card-button]')?.outerHTML.slice(0,500)})),
                ids:[...new Set(all('[data-testid]').map(x=>x.dataset.testid))].slice(-20)}
            }"""),flush=True)
        await browser.close()

if __name__ == '__main__':
    asyncio.run(main())
