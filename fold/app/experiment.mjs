import { sheet } from './calc.mjs'

// 只讨论实际代过的点，取值步长由控件给出。不能把采样结论外推到所有实数。
export function sweep(source, params, key, from, to, step) {
  if (![from, to, step].every(Number.isFinite) || to <= from || step <= 0) throw new Error('请检查试算区间')
  const count = Math.floor((to - from) / step + 1e-8) + 1
  if (count > 301 || count * source.length > 360000) throw new Error('取样过多，请缩小范围或增大步长。')
  const samples = [],
    switches = []
  let names
  for (let i = 0; i < count; i++) {
    const value = Number((from + i * step).toPrecision(13))
    let sample = { value, relation: null }
    try {
      const { outputs } = sheet(source, { ...params, [key]: value })
      if (outputs.length !== 2) throw new Error('需要两个输出')
      const [a, b] = outputs
      names = [a.name, b.name]
      sample = {
        value,
        a: a.value,
        b: b.value,
        relation: a.value === b.value ? '=' : a.value < b.value ? '<' : '>',
      }
    } catch {
      // 例如出现除零或负数开方。这一处缺测，不跨过去寻找变化点。
    }
    const previous = samples.at(-1)
    if (previous?.relation && sample.relation && previous.relation !== sample.relation)
      switches.push([previous, sample])
    samples.push(sample)
  }
  if (!names) throw new Error('区间内没有可用于对照的两个输出。')
  return { key, names, samples, switches, step }
}
export function scaleFor(original, current, hints = []) {
  const span = Math.max(Math.abs(original), Math.abs(current), ...hints.map(Math.abs), 1)
  let step = 10 ** (Math.floor(Math.log10(span)) - 2)
  if ([original, current, ...hints].every(Number.isInteger)) step = Math.max(step, 1)
  let max = Math.ceil((span * 1.32) / step) * step
  if (!Number.isFinite(max) || max === 0) max = span
  const min = original < 0 || current < 0 ? -max : 0
  const samples = Math.ceil((max - min) / step)
  const sweepStep = Number((step * Math.max(1, Math.ceil(samples / 240))).toPrecision(12))
  return { min, max, step, sweepStep }
}
export function unitOf(source) {
  return (
    source.match(/^[\t ]*#[\t ]*(?:结果单位|单位|unit)[\t ]*[:：][\t ]*([^\r\n]{1,20})$/im)?.[1].trim() || ''
  )
}
export function parameterUnit(source, key) {
  const line = source.split(/\r?\n/).find((line) => line.split(/[=＝]/, 1)[0].trim() === key)
  return line?.match(/#\s*(?:单位|unit)\s*[:：]\s*(.{1,20})$/i)?.[1].trim() || ''
}

export function clauses(raw) {
  return raw
    .split(/[。！？；，,;\n]/)
    .map((t) => t.trim())
    .filter(Boolean)
    .slice(0, 10)
}
export function singleChange(before, after, oldIndex, newIndex) {
  const old = clauses(before),
    fresh = clauses(after)
  if (!old[oldIndex] || !fresh[newIndex]) return ''
  const fixed = old.filter((_, i) => i !== oldIndex)
  const held = fixed.length ? '保留「' + fixed.join('，') + '」。' : ''
  return held + '只把「' + old[oldIndex] + '」换成「' + fresh[newIndex] + '」，结果还会一样吗？'
}
