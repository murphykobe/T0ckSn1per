import { expect, test } from 'vitest'
import { clock, choose, transition, validate, matches, search, type Run } from '../src/core'
const r: Run = {slug:'taneda',size:3,start:'2027-01-06',end:'2027-01-31',time:'17:30',
  later:true,release:Date.now()+60000,auto:false,phase:'ARMED',id:'test',tab:2,changed:0}
test('date priority and range',()=>{
  const days=['2027-01-07','2027-02-01','2027-01-29','2027-01-01']
  expect(choose(r,days)).toBe('2027-01-29')
  expect(choose({...r,later:false},days)).toBe('2027-01-07')
  expect(choose(r,[])).toBeUndefined()
})
test('normalize exact time',()=>{
  expect(clock('05:30 pm')).toBe('17:30')
  expect(clock('12:00 AM')).toBe('00:00')
  expect(clock('5:30 AM')).not.toBe('17:30')
  expect(clock('5:30 PM waitlist')).toBeUndefined()
})
test('require correct party and venue',()=>{
  expect(matches(r,new URL(search(r)))).toBe(true)
  expect(matches(r,new URL(search({...r,size:2})))).toBe(false)
  expect(matches(r,new URL(search({...r,slug:'other'})))).toBe(false)
})
test('reject expired or multi-month releases',()=>{
  validate(r)
  expect(()=>validate({...r,release:0})).toThrow()
  expect(()=>validate({...r,end:'2027-02-02'})).toThrow()
})
test('no auto click in manual mode and no second claim',()=>{
  const observing=transition(r,'OBSERVING')
  expect(()=>transition(observing,'SELECTING','2027-01-01')).toThrow()
  const matched=transition(transition(observing,'SELECTING',r.end),'MATCHED')
  expect(()=>transition(matched,'PENDING')).toThrow()
  const pending=transition({...matched,auto:true},'PENDING')
  expect(()=>transition(pending,'PENDING')).toThrow()
  expect(()=>transition(transition(pending,'REVIEW'),'OBSERVING')).toThrow()
  expect(transition(pending,'HELD').day).toBe(r.end)
})
test('skip an exhausted date once, never retry while a click is pending',()=>{
  const first=transition(transition(r,'OBSERVING'),'SELECTING',r.end)
  const retry=transition(first,'OBSERVING')
  expect(retry.tried).toEqual([r.end])
  expect(()=>transition(retry,'SELECTING',r.end)).toThrow()
  const second=transition(retry,'SELECTING',r.start)
  expect(second.day).toBe(r.start)
  const pending=transition(transition({...second,auto:true},'MATCHED'),'PENDING')
  expect(()=>transition(pending,'OBSERVING')).toThrow()
})

test('backoff is bounded and first refresh resets exhausted dates',()=>{
  let state = transition(transition(transition(r,'OBSERVING'),'SELECTING',r.end),'OBSERVING')
  let now = r.release
  for (const delay of [5000,10000,20000,30000,30000]) {
    state=transition(state,'RESTOCK',undefined,'Empty',now)
    expect(state.refreshAt).toBe(now+delay)
    now += delay
    expect(()=>transition(state,'OBSERVING',undefined,undefined,now-1)).toThrow()
    state=transition(state,'OBSERVING',undefined,undefined,now)
    expect(state.tried).toEqual([])
  }
  expect(transition(state,'SELECTING',r.end).day).toBe(r.end)
  expect(state.cycles).toBe(5)
})
test('stock appearing during cooldown can be selected immediately',()=>{
  const wait=transition(transition(r,'OBSERVING'),'RESTOCK')
  const hit=transition(wait,'SELECTING',r.start)
  expect(hit.refreshAt).toBeUndefined()
  expect(hit.phase).toBe('SELECTING')
})
test('expiry prevents another reload and a pending click',()=>{
  const wait=transition(transition(r,'OBSERVING'),'RESTOCK')
  const deadline=r.release+600000
  expect(transition(wait,'OBSERVING',undefined,undefined,deadline).phase).toBe('REVIEW')
  const ready=transition(transition(wait,'SELECTING',r.start),'MATCHED')
  expect(transition({...ready,auto:true},'PENDING',undefined,undefined,deadline).phase).toBe('REVIEW')
})
test('no restock after checkout, manual handoff or stop',()=>{
  for (const phase of ['HELD','PENDING','MATCHED','REVIEW','STOPPED'] as const)
    expect(()=>transition({...r,phase},'RESTOCK')).toThrow()
})
test('explicit rejection allows one distinct automatic fallback across refreshes',async()=>{
  const {unavailableAlert}=await import('../src/core')
  expect(unavailableAlert('This slot is no longer available.')).toBe(true)
  expect(unavailableAlert('Something went wrong')).toBe(false)
  const rejected=transition({...r,auto:true,phase:'PENDING',day:r.end},'REJECTED')
  const restock=transition(rejected,'RESTOCK')
  expect(restock.rejected).toEqual([r.end])
  const refreshed=transition(restock,'OBSERVING',undefined,undefined,restock.refreshAt)
  expect(()=>transition(refreshed,'SELECTING',r.end)).toThrow()
  const hit=transition(transition(refreshed,'SELECTING',r.start),'MATCHED')
  const second=transition(hit,'PENDING')
  expect(transition(second,'HELD').day).toBe(r.start)
  const twice=transition(second,'REJECTED')
  expect(twice.auto).toBe(false)
  const third=transition(transition(transition(twice,'RESTOCK'),'SELECTING','2027-01-20'),'MATCHED')
  expect(()=>transition(third,'PENDING')).toThrow()
})
test('a clickable calendar day marked no availability is not a candidate',()=>{
  expect(choose(r,['2027-01-31, no availability','2027-01-29'])).toBe('2027-01-29')
  expect(choose(r,['2027-01-31, no availability'])).toBeUndefined()
})
test('restock can wait on the same restaurant but cannot act outside the exact search', async()=>{
  const {searchContext}=await import('../src/core')
  const watching: Run={...r,phase:'RESTOCK'}
  const url=(path:string)=>new URL(path,'https://www.exploretock.com')
  expect(searchContext(watching,url('/taneda/'))).toBe('waiting')
  expect(searchContext(watching,url('/taneda/search'))).toBe('waiting')
  expect(searchContext(watching,url('/taneda/search?size=3'))).toBe('search')
  expect(searchContext(watching,url('/taneda/search?size=2'))).toBe('wrong-size')
  expect(searchContext(watching,url('/taneda/checkout/'))).toBe('other')
  expect(searchContext(watching,url('/surrell/'))).toBe('other')
  expect(searchContext({...watching,phase:'SELECTING'},url('/taneda/'))).toBe('closed')
})

import { scheduleDefaults } from '../src/defaults'
test('local date defaults and midnight rollover',()=>{
  const now = new Date(2026,11,31,23,50).getTime()
  expect(scheduleDefaults(now)).toEqual({start:'2026-12-31',end:'2026-12-31',release:'2027-01-01T00:00'})
})
test('keep future preferences, trim past dates and leave active runs intact',()=>{
  const now = new Date(2027,0,10,9,20).getTime()
  const plan = {...r,release:new Date(2027,0,10,11).getTime()}
  expect(scheduleDefaults(now,plan)).toEqual({start:'2027-01-10',end:r.end,release:'2027-01-10T11:00'})
  expect(scheduleDefaults(now,plan,true).start).toBe(r.start)
  expect(scheduleDefaults(new Date(2027,1,1,10,15).getTime(),plan)).toEqual({
    start:'2027-02-01',end:'2027-02-01',release:'2027-02-01T11:00'})
})

import { parseOthers, experienceMatches } from '../src/core'
test('ordered exact backups deduplicate and reject unclear times',()=>{
  expect(parseOthers('17:30','7:30 pm, 18:00, 5:30 PM, 19:30')).toEqual(['19:30','18:00'])
  expect(parseOthers('17:30','')).toEqual([])
  expect(()=>parseOthers('17:30','19:30, 7')).toThrow()
  expect(()=>validate({...r,others:['24:00']})).toThrow()
})
test('an experience filter requires an exact name and matching time',()=>{
  expect(experienceMatches('Dining Room','Book Dining Room at 6:30 PM','18:30')).toBe(true)
  expect(experienceMatches('Dining Room','Book Private Dining Room at 6:30 PM','18:30')).toBe(false)
  expect(experienceMatches('Dining Room',null,'18:30')).toBe(false)
  expect(experienceMatches('Dining Room','Book Dining Room at 6:30 PM','17:30')).toBe(false)
})
