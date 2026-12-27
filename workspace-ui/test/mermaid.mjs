import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'

export async function checkDiagrams(scope, count = 1) {
  const images = scope.locator('.tf-code.tf-mermaid img.tf-diagram[src^="blob:"]')
  await images.nth(count - 1).waitFor()
  assert.equal(await images.count(), count)
  for (const img of await images.all()) {
    await img.scrollIntoViewIfNeeded()
    await img.evaluate((el) => el.decode())
    assert.ok(await img.evaluate((el) => el.naturalWidth > 0 && el.naturalHeight > 0))
  }
}

export async function exerciseMermaid(page, folder) {
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const sel = (target) => page.locator(target)
  const source = sel('#source')
  const preview = sel('#preview')
  const reader = sel('.paper .prose')
  const flow = 'flowchart LR\n  A[浏览器] --> B[Nginx] --> C[工作台]'
  const fence = (text) => '```mermaid\n' + text + '\n```'
  const sequence = '~~~Mermaid\nsequenceDiagram\n  A->>B: 发送请求\n  B-->>A: 返回结果\n~~~'
  const code = '```python\nprint("mermaid")\n```'
  const body = [fence(flow), sequence, code].join('\n\n')
  await page.setViewportSize({ width: 1280, height: 860 })
  await click('首页')
  await click('新建笔记')
  await sel('#name').fill('图表验收')
  await click('开始编辑')
  await sel('#vhost [role=textbox]').waitFor()
  await click('源码')
  await click('插入代码块')
  await sel('#code-search').fill('流程图')
  assert.equal(await sel('#code-language').inputValue(), 'mermaid')
  await sel('#code-text').fill(flow)
  await click('插入到正文')
  assert.equal((await source.inputValue()).trim(), fence(flow))
  await checkDiagrams(preview)
  const first = await preview.locator('.tf-diagram').getAttribute('src')
  await source.fill(fence(flow) + '\n\n补充说明')
  await preview.getByText('补充说明').waitFor()
  await checkDiagrams(preview)
  assert.equal(await preview.locator('.tf-diagram').getAttribute('src'), first)

  // The rendered image remains passive, even for diagrams supplied by others.
  await page.evaluate(() => {
    const create = URL.createObjectURL
    URL.createObjectURL = (blob) => {
      URL.createObjectURL = create
      window.testDiagram = blob.text()
      return create(blob)
    }
  })
  const config = '---\nconfig:\n  htmlLabels: true\n---\n'
  await source.fill(fence(config + flow + '\n  click B "https://example.invalid/" "link"'))
  await preview.locator('code').filter({ hasText: 'click B' }).waitFor({ state: 'attached' })
  await checkDiagrams(preview)
  assert.equal(await preview.locator('.tf-mermaid :is(a, svg, iframe, script)').count(), 0)
  const safe = await page.evaluate(async () => {
    const svg = await window.testDiagram
    delete window.testDiagram
    const doc = new DOMParser().parseFromString(svg, 'image/svg+xml')
    return [...doc.querySelectorAll('text')].some((label) => label.textContent.includes('Nginx')) &&
      !doc.querySelector('parsererror, a, image, script, foreignObject, [onclick], [href]')
  })
  assert.ok(safe)

  // Only the failing block falls back to source. The suite also rejects external requests.
  for (const text of [
    'flowchart TD\n  A[未闭合',
    'flowchart LR\n  A@{ img: "https://example.invalid/private.png", label: "外链" }',
  ]) {
    await source.fill([fence(text), sequence].join('\n\n'))
    const failed = preview.locator('.tf-mermaid').first()
    await failed.locator('pre > code').filter({ hasText: text }).waitFor()
    await failed.locator('.tf-diagram-error').waitFor()
    assert.equal(await failed.locator('img').count(), 0)
    await checkDiagrams(preview)
  }
  await source.fill(body)
  await checkDiagrams(preview, 2)
  assert.equal(await preview.locator('.tf-diagram-error').count(), 0)
  assert.equal(await source.inputValue(), body)
  await click('保存到文件')
  await sel('#editor').waitFor({ state: 'hidden' })
  await checkDiagrams(reader, 2)
  assert.equal(await reader.locator('code.language-python').textContent(), 'print("mermaid")\n')
  const details = reader.locator('.tf-mermaid details').first()
  await details.locator('summary').click()
  await details.locator('pre > code').waitFor()
  assert.equal(await details.locator('pre > code').textContent(), flow + '\n')
  assert.ok((await readFile(join(folder, '图表验收.md'), 'utf8')).endsWith(body))

  await page.setViewportSize({ width: 390, height: 844 })
  await page.reload()
  await checkDiagrams(reader, 2)
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390)
  const wide = reader.locator('.tf-mermaid').nth(1)
  await wide.getByRole('button', { name: '适应宽度' }).click()
  assert.ok(await wide.locator('.tf-diagram-view').evaluate((el) => el.scrollWidth <= el.clientWidth))
  await wide.getByRole('button', { name: '原始大小' }).click()
  assert.ok(await wide.locator('.tf-diagram-view').evaluate((el) => el.scrollWidth > el.clientWidth))
  await click('编辑笔记')
  assert.equal(await source.inputValue(), body)
  await checkDiagrams(preview, 2)
  await click('取消编辑')
  console.log('Passed: Mermaid source preview, error isolation, reader, mobile and Markdown preservation')
}
