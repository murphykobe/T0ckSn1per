"""Opt-in public search capture in a temporary profile. Only calendar buttons are clicked."""
import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright, TimeoutError

FIXTURES = Path(__file__).with_name("fixtures")
SNAPSHOT = r"""() => {
  const all=(s,p=document)=>[...p.querySelectorAll(s)].filter(e=>e.getClientRects().length)
  const days=all('button[data-testid=consumer-calendar-day]:not(.is-out-of-month)')
    .filter(b=>/^2027-01-\d\d/.test(b.ariaLabel))
  const state=b=>({disabled:b.disabled, aria:b.getAttribute('aria-disabled')==='true' ? 'true':
    b.getAttribute('aria-disabled')==='false' ? 'false':null})
  return {
    days:days.map(b=>({date:b.ariaLabel.slice(0,10),suffix:b.ariaLabel.length>10,selected:b.matches('.is-selected'),...state(b)})),
    guests:Number(all('[data-testid=guest-selector-text]')[0]?.innerText.match(/(\d+)\s+guests?/i)?.[1])||null,
    cards:all('[data-testid=search-result]').map(c=>{
      const b=all('button[data-testid=booking-card-button]',c)[0]
      const time=all('[data-testid=search-result-time]',c)[0]?.innerText.trim()
      return {time:/^\d{1,2}:\d\d [AP]M$/i.test(time)?time:null,
        button:b?{...state(b),label:/^book( now)?$/i.test(b.innerText.trim())?b.innerText.trim():null}:null}
    })
  }
}"""

async def main():
    FIXTURES.mkdir(exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", headless=False)
        page = await browser.new_page()
        await page.add_init_script("""document.addEventListener('click',e=>{
          if(!e.target.closest('button[data-testid=consumer-calendar-day]')){
            e.preventDefault();e.stopImmediatePropagation()
          }
        },true)""")
        for slug in ("taneda", "canlis", "surrell"):
            url = f"https://www.exploretock.com/{slug}/search?date=2027-01-15&size=3&time=17%3A30"
            response = await page.goto(url, wait_until="domcontentloaded")
            if response.status != 200:
                raise RuntimeError((slug, response.status))
            day = page.locator('button[data-testid=consumer-calendar-day]:not(.is-out-of-month)[aria-label^="2027-01-"]:visible')
            await day.first.wait_for(timeout=10000)
            frames = [await page.evaluate(SNAPSHOT)]
            enabled = day.and_(page.locator('[aria-disabled=false]:enabled'))
            try:
                await enabled.first.wait_for(timeout=2500)
                await enabled.first.click(timeout=3000)
                frames.append(await page.evaluate(SNAPSHOT))
                await page.locator('[data-testid=search-result]:visible').first.wait_for(timeout=5000)
            except TimeoutError:
                pass
            await page.wait_for_timeout(700)
            frames.append(await page.evaluate(SNAPSHOT))
            print(slug, [(len(f['days']),sum(d['aria']=='false' for d in f['days']),len(f['cards']),f['guests']) for f in frames])
            (FIXTURES / f"{slug}.json").write_text(json.dumps(frames, separators=(",",":"))+'\n')
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
