import { test } from 'node:test'
import assert from 'node:assert/strict'
import { historyOf, compareSources, rediscover } from '../app/lineage.mjs'
import { createRecall } from '../app/recall.mjs'

const make = (id, day, parent, other = []) => ({
  id,
  kind: parent ? 'judgment' : 'note',
  text: '同一个问题？',
  at: '2025-01-' + String(day).padStart(2, '0') + 'T08:00:00',
  rev: id,
  sources: parent ? [{ id: parent, role: 'origin', rev: parent }, ...other] : [],
})
test('只从明确起点建沿革，普通引用和同名问题不串线', () => {
  const q = make('q', 1),
    other = make('other', 2)
  const a = make('a', 3, 'q', [{ id: 'other', role: 'related' }])
  const b = make('b', 4, 'a')
  const c = make('c', 5, 'q')
  const d = make('d', 6, 'other', [{ id: 'c', role: 'judgment' }])
  const history = historyOf([c, b, d, a, q, other])
  assert.deepEqual(
    history.trail('b').map((x) => x.id),
    ['a', 'b', 'c']
  )
  assert.deepEqual(history.trail('other'), [d])
  assert.deepEqual(history.origin('b'), q)
  assert.deepEqual(
    compareSources(a, b).removed.map((x) => x.id),
    ['other']
  )
  assert.deepEqual(
    historyOf([a, b])
      .trail('b')
      .map((x) => x.id),
    ['a', 'b']
  )
})
test('比较依据快照，版本变了或亲手改标注都要指出', () => {
  const a = make('a', 3, 'q', [
    { id: 'x', rev: 'a', role: 'supports' },
    { id: 'y', rev: 'e', role: 'related' },
  ])
  const b = make('b', 6, 'a', [
    { id: 'x', rev: 'b', role: 'supports' },
    { id: 'y', rev: 'e', role: 'open' },
    { id: 'z', role: 'against' },
  ])
  const diff = compareSources(a, b)
  assert.deepEqual(
    diff.changed.map((x) => x.id),
    ['x', 'y']
  )
  assert.deepEqual(
    diff.added.map((x) => x.id),
    ['z']
  )
})
test('个人重访优先提醒本人留下的验证问题与新观察，不把未查到的内容判作没学过', () => {
  const q = make('q', 1),
    a = make('a', 3, 'q')
  const blank = make('blank', 9)
  const view = (entries) =>
    rediscover({
      entries,
      questions: [blank, q],
      recall: createRecall(entries),
      history: historyOf(entries),
      now: '2025-01-10T09:00:00',
    })
  a.next = '换一个采样频率再试。'
  const cue = view([a, q, blank])[0]
  assert.equal(cue.stake, a.next)
  assert.equal(cue.priority, 4)
  const newNote = { ...make('later', 9), ref: 'q', role: 'context' }
  assert.equal(view([newNote, a, q, blank])[0].priority, 6)
})

test('陈述变成问题后，带回验证计划和补记，复判后不再反复催问', () => {
  const start = { ...make('s', 1), text: '试讲时大家都点头。' }
  const a = {
    ...make('a', 2, 's'),
    question: '点头能说明掌握了吗？',
    next: '让听众演示一遍。',
    probe: '只换一份材料可以吗？',
  }
  const note = { ...make('n', 10), text: '换了任务便无从下手。', role: 'against', refRev: a.rev, ref: a.id }
  const view = (entries) =>
    rediscover({
      entries,
      questions: [],
      recall: createRecall(entries),
      history: historyOf(entries),
      now: '2025-01-12T08:00:00',
    })
  const pending = view([a, start])[0]
  assert.equal(pending.priority, 4)
  assert.match(pending.stake, /一份材料.*\n.*演示/)
  const observed = view([note, a, start])[0]
  assert.equal(observed.priority, 6)
  assert.equal(observed.newer.item.id, note.id)
  assert.equal(view([note, { ...a, rev: '不同的版本' }, start])[0].priority, 4)
  const b = make('b', 11, 'a', [{ id: note.id, rev: note.rev, role: note.role }])
  const done = view([b, note, a, start])
  assert.equal(done.length, 1)
  assert.equal(done[0].last.id, b.id)
  assert.equal(done[0].priority, 1)
  assert.ok(!done[0].newer)
})
