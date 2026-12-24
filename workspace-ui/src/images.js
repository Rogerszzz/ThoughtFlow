import { $, api, esc, popup } from './ui.js'

const imageFile = /^[a-f0-9]{64}\.(png|jpg|gif|webp)$/
const accept = 'image/png,image/jpeg,image/gif,image/webp'
const folder = (path) => '../'.repeat(path.split('/').length - 1) + 'attachments/'
const resources = new Map()

// Never use an arbitrary Markdown destination as the src of an image.
export function imageName(path, dest) {
  if (!path || !dest) return
  const prefix = folder(path)
  const name = dest.slice(prefix.length)
  if (dest.startsWith(prefix) && imageFile.test(name)) return name
}

// Blob URLs are private to this page. Never reuse a src supplied in a note,
// and never put these transient URLs into the Markdown that Vditor saves.
export function imageSource(img) {
  const url = resources.get(img.dataset.tfImage)?.url
  return url && url === img.getAttribute('src') ? url : null
}

function paint(entry, img) {
  if (entry.url) {
    if (img.getAttribute('src') !== entry.url) img.src = entry.url
  } else if (entry.error) {
    img.classList.add('missing-image')
    img.title = entry.error
  }
}

async function loadImage(name, entry) {
  const binary = 'image/' + name.split('.')[1].replace('jpg', 'jpeg')
  try {
    const blob = await api('images/read', { name }, { binary, signal: entry.controller.signal })
    if (entry.controller.signal.aborted) return
    entry.url = URL.createObjectURL(blob)
  } catch (error) {
    if (entry.controller.signal.aborted) return
    entry.error = error.message
  }
  for (const img of entry.targets) paint(entry, img)
}

function release(name, entry) {
  clearTimeout(entry.timer)
  entry.controller.abort()
  if (entry.url) URL.revokeObjectURL(entry.url)
  resources.delete(name)
}

// Vditor replaces whole blocks as the user types. Share each in-flight request
// and object URL across editor, preview and reader until the last copy leaves.
function refreshImages() {
  for (const entry of resources.values()) entry.targets.clear()
  for (const img of document.querySelectorAll('img[data-tf-image]')) {
    const name = img.dataset.tfImage
    if (!imageFile.test(name) || img.closest('dialog:not([open])')) continue
    let entry = resources.get(name)
    if (!entry) {
      entry = { targets: new Set(), controller: new AbortController() }
      resources.set(name, entry)
      loadImage(name, entry)
    }
    clearTimeout(entry.timer)
    entry.timer = null
    entry.targets.add(img)
    paint(entry, img)
  }
  for (const [name, entry] of resources) {
    if (!entry.targets.size && !entry.timer) {
      entry.timer = setTimeout(() => release(name, entry), 400)
    }
  }
}

export function watchImages() {
  const containsImage = (n) =>
    n.nodeType === 1 && (n.matches('img[data-tf-image]') || n.querySelector('img[data-tf-image]'))
  const observer = new MutationObserver((changes) => {
    if (changes.some((m) => m.type === 'attributes' ||
      [...m.addedNodes, ...m.removedNodes].some(containsImage))) refreshImages()
  })
  for (const id of ['main', 'editor', 'popup']) {
    observer.observe($(id), { childList: true, subtree: true, attributeFilter: ['open'] })
  }
  window.addEventListener('pagehide', () => {
    for (const [name, entry] of resources) release(name, entry)
  })
  window.addEventListener('pageshow', refreshImages)
}

// Vditor 4 serializes the Markdown from separate marker spans. Remap only the
// thumbnail, before insertion into the live DOM, including on paste and reparse.
export function guardEditorImages(lute, path) {
  for (const key of ['Md2VditorIRDOM', 'SpinVditorIRDOM', 'HTML2VditorIRDOM']) {
    const render = lute[key].bind(lute)
    lute[key] = (...args) => {
      const html = render(...args)
      if (!/<img\b/i.test(html)) return html
      const template = document.createElement('template')
      template.innerHTML = html
      for (const img of template.content.querySelectorAll('img')) {
        const name = imageName(path(), img.getAttribute('src'))
        img.removeAttribute('src')
        img.removeAttribute('srcset')
        img.removeAttribute('data-tf-image')
        if (name) {
          img.dataset.tfImage = name
          img.title = '编辑图片'
        } else {
          img.alt = '[未加载外部图片]'
        }
      }
      return template.innerHTML
    }
  }
}

function imageText(alt, dest) {
  return '![' + alt.replace(/[\n\r\[\]\\<>]/g, ' ').trim() + '](' + dest + ')'
}

async function upload(file) {
  if (file.size > 10 * 1024 * 1024) throw Error('单张图片不能超过 10 MiB')
  if (!file.size || (file.type && !accept.split(',').includes(file.type)))
    throw Error('请选择 PNG、JPEG、GIF 或 WebP 图片')
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(Error('无法读取图片，请重新选择'))
    reader.onload = () => resolve(reader.result.split(',')[1])
    reader.readAsDataURL(file)
  })
  const { name } = await api('images/upload', { data })
  if (!imageFile.test(name)) throw Error('上传返回的图片名称无效')
  return name
}

export function imageTools(pad, { path, value, putAtCursor, replace, warn, locked, progress }) {
  const picker = $('image-files')
  picker.accept = accept
  async function insert(files, put) {
    if (!files.length || locked()) return
    const links = []
    try {
      for (const file of files) {
        progress('正在上传图片 ' + (links.length + 1) + '/' + files.length)
        const name = await upload(file)
        links.push(imageText(file.name, folder(path()) + name))
      }
      // Commit the group at the saved caret only once, after all uploads pass.
      progress('')
      put(links.join('\n\n'), true)
    } catch (e) {
      progress('')
      warn('未插入图片。' + e.message)
    }
  }
  function receive(event) {
    const data = event.clipboardData || event.dataTransfer
    if (!data) return
    const files = Array.from(data.files)
    if (!files.length) {
      for (const item of data.items || []) {
        const file = item.kind === 'file' && item.getAsFile()
        if (file) files.push(file)
      }
    }
    if (!files.length && !data.types.includes('Files')) {
      // Do not let Vditor mount a temporary <img> from HTML/Word clipboard
      // content before it has a chance to pass our destination check.
      if (!/<(?:img|picture|v:imagedata)\b/i.test(data.getData('text/html'))) return
      event.preventDefault()
      event.stopPropagation()
      const text = data.getData('text/plain')
      if (text && !locked()) document.execCommand('insertText', false, text)
      warn('剪贴板里没有可上传的图片文件，请单独复制图片或选择本地图片。')
      return
    }
    event.preventDefault()
    event.stopPropagation()
    if (locked()) return
    if (!files.length) return warn('未读取到图片文件，请点击「图片」重新选择。')
    if (event.type === 'drop') {
      const range = document.caretRangeFromPoint?.(event.clientX, event.clientY)
      if (range && pad.querySelector('.vditor-ir')?.contains(range.startContainer)) {
        const sel = getSelection()
        sel.removeAllRanges()
        sel.addRange(range)
      }
    }
    insert(files, putAtCursor())
  }
  pad.addEventListener('paste', receive, true)
  pad.addEventListener('drop', receive, true)
  pad.addEventListener('dragover', (event) => {
    if (event.dataTransfer.types.includes('Files')) event.preventDefault()
  })
  pad.addEventListener('click', editImage, true)
  function editImage(event) {
    const img = event.target.closest('#preview img, .vditor-ir img')
    if (!img || locked()) return
    event.preventDefault()
    event.stopPropagation()
    const name = img.dataset.tfImage
    if (!imageFile.test(name)) return
    const dest = folder(path()) + name
    const body = value()
    const peers = [...img.closest('#preview, .vditor-ir').querySelectorAll('img')].filter(
      (item) => item.dataset.tfImage === name
    )
    const matches = [...body.matchAll(/!\[([^\n\[\]]*)\]\(([^)\s]+)\)/g)].filter((m) => m[2] === dest)
    // Do not accidentally edit a literal example in a code block.
    const match = matches[peers.indexOf(img)]
    if (!match || matches.length !== peers.length) {
      warn('无法唯一定位这张图片。请切到源码模式修改引用。')
      return
    }
    const box = popup(
      '编辑图片',
      '<img class="image-sample" data-tf-image="' + name + '" alt="所选图片">' +
        '<label>图片说明<input id="image-alt" value="' + esc(match[1]) + '" autofocus></label>' +
        '<label>替换图片<input id="image-replace" type="file" accept="' + accept + '"></label>' +
        '<small>替换或移除只影响此处引用，原图仍保留在附件目录中。</small>' +
        '<div class="foot"><button id="image-remove" class="plain">移除图片</button>' +
        '<button id="image-apply" class="primary">应用修改</button></div>'
    )
    function apply(text) {
      box.close()
      replace(body.slice(0, match.index) + text + body.slice(match.index + match[0].length))
    }
    $('image-remove').onclick = () => apply('')
    $('image-apply').onclick = async () => {
      const file = $('image-replace').files[0]
      const alt = $('image-alt').value
      if (!file) return apply(imageText(alt, dest))
      box.close()
      progress('正在上传替换图片')
      try {
        const name = await upload(file)
        apply(imageText(alt, folder(path()) + name))
      } catch (e) {
        warn('未替换图片。' + e.message)
      } finally {
        progress('')
      }
    }
  }
  return () => {
    const put = putAtCursor()
    picker.value = ''
    picker.onchange = () => insert([...picker.files], put)
    picker.click()
  }
}
