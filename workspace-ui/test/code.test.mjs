import assert from 'node:assert/strict'
import test from 'node:test'
import { highlight, hints, language, suggestLanguage } from '../src/highlight.js'
import { changeLanguage, codeBlocks, fencedCode, sourceReason } from '../src/markdown-structure.js'

test('source protection understands fenced, nested, indented and inline code', () => {
  for (const example of [
    fencedCode('nginx', 'server_name <host>;'),
    fencedCode('python', 'for x in data:\n    print(x)'),
    fencedCode('c', '#include <stdio.h>'),
    fencedCode('cpp', 'std::vector<int> v;'),
    '> ~~~html\n> <script>alert(1)</script>\n> ~~~',
    '- 示例\n\n  ~~~html\n  <span>data:</span>\n  ~~~',
    '    <video src="data:">\n    </video>',
    '行内 `<b>hi</b>` 和 `` `javascript:` ``',
    fencedCode('markdown', '```mermaid\ngraph LR\n```'),
    '一个不等式 a < b && c > d，或 metadata: value',
  ]) assert.equal(sourceReason(example), '', example)
})

test('the real guardrails still report a reason and location outside code', () => {
  const snippet = fencedCode('python', 'for x in data: pass') + '\n\n'
  for (const text of ['<b>raw</b>', '<!-- keep -->', '<iframe src="about:blank">'])
    assert.match(sourceReason(snippet + text), /第 5 行.*HTML/)
  for (const text of ['[link](javascript:alert(1))', 'VBScript:foo', '![a](data:image/png;base64,ab)', '[a]: data:image/png;base64,x'])
    assert.match(sourceReason(text), /特殊链接协议/)
  assert.match(sourceReason('前言\n\n> ~~~Mermaid\n> graph LR\n> ~~~'), /第 3 行.*mermaid/)
  assert.match(sourceReason('```plantuml\nAlice -> Bob\n```'), /plantuml/)
  assert.equal(sourceReason('x'.repeat(120000)), '')
  assert.match(sourceReason('x'.repeat(120001)), /12 万/)
})

test('C++, Nginx and Python aliases share a grammar across editor and reader', () => {
  for (const name of ['nginx', 'python', 'cpp', 'c', 'matlab', 'powershell', 'cmake', 'makefile'])
    assert.ok(hints.includes(name))
  for (const name of ['C++', 'C＋＋', 'cpp', 'CXX']) {
    assert.equal(language(name).id, 'cpp')
    assert.match(highlight('std::vector<int> v;', name), /hljs-type/)
  }
  assert.match(highlight('server { listen 80; }', 'Nginx'), /hljs-attribute/)
  assert.match(highlight('for x in data:', 'py'), /hljs-keyword/)
  assert.match(highlight('#include <stdio.h>', 'C'), /&lt;stdio.h&gt;/)
  assert.doesNotMatch(highlight('<script>alert(1)</script>', 'html'), /<script>/)
  for (const lang of ['', 'unknown', 'constructor', '__proto__', 'txt']) assert.equal(highlight('<img>', lang), '')
  assert.equal(highlight('x'.repeat(50001), 'cpp'), '')
  assert.equal(suggestLanguage('server { listen 443 ssl; server_name example.com; location / { proxy_pass http://localhost:8000; } }')?.id, 'nginx')
  assert.equal(suggestLanguage('plain text'), undefined)
})

test('language changes preserve the code, existing markup and nested fences', () => {
  const example = '前言\n\n> ~~~~  python title="a.py"\n> # sample \n> ~~~~\n\n尾段\n'
  const [block] = codeBlocks(example)
  assert.equal(changeLanguage(example, block, 'cpp'), example.replace('python', 'cpp'))
  assert.equal(changeLanguage(example, block, ''), example.replace('python', 'plaintext'))
  const raw = '    indented\n\n```cpp\nstd::vector<int> v;\n```\n'
  const nested = fencedCode('markdown', raw)
  assert.equal(codeBlocks(nested).length, 1)
  assert.equal(codeBlocks(nested)[0].content, raw)
  assert.equal(changeLanguage(nested, codeBlocks(nested)[0], ''), nested.replace('markdown', ''))
  assert.throws(() => changeLanguage('other', block, 'c'))
})
