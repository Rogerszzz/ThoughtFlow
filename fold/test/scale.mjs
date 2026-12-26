// 只生成虚构记录。独立执行 node fold/test/scale.mjs [记录数] [日期数]。
import { mkdtemp, writeFile, rm } from 'node:fs/promises'
import { join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { mkdir } from 'node:fs/promises'
import { performance } from 'node:perf_hooks'
import { randomUUID } from 'node:crypto'
import assert from 'node:assert/strict'
import { openLibrary } from '../lib/library.mjs'
import { journalBlock, localStamp } from '../lib/format.mjs'
import { preview, saveJudgment } from '../lib/judgments.mjs'
import { createRecall, searchItems } from '../app/recall.mjs'

const count = Number(process.argv[2] || 5000),
  days = Number(process.argv[3] || 365)
assert.ok(Number.isInteger(count) && count > 0 && count <= 50000)
assert.ok(Number.isInteger(days) && days > 0 && days <= 3650 && days <= count)
const dir = fileURLToPath(new URL('../.checks/', import.meta.url))
await mkdir(dir, { recursive: true })
const root = await mkdtemp(join(dir, 'scale-'))
const stats = { count, days }
async function time(name, fn) {
  const before = performance.now()
  const out = await fn()
  stats[name] = Number((performance.now() - before).toFixed(1))
  return out
}
try {
  const lib = await openLibrary(root, 'personal')
  const samples = [
    '直线轴承',
    '键程测试',
    '磁粉探伤',
    '滚动阻力',
    '库仑摩擦',
    '慢启动',
    '接触热阻',
    '校准工装',
    '霍尔偏置',
    '服务队列',
    '带宽分配',
    '评审机制',
    '换向间隙',
    '焦距切换',
    '热端反冲',
    '研究路线',
  ]
  let i = 0
  await time('prepare', async () => {
    for (let day = 0; day < days; day++) {
      let contents = ''
      while (i < Math.floor(((day + 1) * count) / days)) {
        const text =
          `虚构工作台 ` +
          String(i).padStart(6, '0') +
          ' · ' +
          samples[i % samples.length] +
          (i % 11 === 0 ? '的复核条件应该怎样调整？' : '，复查工序 ' + (i % 17) + ' 的设定值。') +
          '\n\n' +
          (i % 29 === 0 ? '先检查 $e_{k} = r_k - y_k$。' : '只改一项，重复三次。')
        const at = localStamp(new Date(2025, 0, 1 + day - days, 9, Math.floor((i % 2400) / 60), i % 60))
        contents += journalBlock({ id: randomUUID(), text, at }, !contents)
        i++
      }
      await writeFile(join(root, '随记', contents.slice(2, 12) + '.md'), contents)
    }
  })
  const first = await time('coldIndex', () => lib.index())
  assert.equal(first.entries.length, count)
  const text = '把换向间隙改小以后，传动端的重复性一定会改善吗？'
  const added = await time('saveNote', () => lib.record({ id: randomUUID(), text }))
  const info = await time('warmIndex', () => lib.index())
  const entries = info.entries
  assert.equal(entries.length, count + 1)
  stats.jsonBytes = Buffer.byteLength(JSON.stringify(info))
  const matches = await time('recall', () => createRecall(entries).matches(added))
  assert.ok(matches.length > 0 || count < 20)
  const found = await time('search', () => searchItems(entries, '000000 直线轴承'))
  assert.equal(found.length, 1)
  const trial = {
    id: randomUUID(),
    question: text,
    answer: '需要看传感器装在传动前还是传动后。',
    sources: [added],
  }
  const view = await time('preview', () => preview(lib, trial))
  await time('saveJudgment', () => saveJudgment(lib, { ...trial, ...view }))
  assert.equal((await lib.index()).entries.length, count + 2)
  console.log('单次计时 ms', JSON.stringify(stats))
} finally {
  assert.ok(resolve(root).startsWith(resolve(dir) + sep + 'scale-'))
  await rm(root, { recursive: true, force: true, maxRetries: 5 })
}
