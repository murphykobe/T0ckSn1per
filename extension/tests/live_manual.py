"""Opt-in read-only check of the built extension. Never arms automatic booking."""
import asyncio
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from models import Task, Selector
from sniper import DayWorker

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
            for slug,day,time,label in [('canlis','05','20:00','8:00 PM'),('surrell','06','18:45','6:45 PM'),
                                        ('taneda','31','17:30','5:30 PM')]:
                await worker.evaluate("chrome.storage.session.clear()")
                dates = ['2027-01-'+day] if slug != 'taneda' else [f'2027-01-{n:02d}' for n in range(31,5,-1)]
                task = Task(url=slug,size='3',selectors=[Selector(dates=dates,exact_times=[label])])
                v2 = DayWorker(task,task.targets[0],page,asyncio.Event(),dry_run=True)
                v2.calendar_targets = task.targets
                hit = await v2._poll()
                print(slug,'v2',hit,v2.target.date,v2.matched_time)
                if any(e["event"]=="ACCESS_ERROR" for e in v2.trace):
                    raise RuntimeError("Access error")

                await worker.evaluate("""async ([slug,day,time])=>{
                  const [tab]=await chrome.tabs.query({active:true,currentWindow:true})
                  await chrome.storage.session.set({run:{id:crypto.randomUUID(),tab:tab.id,slug,size:3,
                    phase:'OBSERVING',start:slug==='taneda'?'2027-01-06':'2027-01-'+day,end:'2027-01-'+day,time,auto:false,
                    release:Date.now(),changed:Date.now(),later:true}})
                }""",[slug,day,time])
                if slug=='surrell':
                    await worker.evaluate('''async()=>{
                      const {run}=await chrome.storage.session.get('run')
                      await chrome.storage.session.set({run:{...run,time:'17:30',others:['18:45','19:00'],
                        experience:'Surrell Full Tasting Menu Experience'}})
                    }''')
                response=await page.goto(f'https://www.exploretock.com/{slug}/search?size=3&date=2027-01-15&time=17%3A30',wait_until='domcontentloaded')
                print(slug, response.status)
                assert response.status == 200, response.status
                for _ in range(100):
                    await asyncio.sleep(.2)
                    run = await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run")
                    if run["phase"] in ("MATCHED","REVIEW") or (run["phase"]=="RESTOCK" and run.get("cycles")):
                        break
                print(slug,"v3",run["phase"],run.get("day"),run.get("cycles"),run.get("reason"))
                if hit:
                    assert run.get('matchedTime')==time
                assert not run['auto'] and all(e['event']!='BOOK_CLICKED' for e in run.get('events',[]))
                assert (hit and run['phase']=='MATCHED' and run["day"]==v2.target.date) or (
                    not hit and run['phase']=='RESTOCK' and run.get('cycles')), slug
            await ctx.close()
if __name__=='__main__':
    asyncio.run(main())
