import { scheduleDefaults } from './defaults.js'
import { validate, parseOthers, type Plan, type Run } from './core.js'
const form = document.querySelector('form')!
const note = document.querySelector('#note')!
const submit = document.querySelector('button')!
const fieldset = document.querySelector('fieldset')!
const field = (key:string) => form.elements.namedItem(key) as HTMLInputElement
const [tab] = await chrome.tabs.query({active:true,currentWindow:true})
const slug:string = tab.id ? await chrome.tabs.sendMessage(tab.id,{op:'venue'}).catch(()=> '') : ''
const {run}:{run?:Run} = await chrome.runtime.sendMessage({op:'get'})
const active = run && run.phase !== 'STOPPED' ? run : undefined
const plan = active ?? (await chrome.storage.local.get(slug))[slug] as Plan | undefined
document.querySelector('#zone')!.textContent = Intl.DateTimeFormat().resolvedOptions().timeZone
if (slug || active) {
  document.querySelector('#name')!.textContent = (active?.slug ?? slug).replaceAll('-',' ')
  fieldset.disabled = !!active
  submit.disabled = false
  const defaults = scheduleDefaults(Date.now(),plan,!!active)
  for (const k of ['start','end','release'] as const) field(k).value = defaults[k]
  field('start').onchange = () => {
    const start = field('start').value
    const end = field('end').value
    if (start && (end < start || end.slice(0,7) !== start.slice(0,7))) field('end').value = start
  }
  if (plan) {
    for (const k of ['size','time'] as const) field(k).value = String(plan[k])
    field('others').value = plan.others?.join(', ') ?? ''
    field('experience').value = plan.experience ?? ''
    field('order').value = plan.later ? 'later':'earlier'
    field('mode').value = plan.immediate ? 'now' : 'launch'
    field('minutes').value = String(plan.minutes ?? 15)
    field('auto').checked = !!active?.auto
  }
  note.textContent = 'Missed dates refresh after 5–30s. Keep this tab visible. Payment stays manual.'
}
function syncMode() {
  const now = field('mode').value === 'now'
  field('release').disabled = now
  document.querySelector<HTMLElement>('#schedule')!.hidden = now
  if (!active) submit.textContent = now ? 'Start restock watch' : 'Arm this tab'
}
field('mode').onchange = syncMode
syncMode()
function render(run:Run) {
  const download = document.querySelector<HTMLAnchorElement>('#export')!
  download.hidden = !run.events?.length
  if (run.events?.length) {
    const data = {runner:'v3',slug:run.slug,size:run.size,release:run.release,events:run.events}
    download.href = 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(data))
    download.download = 'tock-v3-' + run.release + '.json'
  }
  if (run.history?.length) {
    document.querySelector('details')!.hidden = false
    document.querySelector('ol')!.replaceChildren(...run.history.slice().reverse().map(entry=>{
      const item = document.createElement('li')
      item.textContent = [new Date(entry.at).toLocaleTimeString(),entry.phase,entry.detail].join(' ')
      return item
    }))
  }
  if (run.phase === 'STOPPED') return
  document.querySelector('#state')!.textContent = run.phase
  field('auto').checked = run.auto
  submit.textContent = 'Stop assistant'
  const refresh = run.refreshAt ? 'Next check ' + new Date(run.refreshAt).toLocaleTimeString() : ''
  note.textContent = [run.reason,run.day,run.matchedTime,refresh,'Refreshes ' + (run.cycles ?? 0)].filter(Boolean).join(' · ')
}
if (run) render(run)
chrome.storage.onChanged.addListener((changes,area) => {
  if (submit.disabled || area !== 'session' || !changes.run) return
  const updated = changes.run.newValue as Run
  if (updated?.id !== active?.id || updated?.phase === 'STOPPED') location.reload()
  else if (updated) render(updated)
})
form.onsubmit = async event => {
  event.preventDefault()
  submit.disabled = true
  try {
    const p: Plan = {slug,size:+field('size').value,start:field('start').value,end:field('end').value,
      others:parseOthers(field('time').value,field('others').value),experience:field('experience').value.trim(),
      time:field('time').value,later:field('order').value==='later',auto:field('auto').checked,
      immediate:field('mode').value==='now',minutes:+field('minutes').value,
      release:field('mode').value==='now' ? Date.now() : new Date(field('release').value).getTime()}
    if (!active) validate(p)
    const reply = await chrome.runtime.sendMessage(active ? {op:'stop',id:active.id} : {op:'arm',tab:tab.id,plan:p})
    if (reply.error) throw Error(reply.error)
    window.close()
  } catch(error) {
    note.textContent = String(error)
    submit.disabled = false
  }
}
