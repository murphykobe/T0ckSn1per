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
    requests = 0
    simulate_hold = False
    async def intercept(route):
        nonlocal requests
        if route.request.resource_type != 'document':
            return await route.abort()
        requests += 1
        html = fixture(mode)
        if simulate_hold:
            html = html.replace('Number(localStorage.clicks||0)+1',
                'Number(localStorage.clicks||0)+1;localStorage.booked=location.search;'
                'document.querySelector(&quot;aside&quot;).hidden=false')
            html += '<aside data-testid="holding-time" hidden>09:59</aside>'
        if mode=='rejected' and requests<=2:
            html=html.replace('Number(localStorage.clicks||0)+1', '''Number(localStorage.clicks||0)+1;document.querySelector(&quot;aside&quot;).hidden=false''') + '<aside role="alert" hidden>This slot is no longer available.</aside>'
        if mode=='empty' and requests<=2:
            html=html.replace('aria-disabled="false"', 'aria-disabled="true"')
        if mode=='revisit' and requests<=2:
            html=html.replace('5:30 PM','6:30 PM').replace('aria-disabled="false" aria-label="2027-01-29"', 'aria-disabled="true" aria-label="2027-01-29"')
        await route.fulfill(status=429 if mode=='limited' else 200,content_type='text/html',body=html)
    await ctx.route('**/*',intercept)
    async def v2():
        await worker.evaluate('chrome.storage.session.clear()')
        await page.goto(URL)
        task=Task(url='taneda',size='3',selectors=[Selector(dates=DAYS,exact_times=['5:30 PM'])])
        w=DayWorker(task,task.targets[0],page,asyncio.Event(),dry_run=not simulate_hold)
        w.calendar_targets=task.targets
        start=time.perf_counter()
        hit = await w._poll()
        if simulate_hold and mode in ('fallback', 'empty'):
            assert not hit and not w.found_event.is_set()
            assert await page.evaluate('Number(localStorage.clicks||0)') == 0
            hit = await w._poll()
        assert hit and w.target.date == DAYS[2 if mode=='fallback' else 1]
        assert w.matched_time == '5:30 PM'
        return round((time.perf_counter()-start)*1000)
    async def v3(expected='MATCHED',auto=False):
        await worker.evaluate("""async ([tab,auto])=>chrome.storage.session.set({run:{
          id:crypto.randomUUID(),tab,auto,phase:'ARMED',slug:'taneda',size:3,
          start:'2027-01-06',end:'2027-01-31',time:'17:30',later:true,
          release:Date.now()+300,changed:Date.now()}})""",[tab,auto])
        await page.goto(URL)
        await page.get_by_text({'HELD':'Hold timer detected','MATCHED':'Review and book manually','REVIEW':'Automation paused'}[expected],exact=False).wait_for(timeout=16000)
        r=await worker.evaluate("async()=> (await chrome.storage.session.get('run')).run")
        assert r['phase']==expected, r
        if expected in ('MATCHED','HELD'):
            assert r['day']==DAYS[2 if mode in ['fallback','rejected'] else 1],r
        assert await page.evaluate('Number(localStorage.clicks||0)')==int(simulate_hold or mode in ['uncertain','rejected'])
        return r['changed']-r['release']
    samples={'v2':[],'v3':[]}
    for i in range(12):
        for f in ([v2,v3] if i%2==0 else [v3,v2]):
            samples[f.__name__].append(await f())
    for name,numbers in samples.items():
        print(name,numbers,'median',statistics.median(numbers),'ms')
    for mode in ['empty','revisit','rejected','limited','delayed','fallback','wrong party','ambiguous','uncertain']:
        requests = 0
        await page.evaluate("localStorage.clear()")
        await v3('MATCHED' if mode in ['delayed','fallback','empty','revisit','rejected'] else 'REVIEW',mode in ['wrong party','ambiguous','uncertain','rejected'])
        if mode in ['empty','revisit']:
            assert requests == 3,requests
        if mode=='limited':
            assert requests==1
        print('PASS',mode)

    # Exercise both real Book paths against intercepted documents only.
    simulate_hold = True
    for mode in ('normal', 'delayed', 'fallback', 'empty'):
        day = DAYS[2 if mode == 'fallback' else 1]
        for runner in (v2, v3):
            requests = 0
            await page.evaluate("localStorage.clear()")
            if runner is v2:
                await v2()
            else:
                await v3('HELD', True)
            booked = await page.evaluate('[localStorage.clicks, localStorage.booked]')
            assert booked == ['1', f'?date={day}&size=3'], (mode, runner.__name__, booked)
            assert await page.get_by_test_id('holding-time').is_visible()
        print('PASS V2 + V3 simulated hold', mode, day)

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
