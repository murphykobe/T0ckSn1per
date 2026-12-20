import { preferences, experienceMatches, choose, clock, matches, searchContext, endTime, unavailableAlert, type Run, type Phase, type TraceEvent } from './core.js'

const visible = (el: HTMLElement) => el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible'
const days = () => Array.from(document.querySelectorAll<HTMLButtonElement>(
  'button[data-testid="consumer-calendar-day"]:not(.is-out-of-month)[aria-disabled="false"]:enabled'
)).filter(visible)
function correctParty(run: Run) {
  const guest = Array.from(document.querySelectorAll<HTMLElement>('[data-testid="guest-selector-text"]')).find(visible)
  return !guest || guest.innerText.match(/(\d+)\s+guests?\b/i)?.[1] === String(run.size)
}
const hasHold = () => Array.from(document.querySelectorAll<HTMLElement>('[data-testid="holding-time"]')).some(visible)
function button(r: Run) {
  if (!matches(r,new URL(location.href)) || !correctParty(r) || !r.day) return
  const selected = days().find(b => b.classList.contains('is-selected'))
  if (selected?.ariaLabel !== r.day) return
  const cards = Array.from(document.querySelectorAll<HTMLElement>('[data-testid="search-result"]')).filter(visible)
  let disabled = false
  for (const time of preferences(r)) {
    const candidates = cards.filter(c =>
      clock(c.querySelector<HTMLElement>('[data-testid="search-result-time"]')?.innerText ?? '') === time &&
      experienceMatches(r.experience,c.querySelector('button[data-testid="booking-card-button"]')?.ariaLabel ?? null,time))
    if (candidates.length > 1) return null
    const b = candidates[0]?.querySelector<HTMLButtonElement>('button[data-testid="booking-card-button"]')
    if (!b || !visible(b) || !/^book( now)?$/i.test(b.innerText.trim())) continue
    if (b.matches(':disabled') || b.getAttribute('aria-disabled') === 'true') disabled = true
    else return {element:b,time}
  }
  return disabled ? 'disabled' : undefined
}

async function start() {
  const response = await chrome.runtime.sendMessage({op:'get'})
  let run: Run = response.run
  if (!run || run.phase === 'STOPPED') return
  const strip = document.createElement('div')
  strip.style.cssText = 'position:fixed;bottom:14px;left:14px;z-index:2147483647;pointer-events:none;background:#103c33;color:#efffc6;padding:10px 16px;border-radius:8px;font:600 13px system-ui'
  strip.role = 'status'
  document.body.append(strip)
  const pending:TraceEvent[] = []
  let calendarSeen = false, checkoutSeen = false
  let busy = false, stopped = false
  let disabledAt = 0, disabledWake = 0
  const nextDay = (buttons:HTMLButtonElement[], skip?:string) =>
    choose(run,buttons.map(b => b.ariaLabel ?? '').filter(d =>
      d !== skip && !run.tried?.includes(d) && !run.rejected?.includes(d)))
  let beforeBook: Set<string> | undefined
  const alerts = () => Array.from(document.querySelectorAll<HTMLElement>('[role="alert"]')).filter(visible).map(a=>a.innerText.trim())
  let previousCards: HTMLElement[] = []
  const observer = new MutationObserver(() => void tick())
  let interval = 0, deadline = 0
  function pause() { observer.disconnect(); clearInterval(interval); clearTimeout(deadline); clearTimeout(disabledWake) }
  chrome.runtime.onMessage.addListener(m => {
    if (m.stop === run.id) { stopped = true; pause(); strip.remove() }
  })
  function show(text:string) {
    if (run.rejected?.length && !run.auto) text = 'Manual only · ' + text
    if (strip.textContent !== text) strip.textContent = text
  }
  async function step(phase:Phase, day?:string, reason?:string, matchedTime?:string) {
    const result = await chrome.runtime.sendMessage({op:'step',id:run.id,phase,day,reason,matchedTime,events:pending.splice(0)})
    if (result.error || stopped) throw Error('Run interrupted')
    run = result.run
    if (run.phase === 'REVIEW') {
      pause()
      show('Automation paused · ' + (run.reason ?? 'Check the page'))
      if (phase !== 'REVIEW') throw Error('Expired')
    }
  }
  async function tick() {
    if (busy || stopped) return
    busy = true
    try {
      const now = Date.now()
      const age = now - run.changed
      if (run.phase === 'PENDING') {
        if (!checkoutSeen && /\/checkout(?:\/|$)/.test(location.pathname)) {
          checkoutSeen = true
          pending.push({at:now,event:'CHECKOUT_REACHED',day:run.day})
        }
        const url = new URL(location.href)
        if (hasHold()) await step('HELD')
        else if (beforeBook && !checkoutSeen && searchContext(run,url) === 'search' &&
                 url.searchParams.get('date') === run.day && correctParty(run) &&
                 alerts().some(text => !beforeBook!.has(text) && unavailableAlert(text))) {
          beforeBook = undefined
          await step('REJECTED',undefined,'Slot unavailable on ' + run.day)
          queueMicrotask(() => void tick())
          return
        }
        else if (age > 12000) await step('REVIEW',undefined,'Unconfirmed Book attempt · Check cart')
        else { show('Checking for a hold…'); return }
      }
      if (['HELD','REVIEW','MATCHED'].includes(run.phase)) {
        pause()
        show(run.phase === 'HELD' ? 'Hold timer detected · Finish checkout' :
             run.phase === 'MATCHED' ? 'Match · ' + run.day + ' · ' + run.matchedTime + ' · Review and book manually' : 'Automation paused · ' + (run.reason ?? 'Check the page'))
        return
      }
      const review = (why:string) => step('REVIEW',undefined,why)
      if (now >= endTime(run)) return await review('Monitoring window ended')
      const context = searchContext(run,new URL(location.href))
      if (context === 'other') return await review('Left the restaurant search')
      if (context === 'wrong-size') return await review('Guest count changed in search URL')
      if (context === 'closed') return await review('Search closed during selection')
      const status = (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming)?.responseStatus
      if (status >= 400 || /just a moment|access denied|too many requests/i.test(document.title)) {
        return await review('Access or page error · Check Tock')
      }
      if (hasHold()) return await review('Existing cart · Check Tock')
      if (context === 'search' && !correctParty(run)) return await review('Guest count changed on page')
      if (run.phase === 'REJECTED') {
        await step('RESTOCK', undefined, run.auto ? 'Trying another date' : 'Two rejections · Manual only')
        queueMicrotask(() => void tick())
        return
      }
      if (run.phase === 'ARMED') {
        const left = Math.ceil((run.release-now)/1000)
        if (left <= 0) {
          pause()
          show('Refreshing availability…')
          await step('OBSERVING')
        } else {
          const ready = context === 'search' && document.querySelector('[data-testid="consumer-calendar-day"]')
          show((ready ? 'Calendar ready' : 'Check calendar') + ' · ' + Math.floor(left/60) + 'm ' + left%60 + 's')
        }
        return
      }
      if (run.phase === 'OBSERVING' || run.phase === 'RESTOCK') {
        const calendar = document.querySelector('[data-testid="consumer-calendar-day"]')
        const waiting = context === 'waiting'
        if (!waiting && !calendar) {
          show('Waiting for calendar…')
          if (age > 15000) await review('Calendar missing · Check Tock')
          return
        }
        const buttons = waiting ? [] : days()
        if (!waiting && (!calendarSeen || buttons.length && !pending.length)) {
          const at = Date.now()
          if (!calendarSeen) pending.push({at,event:'CALENDAR_READY'})
          calendarSeen = true
          const dates = buttons.map(b=>b.ariaLabel ?? '').filter(d=>/^\d{4}-\d{2}-\d{2}$/.test(d))
          const last = pending.at(-1)
          if (last?.event !== 'AVAILABLE_DATES' || last.dates?.join() !== dates.join())
            pending.push({at,event:'AVAILABLE_DATES',dates})
        }
        const day = nextDay(buttons)
        if (!day) {
          if (run.phase === 'OBSERVING') {
            await step('RESTOCK',undefined,waiting ? 'Search closed · Reopen at next check' : run.tried?.length ? 'Dates exhausted' : 'No eligible dates')
          }
          const left = Math.ceil(((run.refreshAt ?? now) - Date.now())/1000)
          show('Restock · Check ' + ((run.cycles ?? 0) + 1) +
               (waiting ? ' · Reopen search in ' : ' · Refresh in ') + Math.max(0,left) + 's')
          if (left <= 0) {
            pause()
            show('Refreshing availability…')
            await step('OBSERVING')
          }
          return
        }
        const target = buttons.find(b => b.ariaLabel === day)!
        disabledAt = 0
        clearTimeout(disabledWake)
        await step('SELECTING',day)
        if (!matches(run,new URL(location.href)) || !days().includes(target) || target.ariaLabel !== day) {
          await step('OBSERVING',undefined,'Date changed before selection')
          return
        }
        // Never attribute a still-visible result from the previous date to a new day.
        previousCards = target.classList.contains('is-selected') ? [] :
          Array.from(document.querySelectorAll<HTMLElement>('[data-testid="search-result"]')).filter(visible)
        target.click()
        pending.push({at:Date.now(),event:'DATE_SELECTED',day})
        queueMicrotask(() => void tick())
        return
      }
      if (run.phase === 'SELECTING') {
        show('Checking seating · ' + run.day)

        if (age > 4000 || !days().some(b => b.ariaLabel === run.day)) {
          // Exhausted dates are excluded only until the next fresh calendar.
          await step('OBSERVING', undefined, 'No unique seating on ' + run.day)
          queueMicrotask(() => void tick())
          return
        }
        if (previousCards.some(c => c.isConnected && visible(c))) return
        const book = button(run)
        if (book === 'disabled' && new URL(location.href).searchParams.get('date') === run.day) {
          // Give a transient loading button a short chance to enable.
          if (!disabledAt) {
            disabledAt = now
            disabledWake = window.setTimeout(tick, 150)
          } else if (now - disabledAt >= 150 && nextDay(days(),run.day)) {
            await step('OBSERVING',undefined,'Disabled Book on ' + run.day)
            queueMicrotask(() => void tick())
          }
          return
        }
        disabledAt = 0
        clearTimeout(disabledWake)
        if (book === 'disabled') return
        if (book === null) return await review('Multiple matching offerings · Choose manually')
        if (!book) return
        if (new URL(location.href).searchParams.get('date') !== run.day && run.auto) return
        await step('MATCHED',undefined,undefined,book.time)
        if (run.auto) {
          await step('PENDING')
          const current = button(run)
          if (new URL(location.href).searchParams.get('date') !== run.day || !current || current === 'disabled' ||
              current.element !== book.element || current.time !== book.time) return await review('Seating changed before Book')
          if (hasHold()) return await review('Existing cart · Check Tock')
          if (stopped || Date.now() >= endTime(run)) return await review('Stopped before Book')
          beforeBook = new Set(alerts())
          book.element.click()
          void chrome.runtime.sendMessage({op:'trace',id:run.id,
            events:[{at:Date.now(),event:'BOOK_CLICKED',day:run.day,time:book.time}]}).catch(()=>{})
        }
        queueMicrotask(() => void tick())
      }
    } catch {
      pause()
      if (run.phase !== 'REVIEW') show('Run interrupted · Check extension')
    } finally { busy = false }
  }
  observer.observe(document.body,{childList:true,subtree:true,attributes:true,characterData:true})
  // Recheck wall time once per second, with a separate wakeup at release.
  if (run.phase === 'ARMED' && run.release - Date.now() < 2 ** 31) {
    deadline = window.setTimeout(tick, Math.max(0, run.release - Date.now()))
  }
  interval = window.setInterval(tick, run.phase === 'ARMED' ? 1000 : 250)
  await tick()
}
chrome.runtime.onMessage.addListener((m, _sender, reply) => {
  if (m.op === "venue") reply(location.pathname.split("/")[1])
})
void start()
