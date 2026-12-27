import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'

export async function exerciseBreaks(page, folder) {
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const sel = (target) => page.locator(target)
  const pane = sel('#vhost [role=textbox]')
  const source = sel('#source')
  const lines = ['控制器状态', '**已就绪**', '等待指令']
  const paragraph = lines.join('  \n')
  const table = '| 项目 | 状态<br/>详情 |\n| --- | --- |\n| A | 第一行<br />**第二行**<br>第三行 |\n| B | 输入 |'
  const disk = () => readFile(join(folder, '换行验收.md'), 'utf8')
  const save = async () => {
    await click('保存到文件')
    await sel('#editor').waitFor({ state: 'hidden' })
  }

  await page.setViewportSize({ width: 1280, height: 860 })
  await click('首页')
  await click('新建笔记')
  await sel('#name').fill('换行验收')
  await click('开始编辑')
  await pane.click()
  for (const [i, text] of lines.entries()) {
    if (i) await page.keyboard.press('Shift+Enter')
    await page.keyboard.insertText(text)
  }
  await click('源码')
  assert.equal(await source.inputValue(), paragraph)
  const raw = paragraph + '\n\n' + table
  await source.fill(raw)
  await sel('#preview td strong').waitFor()
  assert.equal(await sel('#preview tbody br').count(), 2)
  await click('即时渲染')
  await pane.locator('td strong').waitFor()
  assert.ok(await sel('#editor-alert').isHidden())
  await save()
  await sel('.paper td strong').waitFor()
  assert.ok((await disk()).endsWith(raw))
  assert.equal(await sel('.paper .prose p br').count(), 2)
  assert.equal(await sel('.paper th br').count(), 1)
  assert.equal(await sel('.paper td br').count(), 2)
  assert.doesNotMatch(await sel('.paper .prose').innerText(), /<br/i)

  await page.setViewportSize({ width: 390, height: 844 })
  await click('编辑笔记')
  const cell = pane.locator('td').last()
  await cell.click()
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  await page.keyboard.insertText('**确认**')
  await page.keyboard.press('Shift+Enter')
  await page.keyboard.insertText('完成')
  await save()
  await sel('.paper td').last().filter({ hasText: '完成' }).waitFor()
  assert.equal(await sel('.paper td').last().locator('br').count(), 2)
  const result = await disk()
  assert.ok(result.includes(paragraph))
  assert.ok(result.includes('输入<br />**确认**<br />完成'))
  assert.doesNotMatch(result, /&lt;br/)
  console.log('Passed: Markdown hard breaks and multiline table cells on desktop and mobile')
}
