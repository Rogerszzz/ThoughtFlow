import { join } from 'node:path'
import { readdir } from 'node:fs/promises'
import {
  guard,
  hash,
  localStamp,
  roles,
  journalBlock,
  readJournal,
  checkId,
  checkText,
  Problem,
} from './format.mjs'
import { directory, prepareRoot, checkRoot, plain, utf8, append } from './disk.mjs'
import { links } from './links.mjs'
import { readJudgment } from './judgments.mjs'

const journal = '随记'
export async function openLibrary(location, name, clock = () => new Date()) {
  const { root, id } = await prepareRoot(location, name)
  await directory(join(root, journal), true)
  await directory(join(root, '判断'), true)
  return new Library(root, id, name, clock)
}

// 限制在 4 个并发文件操作。输出仍按文件名排列。
async function mapFiles(files, read) {
  const results = new Array(files.length)
  let pos = 0
  async function worker() {
    while (pos < files.length) {
      const i = pos++
      results[i] = await read(files[i])
    }
  }
  await Promise.all(Array.from({ length: Math.min(4, files.length) }, worker))
  return results
}
class Library {
  #cache = new Map()
  #seen
  #snapshot
  #tail = Promise.resolve()
  constructor(root, id, name, clock) {
    Object.assign(this, { root, id, name, clock })
  }
  async verify() {
    await checkRoot(this.root, this.name, this.id)
  }
  // 同一个库里的读写有确定顺序。失败不阻塞后续写入。
  run(operation) {
    const next = this.#tail.then(() => operation(this))
    this.#tail = next.catch(() => {})
    return next
  }
  async scan(force = false) {
    await this.verify()
    const entries = [],
      warnings = [],
      files = new Map()
    const sources = []
    for (const [folder, pattern, reader] of [
      [journal, /^\d{4}-\d\d-\d\d\.md$/, readJournal],
      ['判断', /^\d{4}-\d\d-\d\d-[0-9a-f-]+\.md$/, readJudgment],
    ]) {
      const dir = join(this.root, folder)
      await directory(dir)
      for (const name of (await readdir(dir)).filter((n) => pattern.test(n)).sort())
        sources.push([folder + '/' + name, reader])
    }
    const chunks = await mapFiles(sources, async ([file, reader]) => {
      const path = join(this.root, file)
      try {
        const stat = await plain(path)
        if (!stat) return null
        const stamp = [stat.mtimeMs, stat.ctimeMs, stat.size, stat.ino].join(':')
        let cached = this.#cache.get(file)
        if (force || cached?.stamp !== stamp) {
          const data = await utf8(path)
          cached = { stamp, digest: hash(data), ...reader(file, data) }
        }
        return cached
      } catch (e) {
        if (!(e instanceof Problem)) throw e
        return { warnings: [file + ' · ' + e.message], entries: [], digest: '' }
      }
    })
    const fingerprint = hash(
      chunks.map((chunk, i) => sources[i][0] + ' ' + (chunk?.digest || '-')).join('\n')
    )
    if (!force && this.#snapshot?.fingerprint === fingerprint && chunks.every((x) => x?.stamp))
      return this.#snapshot
    for (const [i, cached] of chunks.entries()) {
      if (!cached) continue
      files.set(sources[i][0], cached)
      warnings.push(...cached.warnings)
      for (const entry of cached.entries) entries.push(entry)
    }
    this.#cache = files
    const seen = new Set(),
      duplicates = new Set()
    for (const { id } of entries) {
      if (seen.has(id)) duplicates.add(id)
      seen.add(id)
    }
    if (duplicates.size) warnings.push('存在重复的记录编号，已隐藏歧义条目。请检查复制的时间标记。')
    this.#seen = seen
    this.#snapshot = {
      entries: entries
        .filter((x) => !duplicates.has(x.id))
        .reverse()
        .sort((a, b) => b.at.localeCompare(a.at)),
      warnings,
      duplicates,
      fingerprint,
    }
    return this.#snapshot
  }
  async index(force = false, known = '') {
    const snapshot = await this.scan(force)
    const warnings = [...snapshot.warnings]
    const events = await links(this.root, warnings)
    const now = localStamp(this.clock())
    const version = hash(JSON.stringify([this.id, now.slice(0, 10), snapshot.fingerprint, warnings, events]))
    if (!force && version === known) return { library: this.id, version, now, unchanged: true }
    return {
      entries: snapshot.entries,
      warnings,
      events,
      scenarios: this.scenarios,
      now,
      root: this.root,
      library: this.id,
      version,
    }
  }
  requireSource(entries, id, rev) {
    checkId(id)
    const item = entries.find((x) => x.id === id)
    guard(
      item && item.rev === rev,
      item ? '原文已在别处更新。请核对新版后再继续。' : '找不到这条原文。它可能已移动、删除或有重复编号。',
      409,
      { changed: id, current: item ?? null }
    )
    return item
  }
  async record(data) {
    const id = checkId(data.id),
      text = checkText(data.text)
    // 只有沿用旧编号或带引用时才需要重读其他日期。普通新记录只读今天。
    const needScan = !this.#seen || this.#seen.has(id) || data.ref
    const { entries, duplicates } = needScan ? await this.scan() : { entries: [], duplicates: new Set() }
    const prior = entries.find((x) => x.id === id)
    guard(!duplicates.has(id), '编号冲突，请刷新后重试', 409)
    if (prior) {
      guard(
        prior.kind === 'note' && prior.text === text && prior.ref === data.ref && prior.role === data.role,
        '这条记录已保存且内容有变化，请刷新核对。',
        409
      )
      return prior
    }
    const at = localStamp(this.clock())
    const item = { id, text, at }
    if (data.ref) {
      guard(roles.includes(data.role), '请选择这条补记与原话的关系')
      this.requireSource(entries, data.ref, data.rev)
      Object.assign(item, { ref: data.ref, role: data.role, refRev: data.rev })
    }
    const file = journal + '/' + at.slice(0, 10) + '.md'
    const path = join(this.root, file)
    await this.verify()
    await directory(join(this.root, journal))
    const current = await utf8(path)
    guard(!current.includes('<!-- fold:' + id), '当天文件中已存在同一编号，请刷新核对。', 409)
    const block = journalBlock(item, !current, current.includes('\r\n') ? '\r\n' : '\n')
    await append(path, block)
    this.#cache.delete(file)
    this.#seen.add(id)
    await this.verify()
    const saved = readJournal(file, await utf8(path)).entries.filter((x) => x.id === id)
    guard(
      saved.length === 1 &&
        saved[0].text === text &&
        saved[0].ref === item.ref &&
        saved[0].role === item.role,
      '追加时文件被改动，未能核对写入结果。草稿已保留，请检查当天的 Markdown 再重试。',
      409
    )
    return saved[0]
  }
}
