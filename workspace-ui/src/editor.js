import { diffLines } from 'diff'
import katex from 'katex'
import { $, api, revisionLabel, btn, esc, icon, popup } from './ui.js'
import { md, renderMarkdown } from './markdown.js'
import { titleOf, wikiName } from './model.js'
import { keepUnchanged } from './changes.js'
import { guardEditorImages, imageTools } from './images.js'
import { codeTools } from './code-editor.js'
import { renderCodeMenu, renderInsertedCode } from './code-view.js'
import { hints } from './highlight.js'
import { sourceReason } from './markdown-structure.js'
import { bindCellBreaks, instantMarkdown } from './editor-breaks.js'

let active, assets
function loadEditor() {
  if (!assets) {
    assets = Promise.all(
      [
        ['lute', 'vditorLuteScript'],
        ['zh', 'vditorI18nScriptzh_CN'],
        ['icons', 'localIcons'],
        ['vditor', 'localVditor'],
      ].map(
        ([name, id]) =>
          new Promise((ok, fail) => {
            const script = document.createElement('script')
            script.id = id
            script.src = '/vendor/' + name + '.js'
            script.async = false
            script.onload = ok
            script.onerror = fail
            document.head.appendChild(script)
          })
      )
    )
  }
  return assets
}

export function notifyEdit(model) {
  if (!active) return
  active.model = model
  if (active.doc.id && model.byId.get(active.doc.id)?.rev !== active.doc.rev) {
    active.warn('磁盘上的版本已变更。你的草稿仍在这里，保存前请对照新版。')
  }
}
export function diff(from, to) {
  if (from === to) return '<p class="muted">正文没有变化</p>'
  const changes = diffLines(from, to, { maxEditLength: 900 }) || [
    { removed: true, value: from },
    { added: true, value: to },
  ]
  return (
    '<div class="diff">' +
    changes
      .map(
        (p) =>
          `<pre class="${p.added ? 'add' : p.removed ? 'remove' : ''}"><i>${p.added ? '+' : p.removed ? '−' : ' '}</i>${esc(p.value)}</pre>`
      )
      .join('') +
    '</div>'
  )
}

export function openEditor(doc, model, done, updateIndex) {
  if (active) return
  const dialog = $('editor')
  const fresh = !doc.id
  let vd,
    ready = false,
    mode = 'source',
    busy = false,
    uploading = '',
    base = '',
    before = '',
    sourceWarning = '',
    timer,
    fallback
  const note = { doc, model, warn }
  active = note
  dialog.innerHTML = `<header class="edit-head"><span class="file">${icon('FileText')}</span>
    <div class="edit-title"><strong>${esc(titleOf(doc.path))}</strong><small>${esc(doc.path)}</small></div>
    <div class="end">${btn('cancel', '', '取消编辑', '取消')}${btn('download', 'Download', '下载草稿')}
      ${btn('save', 'Check', '保存到文件', '保存到文件', 'primary')}</div></header>
    <div class="switches"><div class="switch">${btn('ir', '', '即时渲染', '即时渲染')}${btn('source', '', '源码', '源码')}</div>
    ${btn('code', 'CodeXml', '插入代码块', '代码块')}
    ${btn('image', 'Image', '插入图片', '图片')}<input type="file" id="image-files" hidden multiple>
    ${btn('math', 'Sigma', '插入公式', '公式')}${btn('wiki', 'Link2', '插入双链', '双链')}${btn('diff', 'FileDiff', '查看改动', '查看改动')}</div>
    <div id="editor-alert" role="alert" hidden></div>
    <div class="pad"><div id="vhost" hidden></div>
      <div id="split"><textarea id="source" spellcheck="false" aria-label="Markdown 源码" placeholder="写下你的理解…"></textarea>
      <article class="prose" id="preview"></article></div></div>
    <footer><span id="hint"></span><span id="dirty" role="status"></span></footer>`
  const source = $('source'),
    host = $('vhost')
  const button = (id) => dialog.querySelector(`[data-action="${id}"]`)
  source.value = doc.body
  const value = (exporting = true) => {
    if (mode !== 'ir' || !ready) return source.value
    const current = vd.getValue().replace(/\r\n/g, '\n')
    // The live counter does not need to parse Markdown on every keystroke.
    return exporting ? instantMarkdown(before, base, current, md) : keepUnchanged(before, base, current)
  }
  const locked = () => Boolean(busy || uploading || (mode === 'ir' && !ready))
  const dirty = (text = value()) => !!uploading || fresh || text !== doc.body
  function warn(message) {
    $('editor-alert').hidden = !message
    $('editor-alert').textContent = message
  }
  function state() {
    if (active !== note) return
    const text = value(false)
    $('dirty').textContent =
      `${text.replace(/\s/g, '').length.toLocaleString()} 字 · ${uploading || (busy ? '保存中…' : dirty(text) ? '未保存' : '与原文一致')}`
    button('save').disabled = button('image').disabled = button('code').disabled = locked()
    if (mode === 'source') {
      clearTimeout(timer)
      timer = setTimeout(() => {
        if (active === note && mode === 'source') $('preview').innerHTML = renderMarkdown(source.value, doc, true)
      }, 110)
    }
  }
  function setMode(next) {
    if (mode === 'ir') source.value = value()
    mode = next
    host.hidden = mode !== 'ir'
    $('split').hidden = mode === 'ir'
    for (const item of ['ir', 'source']) button(item).classList.toggle('on', mode === item)
    $('hint').textContent =
      mode === 'ir' ? '点击公式或图片可编辑 · Ctrl + V 粘贴图片' : '在预览中点击图片可编辑 · Ctrl + S 保存'
    state()
  }
  function matches(q = '') {
    return note.model.nodes.filter(
      (n) =>
        n.id !== doc.id &&
        !/[\[\]|#<>]/.test(n.path) &&
        n.path.toLowerCase().includes(q.trim().toLowerCase())
    )
  }
  async function instant() {
    if (mode === 'ir' || busy) return
    let reason
    try {
      reason = sourceReason(source.value)
    } catch {
      reason = '未能解析正文结构，为保留原文，已切换到源码编辑。'
    }
    if (reason) {
      sourceWarning = reason
      warn(reason)
      return
    }
    if (sourceWarning && $('editor-alert').textContent === sourceWarning) warn('')
    sourceWarning = ''
    setMode('ir')
    before = source.value
    try {
      await loadEditor()
      if (active !== note || mode !== 'ir') return
      if (vd) {
        if (ready) {
          vd.setValue(before, true)
          base = vd.getValue()
          state()
        }
        return
      }
      vd = new window.Vditor('vhost', {
        mode: 'ir',
        // Install the local-only image renderer before rendering user Markdown.
        value: '',
        lang: 'zh_CN',
        i18n: window.VditorI18n,
        cdn: '/vendor',
        icon: '',
        height: '100%',
        width: '100%',
        minHeight: 130,
        cache: { enable: false },
        counter: { enable: false },
        resize: { enable: false },
        outline: { enable: false },
        placeholder: '写下你的理解，输入 [[ 连接一篇笔记…',
        toolbar:
          innerWidth < 600
            ? ['headings', 'bold', 'italic', 'list', 'quote', 'undo', 'redo']
            : [
                'headings',
                'bold',
                'italic',
                'strike',
                '|',
                'list',
                'ordered-list',
                'check',
                'quote',
                '|',
                'inline-code',
                'table',
                'link',
                '|',
                'undo',
                'redo',
              ],
        toolbarConfig: { pin: false },
        tab: '    ',
        typewriterMode: false,
        hint: {
          delay: 120,
          parse: false,
          emoji: {},
          extend: [
            {
              key: '[[',
              hint: async (key) =>
                matches(key)
                  .slice(0, 8)
                  .map((n) => ({ html: esc(n.title), value: esc(wikiName(n, note.model.nodes)) })),
            },
          ],
        },
        preview: {
          theme: { current: 'light', path: '/vendor' },
          math: { engine: 'KaTeX', inlineDigit: true },
          // Use the local shared highlighter in Vditor's preview hook.
          // Disable only its independent script loader.
          hljs: { enable: false, style: 'github', langs: [...hints, 'math'], renderMenu: renderCodeMenu },
          markdown: {
            sanitize: true,
            autoSpace: false,
            fixTermTypo: false,
            inlineMath: true,
            mathBlockPreview: true,
            codeBlockPreview: true,
          },
        },
        input: () => {
          if (ready && mode === 'ir') state()
        },
        after: () => {
          if (active !== note) return
          guardEditorImages(vd.vditor.lute, () => doc.path)
          vd.setValue(before, true)
          ready = true
          base = vd.getValue().replace(/\r\n/g, '\n')
          const pane = host.querySelector('.vditor-ir [contenteditable="true"]')
          if (pane) bindCellBreaks(pane)
          pane?.setAttribute('aria-label', 'Vditor 即时渲染编辑区')
          pane?.setAttribute('role', 'textbox')
          state()
        },
      })
      fallback = setTimeout(() => {
        if (active === note && !ready) {
          setMode('source')
          warn('即时渲染加载超时，已保留原始 Markdown。')
        }
      }, 5000)
    } catch {
      if (active === note) {
        setMode('source')
        warn('未能加载 Vditor，仍可用源码编辑。')
      }
    }
  }
  function insertAtCursor() {
    if (mode === 'source') {
      const start = source.selectionStart,
        end = source.selectionEnd
      return (text, block) => {
        $('popup').close()
        source.focus()
        source.setRangeText(block ? '\n\n' + text + '\n\n' : text, start, end, 'end')
        state()
      }
    }
    const selection = window.getSelection()
    let caret =
      selection.rangeCount && host.contains(selection.anchorNode)
        ? selection.getRangeAt(0).cloneRange()
        : null
    return (text, block) => {
      $('popup').close()
      const pane = host.querySelector('.vditor-ir [contenteditable="true"]')
      if (!ready || !pane) return
      pane.focus()
      if (!caret || !pane.contains(caret.startContainer)) {
        caret = document.createRange()
        caret.selectNodeContents(pane)
        caret.collapse(false)
      }
      selection.removeAllRanges()
      selection.addRange(caret)
      if (block) {
        vd.insertMD(text)
        renderInsertedCode(pane)
      } else vd.insertValue(esc(text), true)
      state()
    }
  }
  const editorTools = {
    value,
    putAtCursor: insertAtCursor,
    locked,
    replace(body) {
      if (mode === 'source') source.value = body
      else {
        before = body
        vd.setValue(body)
        base = vd.getValue().replace(/\r\n/g, '\n')
      }
      state()
    },
    warn,
  }
  const pad = dialog.querySelector('.pad')
  const code = codeTools(pad, { ...editorTools, inSource: () => mode === 'source' })
  const image = imageTools(pad, {
    ...editorTools,
    path: () => doc.path,
    progress(message) {
      uploading = message
      pad.inert = !!uploading
      state()
    },
  })
  function mathBox() {
    const put = insertAtCursor()
    popup(
      '插入公式',
      `<label>LaTeX 表达式<textarea id="latex" rows="3" spellcheck="false" autofocus placeholder="例如 x(t)=x_0+vt"></textarea></label>
      <label class="check"><input type="checkbox" id="block" checked>独立公式</label>
      <div class="math-output" id="result"></div><div class="foot"><small>无需添加 $</small>
      <button id="insert" class="primary">插入到正文</button></div>`
    )
    const field = $('latex'),
      block = $('block'),
      output = $('result')
    field.value = '\\frac{\\mathrm{d}^4 x}{\\mathrm{d}t^4}'
    field.select()
    function preview() {
      try {
        const text = field.value.trim()
        if (!text || text.includes('$') || (!block.checked && text.includes('\n')))
          throw Error('请填写有效的公式。')
        katex.render(text, output, {
          displayMode: block.checked,
          throwOnError: true,
          trust: false,
          maxExpand: 1000,
          maxSize: 25,
        })
        $('insert').disabled = false
      } catch (e) {
        output.textContent = e.message
        $('insert').disabled = true
      }
    }
    field.oninput = block.onchange = preview
    preview()
    $('insert').onclick = () => {
      const v = field.value.trim()
      put(block.checked ? '$$\n' + v + '\n$$' : '$' + v + '$', block.checked)
    }
  }
  function wikiBox() {
    const put = insertAtCursor()
    popup(
      '关联笔记',
      '<input id="wiki-search" aria-label="查找笔记" autofocus placeholder="输入标题或目录"><div id="options" class="results"></div>'
    )
    const fill = () => {
      const nodes = matches($('wiki-search').value).slice(0, 60)
      $('options').innerHTML =
        nodes
          .map(
            (n) => `<button class="row" data-target="${n.id}">${icon('FileText')}
        <span><b>${esc(n.title)}</b><small>${esc(n.path)}</small></span>${icon('Plus')}</button>`
          )
          .join('') || '<p class="muted">没有可关联的笔记</p>'
    }
    $('wiki-search').oninput = fill
    $('options').onclick = (e) => {
      const n = note.model.byId.get(e.target.closest('button')?.dataset.target)
      if (n) put(wikiName(n, note.model.nodes))
    }
    fill()
  }
  function download() {
    const link = document.createElement('a')
    link.download = titleOf(doc.path) + '-草稿.md'
    link.href = URL.createObjectURL(new Blob([value()], { type: 'text/markdown;charset=utf-8' }))
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 3000)
  }
  function finish(saved) {
    active = null
    clearTimeout(timer)
    clearTimeout(fallback)
    $('popup').close()
    if (ready) vd.destroy()
    dialog.close()
    dialog.innerHTML = ''
    document.body.classList.remove('editing')
    done(saved)
  }
  function cancel() {
    if (busy || uploading) return
    if (!dirty() || (fresh && !value())) return finish()
    popup(
      '放弃未保存的修改？',
      '<p>关闭后将丢失当前草稿。可以先返回编辑器下载草稿。</p><div class="foot"><button id="discard" class="plain">放弃修改</button><button data-action="close" class="primary">继续编辑</button></div>'
    )
    $('discard').onclick = () => finish()
  }
  function merge(disk, body) {
    popup(
      '手动合并',
      `<p>以磁盘原文（修订 ${revisionLabel(disk.rev)}） 为基础。编辑草稿，核对后带回编辑器。此处不会写入文件。</p>
      <div class="merge"><label>磁盘原文<textarea id="disk" readonly></textarea></label>
      <label>我的草稿<textarea id="draft" spellcheck="false"></textarea></label></div>
      <div class="foot"><button data-action="close" class="plain">取消</button>
      <button id="use-merged" class="primary">确认合并，返回编辑器</button></div>`,
      true
    )
    $('disk').value = disk.body
    $('draft').value = body
    $('use-merged').onclick = () => {
      const merged = $('draft').value
      $('popup').close()
      doc = disk
      note.doc = disk
      dialog.querySelector('.edit-title small').textContent = disk.path
      dialog.querySelector('.edit-title strong').textContent = titleOf(disk.path)
      setMode('source')
      source.value = merged
      state()
      warn('已载入合并内容。请查看改动，确认后再保存到文件。')
    }
  }
  async function conflict(message, body) {
    warn(message + '。网页草稿已保留。')
    if (fresh) return
    try {
      const disk = await api('read', { id: doc.id })
      if (active !== note) return
      popup(
        '磁盘版本与网页草稿',
        `<p>磁盘原文 · 修订 ${revisionLabel(disk.rev)} · ${esc(disk.path)}。下方以红色标出磁盘原文，绿色标出你的草稿。请先保留草稿再重新编辑。</p>
        ${diff(disk.body, body)}<div class="foot"><button id="keep" class="plain">下载草稿</button>
        <button data-action="close" class="plain">继续编辑</button>
        <button id="merge" class="primary">手动合并</button></div>`,
        true
      )
      $('keep').onclick = download
      $('merge').onclick = () => merge(disk, body)
    } catch (e) {
      warn(e.message + '。未覆盖原文件，可先下载草稿。')
    }
  }
  async function save() {
    if (locked()) return
    const body = value()
    busy = true
    dialog.querySelector('.pad').inert = true
    state()
    try {
      const saved = await api(
        fresh ? 'create' : 'save',
        fresh ? { path: doc.path, body } : { id: doc.id, base: doc.rev, body }
      )
      // Refresh the projection while the dialog still owns focus. A delayed
      // navigation after closing would interrupt the user's next action.
      await updateIndex()
      finish(saved)
    } catch (e) {
      if (e.status === 409) await conflict(e.message, body)
      else warn(e.message)
    } finally {
      busy = false
      if (active === note) {
        dialog.querySelector('.pad').inert = false
        state()
      }
    }
  }
  const actions = {
    save,
    cancel,
    download,
    source: () => setMode('source'),
    ir: instant,
    image,
    code,
    math: mathBox,
    wiki: wikiBox,
    diff: () => popup('查看改动', diff(doc.body, value()), true),
  }
  dialog.onmousedown = (e) => {
    if (['wiki', 'math', 'image', 'code'].includes(e.target.closest('button')?.dataset.action)) e.preventDefault()
  }
  dialog.onclick = (e) => {
    const action = e.target.closest('button')?.dataset.action
    if (busy || uploading || !actions[action]) return
    if (mode === 'ir' && !ready && ['math', 'wiki', 'image', 'code'].includes(action)) return
    actions[action]()
  }
  dialog.oncancel = (e) => {
    e.preventDefault()
    cancel()
  }
  dialog.onkeydown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault()
      save()
    }
  }
  source.oninput = state
  dialog.showModal()
  document.body.classList.add('editing')
  note.dirty = dirty
  setMode('source')
  instant()
}
window.addEventListener('beforeunload', (event) => {
  if (active?.dirty()) {
    event.preventDefault()
    event.returnValue = ''
  }
})
