export const colors = ['#168778', '#5876c5', '#d08a3c', '#9863b8', '#c9677d', '#437e9b', '#82a345']
export const titleOf = (path) => path.split('/').at(-1).replace(/\.md$/i, '')
export const dirOf = (path) => (path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '')
export const leaf = (dir) => dir.split('/').at(-1) || '根目录'

// Catalog entries own file identity. Graph edges reference them, never the reverse
// for lookup. A single-file update keeps all unrelated nodes and relations intact.
export function indexGraph(catalog, graph = {}) {
  const nodes = [],
    byId = new Map(),
    groups = new Map()
  let order, dirs, labels
  function patch(entries) {
    order = null
    for (const entry of entries) {
      const node = byId.get(entry.id)
      if (node?.path === entry.path) {
        Object.assign(node, entry)
        continue
      }
      const dir = dirOf(entry.path)
      if (node && dir !== node.dir) {
        const previous = groups.get(node.dir)
        previous.splice(previous.indexOf(node), 1)
        if (!previous.length) {
          groups.delete(node.dir)
          dirs = null
        }
      }
      if (!groups.has(dir)) {
        groups.set(dir, [])
        dirs = null
      }
      const group = groups.get(dir)
      const n = node || { incoming: [], outgoing: [], adjacent: new Map(), issues: [], aiCount: 0 }
      if (!node) {
        byId.set(entry.id, n)
        nodes.push(n)
      }
      if (n.dir !== dir) {
        n.color = group[0]?.color || colors[(groups.size - 1) % colors.length]
        group.push(n)
      }
      Object.assign(n, entry, { dir, title: titleOf(entry.path) })
    }
  }
  patch(catalog)
  const edges = []
  // Only actual citations are directional. They win even when an AI edge
  // was returned first, or points in the opposite direction.
  for (const kind of ['markdown', 'ai']) {
    for (const e of graph.edges || []) {
      if (!e || (e.kind || 'markdown') !== kind) continue
      const { source, target } = e
      const a = byId.get(source),
        b = byId.get(target)
      if (!a || !b || a === b) continue
      const existing = a.adjacent.get(target)
      if (kind === 'markdown') {
        if (!existing || (existing.source !== source && !existing.reciprocal)) {
          a.outgoing.push(b)
          b.incoming.push(a)
          if (existing) existing.reciprocal = true
        }
      } else {
        if (existing || typeof e.reason !== 'string' || !e.reason.trim()) continue
        a.aiCount++
        b.aiCount++
      }
      if (existing) continue
      const edge = { source, target, kind, reason: kind === 'ai' ? e.reason : undefined }
      edges.push(edge)
      a.adjacent.set(target, edge)
      b.adjacent.set(source, edge)
    }
  }
  const issues = (graph.issues || []).filter((i) => byId.has(i?.source))
  for (const issue of issues) byId.get(issue.source).issues.push(issue)
  return {
    nodes,
    edges,
    groups,
    byId,
    issues,
    patch,
    get latest() {
      return (order ??= [...nodes].sort((a, b) => b.modified - a.modified))
    },
    get dirs() {
      if (!dirs) {
        dirs = [...groups.keys()].sort((a, b) => a.localeCompare(b, 'zh'))
        labels = new Map()
        for (const d of dirs) labels.set(leaf(d), (labels.get(leaf(d)) || 0) + 1)
      }
      return dirs
    },
    dirLabel(dir) {
      return labels?.get(leaf(dir)) > 1 ? dir : leaf(dir)
    },
  }
}

// Transparent, deterministic suggestions until the mentor is connected.
// Include deeper exploration of existing notes, then links across folders.
export function topics(model, recent) {
  const seen = new Set(recent)
  const scores = new Map(
    model.nodes.map((n) => [
      n.id,
      [...n.adjacent.keys()].filter((id) => seen.has(id)).length * 4 + n.adjacent.size,
    ])
  )
  const score = (n) => scores.get(n.id)
  const order = [...model.nodes].sort((a, b) => score(b) - score(a))
  const result = []
  for (const node of order) {
    const related = [...node.adjacent.keys()].map((id) => model.byId.get(id))
    related.sort((a, b) => score(b) - score(a))
    const other = related.find((n) => n.dir !== node.dir)
    const first = related[0]
    if (!first) continue
    const hint = other
      ? `结合《${other.title}》，梳理这两个主题在不同场景中的联系。`
      : related.length > 1
        ? `对照《${first.title}》与《${related[1].title}》，补充这个主题的适用条件。`
        : `从关联笔记《${first.title}》出发，整理这两个概念的联系。`
    result.push({ node, hint, related: related.slice(0, 4) })
    if (result.length === 5) break
  }
  if (result.length < 5) {
    for (const node of model.latest.filter((n) => !n.adjacent.size).slice(0, 5 - result.length)) {
      result.push({
        node,
        related: [],
        hint: '这篇笔记还没有关联。可从它的前置知识或应用场景继续扩展。',
      })
    }
  }
  return result
}

export function wikiName(node, nodes) {
  const same = nodes.filter((n) => n.title.toLowerCase() === node.title.toLowerCase())
  return '[[' + (same.length > 1 ? '/' + node.path.replace(/\.md$/i, '') : node.title) + ']]'
}

// Local maps touch only the immediate neighborhood. Bound SVG and force layout
// work even when all 50,000 notes are in a single connected component.
export function selection(model, focus, kind, limit) {
  const matches = (edge) => kind === 'all' || edge.kind === kind
  const degree = (node) =>
    kind === 'ai' ? node.aiCount : node.adjacent.size - (kind === 'markdown' ? node.aiCount : 0)
  const pool = focus
    ? [
        focus,
        ...[...focus.adjacent].filter(([, edge]) => matches(edge)).map(([id]) => model.byId.get(id)),
      ]
    : [...model.nodes]
  const selected = pool
    .sort((a, b) => Number(b === focus) - Number(a === focus) || degree(b) - degree(a))
    .slice(0, limit)
  const ids = new Set(selected.map((n) => n.id))
  const edges = []
  for (const n of selected) {
    for (const e of n.adjacent.values()) {
      if (e.source === n.id && ids.has(e.target) && matches(e)) edges.push({ ...e })
    }
  }
  return { selected, edges, total: pool.length }
}
