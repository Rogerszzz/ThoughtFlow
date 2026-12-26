// 字面关联只负责找候选。断言支持或反驳的权利留给作者。
const stop = new Set(
  '一个 一些 一句 一个 之后 以后 之前 然后 哪里 需要 每次 一定 能否 真的 如果 因为 可以 必须 我们 自己 问题 情况 这个 这次 那个 那些 什么 怎么 怎样 如何 为什么 是否 继续 还是 比较 所以 只有 现在 已经 可能 要求 不能 今天 昨天 明天 目前 上次 忽然 开始 结束 时间 注意 发现 没有 不会 改变 结果 觉得 应该 不同 发生 记录 准备 很多 再次 应用 一下 工作 内容 实际 说明 进行 不是 是不是 还有 时候 看看 这样 为了 需要 关系 另外 新的 看到 方案 下一步 实验 测试 数据 观察 条件 影响 同样 但是 考虑 一次 一个 后来 而且 其中 其他 似乎 发现 关于 下次 分别 一样 重要 一起 每周 每天 变化 如何 办法 是否 特别 出现 同时 目前 假设 判断 更好 很好 得到 来自 都是 能够 能不能 the for and or not at in to of on if is with do how we be ms mm hz khz mhz min max abs sqrt true false calc math js py md'.split(
    /\s+/
  )
)
const segmenter =
  typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('zh-CN', { granularity: 'word' }) : null
for (const word of '变短 变长 减少 提前 增加 一定能 有关 改善 提高 变成 自己 做到 对于'.split(' '))
  stop.add(word)
const normalize = (text) => text.normalize('NFKC').toLowerCase()
const particle =
  /[了的着得地也我他她它与你在于是什么如何哪里这个那个没每和不同又或到从否就更再还要会能想让而把向为后跟有吗呢吧已先都才去来很从给比]/u
const textOf = (item) =>
  item.kind === 'judgment' ? [item.question, item.condition, item.answer, item.next].join('\n') : item.text

export const labels = {
  related: '相关',
  given: '题面',
  supports: '支持',
  against: '反例',
  context: '条件',
  corrects: '修订',
  open: '待核实',
}
export function questionOf(item) {
  if (!item) return ''
  if (item.question) return item.question
  const clean = item.text
    .replace(/```[\s\S]*?(?:```|$)/g, ' ')
    .replace(/`[^`]*`|https?:\/\/\S+/g, '')
    .replace(/^[-#> *]+/gm, '')
  const found = clean.match(/[^。！？?!\n]{2,200}[?？]/)
  return found?.[0].trim() ?? ''
}
export function terms(value) {
  const text = normalize(value.slice(0, 1800))
  const result = new Set()
  for (const t of text.match(/[a-z][a-z\d_-]*(?:\+\+|#)?/g) || []) {
    if (t.length > 1 && t.length <= 40 && !stop.has(t)) result.add(t)
  }
  for (const run of text.match(/[\p{Script=Han}]{2,}/gu) || []) {
    if (segmenter) {
      let previous = ''
      for (const { segment } of segmenter.segment(run)) {
        // 分词器常把陌生的工程词拆成单字。只拼接相邻实字，避免“的”“了”等共现。
        const pair = previous + segment[0]
        if (previous && !particle.test(pair) && !stop.has(pair)) result.add(pair)
        previous = segment.length === 1 ? segment : ''
        if (segment.length >= 2 && !stop.has(segment)) result.add(segment)
      }
    } else {
      for (let i = 0; i < run.length - 1; i++) {
        const pair = run.slice(i, i + 2)
        if (!stop.has(pair)) result.add(pair)
      }
    }
  }
  return result
}
function pairKey(a, b) {
  return [a, b].sort().join('/')
}
export function searchItems(entries, query) {
  const parts = normalize(query).trim().split(/\s+/).filter(Boolean)
  if (!parts.length) return entries
  return entries.filter((item) => {
    const text = normalize(
      item.at +
        ' ' +
        textOf(item) +
        ' ' +
        [item.before, item.probe, item.prediction, item.calculation].filter(Boolean).join(' ')
    )
    return parts.every((part) => text.includes(part))
  })
}
export function createRecall(entries, events = []) {
  const byId = new Map(entries.map((x) => [x.id, x]))
  const connections = new Map()
  const graph = new Map()
  for (const item of entries) {
    if (item.ref)
      connections.set(pairKey(item.id, item.ref), {
        a: item.ref,
        b: item.id,
        role: item.role,
        aRev: item.refRev,
      })
    if (item.kind === 'judgment')
      for (const ref of item.sources)
        connections.set(pairKey(item.id, ref.id), { a: ref.id, b: item.id, role: 'judgment', aRev: ref.rev })
  }
  for (const event of events) if (event.role !== 'reset') connections.set(pairKey(event.a, event.b), event)
  for (const { a, b, role, aRev, bRev } of connections.values()) {
    if (!byId.has(a) || !byId.has(b) || role === 'dismiss' || role === 'reset') continue
    const stale = Boolean((aRev && byId.get(a).rev !== aRev) || (bRev && byId.get(b).rev !== bRev))
    for (const [key, id] of [
      [a, b],
      [b, a],
    ]) {
      if (!graph.has(key)) graph.set(key, [])
      graph.get(key).push({ item: byId.get(id), role, stale, reverse: key === b })
    }
  }
  const links = (id) => graph.get(id) || []
  const normalized = new Map()
  function matches(item, limit = 4, questionsOnly = false) {
    const keys = [...terms(textOf(item))].slice(0, 64)
    if (!keys.length) return []
    const frequencies = new Map()
    const candidates = []
    for (const other of entries) {
      if (item.id === other.id) continue
      const edge = connections.get(pairKey(item.id, other.id))
      if (edge && edge.role !== 'reset') continue
      if (!normalized.has(other.id)) normalized.set(other.id, normalize(textOf(other).slice(0, 6000)))
      const text = normalized.get(other.id)
      const words = keys.filter(
        (k) =>
          text.includes(k) && (!/^[a-z]/.test(k) || text.match(/[a-z][a-z\d_-]*(?:\+\+|#)?/g)?.includes(k))
      )
      if (!words.length) continue
      for (const word of words) frequencies.set(word, (frequencies.get(word) || 0) + 1)
      const question = questionOf(other)
      if (!questionsOnly || question) candidates.push({ item: other, words, question })
    }
    const weight = (word) => {
      const count = frequencies.get(word) || 0
      return Math.log(1 + entries.length / (1 + count)) * (1 + Math.min(0.6, (word.length - 2) * 0.2))
    }
    const result = []
    for (const candidate of candidates) {
      const { words, question } = candidate
      if (words.length === 1 && entries.length > 12 && frequencies.get(words[0]) > entries.length * 0.35)
        continue
      const score = words.reduce((s, k) => s + weight(k), 0) * (question ? 1.28 : 1)
      result.push({ ...candidate, score, words: words.sort((a, b) => weight(b) - weight(a)).slice(0, 3) })
    }
    return result.sort((a, b) => b.score - a.score || b.item.at.localeCompare(a.item.at)).slice(0, limit)
  }
  // 只沿作者确认过的一段关系回溯，避免让算法自己的联想继续传递。
  function echo(latest) {
    if (!latest || latest.ref) return null
    const hits = matches(latest, 10)
    const available = (x) => {
      const edge = connections.get(pairKey(latest.id, x.id))
      return (
        latest.id !== x.id &&
        (!edge || edge.role === 'reset') &&
        !links(x.id).some((k) => k.role === 'corrects' && !k.reverse && !k.stale)
      )
    }
    const pool = []
    for (const hit of hits) {
      const other = hit.item
      if (!available(other)) continue
      if (other.kind === 'note') pool.push({ ...hit, latest })
      if (other.kind === 'note' && hit.question) continue
      for (const edge of links(other.id)) {
        if (edge.stale || edge.role === 'open' || edge.role === 'corrects' || edge.item.kind !== 'note')
          continue
        if (other.kind === 'judgment' && other.sources[0]?.id !== edge.item.id) continue
        if (!available(edge.item) || !questionOf(edge.item)) continue
        if (hits.some((x) => x.item.id === edge.item.id)) continue
        pool.push({
          ...hit,
          latest,
          item: edge.item,
          question: questionOf(edge.item),
          via: other,
          role: edge.role,
          score: hit.score * 1.12,
        })
      }
    }
    return pool.sort((a, b) => b.score - a.score)[0] || null
  }
  return { links, matches, byId, echo }
}
