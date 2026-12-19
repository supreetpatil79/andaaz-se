import assert from 'node:assert/strict'
import test from 'node:test'
import { comparison, difference } from '../src/comparison.ts'

const sample = {
  speech: { interval_ms: [24000, 26800] },
  same_time_frame_id: 'f024000',
  visual: { best_frame_id: 'f020500', interval_ms: [18000, 20500] },
  offset_ms: -6000,
  confirmation: { status: 'none' },
  boundary: { frame_id: 'f021000', action: 'pouring milk' },
}

test('the displayed still offset differs from the clip start offset', () => {
  const c = comparison(sample)
  assert.equal(c.gap, -3500)
  assert.equal(difference(c.gap), '3.5 s earlier')
  assert.deepEqual(c.frames.map(f => f.ms), [24000, 20500, 21000])
})

test('later cues and short offsets retain direction', () => {
  const c = comparison({ ...sample, same_time_frame_id: 'f013500' })
  assert.equal(difference(c.gap), '7.0 s later')
  assert.equal(difference(-25), '25 ms earlier')
})

test('matching stills collapse to one, with no invented time gap', () => {
  const c = comparison({ ...sample, same_time_frame_id: 'f020500' })
  assert.equal(c.pair.length, 1)
  assert.equal(difference(c.gap), 'Same frame')
})

test('a family choice is labelled only when it names that frame', () => {
  const choose = value => comparison({ ...sample, confirmation: { status: 'family_confirmed', value } })
  assert.equal(choose('f020500').cue.label, 'Family pick')
  assert.equal(choose('2 spoons').cue.label, 'Cooking cue')
})

test('no visual match, no comparison. Missing reference has no timing badge', () => {
  assert.equal(comparison({ ...sample, visual: null }), null)
  for (const ref of [null, 'wrong', 'f-00400']) {
    const c = comparison({ ...sample, same_time_frame_id: ref })
    assert.equal(c.pair.length, 1)
    assert.equal(difference(c.gap), null)
  }
})

test('only distinct frames are in the viewer and the addition must follow the cue', () => {
  const c = comparison({ ...sample, same_time_frame_id: sample.boundary.frame_id })
  assert.equal(c.frames.length, 2)
  assert.equal(comparison({ ...sample, visual: { best_frame_id: 'f025000' } }).boundary, null)
})
