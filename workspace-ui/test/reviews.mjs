import assert from 'node:assert/strict'
import { access, readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { checkDiagrams } from './mermaid.mjs'

export async function exerciseReviews(page, url, folder) {
  const sel = (selector) => page.locator(selector)
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const tab = async (name) => {
    await sel(`[data-state="${name}"]`).click()
    await sel(`[data-state="${name}"][aria-pressed=true]`).waitFor()
  }
  const inspect = async (text) => {
    await sel('.rv-row').filter({ hasText: text }).first().click()
    await sel('#popup[open] .rv-dialog').waitFor()
  }
  const closed = () => sel('#popup').waitFor({ state: 'hidden' })
  await click('草稿审核')
  await sel('.rv-empty').waitFor()
  assert.equal(await sel('[data-rv="demo"]').count(), 0)
  await click('MCP 接入')
  await click('新建令牌')
  await sel('#rv-issue [name=name]').fill('轨迹助手')
  const memory = sel('#rv-issue [value=memory]')
  assert.equal(await memory.isChecked(), false)
  await memory.check()
  await click('生成令牌')
  const secret = await sel('#rv-secret').inputValue()
  assert.ok(secret.startsWith('tf2_'))
  await click('关闭')
  await sel('#rv-secret').waitFor({ state: 'detached' })
  assert.equal(
    await page.evaluate(
      (s) => [localStorage, sessionStorage].some((store) => JSON.stringify(store).includes(s)),
      secret
    ),
    false
  )
  const send = (name, args) =>
    page.request.post(url + 'mcp', {
      headers: { Authorization: 'Bearer ' + secret, Accept: 'application/json, text/event-stream' },
      data: { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } },
    })
  const tool = async (name, args) => {
    const res = await send(name, args)
    assert.equal(res.status(), 200)
    const { result } = await res.json()
    assert.equal(result.isError, false, result.content[0].text.slice(0, 160))
    return result.structuredContent
  }
  const reason = '核对实验口径'
  const source = 'if (q < 2 && enabled) {\n    measure(q); // ' + 'long line '.repeat(14) + '\n}\n'
  const diagram = '```mermaid\nflowchart LR\n  A[采样] --> B[分析]\n```'
  const example = '调用 `measure(q)`。\n\n```cpp\n' + source + '```\n\n' + diagram
  const checkCode = async () => {
    const prose = sel('.rv-dialog .prose')
    await checkDiagrams(prose)
    const cpp = prose.locator('.tf-code:not(.tf-mermaid)')
    const block = cpp.locator('pre > code')
    await block.waitFor()
    assert.equal(await block.textContent(), source)
    assert.ok(await block.locator('.hljs-keyword').count())
    assert.equal(await cpp.locator('.tf-copy').count(), 1)
    const style = await block.evaluate((el) => {
      const code = getComputedStyle(el)
      const pre = getComputedStyle(el.parentElement)
      return {
        background: code.backgroundColor,
        inheritsColor: code.color === pre.color,
        padding: code.padding,
        selectable: !['none', 'all'].includes(code.userSelect),
        whiteSpace: code.whiteSpace,
      }
    })
    assert.deepEqual(style, {
      background: 'rgba(0, 0, 0, 0)',
      inheritsColor: true,
      padding: '0px',
      selectable: true,
      whiteSpace: 'pre',
    })
    const inline = prose.locator('p > code')
    assert.equal(await inline.textContent(), 'measure(q)')
    assert.notEqual(await inline.evaluate((el) => getComputedStyle(el).userSelect), 'all')
    assert.ok(await sel('#popup').evaluate((el) => el.scrollWidth <= el.clientWidth))
    assert.ok(await cpp.locator('pre').evaluate((el) => el.scrollWidth > el.clientWidth))
  }
  await tool('propose_note', {
    path: '振动/模态响应.md',
    content: '## 实验\n\n$Q=1$\n<script>throw Error(1)</script>\n\n' + example,
    reason,
    question: '哪个模态？',
    source: '测试来源',
  })
  await click('首页')
  await sel('.rv-banner').click()
  await inspect('模态响应')
  await sel('#rv-content .katex').first().waitFor()
  assert.equal(await sel('#rv-content script').count(), 0)
  await checkCode()
  assert.match(await sel('.rv-dialog dl').innerText(), /哪个模态/)
  await assert.rejects(access(join(folder, '振动')))
  await sel('#rv-path').fill('振动/模态测试.md')
  await click('编辑正文')
  const edited = '## 实验记录\n\n' + example + '\n\n$Q=2$\n'
  await sel('#rv-body').fill(edited)
  await click('对比改动')
  assert.match(await sel('#rv-content .add').innerText(), /实验记录/)
  await click('最终预览')
  await checkCode()
  await click('批准写入')
  await closed()
  const file = join(folder, '振动', '模态测试.md')
  const first = await readFile(file, 'utf8')
  assert.ok(first.includes('nt_') && first.endsWith(edited))
  const { items } = await tool('search_notes', { query: '模态测试' })
  const note = items.find((n) => n.title === '模态测试')
  await tool('propose_update', { note_id: note.id, base_rev: note.rev, content: '补充观察', reason })
  await inspect('模态测试')
  await click('编辑正文')
  await sel('#rv-body').fill('保留临时修改')
  await writeFile(file, first + '磁盘修改\n')
  await click('批准写入')
  await sel('#rv-reload').waitFor()
  assert.equal(await sel('#rv-body').inputValue(), '保留临时修改')
  assert.ok((await readFile(file, 'utf8')).endsWith('磁盘修改\n'))
  await sel('#rv-reload').click()
  await sel('#rv-confirm').waitFor()
  await sel('#rv-content .diff details summary').click()
  assert.match(await sel('#rv-content .diff').innerText(), /磁盘修改/)
  assert.equal(await sel('.rv-dialog details textarea').inputValue(), '保留临时修改')
  await sel('#rv-confirm').check()
  await click('批准写入')
  await closed()
  assert.match(await readFile(file, 'utf8'), /磁盘修改\n\n补充观察/)
  await tool('propose_note', { path: '合并实验.md', content: '同一主题合并', reason })
  await inspect('合并实验')
  if (!(await sel('#rv-merge').evaluate((el) => el.open))) await sel('#rv-merge summary').click()
  await sel('#rv-lookup').fill('模态测试')
  await sel('#rv-options button').first().click()
  await click('批准合并')
  await closed()
  assert.ok((await readFile(file, 'utf8')).endsWith('同一主题合并'))
  await assert.rejects(access(join(folder, '合并实验.md')))
  await tool('propose_note', { path: '忽略.md', content: example, reason })
  await tool('propose_memory', { key: '学习顺序', content: '先物理后公式', reason })
  await page.setViewportSize({ width: 390, height: 844 })
  await inspect('忽略')
  await checkCode()
  await sel('#rv-comment').fill('无需收录')
  await click('拒绝')
  await closed()
  await tab('rejected')
  await inspect('忽略')
  assert.match(await sel('.rv-dialog dl').innerText(), /无需收录/)
  await checkCode()
  await click('关闭')
  await assert.rejects(access(join(folder, '忽略.md')))
  await tab('pending')
  await inspect('学习顺序')
  assert.ok(await sel('#popup').evaluate((el) => el.scrollWidth <= el.clientWidth))
  await click('批准记忆')
  await closed()
  await tab('memory')
  await sel('.rv-page .rv-memory p').waitFor()
  assert.equal((await tool('get_memory', {})).items[0].body, '先物理后公式')
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390)
  page.once('dialog', (d) => d.accept())
  await click('移除')
  await sel('.rv-empty').waitFor()
  assert.equal((await tool('get_memory', {})).items.length, 0)
  await tab('approved')
  await inspect('模态响应')
  await checkCode()
  await click('关闭')
  await inspect('合并实验')
  await sel('.rv-dialog h3:text-is("原始建议")').waitFor()
  await click('打开当前笔记')
  await sel('.paper h1:text-is("模态测试")').waitFor()
  await page.setViewportSize({ width: 1380, height: 860 })
  await click('草稿审核')
  await click('MCP 接入')
  page.once('dialog', (d) => d.accept())
  await click('撤销')
  await sel('[data-revoke]').waitFor({ state: 'detached' })
  assert.equal((await send('tools/list', {})).status(), 401)
  console.log(
    'Passed: MCP grants, review, Markdown, edit, conflict, merge, reject, history, mobile, memory'
  )
}
