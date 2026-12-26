import { append, utf8 } from './disk.mjs'
import { roles, guard, checkId, uuid, localStamp } from './format.mjs'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
const actions = [...roles, 'dismiss', 'reset']
const filename = '对照关系.jsonl'
export async function links(root, warnings, strict = false) {
  const latest = new Map()
  let lines
  try {
    lines = (await utf8(join(root, filename))).split('\n')
  } catch (e) {
    if (strict) throw e
    warnings.push(filename + ' 无法读取，请检查编码或权限。原始 Markdown 仍然可用。')
    return []
  }
  let bad = 0
  for (const line of lines) {
    if (!line.trim()) continue
    try {
      const event = JSON.parse(line)
      if (!uuid.test(event.a) || !uuid.test(event.b) || !actions.includes(event.role)) throw new Error()
      latest.set([event.a, event.b].sort().join('/'), event)
    } catch {
      bad++
    }
  }
  if (bad) warnings.push(`对照关系中有 ${bad} 行无法读取，未修改文件。`)
  if (strict) guard(!bad, '对照关系有异常行，请先检查对照关系.jsonl 文件。', 409)
  return [...latest.values()]
}
export async function link(lib, data) {
  const { a, b, role, aRev, bRev } = data
  guard(checkId(a) !== checkId(b) && actions.includes(role), '请选两条不同的记录和对照关系')
  const { entries } = await lib.scan()
  const x = lib.requireSource(entries, a, aRev)
  const y = lib.requireSource(entries, b, bRev)
  guard(x.kind === 'note' && y.kind === 'note', '判断笔记保留原有的引用关系')
  await lib.verify()
  const prior = (await links(lib.root, [], true)).find(
    (e) => (e.a === a && e.b === b) || (e.a === b && e.b === a)
  )
  let event = { a, b, aRev, bRev, role, at: localStamp(lib.clock()), id: randomUUID() }
  if (role === 'dismiss' && prior && roles.includes(prior.role)) {
    event.previous = { a: prior.a, b: prior.b, aRev: prior.aRev, bRev: prior.bRev, role: prior.role }
  }
  if (role === 'reset' && data.undo) {
    guard(prior?.role === 'dismiss' && prior.id === data.undo, '此关系已再次改动，请重新读取。', 409)
    const old = prior.previous
    if (old && roles.includes(old.role) && ((old.a === a && old.b === b) || (old.a === b && old.b === a))) {
      event = { ...event, a: old.a, b: old.b, aRev: old.aRev, bRev: old.bRev, role: old.role }
    }
  }
  const path = join(lib.root, filename)
  const dataOnDisk = await utf8(path)
  await append(path, (dataOnDisk && !dataOnDisk.endsWith('\n') ? '\n' : '') + JSON.stringify(event) + '\n')
  return event
}
