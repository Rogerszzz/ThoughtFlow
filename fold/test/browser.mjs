import { chromium } from 'playwright-core'
import { mkdtemp, mkdir, readFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'
import { serve } from '../lib/server.mjs'
import { challenges } from './challenges.mjs'
import { technical } from './technical.mjs'
import { crossing } from './bridge.mjs'
import { followUp } from './follow-up.mjs'
import { largeBrowser } from './large-browser.mjs'

const work = fileURLToPath(new URL('../.checks/', import.meta.url))
await mkdir(work, { recursive: true })
const run = await mkdtemp(join(work, 'browser-'))
const data = join(run, '试用 资料')
console.log('截图和隔离数据', run)
const executablePath = [
  process.env.FOLD_BROWSER,
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  '/usr/bin/chromium',
  '/usr/bin/google-chrome',
].find((x) => x && existsSync(x))
if (!executablePath) throw new Error('请用 FOLD_BROWSER 指定 Chrome 或 Edge 可执行文件。')
const context = await chromium.launchPersistentContext(join(run, 'profile'), {
  executablePath,
  timeout: 15000,
  headless: true,
  viewport: { width: 1440, height: 960 },
  locale: 'zh-CN',
  deviceScaleFactor: 1,
  args: [
    '--disable-background-networking',
    '--no-first-run',
    '--no-import',
    '--no-default-browser-check',
    '--disable-sync',
    '--disable-component-update',
  ],
  downloadsPath: join(run, 'downloads'),
  env: { ...process.env, TEMP: run, TMP: run, TMPDIR: run },
})
const page = context.pages()[0] || (await context.newPage())
const errors = []
const interruptions = []
page.setDefaultTimeout(6500)
page.on('pageerror', (e) => {
  errors.push(e.message)
  console.error(e.message)
})
page.on('console', (log) => {
  if (log.type() === 'error' && !log.text().startsWith('Failed to load resource:')) errors.push(log.text())
})
page.on('response', (res) => {
  if (res.status() < 400) return
  const path = new URL(res.url()).pathname
  if (res.status() === 409) interruptions.push('409 ' + path)
  else errors.push(res.status() + ' ' + path)
})
page.on('requestfailed', (req) => {
  if (req.failure()?.errorText === 'net::ERR_ABORTED' && req.resourceType() !== 'fetch') return
  interruptions.push('中断 ' + new URL(req.url()).pathname)
})
await context.route('**/*', (route) => {
  const url = new URL(route.request().url())
  if (url.hostname === '127.0.0.1' && /^181\d\d$/.test(url.port)) return route.continue()
  errors.push('出现外部资源请求 ' + url.protocol)
  return route.abort()
})
let service
const snap = async (name) => {
  await page.evaluate(() => document.fonts.ready)
  if (name !== 'failure') await page.locator('#toast.show').waitFor({ state: 'hidden', timeout: 8500 })
  const fullPage = ['turning', 'compare', 'people', 'custom-calc'].includes(name)
  await page.screenshot({ path: resolve(run, name + '.png'), animations: 'disabled', fullPage })
}
const first = '动作结束得更早，下一步就一定能开始得更早吗？'
const entry = page.locator('#entry')
const click = (label) => page.getByRole('button', { name: label, exact: true }).first().click()
const start = async () => {
  service = await serve({ data })
  await page.goto(service.url)
  await entry.waitFor()
}
try {
  await start()
  assert.equal(await page.locator('.row').count(), 0)
  assert.equal(await entry.evaluate((x) => x === document.activeElement), true)
  await snap('empty')
  await entry.fill(first)
  await entry.press('Control+Enter')
  await page.getByText(first, { exact: true }).first().waitFor()
  assert.equal(await entry.inputValue(), '')
  const index = await (await fetch(service.url + '/api/personal/index')).json()
  assert.equal(index.entries.length, 1)
  const path = join(index.root, index.entries[0].file)
  assert.ok((await readFile(path, 'utf8')).includes(first))
  await service.close()
  await start()
  assert.ok((await page.locator('#list').innerText()).includes(first))
  await snap('first')
  await click('查看磁盘原文')
  assert.equal(await page.locator('.filepath').textContent(), path)
  await click('关闭')
  await entry.fill('保留 $F=ma$ 和 `PID`，中文测试。')
  await click('预览 Markdown')
  assert.equal(await page.locator('#preview .katex').count(), 1)
  await click('记下')
  await page.locator('#list .katex').waitFor()
  await page.keyboard.press('Control+k')
  await page.locator('#query').fill('动作结束')
  await page.locator('#matches button').first().click()
  assert.equal(await page.locator('.row.highlight').count(), 1)
  assert.deepEqual(errors, [])
  console.log('通过：空库、快捷记录、原文、重启、公式、搜索')
  await page.goto(service.url + '/demo/')
  await page.getByRole('heading', { name: '用五分钟，走过三周' }).waitFor()
  await snap('demo')
  await click('先做判断')
  await page.getByLabel('我的预测', { exact: true }).fill('乙会先开始，因为它稳定得快。')
  const problem = await page.locator('body').innerText()
  assert.ok(problem.includes('35 ms') && !problem.includes('评审会上') && !problem.includes('max(80'))
  await snap('predict')
  await click('展开依据')
  await page.locator('[data-output="甲"]').waitFor()
  assert.deepEqual(await page.locator('output').allTextContents(), ['115', '103'])
  await snap('baseline')
  await click('代入 120')
  assert.deepEqual(await page.locator('output').allTextContents(), ['120', '120'])
  assert.match(await page.locator('.calc-code').innerText(), /等待 = 120/)
  await click('找变化点')
  await page.locator('[data-trial="114"]').click()
  assert.deepEqual(await page.locator('output').allTextContents(), ['115', '114'])
  await snap('turning')
  await click('留作对照')
  await click('返回已选值')
  assert.deepEqual(await page.locator('output').allTextContents(), ['120', '120'])
  await page
    .getByLabel('现在，怎么判断？', { exact: true })
    .fill('两种都要到 120 ms。只改进本轴不会使下一步提前。')
  await page
    .getByLabel('下一步怎么验证（可选）', { exact: true })
    .fill('把等待轴调到 110 ms，记录第一帧启动信号。')
  await page.evaluate(() => window.scrollTo(0, 0))
  await snap('compare')
  await click('预览判断')
  await page.getByRole('button', { name: '存入判断册' }).waitFor()
  await snap('review')
  await click('存入判断册')
  await page.locator('dialog .judgment').waitFor()
  await snap('judgment')
  await click('关闭')
  const demo = await (await fetch(service.url + '/api/demo/index')).json()
  const saved = demo.entries.find((x) => x.kind === 'judgment')
  assert.equal(saved.sources.length, 4)
  assert.ok(!saved.sources.some((x) => x.role === 'open'))
  assert.ok(saved.prediction.startsWith('乙会'))
  assert.ok(saved.calculation.includes('等待 = 120'))
  assert.equal((await (await fetch(service.url + '/api/personal/index')).json()).entries.length, 2)
  await page.goto(service.url + '/demo/')
  await click('团队交流')
  await click('先做判断')
  await click('还说不准')
  await click('展开依据')
  await page.locator('.evidence').first().waitFor()
  assert.equal(await page.locator('.evidence').count(), 4)
  await page.locator('summary').filter({ hasText: '如果一次只改' }).click()
  await page.locator('[data-pick-old="0"]').click()
  await page.locator('[data-pick-new="0"]').click()
  assert.match(await page.locator('.trial-text').textContent(), /保留/)
  await snap('people')
  await click('留作验证问题')
  const savedProbe = page.getByLabel('我的验证问题', { exact: true })
  await savedProbe.fill('先把参与人数固定。')
  await page.locator('summary').filter({ hasText: '如果一次只改' }).click()
  await click('追加验证问题')
  assert.match(await savedProbe.inputValue(), /^先把参与人数固定。\n/)
  await page.getByLabel('过去的前提', { exact: true }).fill('')
  assert.ok(await savedProbe.isVisible())
  await savedProbe.fill('')
  await click('返回')
  await click('放弃本次')
  await page.setViewportSize({ width: 390, height: 844 })
  await snap('narrow-demo')
  await page.goto(service.url)
  await entry.waitFor()
  await snap('narrow')
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
  assert.deepEqual(errors, [])
  console.log('通过：三周演练、预测遮蔽、参数代入、引用快照、管理情境与窄屏')
  await service.close()
  await challenges({ page, run, snap, click })
  await technical({ page, run, snap, click })
  await crossing({ page, run, snap, click })
  await followUp({ page, run, snap, click })
  if (process.argv.includes('--large')) await largeBrowser({ page, run, snap, click })
  assert.deepEqual(interruptions, [
    '409 /api/personal/record',
    '409 /api/personal/save',
    '中断 /api/personal/record',
    '409 /api/personal/preview',
  ])
  assert.deepEqual(errors, [])
} catch (error) {
  await snap('failure').catch(() => {})
  throw error
} finally {
  await context.close()
  await service?.close()
}
