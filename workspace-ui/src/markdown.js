import MarkdownIt from 'markdown-it'
import math from '@vscode/markdown-it-katex'
import katex from 'katex'
import DOMPurify from 'dompurify'
import { esc } from './ui.js'
import { imageName } from './images.js'
import { highlight } from './highlight.js'
import { codeHeader } from './code-view.js'
import './mermaid.js'
import { fenceLanguage, tableBreaks } from './markdown-structure.js'

window.katex = katex
export const md = new MarkdownIt({ html: false, linkify: false, typographer: false, highlight })
md.use(tableBreaks)
// Let the math plugin take precedence over the regular fence renderer.
for (const kind of ['fence', 'code_block']) {
  const original = md.renderer.rules[kind]
  md.renderer.rules[kind] = (tokens, i, options, env, self) => {
    const token = tokens[i]
    const name = fenceLanguage(token.info)
    const diagram = kind === 'fence' && name.toLowerCase() === 'mermaid'
    const tools = codeHeader(diagram ? 'Mermaid' : name, env.editable && kind === 'fence')
    const code = original(tokens, i, options, env, self)
    if (diagram)
      return `<tf-mermaid class="tf-code tf-mermaid" data-line="${token.map[0]}">${tools}
        <div class="tf-diagram-view" role="status">正在绘制图表…</div>
        <details><summary>查看源码</summary>${code}</details></tf-mermaid>\n`
    return `<div class="tf-code" data-line="${token.map[0]}">${tools}${code}</div>\n`
  }
}
md.use(math.default || math, {
  katex,
  throwOnError: false,
  trust: false,
  maxExpand: 1000,
  maxSize: 25,
  enableFencedBlocks: true,
  output: 'htmlAndMathml',
})

md.inline.ruler.before('link', 'wiki', (state, silent) => {
  if (state.linkLevel || !state.src.startsWith('[[', state.pos)) return false
  const match = /^\[\[([^\[\]\n|#]+)(?:#([^\[\]\n|]*))?(?:\|([^\[\]\n]*))?\]\]/.exec(
    state.src.slice(state.pos)
  )
  if (!match) return false
  if (!silent) {
    const token = state.push('wiki', '', 0)
    token.meta = {
      path: match[1].trim(),
      label: match[3] || match[1],
      heading: match[2] || '',
      embed: state.src[state.pos - 1] === '!',
    }
  }
  state.pos += match[0].length
  return true
})

function link(env, syntax, path, fragment = '') {
  const target = env.links.get(syntax + ':' + path)
  if (!target) return `<a class="unresolved" title="没有唯一匹配的笔记 · ${esc(path)}">`
  return `<a class="internal" href="#note/${target}" data-note="${target}" data-section="${esc(fragment)}">`
}

md.renderer.rules.wiki = (tokens, i, opts, env) => {
  const { path, label, heading, embed } = tokens[i].meta
  return embed ? esc(label) : link(env, 'wiki', path, heading) + esc(label) + '</a>'
}
md.renderer.rules.link_open = (tokens, i, opts, env) => {
  const url = tokens[i].attrGet('href') || ''
  if (/^https?:\/\//i.test(url))
    return `<a href="${esc(url)}" rel="noopener noreferrer" target="_blank">`
  try {
    const [name, anchor] = url.split('#')
    if (!name && anchor)
      return `<a href="#note/${env.id}" data-note="${env.id}" data-section="${esc(decodeURIComponent(anchor))}">`
    return link(
      env,
      'markdown',
      decodeURIComponent(name.split('?')[0]),
      decodeURIComponent(anchor || '')
    )
  } catch {
    return '<a class="unresolved">'
  }
}
// Images and embeds should never silently transmit a private note's contents.
md.renderer.rules.image = (tokens, i, opts, env) => {
  const name = imageName(env.path, tokens[i].attrGet('src'))
  const label = esc(tokens[i].content || '附件')
  if (!name) return '<span class="muted">[图片 · ' + label + ']</span>'
  return '<img class="note-image" data-tf-image="' + name + '" alt="' + label +
    '" loading="lazy" decoding="async" tabindex="0" role="button">'
}

export function renderMarkdown(body, node = {}, editable = false) {
  const links = new Map((node.links || []).map((r) => [r.syntax + ':' + r.destination, r.target]))
  try {
    const html = md.render(body, { links, path: node.path, id: node.id || '', editable })
    return DOMPurify.sanitize(html, {
      ADD_TAGS: ['tf-mermaid'],
      ADD_ATTR: ['target'],
      FORBID_TAGS: ['form', 'iframe', 'video', 'audio'],
    })
  } catch {
    return '<pre>' + esc(body) + '</pre>'
  }
}
