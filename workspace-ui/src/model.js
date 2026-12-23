export const colors = ['#168778', '#5876c5', '#d08a3c', '#9863b8', '#c9677d', '#437e9b', '#82a345']
export const titleOf = (path) => path.split('/').at(-1).replace(/\.md$/i, '')
export const dirOf = (path) => (path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '')
export const leaf = (dir) => dir.split('/').at(-1) || '根目录'

export function indexGraph(graph) {
  const dirs = [...new Set(graph.nodes.map((n) => dirOf(n.path)))].sort((a, b) =>
    a.localeCompare(b, 'zh')
  )
  const positions = new Map(dirs.map((d, i) => [d, i]))
  const nodes = graph.nodes.map((n) => {
    const dir = dirOf(n.path)
    return {
      ...n,
      title: titleOf(n.path),
      dir,
      color: colors[positions.get(dir) % colors.length],
      incoming: [],
      outgoing: [],
      adjacent: new Set(),
      issues: [],
    }
  })
  const groups = new Map(dirs.map((dir) => [dir, []]))
  for (const n of nodes) groups.get(n.dir).push(n)
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const edges = []
  for (const { source, target } of graph.edges) {
    const a = byId.get(source),
      b = byId.get(target)
    if (!a || !b) continue
    if (!a.adjacent.has(target)) edges.push({ source, target })
    a.outgoing.push(b)
    b.incoming.push(a)
    a.adjacent.add(target)
    b.adjacent.add(source)
  }
  for (const issue of graph.issues) byId.get(issue.source)?.issues.push(issue)
  const latest = [...nodes].sort((a, b) => b.modified - a.modified)
  return { nodes, edges, dirs, groups, byId, latest, issues: graph.issues }
}

// Transparent, deterministic suggestions until the mentor is connected.
// Include deeper exploration of existing notes, then links across folders.
export function topics(model, recent) {
  const seen = new Set(recent)
  const scores = new Map(
    model.nodes.map((n) => [
      n.id,
      [...n.adjacent].filter((id) => seen.has(id)).length * 4 + n.adjacent.size,
    ])
  )
  const score = (n) => scores.get(n.id)
  const order = [...model.nodes].sort((a, b) => score(b) - score(a))
  const result = []
  for (const node of order) {
    const related = [...node.adjacent].map((id) => model.byId.get(id))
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
