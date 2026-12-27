import test from 'node:test'
import assert from 'node:assert/strict'
import MarkdownIt from 'markdown-it'
import { sourceReason, tableBreaks } from '../src/markdown-structure.js'
import { instantMarkdown } from '../src/editor-breaks.js'

const md = new MarkdownIt({ html: false }).use(tableBreaks)
const table = (content) => '| 名称 | 状态<br>详情 |\n| --- | --- |\n| A | ' + content + ' |'

test('only bare line breaks in parsed cells become breaks, including in headers', () => {
  for (const br of ['<br>', '<br/>', '<br />', '<BR />']) {
    const raw = table('第一行' + br + '**第二行**' + br + '第三行')
    assert.equal(sourceReason(raw), '')
    assert.match(md.render(raw), /<th>状态<br>详情<\/th>/)
    assert.match(md.render(raw), /第一行<br><strong>第二行<\/strong><br>第三行/)
    const outside = 'a | b' + br + 'c'
    assert.match(sourceReason(outside), /HTML/)
    assert.doesNotMatch(md.render(outside), /<br/i)
    assert.match(sourceReason(raw + '\n\n' + outside), /第 5 行.*HTML/)
  }
})

test('cell breaks do not enable attributes, other HTML, code or escaped markup', () => {
  for (const tag of ['<br id="x">', '<br onclick="f()">', '<script>bad()</script>', '<b>raw</b>']) {
    const src = table('x<br />' + tag)
    assert.match(sourceReason(src), /第 3 行.*HTML/)
    assert.ok(!md.render(src).includes(tag))
  }
  const literals = table('`<br />` &lt;br /&gt; \\<br/>')
  assert.equal(sourceReason(literals), '')
  assert.match(md.render(literals), /<td><code>&lt;br \/&gt;<\/code> &lt;br \/&gt; &lt;br\/&gt;<\/td>/)
  assert.match(md.render('```html\n<br />\n```'), /&lt;br \/&gt;/)
})

test('new inline returns in prose use two spaces, excluding code and non-paragraph lines', () => {
  const raw = 'A\n**B**\nC\n\n```c\na\nb\n```\n\n' + table('x<br />y') +
    '\n\n- item 1\n- item 2\n\n`multi\nline`'
  assert.equal(instantMarkdown('', '', raw, md), raw.replace('A\n**B**\n', 'A  \n**B**  \n'))
})

test('an edit keeps original wrapping conventions on untouched lines', () => {
  const source = 'one\nwrapped\n\nA\\\n**B**  \nC\n'
  const base = 'one\nwrapped\n\nA\n**B**\nC\n'
  assert.equal(instantMarkdown(source, base, base, md), source)
  assert.equal(instantMarkdown(source, base, base.replace('B', 'edited'), md), source.replace('B', 'edited'))
  assert.equal(instantMarkdown('A', 'A\n', 'A\nB\n', md), 'A  \nB')
})
