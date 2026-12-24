// Invoked by tests/benchmark.py with a private local server and a synthetic workspace.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const [url, size] = process.argv.slice(2)
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/)
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined })
try {
  const page = await browser.newPage({ viewport: { width: 1380, height: 860 }, locale: 'zh-CN' })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/*', (route) =>
    route.request().url().startsWith(url) ? route.continue() : route.abort()
  )
  page.setDefaultTimeout(90000)
  await page.goto(url)
  // The Python fixture puts up to 500 notes in each directory.
  const folder = page.locator('#rail [data-dir="目录000"]')
  const count = Math.min(Number(size), 500)
  // Both UIs draw the map synchronously in the same turn as the navigation rail.
  await page.locator('.home .net .point[transform]').first().waitFor()
  const start = await folder.evaluate((button) => {
    const time = performance.now()
    button.click()
    return time
  })
  const selector = '#main .listing .row[data-note]'
  await page.locator(selector).first().waitFor()
  const results = await page.evaluate(
    async ({ selector, start }) => {
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      const end = performance.now()
      return {
        home_ms: Math.round(start),
        folder_ms: Math.round(end - start),
        rows: document.querySelectorAll(selector).length,
        dom_elements: document.getElementsByTagName('*').length,
      }
    },
    { selector, start }
  )
  const pages = page.locator('#page-number')
  assert.equal(Number(await folder.locator('small').textContent()), count)
  if (await pages.count()) {
    assert.equal(results.rows, 60)
    assert.equal(Number(await pages.getAttribute('max')), Math.ceil(count / 60))
  } else {
    assert.equal(results.rows, count)
  }
  assert.deepEqual(errors, [])
  console.log(JSON.stringify({ chromium: browser.version(), ...results }))
} finally {
  await browser.close()
}
