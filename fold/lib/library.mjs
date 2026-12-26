import { join } from 'node:path'
import { readdir } from 'node:fs/promises'
import { guard, localStamp, roles, journalBlock, readJournal, checkId, checkText, Problem } from './format.mjs'
import { directory, prepareRoot, plain, utf8, append } from './disk.mjs'
import { links } from './links.mjs'
import { readJudgment } from './judgments.mjs'

const journal = '随记'
export async function openLibrary(location, name, clock = () => new Date()) {
  const { root, id } = await prepareRoot(location, name)
  await directory(join(root, journal), true)
  await directory(join(root, '判断'), true)
  return new Library(root, id, clock)
}

class Library {
  #cache = new Map()
  #tail = Promise.resolve()
  constructor(root, id, clock) {
    Object.assign(this, { root, id, clock })
  }
  // 同一个库里的读写有确定顺序。失败不阻塞后续写入。
  run(operation) {
    const next = this.#tail.then(() => operation(this))
    this.#tail = next.catch(() => {})
    return next
  }
  async scan(force = false) {
    await directory(this.root)
    const entries = [], warnings = [], files = new Map()
    const sources = []
    for(const [folder,pattern,reader] of [
      [journal,/^\d{4}-\d\d-\d\d\.md$/,readJournal],
      ['判断',/^\d{4}-\d\d-\d\d-[0-9a-f-]+\.md$/,readJudgment]
    ]) {
      const dir=join(this.root,folder)
      await directory(dir)
      for(const name of (await readdir(dir)).filter(n=>pattern.test(n)).sort()) sources.push([folder+'/'+name,reader])
    }
    for (const [file,reader] of sources) {
      const path = join(this.root, file)
      try {
        const stat = await plain(path)
        if (!stat) continue
        const stamp = [stat.mtimeMs, stat.ctimeMs, stat.size, stat.ino].join(':')
        let cached = this.#cache.get(file)
        if (force || cached?.stamp !== stamp) {
          const data = await utf8(path)
          cached = { stamp, ...reader(file, data) }
        }
        files.set(file, cached)
        warnings.push(...cached.warnings)
        entries.push(...cached.entries)
      } catch (e) {
        if (!(e instanceof Problem)) throw e
        warnings.push(file + ' · ' + e.message)
      }
    }
    this.#cache = files
    const seen = new Set(), duplicates = new Set()
    for (const {id} of entries) {
      if (seen.has(id)) duplicates.add(id)
      seen.add(id)
    }
    if (duplicates.size) warnings.push('存在重复的记录编号，已隐藏歧义条目。请检查复制的时间标记。')
    return { entries: entries.filter(x => !duplicates.has(x.id)).reverse().sort((a, b) => b.at.localeCompare(a.at)), warnings, duplicates }
  }
  async index(force = false) {
    const { entries, warnings } = await this.scan(force)
    const events = await links(this.root, warnings)
    return { entries, warnings, events, scenarios:this.scenarios, now: localStamp(this.clock()), root: this.root, library: this.id }
  }
  requireSource(entries, id, rev) {
    checkId(id)
    const item = entries.find(x => x.id === id)
    guard(item && item.rev === rev, item ? '原文已在别处更新。请核对新版后再继续。' : '找不到这条原文。它可能已移动、删除或有重复编号。', 409, { changed: id, current: item ?? null })
    return item
  }
  async record(data) {
    const id = checkId(data.id), text = checkText(data.text)
    const { entries, duplicates } = await this.scan()
    const prior = entries.find(x => x.id === id)
    guard(!duplicates.has(id), '编号冲突，请刷新后重试', 409)
    if (prior) {
      guard(prior.kind === 'note' && prior.text === text && prior.ref === data.ref && prior.role === data.role, '这条记录已保存且内容有变化，请刷新核对。', 409)
      return prior
    }
    const at = localStamp(this.clock())
    const item = { id, text, at }
    if (data.ref) {
      guard(roles.includes(data.role), '请选择这条补记与原话的关系')
      this.requireSource(entries, data.ref, data.rev)
      Object.assign(item, {ref:data.ref, role:data.role})
    }
    const file = journal + '/' + at.slice(0,10) + '.md'
    const path = join(this.root, file)
    const current = await utf8(path)
    const block = journalBlock(item, !current, current.includes('\r\n') ? '\r\n' : '\n')
    await append(path, block)
    this.#cache.delete(file)
    const saved = readJournal(file, block).entries[0]
    guard(saved, '已写入磁盘，请检查原文件。', 409)
    return saved
  }
}
