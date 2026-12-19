import { validate, type Plan, type Run } from './core.js'
const form = document.querySelector('form')!
const note = document.querySelector('#note')!
const submit = document.querySelector('button')!
const fieldset = document.querySelector('fieldset')!
const field = (key:string) => form.elements.namedItem(key) as HTMLInputElement
const local = (ms:number) => new Date(ms-new Date(ms).getTimezoneOffset()*60000).toISOString().slice(0,16)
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
  if (plan) {
    for (const k of ['size','start','end','time'] as const) field(k).value = String(plan[k])
    field('order').value = plan.later ? 'later':'earlier'
    field('auto').checked = !!active?.auto
    if (active || plan.release > Date.now()) field('release').value = local(plan.release)
  }
  note.textContent = 'One month per run. Arming opens search in this tab. Keep it visible. Payment is manual.'
}
if (active) {
  document.querySelector('#state')!.textContent = active.phase
  submit.textContent = 'Stop assistant'
  note.textContent = (active.day ? active.day + ' · ' : '') + 'Keep the original tab open. Stopping won’t cancel a hold.'
  chrome.storage.onChanged.addListener((changes,area) => {
    if (area === 'session' && changes.run) location.reload()
  })
}
form.onsubmit = async event => {
  event.preventDefault()
  submit.disabled = true
  try {
    const p: Plan = {slug,size:+field('size').value,start:field('start').value,end:field('end').value,
      time:field('time').value,later:field('order').value==='later',auto:field('auto').checked,
      release:new Date(field('release').value).getTime()}
    if (!active) validate(p)
    const reply = await chrome.runtime.sendMessage(active ? {op:'stop',id:active.id} : {op:'arm',tab:tab.id,plan:p})
    if (reply.error) throw Error(reply.error)
    window.close()
  } catch(error) {
    note.textContent = String(error)
    submit.disabled = false
  }
}
