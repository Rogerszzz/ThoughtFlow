import { chromium } from 'playwright-core'
import { mkdtemp, mkdir, readFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'
import { serve } from '../lib/server.mjs'

const work = fileURLToPath(new URL('../.checks/', import.meta.url))
await mkdir(work, {recursive:true})
const run = await mkdtemp(join(work,'browser-'))
const data = join(run,'试用 资料')
const executablePath = [process.env.FOLD_BROWSER,
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  '/usr/bin/chromium','/usr/bin/google-chrome'].find(x => x && existsSync(x))
if (!executablePath) throw new Error('请用 FOLD_BROWSER 指定 Chrome 或 Edge 可执行文件。')
const context = await chromium.launchPersistentContext(join(run,'profile'),{
  executablePath, timeout:15000, headless:true, viewport:{width:1440,height:960}, locale:'zh-CN', deviceScaleFactor:1,
  args:['--disable-background-networking','--no-first-run','--no-default-browser-check','--disable-sync','--disable-component-update'],
  downloadsPath:join(run,'downloads'), env:{...process.env,TEMP:run,TMP:run,TMPDIR:run}
})
const page = context.pages()[0] || await context.newPage()
const errors=[]
page.setDefaultTimeout(6500)
page.on('pageerror', e=>{ errors.push(e.message);console.error(e.message) })
page.on('console', log=>{if(log.type()==='error') console.error('浏览器', log.text())})
await context.route('**/*',route=>{
  const url=new URL(route.request().url())
  if(url.hostname==='127.0.0.1' && /^181\d\d$/.test(url.port)) return route.continue()
  errors.push('出现外部资源请求 '+url.protocol)
  return route.abort()
})
let service
const snap = async name=>{
  await page.evaluate(()=>document.fonts.ready)
  await page.screenshot({path:resolve(run,name+'.png'),animations:'disabled'})
}
const first = '动作结束得更早，下一步就一定能开始得更早吗？'
const entry=page.locator('#entry')
const click=label=>page.getByRole('button',{name:label,exact:true}).first().click()
const start=async()=>{
  service=await serve({data})
  await page.goto(service.url)
  await entry.waitFor()
}
try {
  console.log('截图和隔离数据', run)
  await start()
  assert.equal(await page.locator('.row').count(),0)
  assert.equal(await entry.evaluate(x=>x===document.activeElement),true)
  await snap('empty')
  await entry.fill(first)
  await entry.press('Control+Enter')
  await page.getByText(first,{exact:true}).first().waitFor()
  assert.equal(await entry.inputValue(),'')
  const index=await (await fetch(service.url+'/api/personal/index')).json()
  assert.equal(index.entries.length,1)
  const path=join(index.root,index.entries[0].file)
  assert.ok((await readFile(path,'utf8')).includes(first))
  await service.close()
  await start()
  assert.ok((await page.locator('#list').innerText()).includes(first))
  await snap('first')
  await click('查看磁盘原文')
  assert.equal(await page.locator('.filepath').textContent(),path)
  await click('关闭')
  await entry.fill('保留 $F=ma$ 和 `PID`，中文测试。')
  await click('预览 Markdown')
  assert.equal(await page.locator('#preview .katex').count(),1)
  await click('记下')
  await page.locator('#list .katex').waitFor()
  await page.keyboard.press('Control+k')
  await page.locator('#query').fill('动作结束')
  await page.locator('#matches button').first().click()
  assert.equal(await page.locator('.row.highlight').count(),1)
  assert.deepEqual(errors,[])
  console.log('通过：空库、快捷记录、原文、重启、公式、搜索')
} catch(error) {
  await snap('failure').catch(()=>{})
  throw error
} finally {
  await context.close()
  await service?.close()
}
