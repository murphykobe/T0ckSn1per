"""Paired offline release replay. No Tock traffic or existing user profiles."""
import argparse
import asyncio
import json
import math
from pathlib import Path
import random
import re
import statistics
import sys
import time
from tempfile import TemporaryDirectory

from playwright.async_api import async_playwright, TimeoutError

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
from models import Task, Selector
from sniper import DayWorker

HTML = (ROOT / "release.html").read_text()
FRAMES = {name: json.loads((ROOT / "fixtures" / f"{name}.json").read_text())[-1]
          for name in ("taneda", "canlis", "surrell")}


STRESS = {"release":200, "lost":200, "disabled":150, "vanish":100, "delayed":100,
          "restock":100, "twice":50, "uncertain":50, "date":17, "party":17, "time":16}


def scenario(i, rng, mode=None):
    mode = mode or {0: "restock", 1: "disabled", 2: "lost"}.get(i % 50, "release")
    venue = rng.choice(["canlis", "surrell"]) if mode == "release" else "taneda"
    frame = FRAMES[venue]
    if venue == "taneda":
        # Inject two hypothetical openings into the captured empty month.
        dates = ["2027-01-31", "2027-01-30"]
        days = [dict(d, suffix=False, disabled=False, aria="false") if d["date"] in dates
                else d for d in frame["days"]]
        frame = dict(frame, days=days, cards=[dict(FRAMES["canlis"]["cards"][0], time="5:30 PM")])
    else:
        dates = sorted([d["date"] for d in frame["days"]
                        if not d["suffix"] and not d["disabled"] and d["aria"]=="false"],
                       reverse=rng.choice([True, False]))
    assert len(dates) >= 2 and frame["guests"] == 3 and frame["cards"]
    return dict(mode=mode, venue=venue, dates=dates, frame=frame,
                calendarMs=rng.randint(300, 800) if mode=="delayed" else rng.randint(5, 90),
                cardMs=rng.randint(350, 1100) if mode=="delayed" else rng.randint(5, 160), holdMs=rng.randint(5, 90))


async def simulate(ctx, cases, rows):
    sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
    page = ctx.pages[0]
    tab = await sw.evaluate("async()=> (await chrome.tabs.query({active:true}))[0].id")

    async def intercept(route):
        nonlocal poll
        if route.request.resource_type != "document":
            return await route.abort()
        payload = json.dumps(dict(case, poll=poll)).replace("<", r"\u003c")
        poll += 1
        await route.fulfill(content_type="text/html", body=HTML.replace("__SCENARIO__", payload))

    await ctx.route("**/*", intercept)
    for i, case in cases:
        dates, mode, slug = case["dates"], case["mode"], case["venue"]
        label = case["frame"]["cards"][-1]["time"]
        clock = time.strftime("%H:%M", time.strptime(label, "%I:%M %p"))
        url = f"https://www.exploretock.com/{slug}/search?size=3&date={dates[0]}&time={clock}"
        for runner in (("v2", "v3") if i % 2 else ("v3", "v2")):
            poll = 0
            await sw.evaluate("chrome.storage.session.clear()")
            await page.goto(url)
            await page.evaluate("localStorage.clear()")
            if runner == "v2":
                task = Task(url=slug, size="3", selectors=[Selector(dates=dates, exact_times=[label])])
                w = DayWorker(task, task.targets[0], page, asyncio.Event())
                w.calendar_targets = task.targets
                start = time.time_ns() // 1_000_000
                w._record("RELEASE_TRIGGERED")
                if not await w._poll():
                    w._record("RESTOCK")
                    await w._poll()
                events = list(w.trace)
                outcome = events[-1]["event"]
            else:
                plan = dict(slug=slug, tab=tab, auto=True, phase="ARMED", size=3,
                            start=min(dates), end=max(dates), time=clock, later=dates[0]>dates[1])
                await sw.evaluate("""async p=>chrome.storage.session.set({run:{
                  ...p,id:crypto.randomUUID(),changed:Date.now(),release:Date.now()+150}})""", plan)
                poll = 0
                await page.reload()
                try:
                    await page.get_by_role("status").filter(
                        has_text=re.compile("Hold timer detected|Automation paused|Review and book manually|Restock · Check")
                    ).wait_for(timeout=18000)
                    if mode == "restock":
                        await page.get_by_text("Hold timer detected",exact=False).wait_for(timeout=15000)
                except TimeoutError:
                    print("Timeout",i,mode,flush=True)
                run = await sw.evaluate("async()=> (await chrome.storage.session.get('run')).run")
                start, events = run["release"], run["events"]
                outcome = events[-1]["event"]
            clicks = await page.evaluate("JSON.parse(localStorage.clicks||'[]')")
            expected = dates[1] if mode in ("disabled","lost","vanish") else dates[0]
            expected_clicks = [[expected, label, 3]]
            if mode == "lost":
                expected_clicks = [[dates[0], label, 3]] + expected_clicks
            names = [e["event"] for e in events]
            holds = await page.evaluate("Number(localStorage.holds||0)")
            if mode in ("date", "party", "time"):
                correct = not clicks and not holds
            elif mode == "uncertain":
                correct = clicks == [[dates[0],label,3]] and not holds and outcome in ("REVIEW","UNCONFIRMED")
            elif mode == "twice":
                correct = clicks == [[d,label,3] for d in dates] and not holds
                if runner=="v3":
                    correct &= names.count("REJECTED")==2 and not run["auto"]
            else:
                correct = (clicks == expected_clicks and events[-1].get("day") == expected
                           and outcome == "HOLD_CONFIRMED" and holds==1
                           and (mode != "lost" or runner != "v3" or "REJECTED" in names)
                           and await page.locator("aside").is_visible())
            correct &= names.count("BOOK_CLICKED")==len(clicks)
            row = dict(trial=i, runner=runner, correct=correct, clicks=clicks, holds=holds,
                       duplicate=len(clicks)!=len(set(map(tuple, clicks))), outcome=outcome,
                       ms=events[-1]["at"]-start, events=events,
                       **{k:v for k,v in case.items() if k not in ("frame","dates")})
            rows.append(row)
            if len(rows)%50==0:
                print("Completed",len(rows),"executions",flush=True)
            if not correct:
                print("FAIL",i,runner,mode,clicks,outcome,flush=True)


async def main(args):
    rng = random.Random(args.seed)
    if args.stress:
        modes = [m for m,count in STRESS.items() for _ in range(count)]
        rng.shuffle(modes)
        args.pairs = len(modes)
        cases = [(i, scenario(i, rng, mode)) for i,mode in enumerate(modes)]
    else:
        cases = [(i, scenario(i, rng)) for i in range(args.pairs)]
    rows = []
    dist = ROOT.parent / "dist"
    async with async_playwright() as pw:
        async def lane(offset):
            with TemporaryDirectory() as profile:
                ctx = await pw.chromium.launch_persistent_context(
                    profile, channel="chromium", headless=True, service_workers="allow",
                    args=[f"--disable-extensions-except={dist}",f"--load-extension={dist}"])
                try:
                    await simulate(ctx, cases[offset::args.jobs], rows)
                finally:
                    await ctx.close()
        await asyncio.gather(*(lane(j) for j in range(args.jobs)))
    args.output.write_text(json.dumps(dict(seed=args.seed, rows=rows),indent=2))
    for runner in ("v2","v3"):
        for mode in STRESS:
            group = [r for r in rows if r["runner"]==runner and r["mode"]==mode]
            if not group:
                continue
            times = sorted(r["ms"] for r in group if r["outcome"]=="HOLD_CONFIRMED")
            print(runner, mode, len(group), "correct", sum(r["correct"] for r in group),
                  "duplicates",sum(r["duplicate"] for r in group),"holds",len(times),
                  "median/p95 ms", (statistics.median(times), times[math.ceil(.95*len(times))-1]) if times else "-")
    if args.stress:
        from stress_summary import summarize
        print(summarize(rows))
    assert len(rows)==2*args.pairs and all(r["correct"] for r in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stress",action="store_true")
    parser.add_argument("--pairs",type=int,default=100)
    parser.add_argument("--jobs",type=int,default=2)
    parser.add_argument("--seed",type=int,default=32)
    parser.add_argument("--output",type=Path,default=Path("parity-report.json"))
    asyncio.run(main(parser.parse_args()))
