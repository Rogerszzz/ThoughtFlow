import { escape as h } from './ink.mjs'
import { icon } from './icons.mjs'
import { labels } from './recall.mjs'
export function button(action, name, label, cls = 'flat', id = '') {
  return `<button type="button" data-action="${action}" data-id="${h(id)}" class="${cls}" aria-label="${h(label)}">${name ? icon(name) : ''}${h(label)}</button>`
}
export function tool(action, name, label, id = '') {
  return `<button type="button" class="tool" data-action="${action}" data-id="${h(id)}" title="${h(label)}" aria-label="${h(label)}">${icon(name)}</button>`
}
export function roles(selected = 'related', id = '', label = '关系') {
  return `<select class="roles" data-role="${h(id)}" aria-label="${h(label)}">${Object.entries(labels)
    .map(([key, title]) => `<option value="${key}" ${selected === key ? 'selected' : ''}>${title}</option>`)
    .join('')}</select>`
}
export const excerpt = (text, n = 100) => (text.length > n ? text.slice(0, n) + '…' : text)
export const stamp = (item) => item.at.slice(0, 16).replace('T', ' ')
export const dayLabel = (at, now) => {
  const count = Math.round((Date.parse(now.slice(0, 10)) - Date.parse(at.slice(0, 10))) / 86400000)
  if (count < 0 || count > 60) return at.slice(0, 10)
  if (count === 0) return '今天'
  if (count === 1) return '昨天'
  return (count % 7 === 0 ? count / 7 + ' 周' : count + ' 天') + '前'
}
export function closeText(text, length = 130) {
  return h(
    excerpt(
      text
        .replace(/```[\s\S]*?(?:```|$)/g, '〔代码〕')
        .replace(/[ \n]+/g, ' ')
        .trim(),
      length
    )
  )
}
export function textField(key, title, placeholder, value = '', rows = 2, limit = 4000) {
  return `<label class="field"><span>${h(title)}</span><textarea data-field="${key}" aria-label="${h(title)}" maxlength="${limit}" placeholder="${h(placeholder)}" rows="${rows}">${h(value)}</textarea></label>`
}
