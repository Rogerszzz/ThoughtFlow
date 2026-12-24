import assert from 'node:assert/strict'

export async function exerciseSettings(page, url) {
  const sel = (selector) => page.locator(selector)
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const tabs = sel('.pref-tabs')
  const tab = (name) => tabs.getByRole('link', { name, exact: true }).click()
  await click('系统设置')
  await tabs.waitFor()
  assert.equal(await tabs.getByRole('link').count(), 5)
  await sel('#pref-panel .profiles').waitFor()
  await tab('数据备份')
  await sel('[data-action="retry-settings"]').waitFor()
  assert.equal(await sel('#backup-form').count(), 0)
  assert.equal(page.url(), url + '#settings/backup')
  // Exercise the managed view without replacing real timers or scheduling a backup.
  const route = '**/v2/backup/*'
  let status = { managed: true, daily: '03:30', days: 7, weeks: 4, months: 6 }
  let blocked = true
  const responses = async (r) => {
    if (r.request().url().endsWith('/settings')) {
      if (blocked) return r.fulfill({ status: 409, json: { error: '维护中，请稍后重试' } })
      status = { managed: true, ...r.request().postDataJSON() }
    }
    return r.fulfill({ json: status })
  }
  await page.route(route, responses)
  const viewport = page.viewportSize()
  try {
    await click('重新读取')
    const enabled = sel('#backup-form [name=enabled]')
    assert.ok(await enabled.isChecked())
    const time = sel('#backup-form [name=daily]')
    assert.equal(await time.inputValue(), '03:30')
    await time.fill('05:20')
    await sel('#backup-form [name=weeks]').fill('53')
    await click('保存备份策略')
    assert.ok(await sel('[name=weeks]').evaluate((f) => f.validity.rangeOverflow))
    await sel('#backup-form [name=weeks]').fill('12')
    await click('保存备份策略')
    await sel('#backup-form [role=alert]').filter({ hasText: '维护中' }).waitFor()
    assert.equal(await time.inputValue(), '05:20')
    assert.equal(status.daily, '03:30')
    blocked = false
    await click('保存备份策略')
    await sel('#pref-panel .kind').filter({ hasText: '05:20' }).waitFor()
    assert.deepEqual(status, { managed: true, daily: '05:20', days: 7, weeks: 12, months: 6 })
    await page.reload()
    assert.equal(await time.inputValue(), '05:20')
    await enabled.uncheck()
    assert.equal(await time.isVisible(), false)
    await click('保存备份策略')
    await sel('#pref-panel .kind').filter({ hasText: '已关闭' }).waitFor()
    assert.equal(status.daily, null)
    await page.setViewportSize({ width: 375, height: 812 })
    for (const [label, key, content] of [
      ['图谱刷新', 'graph', '#graph-form'],
      ['导师定时', 'mentor', '#schedule-form'],
      ['MCP 接入', 'mcp', '#remote-url'],
      ['AI 模型', 'models', '.profiles'],
      ['数据备份', 'backup', '#backup-form'],
    ]) {
      await tab(label)
      await sel(content).waitFor()
      assert.equal(page.url(), url + '#settings/' + key)
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 375, label)
    }
  } finally {
    await page.unroute(route, responses)
    await page.setViewportSize(viewport)
  }
  console.log(
    'Passed: settings links, mobile layout, foreground and managed backups, validation and retries'
  )
}
