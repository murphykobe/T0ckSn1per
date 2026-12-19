"""Offline release-to-match comparison and adversarial extension replays."""
import asyncio
from datetime import date
from pathlib import Path
import statistics
import sys
from tempfile import TemporaryDirectory
import time

from playwright.async_api import async_playwright
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from models import Task, Selector
from sniper import DayWorker

DAYS = [str(d) for i in range(31,5,-1) if (d:=date(2027,1,i)).weekday()>=2]
URL = 'https://www.exploretock.com/taneda/search?date=2027-01-31&size=3&time=17%3A30'
def fixture(mode):
    dates = ''.join(f'<button data-testid="consumer-calendar-day" aria-disabled="{str(d not in DAYS[1:3]).lower()}" aria-label="{d}" onclick="pick(this)">{d}</button>' for d in DAYS)
    return f'''<div class="ConsumerCalendar-month">{dates}</div>
    <div data-testid="guest-selector-text">{2 if mode=='wrong party' else 3} guests</div>
    <main></main>
    <script>
    const mode="{mode}"
    function pick(b){{
      document.querySelectorAll('button').forEach(x=>x.classList.remove('is-selected'))
      b.className='is-selected'
      history.replaceState(null,'','?date='+b.ariaLabel+'&size=3')
      const first=b.ariaLabel.endsWith('30')
      const text=mode==='fallback'&&first?'8:00 PM':'5:30 PM'
      const card='<section data-testid="search-result"><span data-testid="search-result-time">'+text+'</span><button data-testid="booking-card-button" onclick="localStorage.clicks=Number(localStorage.clicks||0)+1">Book</button></section>'
      setTimeout(()=>document.querySelector('main').innerHTML=mode==='ambiguous'?card+card:card,mode==='delayed'?400:0)
    }}
    </script>'''

async def run(ctx):
    worker = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
    page = ctx.pages[0]
    tab = await worker.evaluate('async () => (await chrome.tabs.query({active:true}))[0].id')
    mode = 'normal'
    await ctx.route('**/*',lambda route:route.fulfill(content_type='text/html',body=fixture(mode)))
    async def v2():
        await worker.evaluate('chrome.storage.session.clear()')
        await page.goto(URL)
        task=Task(url='taneda',size='3',selectors=[Selector(dates=DAYS,exact_times=['5:30 PM'])])
        w=DayWorker(task,task.targets[0],page,asyncio.Event(),dry_run=True)
        w.calendar_targets=task.targets
        start=time.perf_counter()
        assert await w._poll() and w.target.date==DAYS[1]
        return round((time.perf_counter()-start)*1000)
    async def v3(expected='MATCHED',auto=False):
        await worker.evaluate("""async ([tab,auto])=>chrome.storage.session.set({run:{
          id:crypto.randomUUID(),tab,auto,phase:'ARMED',slug:'taneda',size:3,
          start:'2027-01-06',end:'2027-01-31',time:'17:30',later:true,
          release:Date.now()+300,changed:Date.now()}})""",[tab,auto])
        await page.goto(URL)
        await page.get_by_text({'MATCHED':'Review and book manually','REVIEW':'Automation paused'}[expected],exact=False).wait_for(timeout=16000)
        r=await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run")
        assert r['phase']==expected, r
        if expected=='MATCHED':
            assert r['day']==DAYS[2 if mode=='fallback' else 1],r
        assert await page.evaluate('Number(localStorage.clicks||0)')==int(mode=='uncertain')
        return r['changed']-r['release']
    samples={'v2':[],'v3':[]}
    for i in range(12):
        for f in ([v2,v3] if i%2==0 else [v3,v2]):
            samples[f.__name__].append(await f())
    for name,numbers in samples.items():
        print(name,numbers,'median',statistics.median(numbers),'ms')
    for mode in ['delayed','fallback','wrong party','ambiguous','uncertain']:
        await v3('MATCHED' if mode in ['delayed','fallback'] else 'REVIEW',mode in ['wrong party','ambiguous','uncertain'])
        print('PASS',mode)

async def main():
    dist=Path('dist').resolve()
    with TemporaryDirectory() as profile:
        async with async_playwright() as p:
            ctx=await p.chromium.launch_persistent_context(profile,channel='chromium',headless=True,
                args=[f'--disable-extensions-except={dist}',f'--load-extension={dist}'])
            await run(ctx)
            await ctx.close()

if __name__=='__main__':
    asyncio.run(main())
