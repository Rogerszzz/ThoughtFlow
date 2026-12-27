import MarkdownIt from 'markdown-it'

// markdown-it parses cell contents later, in the same inline parser used
// for paragraphs. Mark the actual cell token arrays, not lines containing |.
export function tableBreaks(md) {
  const cells = new WeakSet()
  md.core.ruler.before('inline', 'table_cells', ({ tokens }) => {
    for (let i = 1; i < tokens.length; i++) {
      if (tokens[i].type !== 'inline') continue
      const parent = tokens[i - 1].type
      if (parent === 'td_open' || parent === 'th_open') cells.add(tokens[i].children)
    }
  })
  // Recognize bare tags in the original input, before escapes and entities
  // are decoded. Code spans and fences are consumed by their own rules.
  md.inline.ruler.before('html_inline', 'table_break', (state, silent) => {
    if (state.src[state.pos] !== '<' || !cells.has(state.tokens)) return false
    const match = /^<br[ \t]*\/?>/i.exec(state.src.slice(state.pos, state.posMax))
    if (!match) return false
    if (!silent) state.push('table_break', 'br', 0)
    state.pos += match[0].length
    return true
  })
  md.renderer.rules.table_break = () => '<br>'
}

// Only inspect tokens. The reader has a separate renderer with HTML disabled.
// Leave reference definitions in the token stream to check their URLs too.
const parser = new MarkdownIt({ html: true }).disable('reference').use(tableBreaks)
const diagrams = new Set([
  'mindmap', 'plantuml', 'abc', 'echarts', 'graphviz', 'flowchart',
  'wavedrom', 'markmap', 'smiles',
])
const scheme = /\b(?:javascript|vbscript|data):/i
export const fenceLanguage = (info) => info.trim().split(/\s+/, 1)[0]

export function sourceReason(body) {
  if (body.length > 120000) return '正文长度超过 12 万字符，为保持编辑流畅，已切换到源码编辑。'
  const reason = (line, kind) => `第 ${line} 行附近含${kind}，为保留原文，已切换到源码编辑。`
  let line = 1
  for (const token of parser.parse(body, {})) {
    if (token.map) line = token.map[0] + 1
    if (token.type === 'fence') {
      const lang = fenceLanguage(token.info).toLowerCase()
      if (lang === 'mermaid')
        return `第 ${line} 行附近有 mermaid 图表，已切换到源码编辑。修改图表时可在预览区实时查看效果。`
      if (diagrams.has(lang)) return reason(line, ` ${lang} 图表`)
    }
    if (token.type === 'html_block') return reason(line, ' HTML 标记')
    if (token.type !== 'inline') continue
    for (const child of token.children) {
      if (child.type === 'html_inline') return reason(line, ' HTML 标记')
      if (child.type === 'hardbreak' || child.type === 'softbreak') line++
      // Skip inline code, indented blocks and normal fences, including examples
      // of HTML, C headers, Python's "for x in data:" and protocol strings.
      const text = child.type === 'text' ? child.content : child.attrGet('href') || child.attrGet('src')
      if (text && scheme.test(text)) return reason(line, '特殊链接协议')
    }
  }
  return ''
}

export function codeBlocks(body) {
  return parser.parse(body, {}).filter((t) => t.type === 'fence' || t.type === 'code_block')
}

// Only patch the opening line. Keep indentation, quote/list markers, other
// fence attributes, the closing marker and every byte of code intact.
export function changeLanguage(body, block, lang) {
  const lines = body.split('\n')
  const start = block.map[0]
  const line = lines[start]
  const index = line.length - block.info.length
  if (block.type !== 'fence' || !line?.endsWith(block.markup + block.info))
    throw Error('代码块已变化，请重新打开后再试。')
  const suffix = block.info.trimStart().slice(fenceLanguage(block.info).length)
  // Without a language, trailing attributes would be interpreted as the language.
  const label = lang || (suffix.trim() ? 'plaintext' : '')
  lines[start] = line.slice(0, index) + block.info.match(/^\s*/)[0] + label + suffix
  return lines.join('\n')
}

export function fencedCode(lang, text) {
  let length = 3
  for (const run of text.matchAll(/`+/g)) length = Math.max(length, run[0].length + 1)
  const marker = '`'.repeat(length)
  return marker + lang + '\n' + text + (text.endsWith('\n') ? '' : '\n') + marker
}
