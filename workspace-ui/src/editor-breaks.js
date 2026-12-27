import { keepUnchanged } from './changes.js'

// Vditor exports Shift+Enter and hard breaks as bare LF. Compare the same
// paragraph boundaries in all three versions, then keep untouched source
// lines verbatim (including soft wraps and backslash-style hard breaks).
function paragraphBreaks(body, md) {
  if (!/[^\n]\n[^\n]/.test(body)) return body
  const lines = body.split('\n')
  const tokens = md.parse(body, {})
  for (let i = 1; i < tokens.length; i++) {
    const token = tokens[i]
    if (token.type !== 'inline' || tokens[i - 1].type !== 'paragraph_open') continue
    const [start, end] = token.map
    if (end - start <= 1) continue
    const breaks = token.children.filter((t) => t.type === 'softbreak' || t.type === 'hardbreak')
    // A multiline code span, formula or link can consume a newline itself.
    // Never edit a line whose break cannot be located unambiguously.
    if (breaks.length !== end - start - 1) continue
    for (let j = 0; j < breaks.length; j++) {
      const line = lines[start + j]
      const hard = breaks[j].type === 'hardbreak'
      lines[start + j] = (hard && line.endsWith('\\') ? line.slice(0, -1) : line.replace(/ +$/, '')) + '  '
    }
  }
  return lines.join('\n')
}

export function instantMarkdown(source, base, current, md) {
  if (current === base) return source
  return keepUnchanged(source, paragraphBreaks(base, md), paragraphBreaks(current, md), paragraphBreaks(source, md))
}

// Vditor handles both Enter and Shift+Enter in cells. Keep the caret clear
// of hidden Markdown delimiters and of the extra trailing BR it inserts.
export function bindCellBreaks(pane) {
  const isEnter = (e) =>
    e.key === 'Enter' && !e.isComposing && !e.ctrlKey && !e.metaKey && !e.altKey
  pane.addEventListener('keydown', (event) => {
    if (!isEnter(event) || event.defaultPrevented) return
    const selection = getSelection()
    if (!selection.rangeCount || !selection.isCollapsed) return
    const range = selection.getRangeAt(0)
    const text = range.startContainer
    const marker = text.parentElement
    if (text.nodeType !== Node.TEXT_NODE || range.startOffset !== text.length ||
        !marker?.matches('.vditor-ir__marker:last-child') ||
        !marker.parentElement.parentElement?.matches('td,th')) return
    range.setStartAfter(marker.parentElement)
    range.collapse(true)
  }, true)
  pane.addEventListener('keydown', (event) => {
    if (!isEnter(event) || !event.defaultPrevented) return
    const selection = getSelection()
    if (!selection.rangeCount || selection.isCollapsed) return
    const { startContainer: cell, endContainer, startOffset, endOffset } = selection.getRangeAt(0)
    if (cell.matches?.('td,th') && cell === endContainer && endOffset === startOffset + 1 &&
        cell.childNodes[startOffset - 1]?.nodeName === 'BR') selection.collapseToStart()
  })
}
