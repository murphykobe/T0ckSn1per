export interface Plan {
  slug: string
  size: number
  start: string
  end: string
  time: string
  others?: string[]
  experience?: string
  release: number
  later: boolean
  auto: boolean
  immediate?: boolean
  minutes?: number
}
export type Phase = 'ARMED' | 'RESTOCK' | 'OBSERVING' | 'SELECTING' | 'MATCHED' | 'PENDING' | 'REJECTED' | 'HELD' | 'REVIEW' | 'STOPPED'
export interface TraceEvent {
  at: number
  event: string
  day?: string
  dates?: string[]
  time?: string
  reason?: string
}
export interface Run extends Plan {
  matchedTime?: string
  events?: TraceEvent[]
  id: string
  tab: number
  phase: Phase
  cycles?: number
  refreshAt?: number
  reason?: string
  history?: {at:number, phase:Phase, detail:string}[]
  tried?: string[]
  rejected?: string[]
  day?: string
  changed: number
}
const next: Record<Phase, Phase[]> = {
  ARMED: ['OBSERVING', 'REVIEW'],
  RESTOCK: ['OBSERVING','SELECTING','REVIEW'],
  OBSERVING: ['SELECTING', 'RESTOCK', 'REVIEW'],
  SELECTING: ['MATCHED', 'OBSERVING', 'REVIEW'],
  MATCHED: ['PENDING', 'REVIEW'],
  PENDING: ['HELD', 'REJECTED', 'REVIEW'],
  REJECTED: ['RESTOCK','REVIEW'],
  REVIEW: [], HELD: [], STOPPED: []
}
export const endTime = (r: Run) => r.release + (r.minutes ?? 10) * 60000
export const delayMs = (cycles = 0) => [5000,10000,20000,30000][Math.min(cycles,3)]

export function transition(r: Run, phase: Phase, day?: string, reason?:string, now = Date.now()): Run {
  if (phase !== 'STOPPED' && !next[r.phase].includes(phase)) throw Error('Run changed. Check the tab.')
  if (phase === 'PENDING' && (!r.auto || !r.day || r.rejected?.includes(r.day) || (r.rejected?.length ?? 0) >= 2))
    throw Error('Automatic attempt unavailable')
  if (phase === 'SELECTING' && (!day || !choose(r, [day]) || r.tried?.includes(day) || r.rejected?.includes(day))) throw Error('Invalid day')
  if (['OBSERVING','RESTOCK','SELECTING','MATCHED','PENDING'].includes(phase) && now >= endTime(r)) {
    phase = 'REVIEW'
    reason = 'Monitoring window ended'
  }
  const result: Run = { ...r, phase, changed: now, reason, refreshAt:undefined }
  if (phase === 'REJECTED') {
    if (!r.day || !r.auto || r.rejected?.includes(r.day)) throw Error('Unexpected rejection')
    result.rejected = [...(r.rejected ?? []), r.day]
    result.auto = result.rejected.length < 2
    result.day = undefined
  }
  if (phase === 'SELECTING') { result.day = day; result.matchedTime = undefined }
  if (phase === 'OBSERVING' && r.phase === 'SELECTING' && r.day) {
    result.day = undefined
    result.tried = [...(r.tried ?? []),r.day]
  }
  if (phase === 'RESTOCK') result.refreshAt = now + delayMs(r.cycles)
  if (phase === 'OBSERVING' && r.phase === 'RESTOCK') {
    if (!r.refreshAt || now < r.refreshAt) throw Error('Refresh not due')
    result.tried = []
    result.day = undefined
    result.cycles = (r.cycles ?? 0) + 1
  }
  result.history = [...(r.history ?? []), {at:now,phase,detail:reason ?? result.day ?? ''}].slice(-100)
  return result
}
const validTime = /^(?:[01]\d|2[0-3]):[0-5]\d$/
export function parseOthers(first:string, input:string) {
  if (!input.trim()) return []
  const times = input.split(',').map(part=>{
    const value = part.trim()
    if (validTime.test(value)) return value
    const parsed = clock(value)
    if (!parsed) throw Error('Use comma-separated times like 6:00 PM, 19:30.')
    return parsed
  })
  return [...new Set(times)].filter(t=>t!==first)
}
export const preferences = (p:Plan) => [p.time,...(p.others ?? [])]
export function experienceMatches(name:string | undefined, label:string | null, time:string) {
  if (!name) return true
  const match = label?.trim().match(/^book (.+) at (\d{1,2}:\d\d\s*[ap]m)$/i)
  return !!match && clock(match[2]) === time && match[1].trim().toLowerCase() === name.trim().toLowerCase()
}
export function validate(p: Plan) {
  if (p.minutes !== undefined && ![5,10,15,30,60].includes(p.minutes)) throw Error('Invalid duration')
  if (!/^[a-z0-9_-]+$/i.test(p.slug) || !Number.isInteger(p.size) || p.size < 1 || p.size > 99)
    throw Error('Check restaurant and guest count.')
  if (![p.start,p.end].every(d => /^\d{4}-\d\d-\d\d$/.test(d) && new Date(d).toISOString().startsWith(d))
      || p.start > p.end || p.start.slice(0,7) !== p.end.slice(0,7))
    throw Error('Choose an ordered range within one month.')
  if (!preferences(p).every(t=>validTime.test(t)) || !Number.isFinite(p.release) || (!p.immediate && p.release <= Date.now()))
    throw Error('Choose a seating and a future release.')
}
export function choose(p: Plan, days: string[]) {
  const eligible = days.filter(d => /^\d{4}-\d\d-\d\d$/.test(d) && d >= p.start && d <= p.end).sort()
  return eligible.at(p.later ? -1 : 0)
}
// A generic error or timeout cannot establish that the cart was rejected.
export function unavailableAlert(text: string) {
  return /^(?:this|that|the selected) (?:time slot|slot|reservation|time) is no longer available[.!]?$/i.test(text.trim())
}
export function clock(label: string) {
  const m = label.trim().match(/^(0?[1-9]|1[012]):([0-5]\d)\s*([ap])m$/i)
  if (!m) return
  const hour = +m[1] % 12 + (m[3].toLowerCase() === 'p' ? 12 : 0)
  return String(hour).padStart(2,'0') + ':' + m[2]
}
export function search(p: Plan) {
  const params = new URLSearchParams({date:p.later ? p.end : p.start, size:String(p.size), time:p.time})
  return 'https://www.exploretock.com/' + p.slug + '/search?' + params
}
export function matches(p: Plan, url: URL) {
  return url.origin === 'https://www.exploretock.com' && url.pathname.replace(/\/$/,'') === '/' + p.slug + '/search'
    && url.searchParams.get('size') === String(p.size)
}

// A closing search dialog can return to the restaurant listing. Only wait
// there for the next search. Never select a date or book from that page.
export function searchContext(r: Run, url: URL) {
  const path = url.pathname.replace(/\/$/, '')
  const venue = '/' + r.slug
  if (url.origin !== 'https://www.exploretock.com' || (path !== venue && path !== venue + '/search'))
    return 'other'
  const sizes = url.searchParams.getAll('size')
  if (sizes.some(size => size !== String(r.size))) return 'wrong-size'
  if (matches(r,url)) return 'search'
  if (['ARMED','OBSERVING','RESTOCK'].includes(r.phase)) return 'waiting'
  return 'closed'
}
