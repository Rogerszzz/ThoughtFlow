import './trash.css'
import { $, api, esc, icon, popup, toast } from './ui.js'

function counts(item) {
  return item.kind === 'folder'
    ? `${item.notes} 篇笔记 · ${item.folders} 个子文件夹 · ${item.other} 个其他文件`
    : '1 篇笔记'
}

function examples(paths, title) {
  if (!paths?.length) return ''
  return `<details class="trash-examples">
    <summary>${title}</summary><ul>${paths.map((s) => `<li>${esc(s)}</li>`).join('')}</ul>
  </details>`
}

function pathLabel(item) {
  return `<div class="trash-path">${icon(item.kind === 'folder' ? 'Folder' : 'FileText')}
    <strong>${esc(item.path)}</strong></div>`
}

// The shared popup may have been closed or reused while a request was in flight.
async function load(title, action, payload, display) {
  const dialog = popup(title, '<p role="status">正在读取…</p>')
  const section = dialog.querySelector('section')
  try {
    const data = await api('trash/' + action, payload)
    if (dialog.open && section.isConnected) display(section, data)
  } catch (err) {
    section.innerHTML = `<p class="form-error" role="alert">${esc(err.message)}</p>`
  }
}

export function trashDesk(sync, go) {
  async function change(section, action, data, button, query = '') {
    if (button.disabled) return
    const moving = action === 'move'
    const purge = action === 'purge'
    section.querySelector('.trash-success')?.remove()
    const message = section.querySelector('.form-error')
    const buttons = section.querySelectorAll('button, input')
    buttons.forEach((b) => (b.disabled = true))
    button.textContent = moving ? '正在移入…' : purge ? '正在删除…' : '正在恢复…'
    if (message) message.textContent = ''
    try {
      const result = await api('trash/' + action, data)
      if (!purge) await sync()
      const status = moving
        ? '已移入回收站，可从侧栏的「回收站」恢复。'
        : purge ? `已彻底删除 ${result.removed} 项。` : '已恢复到 ' + result.path
      if (section.isConnected && $('popup').open) {
        if (!moving) return browse(false, query, { status })
        go('home')
      }
      toast(status)
    } catch (err) {
      if (!section.isConnected || !$('popup').open) return toast(err.message)
      if (purge) return browse(false, query, { error: err.message })
      buttons.forEach((b) => (b.disabled = false))
      message.textContent = err.message
      message.scrollIntoView({ block: 'nearest' })
      if (moving) {
        // Never resubmit an old ticket after a conflict or uncertain response.
        button.disabled = true
        button.textContent = '请关闭后重新核对'
      } else button.textContent = '恢复'
      await sync()
    }
  }

  function preview(target) {
    const folder = target.kind === 'folder'
    return load(folder ? '删除文件夹' : '删除笔记', 'preview', target, (section, item) => {
      section.innerHTML = `
        ${pathLabel(item)}
        <p class="trash-counts">${counts(item)}</p>
        ${folder ? '<p>整个文件夹及其中的所有内容都会移入回收站。</p>' : ''}
        ${folder ? examples(item.examples, '查看文件示例') : ''}
        ${item.incoming ? `<p class="trash-warning">另有 ${item.incoming} 篇笔记引用了这里的内容，移入后相关链接可能失效。</p>` : ''}
        <p class="muted">其他笔记、共享图片和审核记录保持不变。可以在侧栏的「回收站」恢复到原位置。</p>
        <p class="form-error" role="alert"></p>
        <div class="foot trash-foot"><button id="trash-cancel" data-action="close" class="plain">取消</button>
          <button id="trash-confirm" class="primary">${icon('Trash2')}移入回收站</button>
        </div>`
      $('trash-confirm').onclick = (event) =>
        change(section, 'move', { ticket: item.ticket }, event.currentTarget)
      $('trash-cancel').focus({ preventScroll: true })
    })
  }

  function confirmPurge(target, query) {
    const all = target === null
    const title = all ? '清空回收站' : '彻底删除'
    return load(title, 'purge-preview', all ? { all: true } : { id: target.id }, (section, item) => {
      section.innerHTML = `
        ${all
          ? `<p>将清空回收站中的<strong>全部 ${item.items} 项</strong>，包括筛选后隐藏和尚未加载的条目。</p>`
          : pathLabel({ kind: target.kind, path: item.path }) + `<p class="muted">移入时间　${new Date(target.deleted).toLocaleString('zh-CN')}</p>`}
        <p class="trash-counts">${item.notes} 篇笔记 · ${item.folders} 个文件夹 · ${item.other} 个其他文件</p>
        ${all ? examples(item.examples, '查看原路径示例') : ''}
        <p class="trash-warning">将从磁盘永久删除上述内容的实际文件和文件夹，无法再从回收站恢复。</p>
        <p class="muted">保留共享图片、审核记录和已有备份。</p>
        <div class="foot trash-foot"><button id="purge-cancel" class="plain">取消</button>
          <button id="purge-confirm" class="primary">${icon('Trash2')}确认${title}</button>
        </div>`
      $('purge-cancel').onclick = () => browse(false, query)
      $('purge-confirm').onclick = (event) => {
        if (event.detail > 1) return // Ignore a double-click carried over from the list.
        change(section, 'purge', { ticket: item.ticket }, event.currentTarget, query)
      }
      $('purge-cancel').focus({ preventScroll: true })
    })
  }

  function browse(folders, filter = '', { status, error } = {}) {
    document.body.classList.remove('drawer')
    return load(folders ? '管理文件夹' : '回收站', folders ? 'folders' : 'list', {}, (section, { items, skipped }) => {
      const feedback = `${status ? `<p class="trash-success" role="status">${esc(status)}</p>` : ''}
        ${skipped ? `<p class="trash-warning">回收站中有 ${skipped} 项异常，已暂停清空。请检查知识库中的 .thoughtflow-trash 目录。</p>` : ''}
        <p class="form-error" role="alert">${esc(error)}</p>`
      if (!items.length) {
        section.innerHTML = skipped ? feedback : `${feedback}<p class="muted">${folders ? '没有可以管理的文件夹。' : '回收站为空。'}</p>`
        return
      }
      section.innerHTML = `
        ${feedback}
        ${folders
          ? '<p class="muted">点击路径打开文件夹。删除文件夹时，所有子目录和文件会一起移入回收站。</p>'
          : `<div class="trash-bar"><strong>共 ${items.length} 项</strong>
              <button id="trash-clear" class="plain trash-danger" ${skipped ? 'disabled' : ''}>${icon('Trash2')}清空回收站</button>
            </div>
            <p class="muted">恢复到原位置时不会覆盖同名文件或文件夹。</p>`}
        <input type="search" aria-label="筛选路径" placeholder="筛选路径">
        <div class="trash-list"></div>`
      const list = section.querySelector('.trash-list')
      const input = section.querySelector('input')
      input.value = filter
      if (!folders) $('trash-clear').onclick = () => confirmPurge(null, input.value)
      const entries = folders ? items.map((path) => ({ path, kind: 'folder' })) : items
      let limit = 50
      function draw() {
        const query = input.value.trim().toLowerCase()
        const matches = query ? entries.filter((item) => item.path.toLowerCase().includes(query)) : entries
        list.innerHTML = matches.slice(0, limit).map((item, index) => `
          <div class="trash-row">
            ${icon(item.kind === 'folder' ? 'Folder' : 'FileText')}
            <div>
              ${folders
                ? `<button class="trash-open" id="trash-path-${index}" data-dir="${esc(item.path)}">${esc(item.path)}</button>`
                : `<strong id="trash-path-${index}">${esc(item.path)}</strong>
                  <small>${new Date(item.deleted).toLocaleString('zh-CN')} · ${counts(item)}</small>`}
            </div>
            ${folders
              ? `<button data-trash-delete="${index}" aria-describedby="trash-path-${index}" class="plain trash-danger">删除</button>`
              : `<span class="trash-actions">
                  <button data-trash-restore="${index}" aria-describedby="trash-path-${index}" class="plain">${icon('RotateCcw')}恢复</button>
                  <button data-trash-purge="${index}" aria-describedby="trash-path-${index}" class="plain trash-danger">彻底删除</button>
                </span>`}
          </div>`).join('') || '<p class="muted">未找到匹配的路径。</p>'
        if (matches.length > limit)
          list.insertAdjacentHTML('beforeend', '<button class="plain" data-more>加载更多</button>')
        list.onclick = (event) => {
          const button = event.target.closest('button')
          if (!button || button.disabled || button.hasAttribute('data-dir')) return
          if (button.hasAttribute('data-more')) {
            limit += 50
            draw()
          } else if (folders) {
            preview({ kind: 'folder', path: matches[button.dataset.trashDelete].path })
          } else if (button.hasAttribute('data-trash-purge')) {
            confirmPurge(matches[button.dataset.trashPurge], input.value)
          } else {
            change(section, 'restore', { id: matches[button.dataset.trashRestore].id }, button, input.value)
          }
        }
      }
      input.oninput = () => {
        limit = 50
        draw()
      }
      draw()
    })
  }
  return { preview, folders: () => browse(true), list: () => browse(false) }
}
