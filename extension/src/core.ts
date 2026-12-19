export interface Plan {
  slug: string
  size: number
  start: string
  end: string
  time: string
  release: number
  later: boolean
  auto: boolean
}
export type Phase = 'ARMED' | 'OBSERVING' | 'SELECTING' | 'MATCHED' | 'PENDING' | 'HELD' | 'REVIEW' | 'STOPPED'
export interface Run extends Plan {
  id: string
  tab: number
  phase: Phase
  tried?: string[]
  day?: string
  changed: number
}
const next: Record<Phase, Phase[]> = {
  ARMED: ['OBSERVING', 'REVIEW'],
  OBSERVING: ['SELECTING', 'REVIEW'],
  SELECTING: ['MATCHED', 'OBSERVING', 'REVIEW'],
  MATCHED: ['PENDING', 'REVIEW'],
  PENDING: ['HELD', 'REVIEW'],
  REVIEW: [], HELD: [], STOPPED: []
}
export function transition(r: Run, phase: Phase, day?: string): Run {
  if (phase !== 'STOPPED' && !next[r.phase].includes(phase)) throw Error('Run changed. Check the tab.')
  if (phase === 'PENDING' && !r.auto) throw Error('Manual checkout only')
  if (phase === 'SELECTING' && (!day || !choose(r, [day]) || r.tried?.includes(day))) throw Error('Invalid day')
  if (phase === 'OBSERVING' && r.phase === 'SELECTING' && r.day) {
    return { ...r, phase, changed: Date.now(), day: undefined, tried: [...(r.tried ?? []),r.day] }
  }
  return { ...r, phase, changed: Date.now(), day: phase === 'SELECTING' ? day : r.day }
}
export function validate(p: Plan) {
  if (!/^[a-z0-9_-]+$/i.test(p.slug) || !Number.isInteger(p.size) || p.size < 1 || p.size > 99)
    throw Error('Check restaurant and guest count.')
  if (![p.start,p.end].every(d => /^\d{4}-\d\d-\d\d$/.test(d) && new Date(d).toISOString().startsWith(d))
      || p.start > p.end || p.start.slice(0,7) !== p.end.slice(0,7))
    throw Error('Choose an ordered range within one month.')
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(p.time) || !Number.isFinite(p.release) || p.release <= Date.now())
    throw Error('Choose a seating and a future release.')
}
export function choose(p: Plan, days: string[]) {
  const eligible = days.filter(d => /^\d{4}-\d\d-\d\d$/.test(d) && d >= p.start && d <= p.end).sort()
  return eligible.at(p.later ? -1 : 0)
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
