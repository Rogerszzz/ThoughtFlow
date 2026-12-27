import { esc } from './ui.js'
import { highlight, language } from './highlight.js'

function actions(name, editable) {
  const label = esc(language(name)?.label ?? name)
  const title = editable
    ? `<button type="button" class="tf-language" aria-label="更换代码语言，当前为${label}" title="更换代码语言">${label}</button>`
    : `<span>${label}</span>`
  return `${title}<button type="button" class="tf-copy" aria-label="复制代码">复制</button>`
}

export function codeHeader(name, editable) {
  return `<span class="tf-code-tools">${actions(name, editable)}</span>`
}

// Vditor serializes its editable marker, not this preview. Keep highlighting
// and controls out of the marker so they can never become note content.
export function renderCodeMenu(code, menu) {
  const name = Array.from(code.classList).find((c) => c.startsWith('language-'))?.slice(9) || ''
  const html = highlight(code.textContent, name)
  if (html) code.innerHTML = html
  code.classList.add('hljs')
  menu.className = 'tf-code-tools'
  menu.contentEditable = 'false'
  menu.innerHTML = actions(name, true)
}

// Unlike setValue, Vditor.insertMD leaves code previews pending.
export function renderInsertedCode(pane) {
  for (const panel of pane.querySelectorAll('[data-type="code-block"] > .vditor-ir__preview[data-render="2"]')) {
    const code = panel.querySelector(':scope > code')
    if (!code || !language(code.className.replace(/^language-/, ''))) continue
    const menu = document.createElement('div')
    renderCodeMenu(code, menu)
    code.before(menu)
    panel.dataset.render = '1'
  }
}

// Shared by the reader, review dialogs, tutor and both editor previews.
// Handle the button before Vditor turns a preview click into a caret move.
document.addEventListener('click', async (event) => {
  const button = event.target.closest('.tf-code-tools .tf-copy')
  if (!button) return
  event.stopPropagation()
  const code = button.closest('.tf-code-tools').parentElement.querySelector('pre > code')
  if (!code) return
  try {
    await navigator.clipboard.writeText(code.textContent)
    button.textContent = '已复制'
  } catch {
    const details = code.closest('details')
    if (details && button.closest('.tf-mermaid')) details.open = true
    const selection = getSelection()
    selection.selectAllChildren(code)
    button.textContent = '已选中，请手动复制'
  }
  setTimeout(() => { button.textContent = '复制' }, 2000)
}, true)
