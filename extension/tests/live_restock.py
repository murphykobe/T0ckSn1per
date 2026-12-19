"""Opt-in manual-mode Taneda check. Close the temporary browser after one restock."""
import asyncio
from tempfile import TemporaryDirectory
from pathlib import Path
from playwright.async_api import async_playwright, expect

async def main():
    dist = Path('dist').resolve()
    with TemporaryDirectory() as profile:
        async with async_playwright() as pw:
            ctx = await pw.chromium.launch_persistent_context(
                profile, channel='chromium', headless=False,
                args=[f'--disable-extensions-except={dist}',f'--load-extension={dist}'])
            worker = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
            popup = ctx.pages[0]
            page = await ctx.new_page()
            await page.add_init_script("""document.addEventListener('click', e=>{
              if(!e.target.closest('button[data-testid=consumer-calendar-day]')) {
                e.preventDefault(); e.stopImmediatePropagation()
              }
            },true)""")
            page.on('framenavigated',lambda frame: print('navigation', frame.url.split('#')[0]) if frame == page.main_frame else None)
            response = await page.goto('https://www.exploretock.com/taneda/',wait_until='domcontentloaded')
            assert response.status == 200, response.status
            await page.locator('[data-testid="business-experience-list"]').first.wait_for(timeout=12000)
            await popup.goto(worker.url.replace('background.js','popup.html'))
            await expect(popup.locator('button')).to_be_enabled(timeout=4000)
            await popup.fill('[name=start]', '2027-01-06')
            await popup.fill('[name=end]', '2027-01-31')
            await popup.select_option('[name=mode]','now')
            await expect(popup.locator('[name=auto]')).not_to_be_checked()
            await popup.get_by_text('Start restock watch').click()
            for _ in range(100):
                await asyncio.sleep(.25)
                r = await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run")
                if not r: continue
                if r['phase'] in ('REVIEW','MATCHED') or (r['cycles'] and r['phase']=='RESTOCK'):
                    print(r['history'])
                    assert r['phase'] != 'REVIEW',r['reason']
                    break
            else:
                raise RuntimeError('No completed cycle')
            await ctx.close()
if __name__=='__main__':
    asyncio.run(main())
