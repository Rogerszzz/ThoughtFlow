import { join } from 'node:path'
import { serve } from '../lib/server.mjs'
import assert from 'node:assert/strict'

export async function crossing({ page, run, snap, click }) {
  let now = new Date(2026, 7, 6, 14, 10)
  const service = await serve({ data: join(run, '跨主题'), clock: () => now })
  const entry = page.locator('#entry')
  const capture = async (text) => {
    await entry.fill(text)
    await entry.press('Control+Enter')
    await page
      .locator('#list article .ink')
      .filter({ hasText: text.slice(0, 12) })
      .first()
      .waitFor()
  }
  try {
    await page.setViewportSize({ width: 1440, height: 960 })
    await page.goto(service.url)
    const start = '增加轴承预紧能改善端面跳动吗？'
    const via = '激光测头放进低温箱，零漂明显。'
    const latest = '每次换班都发现零漂，尤其是开机后五分钟。'
    await capture(start)
    now = new Date(2026, 7, 14, 10, 40)
    await click('接着记')
    await page.getByLabel('补记关系').selectOption('context')
    await capture(via)
    now = new Date(2026, 7, 28, 17, 18)
    await capture(latest)
    await page.reload()
    await page.locator('.bridge').waitFor()
    await snap('bridge')
    assert.ok((await page.locator('.bridge').innerText()).includes(via))
    assert.ok((await page.locator('.recall h2').innerText()).includes(start))
    await click('先做判断')
    assert.equal(await page.getByLabel('这次的条件', { exact: true }).inputValue(), latest)
    assert.ok(!(await page.locator('body').innerText()).includes(via))
    await click('还说不准')
    await click('展开依据')
    assert.equal(await page.locator('.evidence').count(), 3)
    const quote = page.locator('.evidence').filter({ hasText: '激光测头' })
    await quote.locator('.ink p').evaluate((p) => {
      const range = document.createRange()
      range.setStart(p.firstChild, 0)
      range.setEnd(p.firstChild, 4)
      const selected = window.getSelection()
      selected.removeAllRanges()
      selected.addRange(range)
    })
    await quote.getByRole('button', { name: '取作旧前提' }).click()
    assert.equal(await page.getByLabel('过去的前提', { exact: true }).inputValue(), '激光测头')
    await click('返回')
    await click('放弃本次')
    await click('忽略这次关联')
    await page.locator('.recall').waitFor({ state: 'hidden' })
    await click('撤销')
    await page.locator('.bridge').waitFor()
    await page.setViewportSize({ width: 390, height: 844 })
    await snap('bridge-narrow')
    await click('先做判断')
    await click('跳过预测')
    await page.getByLabel('现在，怎么判断？', { exact: true }).fill('先预热测头，保持预紧不动。')
    await click('预览判断')
    await page.getByRole('button', { name: '存入判断册' }).waitFor()
    assert.equal(await page.locator('.preview-document').getByText('展开前的预测').count(), 0)
    await click('存入判断册')
    await page.locator('dialog .judgment').waitFor()
    assert.ok(
      await page.evaluate(
        () => document.querySelector('dialog').scrollWidth <= document.querySelector('dialog').clientWidth
      )
    )
    await click('关闭')
    const index = await (await fetch(service.url + '/api/personal/index')).json()
    assert.equal(index.entries.filter((x) => x.kind === 'judgment').length, 1)
    console.log('通过：跨主题回想、找回出处、撤销忽略、窄屏跳过预测和存档')
  } finally {
    await service.close()
  }
}
