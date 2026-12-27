import { diffArrays } from 'diff'

// Preserve original text in unchanged line ranges even if the rich editor canonicalizes list style or spacing.
export function keepUnchanged(source, base, value, comparableSource = source) {
  if (value === base) return source
  const trail = (source.match(/\n+$/) || [''])[0]
  const trimEnd = (s) => s.replace(/\n+$/, '')
  if (trimEnd(base) === trimEnd(source)) return trimEnd(value) + trail

  const orig = trimEnd(source).split('\n'),
    before = trimEnd(base).split('\n'),
    now = trimEnd(value).split('\n')
  const delta = diffArrays(before, now, { maxEditLength: 1200 }),
    align = diffArrays(before, trimEnd(comparableSource).split('\n'), { maxEditLength: 1200 })
  if (!delta || !align) return trimEnd(value) + trail
  const map = []
  let i = 0,
    j = 0
  for (const part of align) {
    if (part.added) {
      j += part.count
      continue
    }
    if (part.removed) {
      i += part.count
      continue
    }
    for (let k = 0; k < part.count; k++) map[i++] = j++
  }
  const changes = []
  i = 0
  for (const part of delta) {
    if (!part.added && !part.removed) {
      i += part.count
      continue
    }
    const current = changes.at(-1)
    let h = current && current.end === i ? current : null
    if (!h) {
      h = { begin: i, end: i, lines: [] }
      changes.push(h)
    }
    if (part.removed) {
      i += part.count
      h.end = i
    } else h.lines.push(...part.value)
  }
  let result = orig.slice()
  for (const c of changes.reverse()) {
    let first = map[c.begin] ?? (c.begin === before.length ? orig.length : undefined),
      last = c.end === c.begin ? first : map[c.end - 1] === undefined ? undefined : map[c.end - 1] + 1
    if (first === undefined || last === undefined || last - first !== c.end - c.begin)
      return trimEnd(value) + trail
    result.splice(first, last - first, ...c.lines)
  }
  return result.join('\n') + trail
}
