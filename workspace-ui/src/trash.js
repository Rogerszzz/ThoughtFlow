import './trash.css'
import { $, api, esc, icon, popup, toast } from './ui.js'

function counts(item) {
  return item.kind === 'folder'
    ? `${item.notes} 篇笔记 · ${item.folders} 个子文件夹 · ${item.other} 个其他文件`
    : '1 篇笔记'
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
  async function change(section, action, data, button) {
    if (button.disabled) return
    const moving = action === 'move'
    const message = section.querySelector('.form-error')
    const buttons = section.querySelectorAll('button, input')
    buttons.forEach((b) => (b.disabled = true))
    button.textContent = moving ? '正在移入…' : '正在恢复…'
    message.textContent = ''
    try {
      const result = await api('trash/' + action, data)
      await sync()
      if (section.isConnected && $('popup').open) go('library')
      toast(moving ? '已移入回收站，可从「全部笔记」恢复。' : '已恢复到 ' + result.path)
    } catch (err) {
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
        <div class="trash-path">${icon(folder ? 'Folder' : 'FileText')}<strong>${esc(item.path)}</strong></div>
        <p class="trash-counts">${counts(item)}</p>
        ${folder ? '<p>整个文件夹及其中的所有内容都会移入回收站。</p>' : ''}
        ${folder && item.examples?.length ? `<details class="trash-examples">
          <summary>查看文件示例</summary><ul>${item.examples.map((s) => `<li>${esc(s)}</li>`).join('')}</ul>
        </details>` : ''}
        ${item.incoming ? `<p class="trash-warning">另有 ${item.incoming} 篇笔记引用了这里的内容，移入后相关链接可能失效。</p>` : ''}
        <p class="muted">其他笔记、共享图片和审核记录保持不变。可以在「全部笔记 → 回收站」恢复到原位置。</p>
        <p class="form-error" role="alert"></p>
        <div class="foot trash-foot"><button id="trash-cancel" data-action="close" class="plain">取消</button>
          <button id="trash-confirm" class="primary">${icon('Trash2')}移入回收站</button>
        </div>`
      $('trash-confirm').onclick = (event) =>
        change(section, 'move', { ticket: item.ticket }, event.currentTarget)
      $('trash-cancel').focus({ preventScroll: true })
    })
  }

  function browse(folders) {
    return load(folders ? '管理文件夹' : '回收站', folders ? 'folders' : 'list', {}, (section, { items }) => {
      if (!items.length) {
        section.innerHTML = `<p class="muted">${folders ? '没有可以删除的文件夹。' : '回收站为空。'}</p>`
        return
      }
      section.innerHTML = `
        <p class="muted">${folders ? '按完整路径查看文件夹，包括空目录。删除前可以核对所有子目录和文件的数量。' : '恢复时保留原始路径，不会覆盖同名文件或文件夹。'}</p>
        <input type="search" aria-label="筛选路径" placeholder="筛选路径">
        <p class="form-error" role="alert"></p>
        <div class="trash-list"></div>`
      const list = section.querySelector('.trash-list')
      const input = section.querySelector('input')
      const entries = folders ? items.map((path) => ({ path, kind: 'folder' })) : items
      let limit = 50
      function draw() {
        const query = input.value.trim().toLowerCase()
        const matches = query ? entries.filter((item) => item.path.toLowerCase().includes(query)) : entries
        list.innerHTML = matches.slice(0, limit).map((item, index) => `
          <div class="trash-row">
            ${icon(item.kind === 'folder' ? 'Folder' : 'FileText')}
            <div><strong id="trash-path-${index}">${esc(item.path)}</strong>
              ${folders ? '' : `<small>${new Date(item.deleted).toLocaleString('zh-CN')} · ${counts(item)}</small>`}
            </div>
            ${folders
              ? `<button data-trash-delete="${index}" aria-describedby="trash-path-${index}" class="plain trash-danger">删除</button>`
              : `<button data-trash-restore="${index}" aria-describedby="trash-path-${index}" class="plain">${icon('RotateCcw')}恢复</button>`}
          </div>`).join('') || '<p class="muted">未找到匹配的路径。</p>'
        if (matches.length > limit)
          list.insertAdjacentHTML('beforeend', '<button class="plain" data-more>加载更多</button>')
        list.onclick = (event) => {
          const button = event.target.closest('button')
          if (!button || button.disabled) return
          if (button.hasAttribute('data-more')) {
            limit += 50
            draw()
          } else if (folders) {
            preview({ kind: 'folder', path: matches[button.dataset.trashDelete].path })
          } else {
            change(section, 'restore', { id: matches[button.dataset.trashRestore].id }, button)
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
