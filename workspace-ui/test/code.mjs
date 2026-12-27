import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'

export async function exerciseCode(page, folder) {
  const sel = (target) => page.locator(target)
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const disk = () => readFile(join(folder, '代码示例.md'), 'utf8')
  const source = sel('#source')
  const samples = [
    ['nginx', 'server {\n    listen 80;\n    server_name <host>;\n}'],
    ['python', 'for x in data:\n    print(x)'],
    ['c', '#include <stdio.h>'],
    ['cpp', 'std::vector<int> v;'],
    ['', 'echo "<b>plain</b>"'],
  ]
  const body = '开头 `<i>data:</i>`\n\n' +
    samples.map(([id, text]) => '```' + id + '\n' + text + '\n```').join('\n\n') + '\n\n尾段'
  await page.setViewportSize({ width: 1280, height: 860 })
  await click('新建笔记')
  await sel('#name').fill('代码示例')
  await click('开始编辑')
  await sel('#vhost [role=textbox]').waitFor()
  await click('源码')
  await source.fill(body + '\n\n<span>保留原文</span>')
  await click('即时渲染')
  await sel('#editor-alert').filter({ hasText: /第 \d+ 行.*HTML/ }).waitFor()
  assert.ok(await source.isVisible())
  await source.fill(body)
  await sel('#preview .language-nginx .hljs-attribute').first().waitFor()
  assert.equal(await sel('#preview .tf-code b').count(), 0)
  await click('即时渲染')
  const ir = '#vhost .vditor-ir__preview'
  await sel(ir + ' .hljs-attribute').first().waitFor()
  assert.ok(await sel('#editor-alert').isHidden())
  assert.deepEqual(await sel(ir + ' .tf-language').allInnerTexts(), ['Nginx', 'Python', 'C', 'C++', '纯文本'])
  for (const [id, example] of samples.slice(0, 4)) {
    const code = sel(ir + ' code.language-' + id)
    assert.ok(await code.locator('[class^="hljs-"]').count())
    assert.equal(await code.textContent(), example + '\n')
  }
  await sel(ir + ' .tf-language').last().click()
  await sel('#code-search').fill('bash')
  await click('应用语言')
  await click('源码')
  const changed = body.replace('```\necho', '```bash\necho')
  assert.equal(await source.inputValue(), changed)
  await sel('#preview .language-bash').waitFor()
  await sel('#preview .tf-language').last().click()
  await sel('#code-language').selectOption('')
  await click('应用语言')
  assert.equal(await source.inputValue(), body)
  await click('即时渲染')
  await click('保存到文件')
  await sel('.paper .language-nginx .hljs-attribute').first().waitFor()
  assert.ok((await disk()).endsWith(body))
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'], { origin: new URL(page.url()).origin })
  await sel('.paper .tf-copy').first().click()
  await sel('.paper .tf-copy').first().filter({ hasText: '已复制' }).waitFor()
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), samples[0][1] + '\n')
  await page.context().clearPermissions()

  await page.setViewportSize({ width: 390, height: 844 })
  await click('编辑笔记')
  await sel(ir + ' .hljs-attribute').first().waitFor()
  await sel('#vhost [role=textbox] > p').last().click()
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  await click('插入代码块')
  await sel('#code-search').fill('C＋＋')
  assert.equal(await sel('#code-language').inputValue(), 'cpp')
  await sel('#code-text').fill('#include <vector>\n')
  await sel('#code-text').press('Tab')
  await page.keyboard.insertText('std::vector<int> x;')
  await click('插入到正文')
  const added = '#include <vector>\n    std::vector<int> x;'
  const last = sel(ir + ' .language-cpp').last()
  await last.locator('.hljs-meta').waitFor()
  assert.equal(await last.textContent(), added + '\n')
  assert.ok(await sel('#editor').evaluate((el) => el.scrollWidth <= el.clientWidth))
  await click('源码')
  const updated = await source.inputValue()
  assert.ok(updated.startsWith(body) && updated.includes('```cpp\n' + added + '\n```'))
  await source.press('Control+End')
  await click('插入代码块')
  await sel('#code-text').fill('def hello(name):\n    print(f"Hello {name}")')
  await click('识别语言')
  assert.equal(await sel('#code-language').inputValue(), 'python')
  await sel('#code-language').selectOption('nginx')
  await sel('#code-text').fill('location / { return 204; }')
  await click('插入到正文')
  const final = await source.inputValue()
  assert.ok(final.includes('```nginx\nlocation / { return 204; }\n```'))
  await click('保存到文件')
  await sel('#editor').waitFor({ state: 'hidden' })
  await sel('.paper .language-nginx').filter({ hasText: 'return 204' }).waitFor()
  assert.ok((await disk()).endsWith(final))
  console.log('Passed: code guards, picker, preview, clipboard, insertion, mobile, Markdown preservation')
}
