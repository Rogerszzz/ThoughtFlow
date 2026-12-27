// Run from workspace-ui after npm run build. Uses only a disposable local vault.
import { exerciseGraph, exerciseCatalog } from './graph.mjs'
import { exerciseImages } from './images.mjs'
import { exerciseCode } from './code.mjs'
import { exerciseBreaks } from './breaks.mjs'
import { exerciseMermaid } from './mermaid.mjs'
import { exerciseRemote } from './remote.mjs'
import { exerciseReviews } from './reviews.mjs'
import { exerciseCredentials, exerciseSettings } from './settings.mjs'
import { exerciseTrash } from './trash.mjs'
import { chromium } from 'playwright'
import { spawn, execFileSync } from 'node:child_process'
import { once } from 'node:events'
import assert from 'node:assert/strict'
import { mkdtemp, mkdir, readFile, writeFile, rename, rm, access } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { tmpdir } from 'node:os'

const sandbox = await mkdtemp(join(tmpdir(), 'thoughtflow-browser-'))
const root = join(sandbox, 'workspace')
const cwd = resolve('..')
const python = process.env.PYTHON || 'python'
const cmd = ['-m', 'thoughtflow', '--root', root, 'workspace']
const env = {
  ...process.env,
  PYTHONUTF8: '1',
  XDG_CONFIG_HOME: join(sandbox, 'config'),
  THOUGHTFLOW_BASE_URL: 'http://127.0.0.1:1/v1',
  THOUGHTFLOW_API_KEY: 'fake-browser-environment',
}
const folder = join(root, 'knowledge')
let server, browser, provider
try {
  await mkdir(root)
  execFileSync(python, [...cmd, 'init'], { cwd, env })
  const port = execFileSync(
    python,
    ['-c', "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1])"],
    { cwd, env, encoding: 'utf8' }
  ).trim()
  execFileSync(
    python,
    [
      'scripts/remote_mcp.py',
      'configure',
      '--root',
      root,
      '--origin',
      'https://mcp.example.com',
      '--port',
      port,
      '--redirect-uri',
      'http://127.0.0.1:35432/callback',
    ],
    { cwd, env }
  )
  const a = join(folder, '四阶轨迹.md'),
    b = join(folder, '输入整形.md')
  const initial =
    '\ufeff---\r\n# 用户注释\r\ntags: [轨迹]\r\n---\r\n\r\n## Snap\r\n\r\n参见 [[输入整形#实例|整形]] 与 [另一入口](输入整形.md)。\r\n\r\n$$\r\ns(t)=x^4\r\n$$\r\n\r\n末行'
  server = spawn(python, [...cmd, 'serve', '--no-browser', '--port', '0'], {
    cwd,
    env,
    stdio: ['ignore', 'pipe', 'inherit'],
  })
  const url = await new Promise((resolve, reject) => {
    let msg = ''
    const timer = setTimeout(() => reject(Error('web server did not start')), 15000)
    server.once('error', reject)
    server.once('exit', () => {
      clearTimeout(timer)
      reject(Error('web server stopped'))
    })
    server.stdout.on('data', (chunk) => {
      msg += chunk
      const address = msg.match(/http:\/\/127\.0\.0\.1:\d+\//)
      if (address) {
        clearTimeout(timer)
        resolve(address[0])
      }
    })
  })
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined })
  const p = await browser.newPage({ viewport: { width: 1380, height: 860 }, locale: 'zh-CN' })
  p.setDefaultTimeout(9000)
  const errors = []
  p.on('pageerror', (e) => errors.push(e.message))
  p.on('console', (msg) => {
    if (msg.text().includes('Content Security Policy')) errors.push(msg.text())
  })
  // The reverse proxy only forwards local JSON POSTs, even for binary responses.
  // Observe requests before interception so mocked and deferred routes are checked too.
  p.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (!path.includes('/v2/')) return
    const headers = request.headers()
    if (
      request.method() !== 'POST' ||
      headers['x-thoughtflow'] !== 'local' ||
      headers['content-type']?.split(';')[0].trim().toLowerCase() !== 'application/json'
    )
      errors.push('Invalid workspace request ' + request.method() + ' ' + path)
  })
  await p.route('**/*', (route) => {
    const target = route.request().url()
    if (target.startsWith(url) || target.startsWith('data:') || target.startsWith('blob:' + url))
      return route.continue()
    errors.push('Unexpected network request ' + target)
    return route.abort()
  })
  const click = (name) => p.getByRole('button', { name, exact: true }).click()
  const inside = (selector) => p.locator(selector)
  const wait = (selector) => p.waitForSelector(selector)
  const disk = () => readFile(a, 'utf8')

  await p.goto(url)
  await wait('.home .first')
  assert.equal(await inside('.point').count(), 0)
  await writeFile(a, initial)
  await writeFile(b, '## 实例\n\n机械振动')
  await click('同步目录')
  await wait('.net .point')
  assert.equal(await inside('.net line').count(), 0)
  await wait('.map-status.stale')
  await click('立即刷新图谱')
  await wait('.net line')
  assert.equal(await inside('.point').count(), 2)
  assert.equal(await inside('.net line').count(), 1)
  await click('放大')
  await p.getByText('125%', { exact: true }).waitFor()
  const point = inside('.point[aria-label="四阶轨迹.md"]')
  const before = await point.getAttribute('transform')
  const dot = await point.locator('.dot').boundingBox()
  await p.mouse.move(dot.x + 5, dot.y + 5)
  await p.mouse.down()
  await p.mouse.move(dot.x + 20, dot.y + 12, { steps: 4 })
  await p.mouse.up()
  await p.waitForFunction(
    (prev) =>
      document.querySelector('.point[aria-label="四阶轨迹.md"]')?.getAttribute('transform') !== prev,
    before
  )
  await point.locator('.dot').click()
  await wait('.paper .katex')
  assert.equal(await inside('article a.internal').count(), 2)
  const original = await disk()
  assert.equal(original.replace(/id: nt_[a-f0-9]{32}\r\n/, ''), initial)
  await click('编辑笔记')
  await wait('#vhost .vditor-ir .katex-display')
  await inside('#vhost .vditor-ir .katex-display').click()
  const formula = inside('#vhost .vditor-ir code[data-type="math-block"]')
  await formula.waitFor({ state: 'visible' })
  await formula.evaluate((el) => getSelection().selectAllChildren(el))
  await p.keyboard.insertText('s(t)=x^5')
  await click('查看改动')
  await inside('.diff .add').filter({ hasText: 's(t)=x^5' }).first().waitFor()
  await click('关闭')
  await click('保存到文件')
  await inside('#editor').waitFor({ state: 'hidden' })
  assert.equal(await disk(), original.replace('x^4', 'x^5'))
  await inside('.paper a.internal').first().click()
  await inside('.paper h1').filter({ hasText: '输入整形' }).waitFor()
  await wait('.related .row')
  await click('首页')
  await wait('.home .point')
  assert.equal(await inside('.pct').innerText(), '125%')
  await mkdir(join(folder, '动力学'))
  await rename(b, join(folder, '动力学', '整形技术.md'))
  await click('立即刷新图谱')
  await wait('.point[aria-label="动力学/整形技术.md"]')
  await wait('.map-status:not(.stale)')
  assert.equal(await inside('.net line').count(), 1)
  await wait('.reading [title="动力学/整形技术.md"]')
  await point.locator('.dot').click()
  await wait('.paper a.internal')
  assert.equal(await inside('.issue').count(), 2)

  await click('编辑笔记')
  await wait('#vhost .vditor-ir .katex-display')
  await click('源码')
  await inside('#source').fill('保留网页草稿')
  const external = (await disk()) + '\r\nVS Code 外部更新'
  await writeFile(a, external)
  await inside('#source').press('Control+s')
  await wait('.diff .remove')
  assert.ok((await inside('.diff').innerText()).includes('VS Code 外部更新'))
  assert.equal(await inside('#source').inputValue(), '保留网页草稿')
  assert.equal(await disk(), external)
  await click('手动合并')
  assert.ok((await inside('#disk').inputValue()).includes('VS Code 外部更新'))
  const merged = (await inside('#disk').inputValue()) + '\n' + (await inside('#draft').inputValue())
  await inside('#draft').fill(merged)
  await click('确认合并，返回编辑器')
  assert.equal(await disk(), external)
  await click('保存到文件')
  await inside('#editor').waitFor({ state: 'hidden' })
  assert.equal(await disk(), external + '\r\n保留网页草稿')
  await click('首页')
  await wait('.home .point')
  await click('新建笔记')
  await inside('#name').fill('观测')
  await inside('#folder').fill('实验/已验证')
  await click('开始编辑')
  const newFile = join(folder, '实验', '已验证', '观测.md')
  await assert.rejects(access(newFile))
  const area = inside('#vhost .vditor-ir [contenteditable="true"]').first()
  await area.click()
  await p.keyboard.insertText('网页创建')
  await p.keyboard.press('Enter')
  await click('插入公式')
  await inside('#latex').fill('v(t)=2t')
  await click('插入到正文')
  await click('插入双链')
  await inside('#wiki-search').fill('整形技术')
  await inside('#options button').first().click()
  await click('源码')
  assert.match(await inside('#source').inputValue(), /\$\$\nv\(t\)=2t\n\$\$/)
  await click('保存到文件')
  await wait('.paper h1:text-is("观测")')
  await wait('.paper a.internal')
  await wait('.related [title="动力学/整形技术.md"]')
  assert.equal(await inside('.mini .net line').count(), 0)
  const saved = await readFile(newFile, 'utf8')
  assert.match(saved, /^---\nid: nt_[a-f0-9]{32}\n---\n/)
  assert.ok(saved.includes('[[整形技术]]'))
  await click('搜索笔记')
  await inside('#query').fill('网页创建')
  await wait('#matches button[title="实验/已验证/观测.md"]')
  await click('关闭')
  await click('首页')
  await wait('.home .point')
  await p.setViewportSize({ width: 390, height: 844 })
  await p.reload()
  await wait('.map .point')
  assert.equal(await inside('.point').count(), 3)
  assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), 390)
  await click('新建笔记')
  await inside('#name').fill('移动端')
  await click('开始编辑')
  await wait('#vhost .vditor-ir [contenteditable=true]')
  await click('源码')
  await inside('#source').fill('移动端内容')
  await click('保存到文件')
  await wait('.paper h1:text-is("移动端")')
  assert.ok((await readFile(join(folder, '移动端.md'), 'utf8')).endsWith('移动端内容'))

  provider = spawn(python, ['examples/demo_model.py', '--port', '0'], {
    cwd,
    env,
    stdio: ['ignore', 'pipe', 'inherit'],
  })
  const [chunk] = await once(provider.stdout, 'data')
  const base = chunk.toString().trim()
  assert.ok(base.startsWith('http://127.0.0.1:'))
  await p.setViewportSize({ width: 1330, height: 820 })
  await click('AI 导师')
  await click('配置模型')
  await click('添加模型')
  await inside('[name=name]').fill('本机演示')
  await inside('[name=base]').fill(base)
  await inside('[name=model]').fill('demo')
  await click('保存并使用')
  await inside('#pref-panel .profiles').filter({ hasText: '本机演示' }).waitFor()
  await exerciseCredentials(p, url, env.THOUGHTFLOW_BASE_URL)
  await click('AI 导师')
  await p.getByRole('button', { name: '立即分析' }).waitFor()
  await exerciseGraph(p, folder)
  await click('AI 导师')
  await click('立即分析')
  assert.equal(await inside('#allow-text').isChecked(), false)
  await inside('#allow-text').check()
  await click('发送并分析')
  await wait('.reports .advice')
  assert.match(await inside('.reports .advice').first().innerText(), /演示建议/)
  assert.match(await inside('.reports').innerText(), /读取 [1-3] 篇全文/)
  await click('设置')
  assert.equal(await inside('#schedule-text').isChecked(), false)
  await inside('#when').fill('19:35')
  await click('确认启用')
  await p.getByText('每天 19:35 · 北京时间').waitFor()
  await p.reload()
  await p.getByText('每天 19:35 · 北京时间').waitFor()
  await click('暂停计划')
  await p.getByText('尚未启用').waitFor()
  await click('AI 导师')
  await click('分析历史')
  await wait('#popup summary')
  await click('关闭')
  await click('首页')
  await wait('.home .point')
  assert.match(await inside('.topic').innerText(), /AI 导师/)
  await click('查看方向')
  await inside('#popup .refs button').first().click()
  await wait('.paper .prose')
  await click('问这篇笔记')
  await inside('#ask-text').fill('从原文解释这个主题')
  await click('发送问题')
  await wait('#conversation .source-note')
  await inside('#ask-text').fill('请举个例子')
  await click('发送问题')
  await p.getByText(/已带入 1 轮对话/).waitFor()
  await click('关闭')
  assert.equal(await disk(), external + '\r\n保留网页草稿')
  assert.equal(await inside('iframe[sandbox]').count(), 0)
  await exerciseReviews(p, url, folder)
  await exerciseTrash(p, folder)
  await exerciseRemote(p, url)
  await exerciseCatalog(p, folder)
  await exerciseSettings(p, url)
  await exerciseImages(p, folder, python)
  await exerciseCode(p, folder)
  await exerciseBreaks(p, folder)
  await exerciseMermaid(p, folder)
  assert.deepEqual(errors, [])
  console.log(
    'Passed: graph, Vditor, CRLF/BOM, rename, merge, search, mobile, model setup, mentor, schedule, Q&A'
  )
} finally {
  if (provider && provider.exitCode === null) provider.kill()
  await browser?.close()
  if (server && server.exitCode === null) {
    const stopped = once(server, 'exit')
    server.kill()
    await stopped
  }
  await rm(sandbox, { recursive: true, force: true })
}
