import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtemp, rm, readFile, mkdir, cp } from 'node:fs/promises'
import { join, resolve, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { once } from 'node:events'

const repo = fileURLToPath(new URL('../../', import.meta.url))
const checks = join(repo, 'fold', '.checks')
const win = process.platform === 'win32'
async function boot(data, demo = false, cwd = repo) {
  // 只允许在刚刚复制到验证目录的空白副本里测试默认库。
  if (!data) assert.ok(resolve(cwd).startsWith(resolve(checks) + sep + 'portable-'))
  const args = ['--no-browser', ...(data ? ['--data', relative(cwd, data)] : [])]
  const proc = win
    ? spawn('cmd.exe', ['/d', '/c', demo ? 'Example.cmd' : 'Start.cmd', ...args], {
        cwd,
        windowsHide: true,
      })
    : spawn(process.execPath, ['fold/start.mjs', ...args, ...(demo ? ['--demo'] : [])], { cwd })
  let log = '',
    stopped = false
  const ended = once(proc, 'close').then(([code]) => {
    stopped = true
    return code
  })
  proc.stdout.setEncoding('utf8')
  proc.stderr.setEncoding('utf8')
  proc.stderr.on('data', (part) => {
    log += part
  })
  let timer
  try {
    const url = await new Promise((res, rej) => {
      timer = setTimeout(() => rej(new Error('启动超时 ' + log)), 12000)
      proc.on('error', rej)
      proc.stdout.on('data', (part) => {
        log += part
        const found = log.match(/http:\/\/127\.0\.0\.1:181\d{2}\/(?:demo\/)?/)
        if (found) res(found[0])
      })
      ended.then((code) => rej(new Error('启动器提前退出 ' + code + ' ' + log)))
    })
    return {
      url,
      stop: async () => {
        if (!stopped) proc.stdin.end('q\n')
        const code = await ended
        assert.equal(code, 0, log)
      },
    }
  } catch (e) {
    if (!stopped) proc.stdin.end('q\n')
    throw e
  } finally {
    clearTimeout(timer)
  }
}
test('从仓库根目录运行正式入口，关停并重启，个人库和演示库分离', { timeout: 35000 }, async (t) => {
  await mkdir(checks, { recursive: true })
  const run = await mkdtemp(join(checks, 'launcher-'))
  const data = join(run, '验证 目录')
  t.after(async () => {
    assert.ok(resolve(run).startsWith(resolve(checks) + sep + 'launcher-'))
    await rm(run, { recursive: true, force: true, maxRetries: 3 })
  })
  const first = await boot(data)
  const text = '集成测试 · 虚构摆锤停住之后为何还有读数？'
  try {
    assert.equal(new URL(first.url).pathname, '/')
    const home = await fetch(first.url)
    assert.equal(home.status, 200)
    assert.match(await home.text(), /折页/)
    const info = await (await fetch(first.url + 'api/personal/index')).json()
    assert.equal(info.entries.length, 0)
    assert.equal(resolve(info.root), resolve(data, 'personal'))
    const out = await fetch(first.url + 'api/personal/record', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: new URL(first.url).origin, 'X-Fold': '1' },
      body: JSON.stringify({ id: randomUUID(), library: info.library, text }),
    })
    assert.equal(out.status, 200)
    const item = await out.json()
    assert.ok((await readFile(join(info.root, item.file), 'utf8')).includes(text))
  } finally {
    await first.stop()
  }
  const second = await boot(data)
  try {
    const items = (await (await fetch(second.url + 'api/personal/index')).json()).entries
    assert.deepEqual(
      items.map((x) => x.text),
      [text]
    )
  } finally {
    await second.stop()
  }
  const demo = await boot(data, true)
  try {
    const { origin, pathname } = new URL(demo.url)
    assert.equal(pathname, '/demo/')
    const info = await (await fetch(origin + '/api/demo/index')).json()
    assert.equal(info.scenarios.length, 3)
    assert.ok(info.entries.every((x) => x.text !== text))
    const personal = await (await fetch(origin + '/api/personal/index')).json()
    assert.equal(personal.entries.length, 1)
  } finally {
    await demo.stop()
  }
})

test('仅凭运行文件从空白副本起步，带着原话、关系和判断搬到新目录', { timeout: 35000 }, async (t) => {
  await mkdir(checks, { recursive: true })
  const run = await mkdtemp(join(checks, 'portable-'))
  t.after(async () => {
    assert.ok(resolve(run).startsWith(resolve(checks) + sep + 'portable-'))
    await rm(run, { recursive: true, force: true, maxRetries: 3 })
  })
  const isolated = join(run, '折页 离线版')
  await mkdir(join(isolated, 'fold'), { recursive: true })
  for (const name of ['Start.cmd', 'Example.cmd', 'fold/app', 'fold/lib', 'fold/start.mjs']) {
    await cp(join(repo, name), join(isolated, name), { recursive: true, force: false, errorOnExist: true })
  }
  const first = await boot(null, false, isolated)
  const source = join(isolated, 'fold', '.local')
  let saved
  try {
    const read = async () => (await fetch(first.url + 'api/personal/index')).json()
    const info = await read()
    assert.equal(info.entries.length, 0)
    assert.equal(resolve(info.root), resolve(source, 'personal'))
    for (const file of [
      'main.mjs',
      'vendor/markdown-it.min.js',
      'vendor/katex.min.css',
      'vendor/fonts/KaTeX_Main-Regular.woff2',
    ]) {
      const res = await fetch(first.url + file)
      assert.equal(res.status, 200)
      assert.ok((await res.arrayBuffer()).byteLength > 100)
    }
    const post = async (action, data) => {
      const res = await fetch(first.url + 'api/personal/' + action, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Origin: new URL(first.url).origin, 'X-Fold': '1' },
        body: JSON.stringify({ ...data, library: info.library }),
      })
      const response = await res.json()
      assert.equal(res.status, 200, response.error)
      return response
    }
    const a = await post('record', { id: randomUUID(), text: '换用铜片能减小热阻吗？' })
    const b = await post('record', { id: randomUUID(), text: '表面粗糙度改变后，接触热阻升高。' })
    await post('link', { a: a.id, b: b.id, aRev: a.rev, bRev: b.rev, role: 'context' })
    const draft = {
      id: randomUUID(),
      question: a.text,
      answer: '先保持表面状态相同，再比较材料。',
      sources: [
        { id: a.id, rev: a.rev },
        { id: b.id, rev: b.rev, role: 'context' },
      ],
    }
    const { at, revision } = await post('preview', draft)
    await post('save', { ...draft, at, revision })
    saved = await read()
    assert.equal(saved.entries.length, 3)
    assert.equal(saved.events.length, 1)
  } finally {
    await first.stop()
  }
  const copy = join(run, '备份 后重新打开')
  await cp(source, copy, { recursive: true, force: false, errorOnExist: true })
  const restored = await boot(copy)
  try {
    const info = await (await fetch(restored.url + 'api/personal/index')).json()
    assert.equal(resolve(info.root), resolve(copy, 'personal'))
    assert.equal(info.library, saved.library)
    assert.deepEqual(info.entries, saved.entries)
    assert.deepEqual(info.events, saved.events)
    assert.deepEqual(info.warnings, [])
  } finally {
    await restored.stop()
  }
})
