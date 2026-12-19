import { choose, clock, matches, type Run, type Phase } from './core.js'

const visible = (el: HTMLElement) => el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible'
const days = () => Array.from(document.querySelectorAll<HTMLButtonElement>(
  'button[data-testid="consumer-calendar-day"]:not(.is-out-of-month)[aria-disabled="false"]:enabled'
)).filter(visible)
function correctParty(run: Run) {
  const guest = Array.from(document.querySelectorAll<HTMLElement>('[data-testid="guest-selector-text"]')).find(visible)
  return !guest || guest.innerText.match(/(\d+)\s+guests?\b/i)?.[1] === String(run.size)
}
function button(r: Run) {
  if (!matches(r,new URL(location.href)) || !correctParty(r) || !r.day) return
  const selected = days().find(b => b.classList.contains('is-selected'))
  if (selected?.ariaLabel !== r.day) return
  const cards = Array.from(document.querySelectorAll<HTMLElement>('[data-testid="search-result"]')).filter(visible)
  const candidates = cards.filter(c => clock(c.querySelector<HTMLElement>('[data-testid="search-result-time"]')?.innerText ?? '') === r.time)
  if (candidates.length !== 1) return
  const b = candidates[0].querySelector<HTMLButtonElement>('button[data-testid="booking-card-button"]:enabled')
  if (b && visible(b) && b.getAttribute('aria-disabled') !== 'true' && /^book( now)?$/i.test(b.innerText.trim())) return b
}

async function start() {
  const response = await chrome.runtime.sendMessage({op:'get'})
  let run: Run = response.run
  if (!run || run.phase === 'STOPPED') return
  const strip = document.createElement('div')
  strip.style.cssText = 'position:fixed;bottom:14px;left:14px;z-index:2147483647;pointer-events:none;background:#103c33;color:#efffc6;padding:10px 16px;border-radius:8px;font:600 13px system-ui'
  strip.role = 'status'
  document.body.append(strip)
  let busy = false, stopped = false
  let previousCards: HTMLElement[] = []
  const observer = new MutationObserver(() => void tick())
  let interval = 0, deadline = 0
  function pause() { observer.disconnect(); clearInterval(interval); clearTimeout(deadline) }
  chrome.runtime.onMessage.addListener(m => {
    if (m.stop === run.id) { stopped = true; pause(); strip.remove() }
  })
  function show(text:string) {
    if (strip.textContent !== text) strip.textContent = text
  }
  async function step(phase:Phase, day?:string) {
    const result = await chrome.runtime.sendMessage({op:'step',id:run.id,phase,day})
    if (result.error || stopped) throw Error('Run interrupted')
    run = result.run
  }
  async function tick() {
    if (busy || stopped) return
    busy = true
    try {
      const now = Date.now()
      const age = now - run.changed
      if (run.phase === 'PENDING') {
        const timer = document.querySelector<HTMLElement>('[data-testid="holding-time"]')
        if (timer && visible(timer)) await step('HELD')
        else if (age > 12000) await step('REVIEW')
        else { show('Checking for a hold…'); return }
      }
      if (['HELD','REVIEW','MATCHED'].includes(run.phase)) {
        pause()
        show(run.phase === 'HELD' ? 'Hold timer detected · Finish checkout' :
             run.phase === 'MATCHED' ? 'Match · ' + run.day + ' · Review and book manually' : 'Check this tab · Automation paused')
        return
      }
      if (!matches(run,new URL(location.href)) || now > run.release + 600000) {
        await step('REVIEW')
        return
      }
      if (run.phase === 'ARMED') {
        const left = Math.ceil((run.release-now)/1000)
        if (left <= 0) {
          pause()
          show('Refreshing availability…')
          await step('OBSERVING')
        } else {
          const ready = document.querySelector('[data-testid="consumer-calendar-day"]')
          show((ready ? 'Calendar ready' : 'Check calendar') + ' · ' + Math.floor(left/60) + 'm ' + left%60 + 's')
        }
        return
      }
      if (run.phase === 'OBSERVING') {
        if (!correctParty(run)) { await step('REVIEW'); return }
        show(run.tried?.length ? 'Checking alternatives · ' + run.tried.length + ' skipped' :
             'Watching calendar · Refresh manually for new inventory')
        const buttons = days()
        const day = choose(run,buttons.map(b => b.ariaLabel ?? '').filter(d => !run.tried?.includes(d)))
        if (!day) {
          if (run.tried?.length && age > 2000) await step('REVIEW')
          return
        }
        const target = buttons.find(b => b.ariaLabel === day)!
        await step('SELECTING',day)
        if (!matches(run,new URL(location.href)) || !days().includes(target) || target.ariaLabel !== day) {
          await step('REVIEW')
          return
        }
        // Never attribute a still-visible result from the previous date to a new day.
        previousCards = target.classList.contains('is-selected') ? [] :
          Array.from(document.querySelectorAll<HTMLElement>('[data-testid="search-result"]')).filter(visible)
        target.click()
        queueMicrotask(() => void tick())
        return
      }
      if (run.phase === 'SELECTING') {
        show('Checking seating · ' + run.day)
        if (!correctParty(run)) { await step('REVIEW'); return }
        if (age > 4000) {
          // No Book attempt yet. Only move on if another eligible day is enabled.
          const alternate = choose(run,days().map(b=>b.ariaLabel ?? '').filter(d=>d!==run.day && !run.tried?.includes(d)))
          await step(alternate ? 'OBSERVING' : 'REVIEW')
          queueMicrotask(() => void tick())
          return
        }
        if (previousCards.some(c => c.isConnected && visible(c))) return
        const book = button(run)
        if (!book) return
        if (new URL(location.href).searchParams.get('date') !== run.day && run.auto) return
        await step('MATCHED')
        if (run.auto) {
          await step('PENDING')
          if (new URL(location.href).searchParams.get('date') !== run.day || button(run) !== book) { await step('REVIEW'); return }
          book.click()
        }
        queueMicrotask(() => void tick())
      }
    } catch {
      pause()
      show('Run interrupted · Check extension')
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
