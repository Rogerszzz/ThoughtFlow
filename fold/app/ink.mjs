export function escape(text) {
  return String(text ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  )
}
export function formula(text, block = false) {
  if (text.length > 3000) return '<code>' + escape(text) + '</code>'
  try {
    return window.katex.renderToString(text, {
      displayMode: block,
      trust: false,
      strict: 'ignore',
      throwOnError: true,
      maxSize: 10,
      maxExpand: 500,
    })
  } catch {
    return '<code class="math-fallback" title="公式无法排版，已保留源文">' + escape(text) + '</code>'
  }
}
const md = window.markdownit({
  html: false,
  linkify: false,
  breaks: true,
  typographer: false,
  maxNesting: 24,
})
const defaultCode = md.renderer.rules.code_inline
md.renderer.rules.code_inline = (tokens, i, ...args) => {
  const path = tokens[i].content
  const local = /^(?:[A-Za-z]:[\\/]|\\\\[^\\]+\\|\.{1,2}[\\/]|\S.*[\\/].*\.[A-Za-z0-9]{1,10}$)/.test(path)
  if (!local || /:\/\//.test(path)) return defaultCode(tokens, i, ...args)
  return (
    '<button class="ref-code" type="button" title="复制资料路径" aria-label="复制资料路径" data-action="copy-ref" data-id="' +
    escape(path) +
    '"><code>' +
    escape(path) +
    '</code></button>'
  )
}
md.renderer.rules.image = (tokens, i) => {
  const token = tokens[i]
  return (
    '<span class="reference">▧ ' +
    escape(token.content || '图片') +
    ' · ' +
    escape(token.attrGet('src')) +
    '</span>'
  )
}
// 资料路径是引用。渲染器本身不会访问文件、远端链接或外部图片。
md.renderer.rules.link_open = (tokens, i) => {
  const href = tokens[i].attrGet('href')
  if (/^https?:\/\//i.test(href))
    return '<a target="_blank" rel="noopener noreferrer" href="' + escape(href) + '">'
  return '<a title="' + escape(href) + '">'
}
md.inline.ruler.before('escape', 'math', (state, silent) => {
  const start = state.pos,
    input = state.src
  const open = input.startsWith('$$', start)
    ? '$$'
    : input.startsWith('$', start)
      ? '$'
      : input.startsWith('\\(', start)
        ? '\\('
        : input.startsWith('\\[', start)
          ? '\\['
          : ''
  if (!open) return false
  const close = { '\\(': '\\)', '\\[': '\\]' }[open] || open
  const from = start + open.length
  if (open === '$' && /\s/.test(input[from])) return false
  let to = input.indexOf(close, from)
  while (to !== -1 && input[to - 1] === '\\') to = input.indexOf(close, to + close.length)
  if (to <= from || to >= state.posMax || (open === '$' && /[\s]/.test(input[to - 1]))) return false
  if (!silent) {
    const token = state.push('math', '', 0)
    token.content = input.slice(from, to)
    token.block = open === '$$' || open === '\\['
  }
  state.pos = to + close.length
  return true
})
md.renderer.rules.math = (tokens, i) => formula(tokens[i].content, tokens[i].block)
const fence = md.renderer.rules.fence
md.renderer.rules.fence = (tokens, i, ...args) =>
  tokens[i].info.trim() === 'math' ? formula(tokens[i].content, true) : fence(tokens, i, ...args)
export function ink(text) {
  try {
    return md.render(text)
  } catch {
    return '<pre>' + escape(text) + '</pre>'
  }
}
export function paragraph(text, extra = '') {
  return '<div class="ink ' + extra + '">' + ink(text) + '</div>'
}
export function pathReference(value, description = '') {
  const path = value.trim()
  if (!path || /[\n\r\x60]/.test(path)) throw new Error('路径请写在同一行，并去掉反引号。')
  const note = description.trim()
  return (note ? note + ' · ' : '') + '`' + path + '`'
}
