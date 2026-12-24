import {
  createElement,
  Waypoints,
  NotebookText,
  Plus,
  Minus,
  Search,
  Scan,
  Check,
  Network,
  House,
  Folder,
  PanelLeft,
  ChevronRight,
  ArrowUpRight,
  RotateCw,
  FileText,
  Maximize2,
  Minimize2,
  Link2,
  PencilLine,
  X,
  Compass,
  Sparkles,
  Settings,
  DatabaseBackup,
  Settings2,
  Clock3,
  ArrowLeft,
  History,
  RefreshCw,
  Unlink,
  Sigma,
  Image,
  Download,
  FileDiff,
  Inbox,
  Trash2,
  RotateCcw,
} from 'lucide'

const icons = {
  Waypoints,
  NotebookText,
  Plus,
  Minus,
  Search,
  Scan,
  Check,
  Network,
  House,
  Folder,
  PanelLeft,
  ChevronRight,
  ArrowUpRight,
  RotateCw,
  FileText,
  Maximize2,
  Minimize2,
  Link2,
  PencilLine,
  X,
  Compass,
  Sparkles,
  Settings,
  DatabaseBackup,
  Settings2,
  Clock3,
  ArrowLeft,
  History,
  RefreshCw,
  Unlink,
  Sigma,
  Image,
  Download,
  FileDiff,
  Inbox,
  Trash2,
  RotateCcw,
}
const cache = {}
export const icon = (name) => (cache[name] ??= createElement(icons[name]).outerHTML)
export const $ = (id) => document.getElementById(id)
export const esc = (text) =>
  String(text ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  )
// This value guards concurrent edits. It is not a sequential version number.
export const revisionLabel = (rev) =>
  `<span title="修订标识 ${esc(rev)}">${esc(String(rev).slice(0, 8))}${String(rev).length > 8 ? '…' : ''}</span>`
export const btn = (action, symbol, title, label = '', cls = 'plain') =>
  `<button class="${cls}" data-action="${action}" title="${title}" aria-label="${title}">${symbol ? icon(symbol) : ''}${label}</button>`

let timer
export function toast(message) {
  $('toast').textContent = message
  $('toast').hidden = false
  clearTimeout(timer)
  timer = setTimeout(() => {
    $('toast').hidden = true
  }, 3600)
}

export function popup(title, content, wide = false) {
  const dialog = $('popup')
  dialog.className = wide ? 'wide' : ''
  dialog.innerHTML = `<header><h2 id="popup-title">${esc(title)}</h2>${btn('close', 'X', '关闭')}</header>
    <section>${content}</section>`
  if (!dialog.open) dialog.showModal()
  dialog.scrollTop = 0
  return dialog
}

export async function api(action, payload = {}, { binary, signal } = {}) {
  let response
  try {
    response = await fetch('/v2/' + action, {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json', 'X-ThoughtFlow': 'local' },
      body: JSON.stringify(payload),
    })
  } catch {
    throw Error('无法连接本地工作区，请检查服务后重试')
  }
  if (response.ok && binary) {
    const blob = await response.blob()
    if (!blob.size || blob.type.split(';')[0] !== binary) throw Error('返回的文件格式不正确')
    return blob
  }
  const result = await response.json().catch(() => {
    const message = response.status === 413 ? '请求过大，请检查反向代理的上传大小限制' : '本地服务返回了无效响应'
    throw Object.assign(Error(message), { status: response.status })
  })
  if (!response.ok) throw Object.assign(Error(result.error || '操作失败'), { status: response.status })
  return result
}
