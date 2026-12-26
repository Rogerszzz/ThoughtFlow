import { test } from 'node:test'
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { join, resolve, sep } from 'node:path'
import { mkdtemp, readFile, writeFile, rm, readdir, unlink } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { openLibrary } from '../lib/library.mjs'
import { link } from '../lib/links.mjs'
import { preview, saveJudgment } from '../lib/judgments.mjs'
import { example } from '../lib/example.mjs'
import { createRecall, questionOf, searchItems } from '../app/recall.mjs'
import { sheet, extractSheet } from '../app/calc.mjs'

async function setup(t) {
  const base = resolve(tmpdir()),
    root = await mkdtemp(join(base, 'fold-think-'))
  t.after(async () => {
    assert.ok(resolve(root).startsWith(base + sep + 'fold-think-'))
    await rm(root, { recursive: true, force: true, maxRetries: 5 })
  })
  const lib = await openLibrary(join(root, 'personal'), 'personal')
  return { root, lib }
}
const note = (lib, text) => lib.record({ text, id: randomUUID() })
const pair = (a, b, role) => ({ a: a.id, aRev: a.rev, b: b.id, bRev: b.rev, role })
const decision = (a, b) => ({
  id: randomUUID(),
  question: a.text,
  condition: '换成柔性支承',
  prediction: '模态向低频移动',
  answer: '仍需扫频验证',
  before: '刚性底板',
  next: '独立测一次相位差',
  sources: [
    { id: a.id, rev: a.rev },
    { id: b.id, rev: b.rev, role: 'open' },
  ],
})
test('只展示字面相同的依据，排除高频空话，支持中文、多词和英文型号', () => {
  const entries = [
    '把风扇改为间歇送风，结露会减少吗？',
    '送风停止后，边缘反而先结露。',
    '项目时间变短',
    '操作时间变短',
    '采集 PID 输出的差分',
    '请检查 pid 限幅',
    '核对 Rapid 值',
  ].map((text, i) => ({ id: String(i), text, at: String(i), kind: 'note' }))
  const recall = createRecall(entries)
  assert.equal(recall.matches(entries[1])[0].item.id, '0')
  assert.ok(
    recall.matches(entries[1])[0].words.includes('送风') ||
      recall.matches(entries[1])[0].words.includes('结露')
  )
  assert.deepEqual(recall.matches(entries[2]), [])
  assert.deepEqual(
    recall.matches(entries[4]).map((x) => x.item.id),
    ['5']
  )
  assert.equal(searchItems(entries, 'ｐｉｄ 差分').length, 1)
  assert.equal(
    questionOf({ text: '```js\nok ? x : y\n```\n控制量足够吗？后面是以前的判断。' }),
    '控制量足够吗？'
  )
})
test('关联可拒绝、恢复、改判；不改原话，不串演示库', async (t) => {
  const { root, lib } = await setup(t)
  const a = await note(lib, '每周交流是不是都需要准备一个新主题？')
  const b = await note(lib, '交流记录显示，同一个主题也能深入。')
  const path = join(lib.root, a.file)
  const raw = await readFile(path)
  const candidates = async () => {
    const { entries, events } = await lib.index()
    return createRecall(entries, events)
  }
  assert.equal((await candidates()).matches(b).length, 1)
  await link(lib, pair(a, b, 'dismiss'))
  assert.equal((await candidates()).matches(b).length, 0)
  await link(lib, pair(a, b, 'reset'))
  assert.equal((await candidates()).matches(b).length, 1)
  await link(lib, pair(a, b, 'against'))
  await link(lib, pair(a, b, 'open'))
  assert.equal((await candidates()).links(a.id)[0].role, 'open')
  assert.deepEqual(await readFile(path), raw)
  const demo = await example(root)
  const info = await demo.index()
  assert.equal(info.scenarios.length, 3)
  assert.equal(info.entries.filter((x) => x.kind === 'judgment').length, 0)
  const model = info.entries.map((x) => extractSheet(x.text)).find(Boolean)
  assert.deepEqual(
    sheet(model).outputs.map((x) => x.value),
    [115, 103]
  )
  assert.deepEqual(
    sheet(model, { 等待: 120 }).outputs.map((x) => x.value),
    [120, 120]
  )
  assert.equal((await lib.index()).entries.length, 2)
  assert.deepEqual((await (await example(root)).index()).entries, info.entries)
})
test('预览不落笔、正文可编辑、重复确认幂等、原话消失后快照仍可读', async (t) => {
  const { lib } = await setup(t)
  const a = await note(lib, '底板变薄会改变共振峰吗？')
  const b = await note(lib, '刚性底板\n\n重复测量只有一组')
  const data = decision(a, b)
  const shown = await preview(lib, data)
  const args = { ...data, at: shown.at, revision: shown.revision }
  assert.deepEqual(await readdir(join(lib.root, '判断')), [])
  await assert.rejects(saveJudgment(lib, { ...args, answer: '改了答案' }), { status: 409 })
  const result = await saveJudgment(lib, args)
  assert.equal(result.sources[1].text, b.text)
  assert.equal(result.answer, data.answer)
  assert.deepEqual((await saveJudgment(lib, args)).id, result.id)
  const path = join(lib.root, result.file)
  assert.equal(await readFile(path, 'utf8'), shown.markdown)
  await unlink(join(lib.root, a.file))
  await writeFile(path, shown.markdown.replace(data.answer, '在外部修订过的结论'))
  const info = await (await openLibrary(lib.root, 'personal')).index()
  assert.equal(info.entries.length, 1)
  assert.equal(info.entries[0].sources[1].text, b.text)
  assert.equal(info.entries[0].answer, '在外部修订过的结论')
})
test('预览后外部改写或移除来源，保留原文件并拒绝过期确认', async (t) => {
  const { lib } = await setup(t)
  const a = await note(lib, '固定频率合适吗？')
  const b = await note(lib, '传感器上次出现尖峰。')
  const path = join(lib.root, b.file)
  const data = decision(a, b)
  const { at, revision } = await preview(lib, data)
  const original = (await readFile(path, 'utf8')).replace('尖峰', '平峰')
  await writeFile(path, original)
  await assert.rejects(
    saveJudgment(lib, { ...data, at, revision }),
    (e) => e.status === 409 && e.extra.changed === b.id
  )
  assert.equal(await readFile(path, 'utf8'), original)
  assert.deepEqual(await readdir(join(lib.root, '判断')), [])
  await unlink(path)
  await assert.rejects(preview(lib, data), { status: 409 })
})

test('借亲手关联的中间观察带回旧问，外部改动或待核实关系不跨过去', async (t) => {
  const { lib } = await setup(t)
  const q = await note(lib, '增加轴承预紧能改善端面跳动吗？')
  const via = await lib.record({
    text: '激光测头放进低温箱，零漂明显。',
    ref: q.id,
    rev: q.rev,
    role: 'context',
    id: randomUUID(),
  })
  const recent = await note(lib, '每次换班都发现零漂，尤其是开机后五分钟。')
  const { entries } = await lib.index()
  const recall = createRecall(entries)
  assert.ok(!recall.matches(recent).some((x) => x.item.id === q.id))
  const tip = recall.echo(recent)
  assert.equal(tip.item.id, q.id)
  assert.equal(tip.via.id, via.id)
  assert.ok(tip.words.includes('零漂'))
  const changed = entries.map((x) => (x === q || x.id === q.id ? { ...x, rev: '新版' } : x))
  assert.notEqual(createRecall(changed).echo(recent)?.item.id, q.id)
  assert.notEqual(createRecall(entries, [pair(q, via, 'open')]).echo(recent)?.item.id, q.id)
  assert.notEqual(createRecall(entries, [pair(q, recent, 'dismiss')]).echo(recent)?.item.id, q.id)
})

test('撤销忽略保留原反例的方向与版本，更新过的关系不会被迟到的撤销覆盖', async (t) => {
  const { lib } = await setup(t)
  const root = await note(lib, '换一个隔离片会更安静吗？')
  const source = await note(lib, '对比实验的频谱里峰值升高了。')
  const original = await link(lib, pair(root, source, 'against'))
  const ignored = await link(lib, pair(source, root, 'dismiss'))
  const restored = await link(lib, { ...pair(source, root, 'reset'), undo: ignored.id })
  assert.equal(restored.role, 'against')
  assert.equal(restored.a, root.id)
  assert.equal(restored.aRev, original.aRev)
  const newer = await link(lib, pair(root, source, 'open'))
  await assert.rejects(link(lib, { ...pair(source, root, 'reset'), undo: ignored.id }), { status: 409 })
  assert.equal((await lib.index()).events[0].id, newer.id)
})
