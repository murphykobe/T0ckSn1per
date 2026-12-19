import { transition, validate, search, type Run, type Plan, type Phase } from './core.js'

type Request = { op: 'get' | 'arm' | 'step' | 'stop', tab: number, plan: Plan, id: string, phase: Phase, day?: string, reason?: string }
async function handle(m: Request, tab?: number) {
  const r = (await chrome.storage.session.get('run')).run as Run | undefined
  if (m.op === 'get') return tab === undefined || tab === r?.tab ? r : null
  let run: Run
  if (m.op === 'arm' && tab === undefined) {
    if (r && r.phase !== 'STOPPED') throw Error('Stop the previous run first.')
    validate(m.plan)
    run = {...m.plan, id: crypto.randomUUID(), tab:m.tab, release:m.plan.immediate ? Date.now() : m.plan.release,
      phase:m.plan.immediate ? 'OBSERVING' : 'ARMED', changed:Date.now(),cycles:0}
    await chrome.storage.local.set({ [run.slug]: m.plan })
  } else {
    if (!r || r.id !== m.id || (tab !== undefined && tab !== r.tab)) throw Error('Stale run')
    run = transition(r, m.op === 'stop' ? 'STOPPED' : m.phase, m.day, m.reason)
  }
  await chrome.storage.session.set({run})
  await chrome.action.setBadgeText({text:run.phase === 'STOPPED' ? '' : run.phase.slice(0,4)})
  if (m.op === 'arm' || (m.op === 'step' && (r?.phase === 'ARMED' || r?.phase === 'RESTOCK') && run.phase === 'OBSERVING')) {
    await chrome.tabs.update(run.tab, {url:search(run)})
  }
  if (run.phase === 'STOPPED') await chrome.tabs.sendMessage(run.tab, {stop:run.id}).catch(()=>{})
  return run
}
// Serialize transitions so a second document cannot claim the same checkout.
let queue = Promise.resolve()
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  queue = queue.then(async () => {
    try { reply({run:await handle(message, sender.url === chrome.runtime.getURL('popup.html') ? undefined : sender.tab?.id)}) }
    catch (error) { reply({error:String(error)}) }
  })
  return true
})
