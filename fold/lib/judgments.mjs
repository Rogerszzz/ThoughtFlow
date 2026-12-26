import { join } from 'node:path'
import { normalize, roles, hash, uuid, guard, checkId, checkText, localStamp } from './format.mjs'
import { createNew, directory, utf8 } from './disk.mjs'

const labels = {
  origin: '原问题',
  related: '参照',
  given: '题面',
  supports: '支持',
  against: '反例',
  context: '条件',
  corrects: '修订',
  open: '待核实',
  judgment: '过去的判断',
}
const fields = [
  ['before', '过去的前提', 4000],
  ['condition', '这次的条件', 4000],
  ['prediction', '展开前的预测', 6000],
  ['answer', '目前的判断', 20000],
  ['probe', '只改变一个前提', 6000],
  ['next', '下次怎么验证', 6000],
  ['calculation', '复算', 20000],
]
const marker = /^<!-- fold-judgment:([0-9a-f-]+) (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d) -->$/m
const section = /^## [^\n]*?<!-- fold-section:([a-z]+) -->[ \t]*$/gm
const source = /^### [^\n]*?\n<!-- fold-ref:([0-9a-f-]+) ([0-9a-f]{64}) ([a-z]+) -->$/gm
export function readJudgment(file, data) {
  const markdown = normalize(data)
  const head = markdown.match(marker),
    question = markdown.match(/^# (.*)$/m)?.[1].trim()
  const invalid = { entries: [], warnings: [file + ' 的标题或分段标记不完整，请检查磁盘原文。'] }
  if (!head || !uuid.test(head[1]) || !question) return invalid
  const item = {
    id: head[1],
    at: head[2],
    file,
    kind: 'judgment',
    question,
    rev: hash(markdown),
    sources: [],
  }
  const sections = [...markdown.matchAll(section)]
  const warnings = []
  for (const [i, m] of sections.entries()) {
    const key = m[1]
    const text = markdown.slice(m.index + m[0].length, sections[i + 1]?.index ?? markdown.length).trim()
    if (fields.some(([k]) => k === key)) item[key] = text
    else if (key === 'sources') {
      const matches = [...text.matchAll(source)]
      for (const [j, ref] of matches.entries()) {
        if (!uuid.test(ref[1]) || !Object.hasOwn(labels, ref[3])) {
          warnings.push(file + ' 中有异常来源标记')
          continue
        }
        const quote = text
          .slice(ref.index + ref[0].length, matches[j + 1]?.index ?? text.length)
          .trim()
          .replace(/^> ?/gm, '')
        item.sources.push({ id: ref[1], rev: ref[2], role: ref[3], text: quote })
      }
    }
  }
  if (!item.answer) return invalid
  if (!item.sources.length) warnings.push(file + ' 未保留来源编号，无法定位原话。')
  item.text = question + '\n\n' + [item.condition, item.answer].filter(Boolean).join('\n\n')
  return { entries: [item], warnings }
}

function compose(lib, entries, data, at) {
  const id = checkId(data.id)
  const question = checkText(data.question, 300).trim()
  guard(!question.includes('\n'), '请用一行写下问题')
  const chunks = ['# ' + question, `<!-- fold-judgment:${id} ${at} -->`]
  for (const [key, title, limit] of fields) {
    const text = checkText(data[key] ?? '', limit, key !== 'answer').trim()
    if (!text) continue
    chunks.push(`## ${title} <!-- fold-section:${key} -->`, text)
  }
  guard(
    Array.isArray(data.sources) && data.sources.length > 0 && data.sources.length <= 16,
    '请选择 1 到 16 条原话'
  )
  const seen = new Set([id])
  chunks.push('## 依据快照 <!-- fold-section:sources -->')
  for (const [i, ref] of data.sources.entries()) {
    guard(ref && !seen.has(ref.id), '依据编号缺失或重复')
    const item = lib.requireSource(entries, ref.id, ref.rev)
    seen.add(ref.id)
    const role = i === 0 ? 'origin' : item.kind === 'judgment' ? 'judgment' : ref.role
    guard(roles.includes(role) || ['origin', 'judgment'].includes(role), '请检查依据关系')
    const from = `[${item.at.replace('T', ' ')}](../${item.file})`
    chunks.push(
      `### ${labels[role]} · ${from}\n<!-- fold-ref:${item.id} ${item.rev} ${role} -->`,
      item.text.replace(/^/gm, '> ')
    )
  }
  const markdown = chunks.join('\n\n') + '\n'
  const file = `判断/${at.slice(0, 10)}-${id}.md`
  return { file, markdown, at, revision: hash(markdown) }
}
export async function preview(lib, data) {
  const { entries, duplicates } = await lib.scan(true)
  guard(
    !duplicates.has(data.id) && !entries.some((x) => x.id === data.id),
    '这次判断已保存，请刷新后查看。',
    409
  )
  return compose(lib, entries, data, localStamp(lib.clock()))
}
export async function saveJudgment(lib, data) {
  const { entries, duplicates } = await lib.scan(true)
  const prior = entries.find((x) => x.id === data.id)
  guard(!duplicates.has(data.id), '编号冲突，请重新预览。', 409)
  if (prior && prior.kind === 'judgment' && prior.rev === data.revision) return prior
  guard(
    !prior && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$/.test(data.at) && typeof data.revision === 'string',
    '请先预览最新版本。',
    409
  )
  const result = compose(lib, entries, data, data.at)
  guard(result.revision === data.revision, '这份预览已失效。请重新预览后再保存。', 409)
  const parsed = readJudgment(result.file, result.markdown)
  guard(parsed.entries.length && !parsed.warnings.length, '无法识别判断，请检查正文和引用。')
  await lib.verify()
  await directory(join(lib.root, '判断'))
  const path = join(lib.root, result.file)
  await createNew(path, result.markdown)
  await lib.verify()
  await directory(join(lib.root, '判断'))
  guard(
    hash(await utf8(path)) === data.revision,
    '落盘后判断文件有变化，未能确认保存。请核对磁盘原文后重试。',
    409
  )
  return parsed.entries[0]
}
