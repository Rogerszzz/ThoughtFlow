import './app.css'
import { settingsPage } from './settings.js'
import { reviewDesk } from './review.js'
import { advisor } from './mentor.js'
import { $, api, revisionLabel, btn, esc, icon, popup, toast } from './ui.js'
import { indexGraph, topics, leaf, titleOf } from './model.js'
import { mapPanel, attachMap } from './graph.js'
import { graphControls } from './refresh.js'
import { renderMarkdown } from './markdown.js'
import { watchImages, imageSource } from './images.js'
import { openEditor, notifyEdit } from './editor.js'
import { trashDesk } from './trash.js'

let model,
  token,
  graphToken,
  graph,
  current,
  anomalies = [],
  errorCount = 0,
  dirLimit = 100,
  listPage = 1,
  listKey,
  recent = [],
  section = '',
  theme = 0
let revision = 0,
  detach = () => {},
  error = '',
  running
const mentor = advisor(() => sync(false, true), go)
const refreshGraph = graphControls(mentor, sync)
const trash = trashDesk(() => sync(false, true), go)
const reviews = reviewDesk(
  () => sync(false, true),
  () => render(true)
)
const nav = [
  ['home', 'House', '首页'],
  ['library', 'NotebookText', '全部笔记'],
  ['graph', 'Network', '知识图谱'],
  ['mentor', 'Sparkles', 'AI 导师'],
  ['review', 'Inbox', '草稿审核'],
  ['issues', 'Unlink', '链接检查'],
  ['settings', 'Settings', '系统设置'],
]
const page = () => location.hash.slice(1).split('/')[0] || 'home'
const key = () => location.hash.split('/').slice(1).join('/')
function go(hash) {
  $('popup').close()
  document.body.classList.remove('drawer')
  if (location.hash === '#' + hash || (!location.hash && hash === 'home')) render()
  else location.hash = hash
}
const open = (id) => go('note/' + id)
function rail() {
  const dirs = model.dirs
  const status = error ? '请检查同步' : errorCount ? `${errorCount} 个文件异常` : '本地文件'
  const scroll = document.querySelector('.directories')?.scrollTop || 0
  $('rail').innerHTML = `<button data-action="home" class="brand"><span>${icon('Waypoints')}</span>
    <strong>ThoughtFlow<small>个人知识库</small></strong></button>
    <nav>${nav
      .map(
        ([
          id,
          ico,
          name,
        ]) => `<button data-action="${id}" class="${page() === id ? 'chosen' : ''}">${icon(ico)}
      ${name}${
        id === 'library'
          ? `<small>${model.nodes.length}</small>`
          : id === 'review' && reviews.count()
            ? `<small aria-hidden="true" class="rv-count">${reviews.count()}</small>`
            : id === 'issues' && model.issues.length
              ? `<small class="attention">${model.issues.length}</small>`
              : ''
      }</button>`
      )
      .join('')}</nav>
    <div class="dir-title">知识目录</div>
    <div class="directories">${
      dirs
        .slice(0, dirLimit)
        .map((dir) => {
          const group = model.groups.get(dir)
          return `<button class="dir ${page() === 'folder' && encodeURIComponent(dir) === key() ? 'chosen' : ''}"
        data-dir="${esc(dir)}" title="${esc(dir || '根目录')}"><span class="swatch" style="color:${group[0].color}">${icon('Folder')}</span>
        <span>${esc(model.dirLabel(dir))}</span><small>${group.length}</small></button>`
        })
        .join('') || '<p class="muted">新建笔记时可指定目录</p>'
    }${dirs.length > dirLimit ? btn('more-dirs', 'Plus', '加载更多目录', '更多目录') : ''}</div>
    <div class="local"><i class="${error || errorCount ? 'warn' : ''}"></i>${status}${btn('refresh', 'RefreshCw', '同步目录', '同步目录')}</div>`
  document.querySelector('.directories').scrollTop = scroll
  const breadcrumb =
    page() === 'note'
      ? model.byId.get(key())?.title || '笔记'
      : page() === 'folder'
        ? leaf(decodeDir())
        : nav.find((r) => r[0] === page())?.[2] || '首页'
  $('topbar').innerHTML = `${btn('menu', 'PanelLeft', '切换侧栏')}
    <div class="breadcrumbs"><button data-action="home">知识库</button>${icon('ChevronRight')}<b>${esc(breadcrumb)}</b></div>
    <div class="end"><button data-action="search" class="find" aria-label="搜索笔记">${icon('Search')}<span>搜索笔记</span><kbd>Ctrl K</kbd></button>
    ${btn('new', 'Plus', '新建笔记', '新建笔记', 'primary')}</div>`
}

function decodeDir() {
  try {
    return decodeURIComponent(key())
  } catch {
    return ''
  }
}
function row(n, sub = n.dir || '根目录') {
  return `<button data-note="${n.id}" class="row" title="${esc(n.path)}">
    <span class="file" style="--tone:${n.color}">${icon('FileText')}</span>
    <span><b>${esc(n.title)}</b><small>${esc(sub)}</small></span>${icon('ChevronRight')}</button>`
}
function recommendations() {
  const picked = mentor.directions()
  return picked.length ? picked : topics(model, recent)
}
function direction() {
  const picks = recommendations()
  const item = picks[theme % picks.length]
  return `<section class="topic"><header><h2>${icon('Compass')}研究方向</h2>
    ${picks.length > 1 ? btn('next', 'RotateCw', '换一条', '换一条') : ''}</header>
    ${
      item
        ? `<button class="suggestion" data-action="topic"><strong>${esc(item.node.title)}</strong>
      <span>${esc(item.hint)}</span></button><div class="based"><small>${item.ai ? 'AI 导师 · ' + esc(item.ai.kind) : '依据笔记关联'}</small>
      ${btn('topic', 'ArrowUpRight', '查看方向', '查看方向')}</div>`
        : '<strong>从感兴趣的主题开始</strong><p>添加笔记后，这里会根据真实关联推荐可以继续学习的内容。</p>'
    }</section>`
}
function showTopic() {
  const picks = recommendations(),
    item = picks[theme % picks.length]
  if (!item) return
  if (item.ai) return mentor.detail(item.ai)
  popup(
    '研究方向',
    `<h2>${esc(item.node.title)}</h2><p>${esc(item.hint)}</p>
    <p class="muted">根据已有链接和最近阅读排序，未调用 AI。</p>
    ${row(item.node)}${item.related.length ? '<h3>关联阅读</h3>' + item.related.map((n) => row(n)).join('') : ''}
    ${
      picks.length > 1
        ? '<h3>其他方向</h3>' +
          picks
            .filter((p) => p !== item)
            .map((p) => row(p.node, p.hint))
            .join('')
        : ''
    }`
  )
}
function reading() {
  const docs = recent.map((id) => model.byId.get(id)).filter(Boolean)
  const more =
    docs.length < 3
      ? model.latest
          .slice(0, 3)
          .filter((n) => !recent.includes(n.id))
          .slice(0, 3 - docs.length)
      : []
  return `<section class="reading panel"><header><h2>${icon('History')}最近阅读</h2>
    ${docs.length > 4 ? btn('recent', 'ChevronRight', '全部阅读记录', '全部') : ''}</header>
    ${
      docs.length
        ? docs
            .slice(0, 4)
            .map((n) => row(n))
            .join('')
        : '<p class="muted">打开笔记后，阅读记录会显示在这里。</p>'
    }
    ${more.length ? '<h3 class="latest-title">最近更新</h3>' + more.map((n) => row(n)).join('') : ''}</section>`
}
function home() {
  return `${reviews.banner()}<div class="home">${mapPanel(model)}<div class="stack">${direction()}${reading()}</div></div>`
}
const reasons = { ambiguous: '同名或旧路径冲突', missing: '未找到目标', moved: '路径已变更' }
function suggestion(item) {
  if (item.syntax === 'markdown') {
    try {
      return decodeURIComponent(item.suggested)
    } catch {
      /* show the original spelling */
    }
  }
  return item.suggested
}
function issueList(items) {
  return items
    .map(
      (i) => `<button class="issue" data-note="${i.source}">
    <span>${esc(reasons[i.reason])}</span><b>${esc(i.destination)}</b>
    <small>来自 ${esc(i.path)}</small>${i.suggested ? `<small>建议目标　${esc(suggestion(i))}</small>` : ''}
    ${Array.isArray(i.candidates) && i.candidates.length ? `<small>候选　${esc(i.candidates.join('、'))}</small>` : ''}</button>`
    )
    .join('')
}
function library() {
  const issues = page() === 'issues'
  const dir = page() === 'folder' ? decodeDir() : null
  const notes = issues
    ? model.issues
    : dir === null
      ? model.latest
      : [...(model.groups.get(dir) || [])].sort((a, b) => b.modified - a.modified)
  const size = 60,
    pages = Math.ceil(notes.length / size)
  if (listKey !== location.hash) listPage = 1
  listKey = location.hash
  listPage = Math.max(1, Math.min(listPage, pages))
  const start = (listPage - 1) * size
  const batch = notes.slice(start, start + size)
  const pager =
    pages > 1
      ? `<div class="list-pages">
      <button data-action="prev-page" ${listPage === 1 ? 'disabled' : ''}>上一页</button>
      <label>第 <input type="number" min="1" max="${pages}" value="${listPage}" id="page-number" aria-label="跳转页码"> / ${pages} 页</label>
      <button data-action="next-page" ${listPage === pages ? 'disabled' : ''}>下一页</button>
    </div>`
      : ''
  if (issues)
    return `<section class="listing panel"><h1>链接检查</h1>
    <p>以下结果来自最近一次图谱刷新。点击条目核对原文并调整链接。${btn('graph-start', 'RefreshCw', '立即刷新图谱', '刷新图谱')}</p>
    ${pager}
    ${issueList(batch) || '<div class="empty">当前没有需要核对的引用。</div>'}</section>`
  const tools = dir === null
    ? btn('manage-folders', 'Folder', '管理文件夹', '管理文件夹') + btn('trash', 'Trash2', '回收站', '回收站')
    : dir && !/^attachments(\/|$)/i.test(dir)
      ? btn('delete-folder', 'Trash2', '删除文件夹', '删除文件夹', 'plain trash-danger')
      : ''
  return `<section class="listing panel"><header class="library-head"><div><h1>${esc(dir === null ? '全部笔记' : dir || '根目录')}</h1>
    <small>最近更新 · ${dir === null ? '共' : '当前目录'} ${notes.length} 篇</small></div>
    <div class="library-tools">${tools}</div></header>
    ${pager}
    ${batch.map((n) => row(n)).join('') || '<div class="empty">这个目录还没有笔记。</div>'}</section>`
}
function article(n, doc) {
  const outgoing = [...new Set(doc.links.map((ref) => ref.target))]
    .map((id) => model.byId.get(id))
    .filter((target) => target && target !== n)
  const related = (title, list) => `<div class="links"><h3>${title}<small>${list.length}</small></h3>
    ${list.map((r) => row(r)).join('') || '<p class="muted">暂无链接</p>'}</div>`
  return `<div class="document"><section class="paper panel">
    <header>${btn('back', 'ArrowLeft', '返回上一页', '<span>返回</span>')}<div class="note-actions">
    ${btn('delete-note', 'Trash2', '删除笔记', '<span>删除</span>', 'plain trash-danger')}
    ${btn('export', 'Download', '导出含图 ZIP', '<span>导出</span>')}${btn('ask', 'Sparkles', '问这篇笔记', '<span>问 AI</span>')}${btn('edit', 'PencilLine', '编辑笔记', '编辑笔记', 'primary')}</div></header>
    <article><h1>${esc(n.title)}</h1><div class="path">${icon('FileText')}${esc(n.path)} · 修订 ${revisionLabel(doc.rev)}</div>
    <div class="prose">${doc.body.trim() ? renderMarkdown(doc.body, doc) : '<p class="muted">正文为空，点击「编辑笔记」开始写作。</p>'}</div></article></section>
    <aside class="stack">${mapPanel(model, n)}
      <section class="panel related">${related('反向链接', n.incoming)}${related('文中引用', outgoing)}
      ${n.issues.length ? '<h3>需要核对</h3>' + issueList(n.issues) : ''}</section></aside></div>`
}
async function render(keepScroll = false) {
  if (!model || $('editor').open) return
  const serial = ++revision
  detach()
  detach = () => {}
  const top = keepScroll ? window.scrollY : 0
  current = null
  const name = page(),
    id = key()
  let html, focus, settings
  if (name === 'note') {
    const n = model.byId.get(id)
    try {
      if (!n) throw Error('这篇笔记已移除，或不在当前知识库中。')
      const doc = await api('read', { id, visit: true })
      if (serial !== revision || $('editor').open) return
      current = doc
      recent = [id, ...recent.filter((i) => i !== id)].slice(0, 50)
      focus = n
      html = article(n, doc)
    } catch (e) {
      if (serial !== revision) return
      html = `<section class="panel empty"><p>${esc(e.message)}</p>${btn('refresh', 'RefreshCw', '同步外部文件', '同步目录')}${btn('home', 'House', '返回首页', '返回首页')}</section>`
    }
  } else if (name === 'graph') html = mapPanel(model, null, true)
  else if (name === 'mentor') html = mentor.page()
  else if (name === 'settings') {
    settings = settingsPage(id, mentor, refreshGraph)
    html = settings.html
  } else if (name === 'review') {
    html = await reviews.page()
    if (serial !== revision || $('editor').open) return
  } else if (['library', 'issues', 'folder'].includes(name)) html = library()
  else html = home()
  rail()
  $('main').innerHTML = html
  if (settings) settings.mount($('pref-panel'))
  document.title = (name === 'settings' ? '系统设置' : focus?.title || '个人知识库') + ' · ThoughtFlow'
  const plane = $('main').querySelector('.plane')
  if (plane) detach = attachMap(plane, model, focus, open)
  refreshGraph.update()
  if ($('page-number'))
    $('page-number').onchange = (e) => {
      const value = e.target.valueAsNumber
      if (!Number.isInteger(value) || !e.target.validity.valid) e.target.value = listPage
      else {
        listPage = value
        render()
      }
    }
  window.scrollTo(0, top)
  if (section) {
    const target = [...document.querySelectorAll('.prose :is(h1,h2,h3,h4,h5,h6)')].find(
      (el) => el.textContent.trim() === section
    )
    target?.scrollIntoView({ block: 'center' })
    section = ''
  }
}

function notice(message) {
  error = message || ''
  $('notice').hidden = !error && !errorCount
  $('notice').innerHTML = error
    ? `<span>${esc(error)}</span>${btn('refresh', 'RotateCw', '重试', '重试')}`
    : errorCount
      ? `<span>同步时跳过 ${errorCount} 个异常文件，其余笔记可正常使用。</span>${btn('anomalies', 'FileText', '查看异常', '查看异常')}`
      : ''
}

function showAnomalies() {
  popup(
    '同步异常',
    `<p>请在本地修复这些文件，再同步目录。${errorCount > anomalies.length ? '仅列出前 ' + anomalies.length + ' 项。' : ''}</p>
    ${anomalies.map(({ path, reason }) => `<p><b>${esc(path)}</b><br><small>${esc(reason)}</small></p>`).join('')}`
  )
}

async function sync(force = false, afterSave = false) {
  while (running) {
    await running
    if (!force && !afterSave) return
  }
  running = (async () => {
    try {
      const data = await api(force ? 'refresh' : 'state', {
        token,
        graphToken,
        mentorToken: mentor.stamp(),
      })
      const catalogChanged = !!(data.catalog || data.patch)
      const graphChanged = !!data.graph
      const reviewChanged = reviews.stamp() !== data.reviewToken
      const recentChanged = recent.join() !== data.recent.join()
      const noticeChanged = (data.error || '') !== error || errorCount !== data.errorCount
      recent = data.recent
      anomalies = data.errors || []
      errorCount = data.errorCount || 0
      if (noticeChanged) notice(data.error)
      refreshGraph.update(data.graphStatus)
      if (data.patch) model.patch(data.patch)
      if (graphChanged) graph = data.graph
      if (data.catalog || graphChanged || !model) {
        const catalog =
          data.catalog ??
          model?.nodes.map(({ id, path, modified, rev }) => ({ id, path, modified, rev })) ??
          []
        model = indexGraph(catalog, graph)
      }
      token = data.token
      graphToken = data.graphToken
      mentor.receive(data, model)
      reviews.receive(data, model)
      if ($('editor').open) {
        if (!afterSave && catalogChanged) notifyEdit(model)
        return
      }
      const visible = page()
      const changed =
        force ||
        catalogChanged ||
        (graphChanged && ['graph', 'home', 'note', 'issues'].includes(visible)) ||
        (reviewChanged && ['review', 'home'].includes(visible)) ||
        (data.mentor && ['mentor', 'home'].includes(visible)) ||
        (recentChanged && visible === 'home')
      if (visible === 'settings' && document.querySelector('#pref-panel')) {
        if (
          (afterSave && key() === 'mentor') ||
          ((afterSave || data.mentor) && ['models', ''].includes(key()))
        )
          await render(true)
        else if (changed || reviewChanged || noticeChanged || graphChanged) rail()
      } else if (changed) await render(true)
      else if (reviewChanged || noticeChanged || graphChanged) rail()
    } catch (err) {
      notice(err.message)
    }
  })()
  try {
    await running
  } finally {
    running = null
  }
}

function edit(doc) {
  openEditor(
    doc,
    model,
    (saved) => {
      if (saved) {
        open(saved.id)
        toast('已保存到 ' + saved.path)
      } else render(true)
    },
    () => sync(false, true)
  )
}
function newNote() {
  const folder = page() === 'folder' ? decodeDir() : model.byId.get(current?.id)?.dir || ''
  const el = popup(
    '新建笔记',
    `<form id="new-form"><label>笔记标题
    <input id="name" required autocomplete="off" maxlength="180" placeholder="例如，输入整形" autofocus></label>
    <label>保存目录<input id="folder" value="${esc(folder)}" list="dirs" placeholder="根目录，可输入新目录如 运动控制/轨迹规划"></label>
    <datalist id="dirs"></datalist>
    <p class="form-error" role="alert"></p><div class="foot"><small>保存时创建文件和目录</small>
    <button type="submit" class="primary">开始编辑</button></div></form>`
  )
  $('folder').oninput = () => {
    const text = $('folder').value.toLowerCase()
    const dirs = text ? model.dirs.filter((d) => d.toLowerCase().includes(text)) : model.dirs
    $('dirs').innerHTML = dirs
      .slice(0, 100)
      .map((dir) => `<option value="${esc(dir)}">`)
      .join('')
  }
  $('folder').oninput()
  $('new-form').onsubmit = (ev) => {
    ev.preventDefault()
    const title = $('name').value.trim().replace(/\.md$/i, '').trim()
    const dir = $('folder').value.trim().replaceAll('\\', '/')
    const path = (dir ? dir + '/' : '') + title + '.md'
    const invalid =
      !title ||
      title.includes('/') ||
      /[\\:*?"<>|#\[\]]/.test(path) ||
      path
        .split('/')
        .some(
          (p) =>
            !p ||
            p.startsWith('.') ||
            p !== p.trim() ||
            p.endsWith('.') ||
            /^(runtime|vault|__pycache__|node_modules)$/i.test(p)
        )
    if (invalid || model.nodes.some((n) => n.path.toLowerCase() === path.toLowerCase())) {
      el.querySelector('.form-error').textContent = invalid
        ? '请输入有效的笔记名和相对目录。'
        : '同名笔记已存在，请更换名称。'
      return
    }
    el.close()
    edit({ path, body: '' })
  }
}
function search() {
  popup(
    '搜索笔记',
    `<input id="query" autofocus autocomplete="off" maxlength="150" aria-label="检索词" placeholder="输入标题或正文关键词">
    <div class="results" id="matches"></div>`
  )
  const box = $('query'),
    matches = $('matches')
  let timer
  const fill = (rows) => {
    matches.innerHTML = rows.join('') || '<p class="empty">没有匹配的笔记</p>'
  }
  fill(model.latest.slice(0, 8).map((n) => row(n)))
  box.oninput = () => {
    clearTimeout(timer)
    const text = box.value.trim()
    timer = setTimeout(async () => {
      if (!text) return fill(model.latest.slice(0, 8).map((n) => row(n)))
      try {
        const hits = await api('search', { text })
        if (box.value.trim() !== text) return
        fill(
          hits
            .filter((h) => model.byId.has(h.id))
            .map((h) => row(model.byId.get(h.id), h.path + ' · ' + h.summary))
        )
      } catch (e) {
        matches.textContent = e.message
      }
    }, 140)
  }
  box.onkeydown = (e) => {
    if (e.key === 'Enter') matches.querySelector('button')?.click()
  }
}

async function exportNote() {
  const note = current
  const button = document.querySelector('.paper [data-action="export"]')
  if (!note || !button || button.disabled) return
  button.disabled = true
  try {
    const archive = await api('export', { id: note.id }, { binary: 'application/zip' })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(archive)
    link.download = titleOf(note.path) + '.zip'
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 30000)
  } catch (e) {
    toast(e.message)
  } finally {
    button.disabled = false
  }
}

// A standalone diagram opens at a readable size without losing the note's scroll position.
function viewImage(image) {
  const url = imageSource(image)
  if (!url) return toast('图片仍在加载，请稍后再试')
  const title = image.alt || '图片'
  const dialog = popup(
    title,
    '<a class="image-full" target="_blank" rel="noopener noreferrer" href="' + esc(url) +
      '"><img alt="' + esc(title) + '" src="' + esc(url) + '">在新标签页查看原图</a>',
    true
  )
  dialog.classList.add('image-view')
}
document.addEventListener('error', (e) => {
  if (!e.target.matches?.('img.note-image, #vhost .vditor-ir img[src]')) return
  e.target.classList.add('missing-image')
  e.target.title = '图片附件缺失或已损坏，请核对附件目录'
}, true)

const actions = {
  export: exportNote,
  'delete-note': () => current && trash.preview({ kind: 'note', id: current.id, base: current.rev }),
  'delete-folder': () => page() === 'folder' && decodeDir() && trash.preview({ kind: 'folder', path: decodeDir() }),
  'manage-folders': trash.folders,
  trash: trash.list,
  menu: () =>
    document.body.classList.toggle(matchMedia('(max-width: 1000px)').matches ? 'drawer' : 'fold'),
  refresh: async () => {
    toast('正在同步目录…')
    await sync(true)
    if (!error) toast(errorCount ? `已同步目录，跳过 ${errorCount} 个异常文件` : '已同步目录')
  },
  anomalies: showAnomalies,
  'more-dirs': () => {
    dirLimit += 100
    rail()
  },
  'prev-page': () => {
    listPage--
    render()
  },
  'next-page': () => {
    listPage++
    render()
  },
  'graph-start': refreshGraph.start,
  'graph-settings': () => go('settings/graph'),
  settings: () => go('settings'),
  'mcp-settings': () => go('settings/mcp'),
  'retry-settings': () => render(),
  home: () => go('home'),
  library: () => go('library'),
  issues: () => go('issues'),
  mentor: () => go('mentor'),
  review: () => {
    reviews.reset()
    go('review')
  },
  ask: () => current && mentor.chat(current),
  graph: () => go('graph'),
  back: () => (history.state?.inside ? history.back() : go('home')),
  next: () => {
    theme++
    document.querySelector('.topic').outerHTML = direction()
  },
  topic: showTopic,
  search,
  new: newNote,
  edit: () => current && edit(current),
  recent: () =>
    popup(
      '最近阅读',
      recent
        .map((id) => model.byId.get(id))
        .filter(Boolean)
        .map((n) => row(n))
        .join('')
    ),
  close: () => $('popup').close(),
}
document.addEventListener('mousedown', (e) => {
  if (e.target.closest('[data-action="ask"]')) e.preventDefault()
})
document.addEventListener('click', (e) => {
  if (e.target.matches('.paper img.note-image') && !e.target.closest('a')) {
    if (e.target.classList.contains('missing-image')) return toast(e.target.title)
    return viewImage(e.target)
  }
  const el = e.target.closest('button,[data-note],[data-dir]')
  if (!el) return
  const { action, note, dir } = el.dataset
  if (action === 'close') return actions.close()
  if ($('editor').open) {
    if (note) e.preventDefault()
    return
  }
  if (note) {
    e.preventDefault()
    section = el.dataset.section || ''
    open(note)
  } else if (dir !== undefined) go('folder/' + encodeURIComponent(dir))
  else if (actions[action]) actions[action]()
})
document.addEventListener('keydown', (e) => {
  if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('img.note-image')) {
    e.preventDefault()
    e.target.click()
    return
  }
  if ($('editor').open || $('popup').open) return
  if (e.key === 'Escape') document.body.classList.remove('drawer')
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    search()
  }
})
watchImages()
window.addEventListener('hashchange', () => {
  if ($('popup').open) $('popup').close()
  history.replaceState({ inside: true }, '')
  if (!$('editor').open) render()
})
window.addEventListener('focus', () => sync())
setInterval(() => {
  if (!document.hidden) sync()
}, 2100)
sync()
