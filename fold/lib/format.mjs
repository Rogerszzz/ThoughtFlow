import { createHash } from 'node:crypto'

export const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
export const dayPattern = /^\d{4}-\d\d-\d\d$/
const marker =
  /^## (\d\d:\d\d:\d\d) <!-- fold:([0-9a-f-]+)(?: ([a-z]+):([0-9a-f-]+)(?:@([0-9a-f]{64}))?)? -->[ \t]*\r?$/gm
export const roles = ['related', 'given', 'supports', 'against', 'context', 'corrects', 'open']
const pad = (n) => String(n).padStart(2, '0')
export function localStamp(now = new Date()) {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
}
export const hash = (value) => createHash('sha256').update(value).digest('hex')
export const normalize = (text) => text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
export class Problem extends Error {
  constructor(status, message, extra = {}) {
    super(message)
    this.status = status
    this.extra = extra
  }
}
export function guard(test, message, status = 400, extra) {
  if (!test) throw new Problem(status, message, extra)
}
export function checkId(id) {
  guard(typeof id === 'string' && uuid.test(id), '无效的记录编号')
  return id
}
export function checkText(text, max = 40000, optional = false) {
  guard(typeof text === 'string', '请输入文字')
  text = normalize(text).replace(/^\n+|\n+$/g, '')
  guard(optional || text.trim(), '还没有写内容')
  guard(text.length <= max, `这段文字超过 ${max} 个字符，请分开记录`)
  guard(!text.includes('\0') && !/<!--\s*fold[:/-]/i.test(text), '请移除保留的 fold 标记或空字符')
  return text
}
export function journalBlock({ id, at, text, ref, role, refRev }, first, eol = '\n') {
  const prefix = first ? '# ' + at.slice(0, 10) : ''
  const link = ref ? ` ${role}:${ref}${refRev ? '@' + refRev : ''}` : ''
  return `${prefix}\n\n## ${at.slice(11)} <!-- fold:${id}${link} -->\n\n${text}\n`.replaceAll('\n', eol)
}
export function readJournal(file, data) {
  const date = file.slice(-13, -3)
  const content = normalize(data)
  const matches = [...content.matchAll(marker)]
  const entries = []
  const warnings = []
  const title = content.slice(0, matches[0]?.index ?? content.length).trim()
  if (title && title !== '# ' + date) warnings.push(file + ' 有未归入时间段的文字，已原样保留')
  for (const [i, m] of matches.entries()) {
    const text = content
      .slice(m.index + m[0].length, matches[i + 1]?.index ?? content.length)
      .replace(/^\n+|\n+$/g, '')
    if (!uuid.test(m[2]) || !text.trim() || /<!--\s*fold:/i.test(text)) {
      warnings.push(file + ' 存在空记录或不完整的时间标记，请核对原文件')
      continue
    }
    const link =
      m[3] && roles.includes(m[3]) && uuid.test(m[4]) ? { role: m[3], ref: m[4], refRev: m[5] } : {}
    entries.push({
      id: m[2],
      at: date + 'T' + m[1],
      text,
      kind: 'note',
      file,
      rev: hash(m[0] + '\n' + text),
      ...link,
    })
  }
  return { entries, warnings }
}
