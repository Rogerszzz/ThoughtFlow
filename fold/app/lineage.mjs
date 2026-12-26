// 只有明确的“起点”才能让两次判断进入同一条沿革。共同词和普通引用不可以。
export function historyOf(entries) {
  const byId = new Map(entries.map((item) => [item.id, item]))
  const root = new Map(),
    families = new Map()
  for (const entry of entries) {
    if (entry.kind !== 'judgment') continue
    let id = entry.id
    const seen = new Set()
    while (!seen.has(id)) {
      if (root.has(id)) {
        id = root.get(id)
        break
      }
      seen.add(id)
      const current = byId.get(id)
      if (current?.kind !== 'judgment') break
      const parent = current.sources.find((x) => x.role === 'origin')
      if (!parent) break
      id = parent.id
    }
    for (const x of seen) root.set(x, id)
    if (!families.has(id)) families.set(id, [])
    families.get(id).push(entry)
  }
  for (const items of families.values())
    items.sort(
      (a, b) =>
        a.at.localeCompare(b.at) || (a.sources[0]?.id === b.id ? 1 : b.sources[0]?.id === a.id ? -1 : 0)
    )
  function trail(id) {
    return families.get(root.get(id) || id) || []
  }
  function origin(id) {
    return byId.get(root.get(id) || id)
  }
  return { trail, origin }
}

export function compareSources(left, right) {
  const evidence = (item) => item.sources.filter((x) => x.role !== 'origin' && x.role !== 'judgment')
  const first = new Map(evidence(left).map((x) => [x.id, x]))
  const second = new Map(evidence(right).map((x) => [x.id, x]))
  return {
    added: [...second.values()].filter((x) => !first.has(x.id)),
    changed: [...second.values()].filter(
      (x) => first.has(x.id) && (first.get(x.id).rev !== x.rev || first.get(x.id).role !== x.role)
    ),
    removed: [...first.values()].filter((x) => !second.has(x.id)),
  }
}
// 从判断进入「记录结果」的原话永远是后来补充的，不能算作原判断当时的证据。
export function followUps(recall, id) {
  return recall
    .links(id)
    .filter((x) => !x.reverse && x.item.kind === 'note')
    .sort((a, b) => b.item.at.localeCompare(a.item.at))
}
export function planOf(item) {
  return [item?.probe, item?.next].filter(Boolean).join('\n')
}
export function rediscover({ questions, recall, history, now, entries }) {
  const today = Date.parse(now.slice(0, 10))
  const age = (x) => Math.round((today - Date.parse(x.at.slice(0, 10))) / 86400000)
  const candidates = []
  const roots = new Map(questions.map((q) => [q.id, q]))
  // 一条陈述也能在「换个条件」里被写成问题。它的验证计划同样值得带回来。
  for (const item of entries) {
    if (item.kind !== 'judgment') continue
    const origin = history.origin(item.id) || history.trail(item.id)[0]
    if (!roots.has(origin.id)) roots.set(origin.id, origin)
  }
  for (const q of roots.values()) {
    const judgments = history.trail(q.id)
    const last = judgments.at(-1)
    const links = recall.links(q.id).filter((x) => !x.reverse && !x.stale && x.item.kind === 'note')
    const contrary = links.find((x) => x.role === 'against')
    const support = links.find((x) => x.role === 'supports')
    const later = last ? followUps(recall, last.id).filter((x) => !x.stale) : []
    const newer =
      last &&
      (later[0] || links.find((x) => x.item.at > last.at && !last.sources.some((y) => y.id === x.item.id)))
    const stake = planOf(last)
    const time = age(last || q)
    let reason = '从问题簿里再挑一道，换一个前提看看。',
      priority = 1
    if (newer) {
      reason = '上次判断后，你又给它补了记录。新观察能改变哪一步？'
      priority = 6
    } else if (contrary && support && !last) {
      reason = '你同时标过支持和反例。它们的前提有什么不同？'
      priority = 5
    } else if (stake && time >= 3) {
      reason = '你上次留下了验证问题。现在有新观察了吗？'
      priority = 4
    } else if (links.length > 0 && !last) {
      reason = '已有你关联的原话。先写一句预测，再翻开对照。'
      priority = 3
    } else if (time >= 7) {
      reason = last ? '隔了一段时间，还会做出同样的判断吗？' : '这个问题曾经被你记下。今天的条件有什么不同？'
      priority = 2
    } else if (!last) reason = '有了新观察，可以直接接着记。也可以先换个条件试一试。'
    candidates.push({ q, reason, priority, last, stake, time, newer })
  }
  // 每天从同一优先级里换一问，用户可以直接跳到其他问题。
  const day = Math.floor(today / 86400000)
  const queue = []
  for (let rank = 6; rank >= 1; rank--) {
    const group = candidates.filter((x) => x.priority === rank)
    if (!group.length) continue
    const offset = rank >= 2 ? Math.abs(day) % group.length : 0
    queue.push(...group.slice(offset), ...group.slice(0, offset))
  }
  if (!queue.length) {
    const latest = entries.find((x) => x.kind === 'judgment')
    if (latest) queue.push({ q: latest, reason: '从上次的判断出发，试试别的条件。', last: latest })
  }
  return queue
}
