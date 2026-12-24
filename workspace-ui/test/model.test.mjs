import test from 'node:test'
import assert from 'node:assert/strict'
import { keepUnchanged } from '../src/changes.js'
import { indexGraph, selection, topics, wikiName } from '../src/model.js'

test('reciprocal links share one line but both notes have backlinks', () => {
  const graph = indexGraph(
    [
      { id: 'a', path: '实验/模态.md' },
      { id: 'b', path: '阅读/模态.md' },
      { id: 'c', path: '独立.md' },
    ],
    {
      edges: [
        { source: 'a', target: 'b' },
        { source: 'b', target: 'a' },
      ],
      issues: [],
    }
  )
  assert.equal(graph.edges.length, 1)
  assert.equal(graph.byId.get('a').incoming[0].id, 'b')
  assert.equal(graph.byId.get('a').outgoing[0].id, 'b')
  assert.equal(wikiName(graph.byId.get('a'), graph.nodes), '[[/实验/模态]]')
  assert.equal(wikiName(graph.byId.get('c'), graph.nodes), '[[独立]]')
  assert.equal(graph.byId.get('c').adjacent.size, 0)
  assert.equal(topics(graph, ['a'])[0].node.id, 'b')
  assert.deepEqual(topics(indexGraph([]), []), [])
})

test('an editor round trip preserves untouched paragraphs and final newlines', () => {
  const disk = '## 标题\n\n\n+ A\n\n$$\nx^2\n$$\n\n结尾'
  const canonical = '## 标题\n\n* A\n\n$$\nx^2\n$$\n\n结尾\n'
  assert.equal(keepUnchanged(disk, canonical, canonical), disk)
  assert.equal(
    keepUnchanged(disk, canonical, canonical.replace('x^2', 'x^4')),
    disk.replace('x^2', 'x^4')
  )
})

test('AI reasons are undirected and never become citations or unresolved note entries', () => {
  const catalog = ['a', 'b', 'c'].map((id) => ({ id, path: id + '.md' }))
  const graph = indexGraph(catalog, {
    edges: [
      { source: 'b', target: 'a', kind: 'ai', reason: '已有引用' },
      { source: 'a', target: 'b', kind: 'markdown' },
      { source: 'a', target: 'b', kind: 'markdown' },
      { source: 'b', target: 'c', kind: 'ai', reason: '桥接' },
      { source: 'c', target: 'b', kind: 'ai', reason: '反向建议' },
      { source: 'a', target: 'c', kind: 'ai', reason: '' },
      { source: 'c', target: 'c', kind: 'ai', reason: '自身' },
      { source: 'b', target: 'unknown', kind: 'ai', reason: '不存在' },
    ],
    issues: [null, { source: 'a' }, { source: 'unknown' }],
  })
  assert.deepEqual(
    graph.edges.map((e) => e.kind),
    ['markdown', 'ai']
  )
  const b = graph.byId.get('b')
  assert.equal(b.incoming.length, 1)
  assert.equal(b.outgoing.length, 0)
  assert.equal(b.aiCount, 1)
  assert.equal(graph.issues.length, 1)
  assert.equal(selection(graph, null, 'all', 3).edges.length, 2)
  assert.equal(selection(graph, null, 'markdown', 3).edges.length, 1)
  assert.equal(selection(graph, null, 'ai', 3).edges[0].reason, '桥接')
  const local = { byId: graph.byId }
  assert.deepEqual(
    selection(local, b, 'ai', 3).selected.map((n) => n.id),
    ['b', 'c']
  )
  assert.deepEqual(
    selection(local, b, 'markdown', 3).selected.map((n) => n.id),
    ['b', 'a']
  )
  assert.equal(selection(local, b, 'all', 2).selected.length, 2)
  assert.equal(graph.edges[1].source, 'b')
})

test('small catalog patches update one entry, preserve existing relationships and resort on demand', () => {
  const graph = indexGraph(
    [
      { id: 'a', path: 'a.md', modified: 1 },
      { id: 'b', path: 'old/b.md', modified: 2 },
    ],
    { edges: [{ source: 'a', target: 'b', kind: 'markdown' }] }
  )
  const a = graph.byId.get('a'),
    b = graph.byId.get('b')
  assert.equal(graph.latest[0], b)
  graph.patch([{ id: 'a', path: 'a.md', modified: 3, rev: 9 }])
  assert.equal(graph.latest[0], a)
  assert.equal(a.rev, 9)
  graph.patch([
    { id: 'b', path: 'new/c.md', modified: 4 },
    { id: 'd', path: 'd.md', modified: 5 },
  ])
  assert.equal(graph.latest[0].id, 'd')
  assert.equal(graph.nodes.length, 3)
  assert.deepEqual(graph.dirs, ['', 'new'])
  assert.equal(graph.groups.get('new')[0], b)
  assert.equal(a.outgoing[0].title, 'c')
  assert.equal(graph.edges.length, 1)
})
