import { test } from 'node:test'
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { join, resolve, sep } from 'node:path'
import { mkdtemp, readFile, writeFile, rm, mkdir, link } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { openLibrary } from '../lib/library.mjs'
import { serve } from '../lib/server.mjs'

async function sandbox(t) {
  const base = resolve(tmpdir())
  const dir = await mkdtemp(join(base, 'fold-虚构 演练-'))
  t.after(async () => {
    assert.ok(resolve(dir).startsWith(base + sep + 'fold-虚构 演练-'))
    await rm(dir, { recursive: true, force: true, maxRetries: 5 })
  })
  return dir
}
const phrase = '动作结束得更早，下一步就一定能开始得更早吗？'
test('空库、按日合并、重启、跨午夜，可直接读 Markdown', async (t) => {
  const root = await sandbox(t)
  let now = new Date(2026, 4, 11, 23, 59, 59)
  const lib = await openLibrary(root, 'personal', () => now)
  assert.deepEqual((await lib.index()).entries, [])
  const one = await lib.record({ id: randomUUID(), text: phrase })
  const two = await lib.record({ id: randomUUID(), text: '```c\n## 不是标记\n```\n$F=ma$ 🛠️' })
  assert.equal(one.file, '随记/2026-05-11.md')
  assert.equal(one.file, two.file)
  assert.ok((await readFile(join(root, one.file), 'utf8')).includes(phrase))
  now = new Date(2026, 4, 12, 0, 0, 1)
  const three = await lib.record({ id: randomUUID(), text: '再想一下' })
  const reopened = await openLibrary(root, 'personal')
  assert.deepEqual(
    (await reopened.index()).entries.map((x) => x.id),
    [three.id, two.id, one.id]
  )
  assert.equal(three.file, '随记/2026-05-12.md')
})
test('重试去重、同一毫秒内的并发追加、外部 CRLF 与 BOM', async (t) => {
  const root = await sandbox(t)
  const lib = await openLibrary(root, 'personal')
  const msg = { id: randomUUID(), text: phrase }
  const one = await lib.record(msg)
  const path = join(root, one.file)
  const original = '\ufeff' + (await readFile(path, 'utf8')).replaceAll('\n', '\r\n')
  await writeFile(path, original)
  await Promise.all(
    [msg, ...Array.from({ length: 24 }, (_, i) => ({ id: randomUUID(), text: '记录 ' + i }))].map((item) =>
      lib.run((x) => x.record(item))
    )
  )
  assert.equal((await lib.index()).entries.length, 25)
  assert.ok((await readFile(path, 'utf8')).startsWith(original))
  await assert.rejects(lib.record({ ...msg, text: '写错了' }), { status: 409 })
})
test('源文件先改过时，旧版本不能补写；草稿可独立另存', async (t) => {
  const root = await sandbox(t)
  const lib = await openLibrary(root, 'personal')
  const note = await lib.record({ id: randomUUID(), text: phrase })
  const path = join(root, note.file)
  const outside = (await readFile(path, 'utf8')).replace(phrase, '外部修订')
  await writeFile(path, outside)
  const draft = { id: randomUUID(), text: '我的草稿' }
  await assert.rejects(lib.record({ ...draft, ref: note.id, rev: note.rev, role: 'corrects' }), {
    status: 409,
  })
  assert.equal(await readFile(path, 'utf8'), outside)
  await lib.record(draft)
  assert.ok((await readFile(path, 'utf8')).startsWith(outside))
})
test('拒绝现有未知目录，拒绝把演示库当作个人库', async (t) => {
  const root = await sandbox(t)
  await mkdir(join(root, '原有内容'))
  await assert.rejects(openLibrary(root, 'personal'), { status: 409 })
  const sub = join(root, '新目录')
  await openLibrary(sub, 'demo')
  await assert.rejects(openLibrary(sub, 'personal'), { status: 409 })
})
test('本机服务端口冲突时顺延，拦截跨站和跨库写入', async (t) => {
  const a = await serve({ data: await sandbox(t) })
  t.after(() => a.close())
  const b = await serve({ data: await sandbox(t) })
  t.after(() => b.close())
  assert.match(a.url, /^http:\/\/127\.0\.0\.1:181\d\d$/)
  assert.notEqual(a.url, b.url)
  const api = a.url + '/api/personal/'
  const { library } = await (await fetch(api + 'index')).json()
  const send = (origin, id = library) =>
    fetch(api + 'record', {
      method: 'POST',
      headers: { origin, 'content-type': 'application/json', 'x-fold': '1' },
      body: JSON.stringify({ id: randomUUID(), text: phrase, library: id }),
    })
  assert.equal((await send(b.url)).status, 403)
  assert.equal((await send(a.url, 'wrong')).status, 409)
  assert.equal((await send(a.url)).status, 200)
  assert.equal((await (await fetch(api + 'index')).json()).entries.length, 1)
  assert.equal((await (await fetch(b.url + '/api/personal/index')).json()).entries.length, 0)
})

test('同一资料库重复启动被拦截，关闭后可以再次打开', async (t) => {
  const data = await sandbox(t)
  const a = await serve({ data })
  t.after(() => a.close())
  await assert.rejects(
    async () => {
      const duplicate = await serve({ data })
      await duplicate.close()
    },
    { status: 409 }
  )
  await a.close()
  const b = await serve({ data })
  await b.close()
})
test('运行时目录标记被替换时，停止读取及普通追加', async (t) => {
  const dir = await sandbox(t)
  const lib = await openLibrary(dir, 'personal')
  const note = await lib.record({ id: randomUUID(), text: '已有原话' })
  const before = await readFile(join(dir, note.file))
  await writeFile(join(dir, '.fold.json'), JSON.stringify({ kind: 'demo', format: 1, id: randomUUID() }))
  await assert.rejects(lib.index(), { status: 409 })
  await assert.rejects(lib.record({ id: randomUUID(), text: '禁止追加' }), { status: 409 })
  assert.deepEqual(await readFile(join(dir, note.file)), before)
})
test('无变化时不重发正文，外部修改有新版本，衍生文件异常仍可阅读', async (t) => {
  const dir = await sandbox(t)
  const lib = await openLibrary(dir, 'personal')
  const item = await lib.record({ id: randomUUID(), text: phrase })
  const info = await lib.index()
  const same = await lib.index(false, info.version)
  assert.equal(same.unchanged, true)
  assert.equal(same.entries, undefined)
  const path = join(dir, item.file)
  const old = await readFile(path, 'utf8')
  await writeFile(path, old.replace(phrase, '新的文字'))
  const changed = await lib.index(false, info.version)
  assert.equal(changed.entries[0].text, '新的文字')
  await writeFile(join(dir, '对照关系.jsonl'), new Uint8Array([255, 255, 255]))
  const snapshot = await lib.index()
  assert.equal(snapshot.entries.length, 1)
  assert.match(snapshot.warnings[0], /无法读取/)
})

test('拒绝硬链接，不能从库外引入或改写其他资料', async (t) => {
  const data = await sandbox(t)
  const root = join(data, '空白库')
  const lib = await openLibrary(root, 'personal', () => new Date(2026, 9, 3, 10, 0))
  const other = join(data, '隔离区外的虚构文件.md')
  await writeFile(other, '仅用于本测试的虚构占位文字')
  try {
    await link(other, join(root, '随记', '2026-10-03.md'))
  } catch (error) {
    if (['EPERM', 'ENOSYS', 'EOPNOTSUPP', 'ENOTSUP'].includes(error.code)) {
      return t.skip('当前卷或运行沙箱不允许建立硬链接，请在支持硬链接的文件系统复测')
    }
    throw error
  }
  const info = await lib.index()
  assert.deepEqual(info.entries, [])
  assert.ok(info.warnings[0].includes('链接'))
  await assert.rejects(lib.record({ id: randomUUID(), text: '不要写入链接' }), { status: 409 })
  assert.equal(await readFile(other, 'utf8'), '仅用于本测试的虚构占位文字')
})
test('相同编号的两条原话不自动归并，错误标记有明确提示', async (t) => {
  const root = await sandbox(t)
  const lib = await openLibrary(root, 'personal')
  const x = await lib.record({ id: randomUUID(), text: '带宽测量' })
  const path = join(root, x.file)
  const body = await readFile(path, 'utf8')
  await writeFile(path, body + body)
  const info = await lib.index()
  assert.equal(info.entries.length, 0)
  assert.ok(info.warnings.some((w) => w.includes('重复')))
  await assert.rejects(lib.record({ id: x.id, text: '带宽测量' }), { status: 409 })
  assert.equal(await readFile(path, 'utf8'), body + body)
})
test('空内容、超长输入、保留注释均不落盘', async (t) => {
  const root = await sandbox(t)
  const lib = await openLibrary(root, 'personal')
  for (const text of [' \n\t ', 'x'.repeat(40001), '<!-- fold:foo -->']) {
    await assert.rejects(lib.record({ id: randomUUID(), text }), { status: 400 })
  }
  assert.deepEqual((await lib.index()).entries, [])
})
