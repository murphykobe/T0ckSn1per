"""Opt-in read-only check of the built extension. Never arms automatic booking."""
import asyncio
from tempfile import TemporaryDirectory
from pathlib import Path
from playwright.async_api import async_playwright, TimeoutError

async def main():
    dist = Path('dist').resolve()
    with TemporaryDirectory() as profile:
        async with async_playwright() as p:
            ctx = await p.chromium.launch_persistent_context(profile, channel='chromium', headless=False,
                args=[f'--disable-extensions-except={dist}',f'--load-extension={dist}'])
            worker = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
            page = ctx.pages[0]
            await page.add_init_script("""document.addEventListener('click', e=>{
              if(!e.target.closest('button[data-testid=consumer-calendar-day]')) {
                e.preventDefault(); e.stopImmediatePropagation()
              }
            },true)""")
            for slug,day,time in [('canlis','05','20:00'),('surrell','06','18:45')]:
                await worker.evaluate("""async ([slug,day,time])=>{
                  const [tab]=await chrome.tabs.query({active:true,currentWindow:true})
                  await chrome.storage.session.set({run:{id:crypto.randomUUID(),tab:tab.id,slug,size:3,
                    phase:'OBSERVING',start:'2027-01-'+day,end:'2027-01-'+day,time,auto:false,
                    release:Date.now(),changed:Date.now(),later:true}})
                }""",[slug,day,time])
                response=await page.goto(f'https://www.exploretock.com/{slug}/search?size=3&date=2027-01-15&time=17%3A30',wait_until='domcontentloaded')
                print(slug, response.status)
                if response.status != 200: break
                try:
                    await page.get_by_text('Review and book manually',exact=False).wait_for(timeout=12000)
                except TimeoutError:
                    print('No match',await page.title(),await page.locator('[data-testid=search-result-time]').all_inner_texts())
                print(await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run.phase"),page.url)
            await ctx.close()
if __name__=='__main__':
    asyncio.run(main())
