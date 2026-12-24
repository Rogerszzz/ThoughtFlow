import assert from 'node:assert/strict'

export async function exerciseCredentials(page, url, base) {
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const row = (name) => page.locator('.profiles > div').filter({ hasText: name })
  const profile = row('凭据测试')
  const edit = () => profile.getByRole('button', { name: '编辑' }).click()
  const key = page.locator('#model-form [name=key]')
  const secret = 'fake-browser-profile'
  await click('添加模型')
  await page.locator('#model-form [name=name]').fill('凭据测试')
  await page.locator('#model-form [name=base]').fill(base)
  await page.locator('#model-form [name=model]').fill('first')
  await key.fill(secret)
  await click('保存并使用')
  await profile.getByText('first · 密钥已保存').waitFor()
  await page.reload()
  await profile.getByText('first · 密钥已保存').waitFor()
  assert.match(await row('本机演示').innerText(), /免密钥/)
  const state = await page.request.post(url + 'v2/state', {
    data: {},
    headers: { Origin: new URL(url).origin, 'X-ThoughtFlow': 'local' },
  })
  assert.ok(state.ok())
  assert.doesNotMatch(await state.text(), /fake-browser-/)
  assert.ok(
    await page.evaluate(() =>
      [localStorage, sessionStorage].every((store) => !JSON.stringify(store).includes('fake-browser-'))
    )
  )
  await edit()
  assert.equal(await key.inputValue(), '')
  await page.locator('#model-form [name=model]').fill('second')
  await click('保存并使用')
  await profile.getByText('second · 密钥已保存').waitFor()
  await edit()
  await key.fill('fake-browser-discard')
  await page.locator('#model-form [name=clear]').check()
  assert.equal(await key.inputValue(), '')
  assert.ok(await key.isDisabled())
  await click('保存并使用')
  await profile.getByText('second · 使用环境变量').waitFor()
  await edit()
  await key.fill(secret)
  await page.locator('#model-form [name=base]').fill(base + '/other')
  assert.equal(await key.inputValue(), '')
  await click('保存并使用')
  await profile.getByText('second · 免密钥').waitFor()
  await profile.getByRole('button', { name: '移除' }).click()
  await click('确认移除')
  await profile.waitFor({ state: 'detached' })
  await row('本机演示').getByRole('button', { name: '使用', exact: true }).click()
  await row('本机演示').getByText('当前使用').waitFor()
  console.log('Passed: model key status, no disclosure, blank edit, explicit clear, fallback and removal')
}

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
