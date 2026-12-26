import { escape as h, paragraph, pathReference } from './ink.mjs'
import { button, tool, stamp } from './ui.mjs'
import { desk, timeline, roleTip, teaser } from './desk.mjs'
import { createRecall, questionOf, searchItems } from './recall.mjs'
import { studySession } from './study.mjs'
import { sourceActions } from './sources.mjs'
import { historyOf, rediscover } from './lineage.mjs'
import { openTrail } from './trail.mjs'
import { sheet } from './calc.mjs'

const $ = (selector, root = document) => root.querySelector(selector)
const shell = $('#shell'),
  modal = $('#modal')
const demo = location.pathname.startsWith('/demo')
const scope = demo ? 'demo' : 'personal'
const state = {
  entries: [],
  page: 'journal',
  draft: '',
  pending: null,
  sending: false,
  filter: '',
  max: 30,
  offset: 0,
  preview: false,
  demo,
  guide: demo,
  scenario: 0,
  studying: false,
  cueIndex: 0,
  reply: null,
  parked: [],
  outbox: [],
}
const find = (id) => state.recall.byId.get(id)
let toastTimer
function toast(message, error = false, undo = '') {
  let el = $('#toast')
  if (modal.open) {
    if (!$('#notice', modal)) modal.insertAdjacentHTML('beforeend', '<div id="notice" role="status"></div>')
    el = $('#notice', modal)
  }
  clearTimeout(toastTimer)
  el.className = error ? 'error show' : 'show'
  el.textContent = message
  if (undo) el.insertAdjacentHTML('beforeend', button(undo, null, '撤销', 'undo'))
  toastTimer = setTimeout(
    () => {
      el.className = ''
      el.replaceChildren()
    },
    error || undo ? 6500 : 2400
  )
}
async function api(action, data) {
  let response
  try {
    response = await fetch(
      `/api/${scope}/${action}`,
      data
        ? {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Fold': '1' },
            body: JSON.stringify({ ...data, library: state.library }),
          }
        : { cache: 'no-store' }
    )
  } catch {
    throw new Error('连接中断。请保持本页打开，检查终端后重试。')
  }
  const result = await response.json()
  if (!response.ok) throw Object.assign(new Error(result.error), result)
  return result
}
function dialog(title, content, cls = '') {
  $('#toast').className = ''
  modal.className = cls
  modal.setAttribute('aria-label', title)
  modal.innerHTML = `<div class="dialog-title"><h2>${h(title)}</h2>${tool('close', 'close', '关闭')}</div>${content}`
  modal.scrollTop = 0
  if (!modal.open) modal.showModal()
}
function locate(item) {
  const path =
    state.root +
    (item ? (state.root.includes('\\') ? '\\' + item.file.replaceAll('/', '\\') : '/' + item.file) : '')
  dialog(
    item ? '磁盘原文' : '本机资料库',
    `
    <p>${item ? '请用 VS Code 打开以下文件。' : '所有文字都保存在这台电脑上。备份时，请复制整个资料库目录。'}</p>
    <code class="filepath">${h(path)}</code>
    <div class="actions">${button('copy-path', 'copy', '复制路径', 'light', item?.id || '')}${state.studying ? '' : button('refresh', 'retry', '重新读取')}</div>
    <p class="hint">随记按日期合并为 UTF-8 Markdown。请保留每条上方的时间和编号，在下方直接编辑正文。判断另存于「判断」目录。</p>`
  )
}
function derive() {
  const s = state
  s.recall = createRecall(s.entries, s.events)
  s.history = historyOf(s.entries)
  const notes = s.entries.filter((x) => x.kind === 'note')
  s.notes = notes
  s.book = s.entries.filter((x) => x.kind === 'judgment')
  s.questions = notes.filter(
    (x) => questionOf(x) && !s.recall.links(x.id).some((y) => y.role === 'corrects' && !y.reverse)
  )
  const latest = notes[0]
  s.tip = s.recall.echo(latest)
  const muted = new Set(
    s.events
      .filter((e) => e.role === 'dismiss' && (e.a === latest?.id || e.b === latest?.id))
      .map((e) => (e.a === latest?.id ? e.b : e.a))
  )
  if (muted.size) s.tip = null
  s.queue = rediscover(s).filter((x) => x.q.id !== s.tip?.item.id && !muted.has(x.q.id))
  s.cueIndex = s.queue.length ? s.cueIndex % s.queue.length : 0
  s.cue = s.queue[s.cueIndex]?.q
}
function render(focus = false) {
  if (state.studying) return
  state.preview = false
  shell.innerHTML = desk(state)
  if ($('#entry')) {
    if (state.draft) inputChanged()
    if (focus) $('#entry').focus({ preventScroll: true })
  }
  document.title = ($('main h1')?.textContent || '随手记') + ' · 折页' + (demo ? ' · 演示' : '')
}
let interaction = 0
async function reload(force = false, background = false) {
  const at = ++interaction
  const data = await api(
    'index' + (force ? '?refresh=1' : background && state.version ? '?known=' + state.version : '')
  )
  if (state.library && data.library !== state.library)
    throw new Error('资料库已切换。请先复制草稿，再刷新本页。')
  if (data.unchanged || (background && at !== interaction)) return false
  Object.assign(state, data)
  derive()
  return true
}
function inputChanged() {
  const el = $('#entry')
  state.draft = el.value
  el.style.height = 'auto'
  el.style.height = Math.min(360, Math.max(102, el.scrollHeight + 1)) + 'px'
  $('#submit').disabled = !state.draft.trim()
}
async function record(approved = false) {
  if (!state.draft.trim()) return
  const text = state.draft
  const reply = state.reply
  const { item: ref, role } = state.reply || {}
  if (role === 'corrects' && !approved) {
    if (text === ref.text) return toast('文字没有改变。可以取消关联，或改好后再存。')
    dialog(
      '另存一条修订',
      `<div class="duo"><section><span class="tag">原话 · 保留</span>${paragraph(ref.text)}</section>
      <section><span class="tag now">这次的修订</span>${paragraph(text)}</section></div>
      <p class="hint">会在今天的随记末尾新增一条记录，保留旧版和之前的判断。</p>
      <div class="actions">${button('close', 'edit', '继续改', 'flat')}${button('confirm-correction', 'check', '追加修订', 'primary')}</div>`,
      'wide'
    )
    return
  }
  ++interaction
  if (
    state.pending?.text !== text ||
    state.pending?.ref !== ref?.id ||
    state.pending?.role !== role ||
    state.pending?.rev !== ref?.rev
  )
    state.pending = { id: crypto.randomUUID(), text, ref: ref?.id, role, rev: ref?.rev }
  state.outbox.push({ text, reply, request: state.pending })
  state.pending = null
  state.draft = ''
  state.reply = null
  if (state.preview) togglePreview()
  $('#entry').value = ''
  $('#entry').focus({ preventScroll: true })
  $('#compose .reply')?.remove()
  inputChanged()
  return flushRecords()
}
function syncJournal() {
  if (state.studying || state.page !== 'journal' || !$('#entry')) return
  // 不重建正在输入的文本框，保留输入法候选、当前选区和撤销历史。
  const template = document.createElement('template')
  template.innerHTML = desk(state)
  for (const selector of ['#list', '#side', '#rail', '.date']) {
    const next = template.content.querySelector(selector)
    if (next) $(selector)?.replaceWith(next)
  }
  $('.grid').className = template.content.querySelector('.grid').className
}
async function flushRecords() {
  if (state.sending) return
  state.sending = true
  try {
    while (state.outbox.length) {
      const current = state.outbox[0]
      let item
      try {
        item = await api('record', current.request)
      } catch (e) {
        // 只有按过提交的那次快照才会发送。若失败，保留后面所有已提交与未提交的文字。
        const failed = state.outbox.splice(0)
        if (state.draft) failed.push({ text: state.draft, reply: state.reply, request: state.pending })
        const retry = failed.shift()
        state.parked.unshift(...failed)
        state.draft = retry.text
        state.reply = retry.reply
        state.pending = retry.request
        if (state.studying || modal.open) return toast('未保存的随记留在了输入框，请返回后重试。', true)
        state.page = 'journal'
        state.guide = false
        render(true)
        if (!e.changed) throw e
        state.conflict = e.current
        dialog(
          '原话已在外部修改',
          `<p>磁盘内容没有被覆盖，你的补记也留在输入框里。</p>
      ${e.current ? '<div class="source-focus"><span class="tag">现在的原话</span>' + paragraph(e.current.text) + '</div>' : ''}
      <div class="actions">${button('detach', null, '改为独立随记', 'light')}${e.current ? button('replace-ref', 'retry', '对照新版', 'primary') : button('close', null, '保留草稿', 'primary')}</div>`
        )
        return
      }
      state.outbox.shift()
      state.cueIndex = 0
      state.offset = 0
      state.now = item.at
      state.version = ''
      state.entries = [item, ...state.entries.filter((x) => x.id !== item.id)]
      derive()
      syncJournal()
      if (!modal.open && !state.studying) toast('已存至 ' + item.file)
    }
  } finally {
    state.sending = false
  }
}
function insert(before, after, sample = '') {
  if (state.preview) togglePreview()
  const el = $('#entry')
  const start = el.selectionStart,
    end = el.selectionEnd
  const content = el.value.slice(start, end) || sample
  if (el.value.length + before.length + after.length + content.length - (end - start) > 40000)
    throw new Error('随记太长，请拆成两条再试。')
  el.setRangeText(before + content + after, start, end, 'end')
  el.focus()
  el.setSelectionRange(start + before.length, start + before.length + content.length)
  inputChanged()
}
function reference() {
  const entry = $('#entry')
  const selected = entry.value.slice(entry.selectionStart, entry.selectionEnd)
  dialog(
    '引用本地资料',
    `<p class="hint">只记位置，不上传、不移动，也不会打开文件。</p>
    <label class="field"><span>文件或目录路径</span><input id="ref-path" maxlength="1200" placeholder="试验\\虚构台架\\复测.csv" value="${h(selected)}"></label>
    <label class="field"><span>定位说明（可选）</span><input id="ref-label" maxlength="180" placeholder="例如：第 18 行，或视频 03:12"></label>
    <div class="actions">${button('close', null, '取消', 'flat')}${button('add-path', 'link', '插入引用', 'primary')}</div>`
  )
  $('#ref-path').focus()
}
function addReference() {
  const text = pathReference($('#ref-path').value, $('#ref-label').value)
  addText(text)
}
function addText(text) {
  const entry = $('#entry')
  const start = entry.selectionStart
  const prefix = start && !/^\s/.test(text) && !/\s$/.test(entry.value.slice(0, start)) ? ' ' : ''
  if (entry.value.length + text.length + prefix.length - (entry.selectionEnd - start) > 40000)
    throw new Error('随记太长，请拆成两条再试。')
  modal.close()
  if (state.preview) togglePreview()
  entry.setRangeText(prefix + text, start, entry.selectionEnd, 'end')
  entry.focus()
  inputChanged()
}
function calcEditor() {
  const entry = $('#entry')
  const code = entry.value.slice(entry.selectionStart, entry.selectionEnd).trim()
  dialog(
    '插入可调算式',
    `<p>把数字单独放一行，之后就能在「换个条件」里拖动它复算。</p>
    <label class="field"><span>每行一个等式</span><textarea rows="5" maxlength="16000" id="sheet-input" spellcheck="false" placeholder="数量 = 8&#10;自制 = 24 + 3 * 数量&#10;采购 = 7 * 数量">${h(code)}</textarea></label>
    <div id="sheet-values" role="status"></div>
    <p class="hint">支持 + − × ÷ ^、括号、min、max、abs、sqrt。把「# 结果单位：元」单独写一行。参数单位可以写成「件数 = 10 # 单位：件」。单位仅用于显示。</p>
    <div class="actions">${button('close', null, '取消', 'flat')}${button('add-calc', 'plus', '插入随记', 'primary')}</div>`
  )
  const input = $('#sheet-input'),
    out = $('#sheet-values')
  input.focus()
  input.oninput = () => {
    out.className = 'hint'
    try {
      const { outputs } = sheet(input.value)
      out.textContent = outputs.length
        ? outputs.map((x) => x.name + ' = ' + Number(x.value.toPrecision(11))).join('　')
        : '再写一行使用变量的表达式，看看结果。'
    } catch (e) {
      if (input.value.trim()) out.className = 'warning'
      out.textContent = input.value.trim() ? e.message : ''
    }
  }
  input.oninput()
}
function addCalc() {
  const code = $('#sheet-input').value.trim()
  if (!sheet(code).outputs.length) return toast('至少要有一个含运算或变量的结果。', true)
  const prefix = $('#entry').selectionStart > 0 ? '\n\n' : ''
  addText(prefix + '```calc\n' + code + '\n```\n')
}
function correct(id) {
  const item = find(id)
  if (state.draft) state.parked.push({ text: state.draft, reply: state.reply, request: state.pending })
  state.reply = { item, role: 'corrects' }
  state.draft = item.text
  state.guide = false
  page('journal')
  $('#entry').setSelectionRange(item.text.length, item.text.length)
}
function toggleNote(id, el) {
  const container = el.closest('.long-note'),
    item = find(id)
  const open = container.classList.toggle('open')
  container.innerHTML =
    (open ? paragraph(item.text) : teaser(item)) +
    button('expand-note', open ? 'up' : 'down', open ? '收起全文' : '展开全文', 'quiet', id)
  if (!open) container.closest('article').scrollIntoView({ block: 'start' })
}
function togglePreview() {
  state.preview = !state.preview
  const area = $('#entry'),
    preview = $('#preview')
  area.hidden = state.preview
  preview.hidden = !state.preview
  preview.innerHTML = state.preview ? paragraph(state.draft || '还没有内容') : ''
  const control = $('[data-action="preview"]')
  control.classList.toggle('selected', state.preview)
  control.title = state.preview ? '继续编辑' : '预览 Markdown'
  control.setAttribute('aria-label', control.title)
  if (!state.preview) area.focus()
}
function search() {
  dialog(
    '搜索',
    `<input id="query" placeholder="输入原话、关键词或型号" type="search" aria-label="搜索全部记录"><div id="matches"></div>`
  )
  $('#query').focus()
  $('#query').oninput = () => {
    const q = $('#query').value.toLowerCase().trim()
    const hits = searchItems(state.entries, q)
    $('#matches').innerHTML =
      hits
        .slice(0, 60)
        .map(
          (item) =>
            `<button type="button" class="result" data-action="${item.kind === 'judgment' ? 'judgment' : 'goto'}" data-id="${item.id}"><small>${stamp(item)} · ${item.kind === 'judgment' ? '判断' : '随记'}</small>${h(item.text.slice(0, 150))}</button>`
        )
        .join('') || '<p>没有找到匹配的原话。</p>'
  }
  $('#query').oninput()
}
function page(key) {
  state.page = key
  state.max = 30
  state.offset = 0
  state.filter = ''
  render(key === 'journal')
  window.scrollTo({ top: 0 })
}
function go(id) {
  modal.close()
  state.guide = false
  state.page = 'journal'
  state.filter = ''
  state.offset = Math.max(0, state.notes.findIndex((x) => x.id === id) - 3)
  render()
  const el = $('#n-' + id)
  el?.scrollIntoView({ block: 'center' })
  el?.classList.add('highlight')
}
const common = { s: state, shell, modal, dialog, api, toast, render, refresh: reload }
const sources = sourceActions({ ...common, go })
const study = studySession({ ...common, picker: sources.picker, showJudgment: sources.actions.judgment })
function moveList(offset) {
  state.offset = Math.max(0, offset)
  $('#list').innerHTML = timeline(state)
  $('#list').scrollIntoView({ block: 'start' })
}
const actions = {
  ...sources.actions,
  ...study.actions,
  close: () => modal.close(),
  journal: () => {
    state.guide = false
    page('journal')
  },
  questions: () => page('questions'),
  book: () => page('book'),
  trail: (id) => openTrail(state, dialog, id),
  shuffle: () => {
    state.cueIndex++
    derive()
    render()
  },
  scenario: (id) => {
    state.scenario = Number(id)
    render()
  },
  guided: () => {
    state.guide = true
    page('journal')
  },
  unguided: () => {
    state.guide = false
    page('journal')
  },
  search,
  locate: (id) => locate(find(id)),
  correct,
  'confirm-correction': () => {
    modal.close()
    return record(true)
  },
  'expand-note': toggleNote,
  'copy-path': async () => {
    await navigator.clipboard.writeText($('.filepath').textContent)
    toast('路径已复制')
  },
  'copy-ref': async (text) => {
    await navigator.clipboard.writeText(text)
    toast('资料路径已复制')
  },
  refresh: async () => {
    await reload(true)
    modal.close()
    render()
    toast('已从磁盘重新读取')
  },
  more: () => moveList(state.offset + state.max),
  newer: () => moveList(state.offset - state.max),
  newest: () => moveList(0),
  reply: (id) => {
    modal.close()
    state.reply = { item: find(id), role: 'related' }
    state.guide = false
    page('journal')
  },
  parked: () => {
    const other = state.parked.shift()
    if (state.draft) state.parked.push({ text: state.draft, reply: state.reply, request: state.pending })
    state.draft = other.text
    state.reply = other.reply
    state.pending = other.request || null
    render(true)
  },
  'cancel-reply': () => {
    state.reply = null
    render(true)
  },
  detach: () => {
    modal.close()
    state.reply = null
    render(true)
  },
  'replace-ref': async () => {
    await reload(true)
    state.reply.item = state.conflict
    modal.close()
    render(true)
  },
  formula: () => insert('$', '$', 'F = ma'),
  calc: calcEditor,
  'add-calc': addCalc,
  code: () => insert('\n```\n', '\n```\n'),
  link: reference,
  'add-path': addReference,
  preview: togglePreview,
}
function report(e) {
  toast(e.message || '请重试', true)
}
document.addEventListener('mousedown', (e) => {
  if (e.target.closest('[data-action="use-before"]') && !window.getSelection().isCollapsed) e.preventDefault()
})
document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-action]')
  if (el)
    Promise.resolve()
      .then(() => actions[el.dataset.action]?.(el.dataset.id, el))
      .catch(report)
})
document.addEventListener('input', (e) => {
  if (e.target.id === 'entry') inputChanged()
  if (e.target.id === 'filter') {
    state.filter = e.target.value
    state.offset = 0
    $('#list').innerHTML = timeline(state)
  }
  if (e.target.dataset.role === 'reply') {
    state.reply.role = e.target.value
    $('#role-tip').textContent = roleTip(state.reply.role)
  }
})
document.addEventListener('submit', (e) => {
  if (e.target.id === 'compose') {
    e.preventDefault()
    record().catch(report)
  }
})
document.addEventListener('keydown', (e) => {
  if (e.isComposing || e.keyCode === 229) return
  if (modal.open && e.key === 'Enter' && ['ref-label', 'ref-path'].includes(e.target.id)) {
    e.preventDefault()
    try {
      addReference()
    } catch (error) {
      report(error)
    }
  } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !modal.open && $('#compose')) {
    e.preventDefault()
    record().catch(report)
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !modal.open && !state.studying) {
    e.preventDefault()
    search()
  }
})
window.addEventListener('beforeunload', (e) => {
  if (state.sending || state.parked.length || state.draft.trim() || study.dirty()) {
    e.preventDefault()
    e.returnValue = true
  }
})
window.addEventListener('focus', async () => {
  if (!state.library || state.studying || state.sending || modal.open || state.preview) return
  const focused = $('#entry') === document.activeElement
  try {
    const changed = await reload(false, true)
    if (changed && !state.studying && !state.sending && !modal.open && !state.preview) {
      const input = $('#entry'),
        start = input?.selectionStart,
        end = input?.selectionEnd
      render(focused)
      if (focused && $('#entry')) $('#entry').setSelectionRange(start, end)
      toast('已同步磁盘改动')
    }
  } catch (e) {
    report(e)
  }
})
reload()
  .then(() => render(true))
  .catch((e) => {
    shell.innerHTML = `<main><h1>折页</h1><p>${h(e.message)}</p></main>`
  })
