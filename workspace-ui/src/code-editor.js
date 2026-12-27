import { $, popup } from './ui.js'
import { languages, language, suggestLanguage } from './highlight.js'
import { changeLanguage, codeBlocks, fenceLanguage, fencedCode } from './markdown-structure.js'

function indent(event) {
  if (event.key !== 'Tab' || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const field = event.target
  const { selectionStart: start, selectionEnd: end } = field
  event.preventDefault()
  if (field.value.slice(start, end).includes('\n')) {
    const first = field.value.lastIndexOf('\n', start - 1) + 1
    field.setRangeText(field.value.slice(first, end).replace(/^/gm, '    '), first, end, 'select')
  } else field.setRangeText('    ', start, end, 'end')
  field.dispatchEvent(new Event('input', { bubbles: true }))
}

// Keep diagram fences in source mode, outside Vditor's own plugin loaders.
const sourceLanguages = [...languages, { id: 'mermaid', label: 'Mermaid', aliases: ['图表', '流程图', '时序图'] }]

function picker({ current = '', text, editing = false, source }, onSubmit) {
  popup(
    editing ? '更换代码语言' : '插入代码块',
    `<div class="tf-picker">
      <label>代码语言<select id="code-language" aria-label="代码语言"></select></label>
      <label>搜索语言<input id="code-search" type="search" placeholder="如 py、C++、nginx"></label>
    </div>
    ${editing ? '' : '<label>代码<textarea id="code-text" rows="9" wrap="off" spellcheck="false" placeholder="粘贴或输入代码，无需添加反引号"></textarea></label>'}
    <small id="code-hint" role="status">${editing ? '只修改语言标记，保留代码原文' : 'Tab 缩进 · Shift + Tab 返回上一个控件'}</small>
    <div class="foot"><button id="code-detect" class="plain">识别语言</button>
      <button id="code-apply" class="primary">${editing ? '应用语言' : '插入到正文'}</button></div>`
  )
  const search = $('code-search'), select = $('code-language'), field = $('code-text'), apply = $('code-apply')
  const update = () => {
    const term = search.value.trim().normalize('NFKC').toLowerCase()
    const results = (source ? sourceLanguages : languages).filter(({ id, label, aliases }) =>
      [id, label, ...aliases].some((name) => name.toLowerCase().includes(term)))
    select.replaceChildren(...results.map(({ id, label }) => new Option(label, id)))
    if (!results.length) select.add(new Option('未找到匹配语言', ''))
    const exact = language(term || current) || results.find(({ id }) => id === (term || current).toLowerCase())
    if (exact && results.includes(exact)) select.value = exact.id
    if (!term && !exact) select.add(new Option(current, current, false, true))
    select.disabled = apply.disabled = !results.length
  }
  search.oninput = update
  update()
  if (field) {
    field.value = text
    field.onkeydown = indent
    field.focus()
  }
  $('code-detect').onclick = () => {
    const match = suggestLanguage(field?.value ?? text)
    if (!match) {
      $('code-hint').textContent = '暂时无法确定，请手动选择语言。'
      return
    }
    search.value = ''
    update()
    select.value = match.id
    $('code-hint').textContent = `建议使用 ${match.label}，请核对后确认。`
  }
  apply.onclick = () => onSubmit(select.value, field?.value)
}

export function codeTools(pad, { value, inSource, putAtCursor, replace, locked, warn }) {
  const source = $('source')
  source.onkeydown = (event) => {
    if (event.key !== 'Tab' || event.shiftKey) return
    const line = source.value.slice(0, source.selectionStart).split('\n').length - 1
    if (codeBlocks(source.value).some((b) => b.type === 'fence' && line > b.map[0] && line < b.map[1] - 1))
      indent(event)
  }
  pad.addEventListener('mousedown', (event) => {
    if (event.target.closest('.tf-code-tools')) event.preventDefault()
  }, true)
  pad.addEventListener('click', (event) => {
    const button = event.target.closest('.tf-language')
    if (!button) return
    event.stopPropagation()
    if (locked()) return
    const body = value()
    const blocks = codeBlocks(body)
    const preview = button.closest('.tf-code, .vditor-ir__preview')
    const block = inSource()
      ? blocks.find((item) => item.map[0] === Number(preview.dataset.line))
      : blocks[[...pad.querySelectorAll('.vditor-ir [data-type="code-block"]')].indexOf(preview.parentElement)]
    // A delayed source preview or a difference between the two Markdown
    // parsers must never cause us to change the wrong fence.
    const shown = preview.querySelector('pre > code')?.textContent
    if (block?.type !== 'fence' || block.content !== shown)
      return warn('预览与代码块未对应，请在源码中核对语言标记。')
    const current = fenceLanguage(block.info)
    picker({ current, text: block.content, editing: true, source: inSource() }, (lang) => {
      $('popup').close()
      if (lang === (language(current)?.id ?? current)) return
      if (value() !== body) return warn('正文已变化，请重新选择代码块。')
      try {
        replace(changeLanguage(body, block, lang))
      } catch (error) {
        warn(error.message)
      }
    })
  }, true)
  return () => {
    const put = putAtCursor()
    const selection = getSelection()
    const text = inSource()
      ? source.value.slice(source.selectionStart, source.selectionEnd)
      : pad.contains(selection.anchorNode) ? selection.toString() : ''
    picker({ text, source: inSource() }, (lang, code) => put(fencedCode(lang, code), true))
  }
}
