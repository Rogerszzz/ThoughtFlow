import assert from 'node:assert/strict'

// Only the temporary local workspace is used. No requests are sent to the displayed origin.
export async function exerciseRemote(page, url) {
  const sel = (query) => page.locator(query)
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const dialog = sel('#popup[open]')
  const previous = page.viewportSize()
  await page.goto(url + '#review')
  const route = '**/v2/remote/status'
  const disabled = (r) => r.fulfill({ json: { enabled: false } })
  await page.route(route, disabled)
  try {
    await click('MCP 接入')
    await click('查看启用步骤')
    await dialog.locator('.remote-command').waitFor()
    assert.equal(await dialog.locator('#remote-pair').count(), 0)
    await click('关闭')
  } finally {
    await page.unroute(route, disabled)
  }
  await page.reload()
  await click('新建令牌')
  assert.equal(await dialog.locator('#rv-issue [name=remote]').isChecked(), false)
  await click('关闭')
  await click('配置配对')
  await dialog.locator('#remote-pair').waitFor()
  assert.equal(await sel('#remote-url').textContent(), 'https://mcp.example.com/mcp')
  assert.equal(
    await sel('#remote-pair [name=redirect_uri]:checked').inputValue(),
    'http://127.0.0.1:35432/callback'
  )
  const checked = async () =>
    sel('#remote-pair [name=scopes]:checked').evaluateAll((inputs) =>
      inputs.map((el) => el.value).sort()
    )
  assert.deepEqual(await checked(), ['notes', 'submit'])
  await sel('#remote-pair [value=notes]').uncheck()
  await click('生成一次性配对码')
  await dialog.locator('#remote-error').waitFor()
  await sel('#remote-pair [value=notes]').check()
  await page.setViewportSize({ width: 390, height: 844 })
  assert.ok(await dialog.evaluate((d) => d.scrollWidth <= d.clientWidth))
  await click('生成一次性配对码')
  await dialog.locator('#remote-code').waitFor()
  assert.match(await dialog.locator('dl').innerText(), /https:\/\/mcp\.example\.com\/oauth\/authorize/)
  // Do not export the actual pairing code to the test runner or logs.
  assert.ok(
    await sel('#remote-code').evaluate(
      (el) =>
        el.readOnly &&
        el.value.length > 0 &&
        [localStorage, sessionStorage].every((store) => !JSON.stringify(store).includes(el.value))
    )
  )
  await page.keyboard.press('Escape')
  await sel('#remote-code').waitFor({ state: 'detached' })
  await page.setViewportSize(previous)
  console.log('Passed: remote access setup, callback, scope defaults, one-time pairing and code cleanup')
}
