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
test('skip an exhausted date once, never retry after a click',()=>{
  const first=transition(transition(r,'OBSERVING'),'SELECTING',r.end)
  const retry=transition(first,'OBSERVING')
  expect(retry.tried).toEqual([r.end])
  expect(()=>transition(retry,'SELECTING',r.end)).toThrow()
  const second=transition(retry,'SELECTING',r.start)
  expect(second.day).toBe(r.start)
  const pending=transition(transition({...second,auto:true},'MATCHED'),'PENDING')
  expect(()=>transition(pending,'OBSERVING')).toThrow()
})
