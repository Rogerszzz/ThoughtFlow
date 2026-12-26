import { randomUUID } from 'node:crypto'
import { writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { performance } from 'node:perf_hooks'
import assert from 'node:assert/strict'
import { journalBlock, localStamp } from '../lib/format.mjs'
import { serve } from '../lib/server.mjs'

export async function largeBrowser({ page, run, snap, click }) {
  const now = new Date(2026, 10, 11, 12)
  const service = await serve({ data: join(run, '大量虚构资料'), clock: () => now })
  try {
    const size = 50000
    const names = [
      '敏捷排期',
      '电机相序',
      '样品工装',
      '电感辨识',
      '热传递',
      '接触阻抗',
      '温控回差',
      '会议目标',
      '航向估计',
      '线束布置',
      '码盘对准',
      '间歇采样',
      '曝光补偿',
      '缓冲队列',
      '测试先决项',
      '观察窗口',
      '并发上限',
      '机构设计',
    ]
    let earliest = ''
    for (let day = 0; day < 1000; day++) {
      let raw = '',
        at
      for (let i = 0; i < 50; i++) {
        const id = randomUUID(),
          n = day * 50 + i
        if (n === 0) earliest = id
        at = localStamp(new Date(2026, 10, 11 - 1000 + day, 9, 10 + i))
        const text =
          '虚构记录 ' +
          String(n).padStart(6, '0') +
          ' · ' +
          names[n % names.length] +
          (n % 13 === 0 ? '的验收前提可以沿用吗？' : '，先用条件 ' + (n % 37) + ' 复测。')
        raw += journalBlock({ id, at, text }, !raw)
      }
      await writeFile(join(service.root, 'personal', '随记', at.slice(0, 10) + '.md'), raw)
    }
    await page.setViewportSize({ width: 1366, height: 820 })
    const t0 = performance.now()
    await page.goto(service.url)
    const entry = page.locator('#entry')
    await entry.waitFor({ timeout: 20000 })
    const t1 = performance.now()
    await entry.fill('机构设计变更后，要补一次全行程测试吗？')
    const t2 = performance.now()
    await entry.press('Control+Enter')
    await page
      .locator('#list .row')
      .first()
      .getByText('机构设计变更后，要补一次全行程测试吗？', { exact: true })
      .waitFor()
    const t3 = performance.now()
    await page.keyboard.press('Control+k')
    await page.locator('#query').fill('000000 敏捷排期')
    await page.locator('#matches button').first().click()
    await page.locator('#n-' + earliest + '.highlight').waitFor()
    const t4 = performance.now()
    assert.ok((await page.locator('.row').count()) <= 30)
    await snap('oldest')
    await click('回到最新')
    assert.match(await page.locator('#list .row').first().innerText(), /全行程/)
    await click('更早的记录')
    assert.ok((await page.locator('.row').count()) <= 30)
    await click('较新的记录')
    await click('问题簿')
    await page.locator('#filter').fill('电机相序')
    assert.ok((await page.locator('.question-row').count()) > 0)
    console.log(
      '大库 UI（毫秒，含浏览器操作）',
      JSON.stringify({
        size,
        first: Math.round(t1 - t0),
        record: Math.round(t3 - t2),
        jump: Math.round(t4 - t3),
      })
    )
  } finally {
    await service.close()
  }
}
