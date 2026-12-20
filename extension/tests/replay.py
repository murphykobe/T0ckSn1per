"""Run from extension/ after npm run build. All HTTP traffic is intercepted."""
import asyncio
import json
from urllib.parse import unquote
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.async_api import async_playwright, expect

HTML = """
<div id="days">
<button data-testid="consumer-calendar-day" aria-label="2027-01-06" aria-disabled="false">6</button>
<button data-testid="consumer-calendar-day" aria-label="2027-01-30" aria-disabled="false"
 onclick="history.replaceState(null,'','?size=3&date=2027-01-30');this.className='is-selected';document.querySelector('section').hidden=false">30</button>
</div>
<section hidden data-testid="search-result">
<span data-testid="search-result-time">5:30 PM</span>
<button data-testid="booking-card-button" onclick="localStorage.clicks=Number(localStorage.clicks||0)+1;document.querySelector('aside').hidden=false">Book</button>
</section><aside hidden data-testid="holding-time">09:59</aside>
"""

async def main():
    dist = Path("dist").resolve()
    with TemporaryDirectory() as profile:
        async with async_playwright() as pw:
            ctx = await pw.chromium.launch_persistent_context(
                profile, channel="chromium", headless=True,
                args=[f"--disable-extensions-except={dist}", f"--load-extension={dist}"])
            await ctx.route("https://**/*", lambda route: route.fulfill(content_type="text/html", body=HTML))
            worker = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
            popup = ctx.pages[0]
            page = await ctx.new_page()
            await page.goto("https://www.exploretock.com/taneda/")
            url = worker.url.replace("background.js", "popup.html")
            for auto in [False, True]:
                await popup.goto(url)
                await expect(popup.locator("button")).to_be_enabled(timeout=3000)
                if not auto:
                    today = await popup.evaluate("new Date().toLocaleDateString('sv-SE')")
                    for key in ("start", "end"):
                        await expect(popup.locator(f"[name={key}]")).to_have_value(today)
                    assert await popup.evaluate("new Date(document.querySelector('[name=release]').value) > new Date()")
                    await popup.fill("[name=start]", "2034-12-31")
                    await expect(popup.locator("[name=end]")).to_have_value("2034-12-31")
                await popup.fill("[name=start]", "2027-01-06")
                await popup.fill("[name=end]", "2027-01-31")
                await popup.fill("[name=release]", "2035-01-01T12:00")
                await popup.set_checked("[name=auto]", auto)
                if not auto:
                    await popup.locator("body").screenshot(path="dist-preview.png")
                await popup.click("button")
                await page.wait_for_url("**/search**", timeout=4000)
                await page.get_by_role("status").wait_for(timeout=4000)
                # Move the deadline forward for the test, then simulate a user reload.
                await worker.evaluate("""async () => {
                  const {run}=await chrome.storage.session.get('run')
                  await chrome.storage.session.set({run:{...run,release:Date.now()+700}})
                }""")
                await page.reload()
                await page.get_by_text("Hold timer detected" if auto else "Review and book manually",exact=False).wait_for(timeout=5000)
                await page.reload()
                await page.get_by_role("status").wait_for(timeout=4000)
                assert await page.evaluate("Number(localStorage.clicks||0)") == int(auto)
                popup = await ctx.new_page()
                await popup.goto(url)
                href = await popup.locator('#export').get_attribute('href',timeout=3000)
                trace = json.loads(unquote(href.split(',',1)[1]))
                assert set(trace) == {'runner','slug','size','release','events'}
                names = [event['event'] for event in trace['events']]
                assert 'CALENDAR_READY' in names and 'SLOT_MATCHED' in names
                assert names.count('BOOK_CLICKED') == int(auto)
                assert names[-1] == ('HOLD_CONFIRMED' if auto else 'SLOT_MATCHED')
                await popup.get_by_text('Stop assistant').click(timeout=3000)
                await page.get_by_role("status").wait_for(state="detached",timeout=3000)
                print("PASS", "one click" if auto else "manual")
                popup = await ctx.new_page()
                await page.bring_to_front()
            await popup.goto(url)
            await popup.select_option('[name=mode]', 'now')
            await popup.select_option('[name=minutes]', '30')
            await expect(popup.locator('[name=release]')).to_be_hidden()
            await expect(popup.locator('[name=auto]')).not_to_be_checked()
            await popup.get_by_text('Start restock watch').click()
            await page.get_by_text('Review and book manually',exact=False).wait_for(timeout=5000)
            run = await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run")
            assert run['immediate'] and run['minutes']==30 and run['phase']=='MATCHED'
            assert await page.evaluate('Number(localStorage.clicks||0)') == 1
            print("PASS immediate manual restock")
            # Sold-out search disappears in the same document between checks.
            await worker.evaluate("""async () => {
                const {run}=await chrome.storage.session.get('run')
                await chrome.storage.session.set({run:{...run,phase:'RESTOCK',day:null,
                  refreshAt:Date.now()+1800,cycles:0}})
            }""")
            await page.goto("https://www.exploretock.com/taneda/")
            await page.get_by_text('Reopen search in',exact=False).wait_for(timeout=1500)
            await page.get_by_text('Review and book manually',exact=False).wait_for(timeout=5000)
            run=await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run")
            assert run['cycles']==1 and run['phase']=='MATCHED'
            assert await page.evaluate('Number(localStorage.clicks||0)')==1
            print("PASS return to listing during restock")
            # Synthetic offerings deliberately put the lower priority card first.
            await worker.evaluate("chrome.storage.session.clear()")
            await page.evaluate("localStorage.clear()")
            html = HTML.replace("document.querySelector('section').hidden=false",
                                "document.querySelectorAll('section').forEach(x=>x.hidden=false)")
            first = html[html.index("<section"):html.index("<aside")]
            def card(name, time):
                return first.replace("5:30 PM",time).replace("<button ",f'<button aria-label="Book {name} at {time}" ').replace(
                    'onclick="localStorage.clicks',f'onclick="localStorage.chosen=\'{name} {time}\';localStorage.clicks')
            html = html.replace(first,card("Dining Room","6:00 PM")+card("Private Dining Room","5:30 PM")+card("Dining Room","7:30 PM"))
            await ctx.route("https://**/*",lambda route:route.fulfill(content_type="text/html",body=html))
            popup = await ctx.new_page()
            await page.bring_to_front()
            await popup.goto(url)
            await popup.fill("[name=others]", "7:30 PM, 18:00")
            await popup.fill("[name=experience]", "Dining Room")
            await popup.check("[name=auto]")
            await popup.get_by_text('Start restock watch').click()
            await page.get_by_text("Hold timer detected",exact=False).wait_for(timeout=6000)
            run=await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run")
            assert run['matchedTime']=='19:30'
            assert await page.evaluate("localStorage.chosen")=="Dining Room 7:30 PM"
            assert await page.evaluate("localStorage.clicks")=="1"
            print("PASS ordered times and exact experience")
            await ctx.close()

asyncio.run(main())
