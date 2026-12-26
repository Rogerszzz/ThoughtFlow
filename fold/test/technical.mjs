import assert from 'node:assert/strict'
import { join } from 'node:path'
import { readFile } from 'node:fs/promises'
import { serve } from '../lib/server.mjs'

export async function technical({page,run,snap,click}) {
  const options={data:join(run,'技术验证'),clock:()=>new Date(2026,5,8,10,32,8)}
  let service=await serve(options)
  const index=async()=>await (await fetch(service.url+'/api/personal/index')).json()
  const entry=page.locator('#entry')
  try {
    await page.setViewportSize({width:1440,height:960})
    await page.goto(service.url)
    await entry.waitFor()
    // 模拟 IME 编辑态的按键，不向系统输入法或剪贴板发送事件。
    await entry.fill('为什么一阶惯性环节会出现相位滞后？')
    await entry.dispatchEvent('keydown',{key:'Enter',ctrlKey:true,isComposing:true,bubbles:true})
    assert.equal((await index()).entries.length,0)
    await entry.press('Control+Enter')
    await page.locator('#list article').first().waitFor()
    const first=await index()
    const original=first.entries[0]
    const file=join(first.root,original.file)
    const raw=await readFile(file,'utf8')
    await click('修订这句')
    assert.equal(await entry.inputValue(),original.text)
    await entry.fill('为什么一阶低通滤波器在截止频率处出现相位滞后？')
    await click('补记')
    await page.getByRole('heading',{name:'另存一条修订'}).waitFor()
    assert.equal((await index()).entries.length,1)
    await click('追加修订')
    await page.getByText('有修订').first().waitFor()
    assert.ok((await readFile(file,'utf8')).startsWith(raw))
    assert.equal((await index()).entries[0].role,'corrects')
    await click('问题簿')
    assert.equal(await page.locator('.question-row').count(),1)
    await click('随手记')
    const body=[
      '用 $H(s)=1/(1+\\tau s)$ 核对相位响应，令 $\\omega_c = 1/\\tau$。',
      '',
      '$$',
      '\\angle H(j\\omega) = -\\arctan(\\omega \\tau)',
      '$$',
      '',
      '```python',
      'phase = -atan(omega * tau)',
      '```',
      ''
    ].join('\n')
    await entry.fill(body)
    await entry.press('Control+End')
    await click('引用本地资料')
    const ref='试验\\虚构信号台\\扫频 01.csv'
    await page.getByLabel('文件或目录路径').fill(ref)
    await page.getByLabel('定位说明（可选）',{exact:true}).fill('第 36 行')
    await click('插入引用')
    assert.ok((await entry.inputValue()).endsWith('第 36 行 · `'+ref+'`'))
    await click('预览 Markdown')
    assert.equal(await page.locator('#preview .katex').count(),3)
    assert.equal(await page.locator('#preview pre').count(),1)
    assert.equal(await page.locator('#preview .ref-code').getAttribute('data-id'),ref)
    await click('记下')
    await page.locator('#list .katex-display').waitFor()
    await snap('technical')
    await page.keyboard.press('Control+k')
    await page.locator('#query').fill('扫频 tau')
    assert.equal(await page.locator('#matches .result').count(),1)
    await click('关闭')
    const code='```txt\n'+Array.from({length:30},(_,i)=>'## 试验 '+i).join('\n')+'\n```'
    await entry.fill(code)
    await entry.press('Control+Enter')
    await click('展开全文')
    assert.match(await page.locator('.long-note').innerText(), /试验 29/)
    await click('收起全文')
    await entry.fill('<b>按原文显示</b>\n![不要联网](https://example.invalid/picture.png)')
    await click('记下')
    await page.locator('.row .reference').first().waitFor()
    assert.equal(await page.locator('.row .ink img,.row .ink b').count(),0)
    await page.setViewportSize({width:360,height:780})
    await page.reload()
    await entry.waitFor()
    const width=await page.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth])
    assert.equal(width[0],width[1])
    await snap('narrow-content')
    console.log('通过：中文编辑态、预览后追加修订、行间公式、代码、本地引用、长文与外部资源隔离')
    await page.setViewportSize({width:1366,height:870})
    await entry.fill('随着批量增加，外购和自制哪个成本更低？')
    await entry.press('Control+End')
    await click('插入可调算式')
    await page.locator('#sheet-input').fill('# 结果单位：元\n件数 = 10  # 单位：件\n自制 = 40 + 5 * 件数\n外购 = 8 * 件数')
    assert.match(await page.locator('#sheet-values').innerText(),/自制 = 90/)
    await click('插入随记')
    await entry.press('Control+Enter')
    await page.locator('#list .row').first().getByText(/随着批量/).waitFor()
    await page.locator('#list .row').first().getByRole('button',{name:'换个条件'}).click()
    await page.getByLabel('这次的条件',{exact:true}).fill('订单改为 20 件。')
    await page.getByLabel('我的预测',{exact:true}).fill('自制的固定成本有机会被摊薄。')
    await click('展开依据')
    await click('代入 20')
    assert.match(await page.locator('.parameter').innerText(),/原值 10 件/)
    assert.match(await page.locator('.calc-result').innerText(),/单位 元/)
    assert.deepEqual(await page.locator('output').allTextContents(),['140','160'])
    await click('找变化点')
    assert.equal(await page.locator('[data-trial="13"]').count(),1)
    assert.equal(await page.locator('[data-trial="14"]').count(),1)
    await snap('custom-calc')
    await page.getByLabel('现在，怎么判断？',{exact:true}).fill('在给定模型和 20 件条件下，自制总额更低。')
    await click('预览判断')
    await click('存入判断册')
    await page.locator('dialog .judgment').waitFor()
    await service.close()
    service=await serve(options)
    await page.goto(service.url)
    await click('判断册')
    await page.locator('#list .row').first().getByRole('button',{name:'换个条件'}).click()
    await page.getByLabel('这次的条件',{exact:true}).fill('数量减少到 9 件。')
    await click('跳过预测')
    await click('代入 9')
    assert.deepEqual(await page.locator('output').allTextContents(),['85','72'])
    await click('返回')
    await click('放弃本次')
    console.log('通过：自写成本模型，跨过取样点后排序改变，重启再代入另一批量')
  } finally {await service.close()}
}
