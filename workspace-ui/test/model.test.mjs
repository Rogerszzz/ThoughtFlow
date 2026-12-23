import test from 'node:test'
import assert from 'node:assert/strict'
import { keepUnchanged } from '../src/changes.js'
import { indexGraph, topics, wikiName } from '../src/model.js'

test('reciprocal links share one line but both notes have backlinks', () => {
  const graph = indexGraph({
    nodes: [
      { id: 'a', path: '实验/模态.md' },
      { id: 'b', path: '阅读/模态.md' },
      { id: 'c', path: '独立.md' },
    ],
    edges: [
      { source: 'a', target: 'b' },
      { source: 'b', target: 'a' },
    ],
    issues: [],
  })
  assert.equal(graph.edges.length, 1)
  assert.equal(graph.byId.get('a').incoming[0].id, 'b')
  assert.equal(graph.byId.get('a').outgoing[0].id, 'b')
  assert.equal(wikiName(graph.byId.get('a'), graph.nodes), '[[/实验/模态]]')
  assert.equal(wikiName(graph.byId.get('c'), graph.nodes), '[[独立]]')
  assert.equal(graph.byId.get('c').adjacent.size, 0)
  assert.equal(topics(graph, ['a'])[0].node.id, 'b')
  assert.deepEqual(topics(indexGraph({ nodes: [], edges: [], issues: [] }), []), [])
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
