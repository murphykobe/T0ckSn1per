import type { Plan } from './core.js'

function local(ms:number) {
  return new Date(ms - new Date(ms).getTimezoneOffset()*60000).toISOString().slice(0,16)
}

export function scheduleDefaults(now:number, plan?:Plan, active=false) {
  const today = local(now).slice(0,10)
  const start = plan && (active || plan.start >= today) ? plan.start : today
  const end = plan && plan.end >= start ? plan.end : start
  const nextHour = new Date(now)
  nextHour.setHours(nextHour.getHours()+1,0,0,0)
  const release = plan && (active || (!plan.immediate && plan.release > now))
    ? plan.release : nextHour.getTime()
  return {start, end, release:local(release)}
}
