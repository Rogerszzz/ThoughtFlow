import './review.css'
import { remoteSettings } from './remote.js'
import { $, api, revisionLabel, esc, icon, popup, toast } from './ui.js'
import { renderMarkdown } from './markdown.js'
import { diff } from './editor.js'

const states = { pending: '待审核', approved: '已通过', rejected: '已拒绝', memory: '个人记忆' }
const kinds = { note: '新笔记', update: '补充正文', links: '添加双链', memory: '个人记忆' }
const grants = { notes: '读取笔记', submit: '提交草稿', memory: '读取记忆' }
const date = (value) =>
  new Date(value).toLocaleString('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
const kind = (d) => (d.mode === 'replace' || d.proposal?.mode === 'replace' ? '替换全文' : kinds[d.kind])
const tag = (d) => `<span class="rv-tag rv-${d.kind}">${kind(d)}</span>`
const alert = (message) => {
  $('rv-error').textContent = message
  $('rv-error').scrollIntoView({ block: 'nearest' })
}
const show = (title, body, wide = true) =>
  popup(
    title,
    `<div class="rv-dialog">${body}<p role="alert" id="rv-error" class="form-error"></p></div>`,
    wide
  )

function row(d) {
  if (d.key)
    return `<div class="rv-memory"><div><strong>${esc(d.key)}</strong><small>第 ${d.rev} 版 · ${date(d.updated)}</small>
    <p>${esc(d.body)}</p></div><button class="plain" data-rv="forget" data-key="${esc(d.key)}" data-rev="${d.rev}">移除</button></div>`
  return `<button class="rv-row" data-rv="inspect" data-item="${d.id}">${tag(d)}
    <span class="rv-summary"><strong>${esc(d.title)}</strong><span>${esc(d.reason)}</span>
    <small>${esc(d.source)}${d.path ? ' · ' + esc(d.path) : ''}</small></span>
    <time>${date(d.decided || d.created)}</time>${icon('ChevronRight')}</button>`
}

async function access() {
  const [clients, remote] = await Promise.all([api('access/clients'), api('remote/status')])
  const url = location.origin + '/mcp'
  const dialog = show(
    '连接外部 AI',
    `<p class="muted">本机 Streamable HTTP 地址</p><code>${esc(url)}</code>
    <p class="muted">跨设备使用 OAuth，请前往<button class="plain" data-rv="remote">远程接入 ${icon('ArrowUpRight')}</button></p>
    ${
      clients.length
        ? `<h3>已授权的客户端</h3>${clients
            .map(
              (
                c
              ) => `<div class="rv-client"><div><strong>${esc(c.name)}</strong><small>${c.remote ? '本机与远程' : '本机'} · ${c.scopes.map((s) => grants[s]).join(' · ')}</small></div>
      <button class="plain" data-rv="revoke" data-item="${c.id}">撤销</button></div>`
            )
            .join('')}`
        : ''
    }
    <h3>新建连接</h3><p class="muted">每个客户端用一枚独立令牌。所有修改都需你在这里批准。</p>
    <form id="rv-issue"><label>客户端名称<input name="name" required maxlength="50" placeholder="如 OpenCode" autocomplete="off"></label>
    <div class="rv-grants">${Object.entries(grants)
      .map(
        ([key, label]) =>
          `<label class="check"><input type="checkbox" name="scopes" value="${key}" ${key !== 'memory' ? 'checked' : ''}>${label}</label>`
      )
      .join('')}</div>
    ${remote.enabled ? `<label class="check"><input type="checkbox" name="remote" autocomplete="off">同时允许从远程 MCP 地址使用此令牌</label>` : ''}
    <small>读取笔记会开放全库正文、图谱概览、关联来源和推断理由。开启记忆权限后，客户端可以读取全部已确认记忆。提交草稿只适用于勾选的类别。</small>
    <div class="foot"><button class="primary" type="submit">生成令牌</button></div></form>`,
    false
  )
  $('rv-issue').onsubmit = async (e) => {
    e.preventDefault()
    const form = e.target
    const data = new FormData(form)
    form.querySelector('button').disabled = true
    try {
      const allowRemote = remote.enabled && data.has('remote')
      const client = await api('access/issue', {
        name: data.get('name'),
        scopes: data.getAll('scopes'),
        ...(allowRemote ? { remote: true } : {}),
      })
      if (!dialog.open || !form.isConnected) return
      show(
        '连接 ' + data.get('name'),
        `<label>${allowRemote ? '本机 MCP 地址' : '本机 MCP 地址（令牌仅限本机）'}<input readonly value="${esc(url)}"></label>
      ${allowRemote ? `<label>远程 MCP 地址<input readonly value="${esc(remote.origin)}/mcp"></label>` : ''}
      <label>访问令牌（仅显示一次）<input id="rv-secret" type="password" readonly autocomplete="off"></label>
      <small>在客户端将令牌设置为 Bearer 凭据。使用 stdio 时，通过环境变量 THOUGHTFLOW_MCP_TOKEN 提供。请勿写入笔记或提交到仓库。</small>
      <div class="foot"><button id="rv-reveal" class="plain">显示</button><button class="primary" id="rv-copy">复制令牌</button></div>`,
        false
      )
      const input = $('rv-secret')
      input.value = client.token
      dialog.addEventListener(
        'close',
        () => {
          input.value = ''
          if (input.isConnected) dialog.replaceChildren()
        },
        { once: true }
      )
      $('rv-reveal').onclick = (e) => {
        input.type = input.type === 'text' ? 'password' : 'text'
        e.currentTarget.textContent = input.type === 'text' ? '隐藏' : '显示'
      }
      $('rv-copy').onclick = async () => {
        try {
          await navigator.clipboard.writeText(input.value)
          $('rv-copy').textContent = '已复制'
        } catch {
          input.type = 'text'
          input.select()
          alert('请手动复制选中的令牌。')
        }
      }
    } catch (err) {
      if (form.isConnected) {
        form.querySelector('button').disabled = false
        alert(err.message)
      }
    }
  }
}

export function reviewDesk(sync, redraw) {
  let model,
    token,
    pending = 0,
    demo = false,
    state = 'pending',
    offset = 0
  const banner = () =>
    pending
      ? `<button class="rv-banner" data-action="review">${icon('Inbox')}有 ${pending} 条草稿等你核对 ${icon('ChevronRight')}</button>`
      : ''
  async function page() {
    const sel = state
    let data
    try {
      data = await api('review/list', { state: sel, offset })
      if (!data.items.length && offset && sel === state) {
        offset = 0
        data = await api('review/list', { state: sel })
      }
    } catch (e) {
      return `<p>${esc(e.message)}</p>`
    }
    const { counts, items } = data
    const empty =
      sel === 'pending'
        ? '暂时没有待审核的草稿。连接外部 AI 后，它提交的建议会出现在这里。'
        : sel === 'memory'
          ? '你批准的学习偏好和目标会保存在这里。'
          : '暂无记录'
    return `<div class="rv-page"><div class="rv-head"><div><h1>草稿审核</h1><p class="muted">先核对内容和去向，批准后才会写入。</p></div>
      <div class="rv-actions">${demo ? '<button class="plain" data-rv="demo">载入示例草稿</button>' : ''}
      <button class="plain" data-rv="remote">${icon('Network')}远程接入</button>
      <button class="primary" data-rv="access">${icon('Link2')}连接 AI</button></div></div>
      <div class="panel"><div class="rv-tabs">${Object.entries(states)
        .map(
          ([s, label]) =>
            `<button data-rv="state" data-state="${s}" aria-pressed="${s === sel}">${label}<small>${counts[s]}</small></button>`
        )
        .join('')}</div>
      ${sel === 'memory' ? '<p class="rv-privacy">只有授予记忆权限的 MCP 客户端可以读取这些内容。移除后，审核历史仍会保留。</p>' : ''}
      ${items.length ? items.map(row).join('') : `<div class="rv-empty">${icon('Inbox')}<p>${empty}</p></div>`}
      ${
        counts[sel] > 30
          ? `<div class="rv-pages"><button data-rv="prev" ${offset ? '' : 'disabled'}>上一页</button>
      <span>${offset + 1}–${offset + items.length} / ${counts[sel]}</span><button data-rv="next" ${offset + items.length >= counts[sel] ? 'disabled' : ''}>下一页</button></div>`
          : ''
      }</div></div>`
  }
  async function inspect(id, merge_id, prior = {}) {
    const d = await api('review/detail', { id, merge_id })
    const a = d.proposal
    const intro = `<div class="rv-origin">${tag(d)}<span>${esc(d.source)} · ${date(d.created)}</span></div>
      <h2>${esc(d.title)}</h2><dl>${[
        ['原问题', a.question],
        ['建议理由', a.reason],
        ['参考来源', a.source],
        ['审核意见', d.comment],
      ]
        .filter(([, v]) => v)
        .map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`)
        .join('')}</dl>`
    if (d.state !== 'pending') {
      const r = d.result
      show(
        states[d.state] + ' · ' + date(d.decided),
        intro +
          `<h3>${r?.body != null ? '收录内容' : '原始建议'}</h3><p class="muted">${esc(r?.path || a.path)}${r ? ' · 修订 ' + revisionLabel(r.rev) : ''}</p>
        <div class="prose">${renderMarkdown(r?.body ?? a.content)}</div>
        ${r?.body != null ? `<details><summary>查看原始建议</summary><div class="prose">${renderMarkdown(a.content)}</div></details>` : ''}
        ${r?.id && model.byId.has(r.id) ? `<button data-note="${r.id}" class="primary">打开当前笔记 ${icon('ArrowUpRight')}</button>` : ''}`
      )
      return
    }
    const isNew = d.kind === 'note',
      memory = d.kind === 'memory'
    const location =
      isNew && !merge_id
        ? `<label>保存路径<input id="rv-path" required value="${esc(prior.path || a.path)}" autocomplete="off"></label>`
        : `<p class="rv-location">${esc(memory ? '个人记忆 · ' + d.title : d.path || a.path)}${d.rev ? ' · 当前修订 ' + revisionLabel(d.rev) : ''}</p>`
    const merge = isNew
      ? `<details id="rv-merge" ${merge_id || d.similar?.length ? 'open' : ''}><summary>${merge_id ? '将内容补充到现有笔记' : '合并到已有笔记' + (d.similar?.length ? ' · 找到相近主题' : '')}</summary>
      ${merge_id ? '<button class="plain" id="rv-new">改为新建笔记</button>' : ''}
      <input id="rv-lookup" type="search" placeholder="搜索笔记标题或路径" aria-label="搜索合并目标"><div id="rv-options"></div></details>`
      : ''
    const warning = d.blocked
      ? `<p class="rv-warning">暂时无法写入 · ${esc(d.blocked)}</p>`
      : d.stale
        ? `<p class="rv-warning">提交后原文或引用有变化。请对照最新版，保留需要的内容。${a.mode === 'replace' ? '这条建议会替换全文。' : ''}</p>`
        : ''
    const dialog = show(
      '核对草稿',
      intro +
        location +
        merge +
        warning +
        `
      ${prior.edits ? `<details><summary>上一次核对时的编辑内容（仅供复制）</summary><textarea readonly>${esc(prior.edits)}</textarea></details>` : ''}
      <div class="rv-tabs">${[
        ['preview', '最终预览'],
        ['diff', '对比改动'],
        ['edit', '编辑正文'],
      ]
        .filter(([v]) => !d.blocked || v === 'preview')
        .map(([v, label]) => `<button data-view="${v}">${d.blocked ? '原始建议' : label}</button>`)
        .join('')}</div>
      <div id="rv-content"></div><textarea id="rv-body" aria-label="最终正文" spellcheck="false" hidden></textarea>
      ${d.stale ? '<label class="check rv-confirm"><input id="rv-confirm" type="checkbox">已对照最新版本，确认按上方内容写入</label>' : ''}
      <div class="rv-foot"><input id="rv-comment" placeholder="审核意见（可选）" maxlength="500" aria-label="审核意见" value="${esc(prior.comment)}">
      <button id="rv-reject" class="plain">拒绝</button>
      <button id="rv-reload" class="plain" ${!d.blocked ? 'hidden' : ''}>重新核对</button>
      ${d.blocked ? '' : `<button id="rv-approve" class="primary">${icon('Check')}${memory ? '批准记忆' : merge_id ? '批准合并' : '批准写入'}</button>`}</div>`
    )
    const body = $('rv-body'),
      content = $('rv-content'),
      comment = $('rv-comment')
    const initial = d.after ?? a.content
    body.value = initial
    let previewId = 0
    async function view(name) {
      const serial = ++previewId
      dialog
        .querySelectorAll('[data-view]')
        .forEach((b) => b.setAttribute('aria-pressed', b.dataset.view === name))
      body.hidden = name !== 'edit'
      content.hidden = !body.hidden
      if (!body.hidden) return body.focus()
      content.scrollTop = 0
      if (name === 'diff') {
        content.innerHTML = diff(d.before || '', body.value)
        for (const block of content.querySelectorAll('.diff pre:not(.add,.remove)')) {
          const count = block.textContent.split('\n').length
          if (count <= 6 && block.textContent.length < 350) continue
          const folded = document.createElement('details')
          const label = document.createElement('summary')
          label.textContent = '展开未改动的原文'
          block.replaceWith(folded)
          folded.append(label, block)
        }
        const first = content.querySelector('.add,.remove')
        if (first)
          content.scrollTop =
            first.getBoundingClientRect().top - content.getBoundingClientRect().top - 55
        return
      }
      const raw = body.value
      const node = { links: [] }
      if (!d.blocked && !memory && raw.includes('[')) {
        content.textContent = '正在核对引用…'
        try {
          const resolved = await api('review/references', {
            target: d.target,
            path: $('rv-path')?.value,
            body: raw,
          })
          node.links = resolved.links
        } catch (e) {
          if (serial === previewId && body.isConnected) alert(e.message)
        }
      }
      if (serial !== previewId || !body.isConnected) return
      content.innerHTML = `<div class="prose">${renderMarkdown(raw, node)}</div>`
      for (const link of content.querySelectorAll('a[data-note]')) {
        link.removeAttribute('data-note')
        link.target = '_blank'
        link.rel = 'noopener noreferrer'
        link.title = '在新标签页打开，保留本次核对'
      }
    }
    const pathField = $('rv-path')
    if (pathField)
      pathField.onchange = () => {
        if (dialog.querySelector('[data-view="preview"][aria-pressed=true]')) view('preview')
      }
    dialog.querySelectorAll('[data-view]').forEach((b) => (b.onclick = () => view(b.dataset.view)))
    view(!d.blocked && (d.stale || d.target || d.rev) ? 'diff' : 'preview')
    const reload = async (target) => {
      const inputs = {
        path: $('rv-path')?.value || prior.path,
        comment: comment.value,
        edits: body.value !== initial ? body.value : prior.edits,
      }
      try {
        await inspect(id, target, inputs)
      } catch (e) {
        alert(e.message)
      }
    }
    $('rv-reload').onclick = () => reload(merge_id)
    if (isNew) {
      const input = $('rv-lookup'),
        options = $('rv-options')
      const matches = () => {
        const q = input.value.trim().toLowerCase()
        const rows = q
          ? model.nodes.filter((n) => n.path.toLowerCase().includes(q)).slice(0, 8)
          : d.similar
        options.innerHTML =
          rows
            ?.map((n) => `<button data-target="${n.id}">${icon('FileText')}${esc(n.path)}</button>`)
            .join('') || (q ? '<small>未找到匹配项</small>' : '')
        options.querySelectorAll('button').forEach((b) => (b.onclick = () => reload(b.dataset.target)))
      }
      input.oninput = matches
      matches()
      if (merge_id) $('rv-new').onclick = () => reload()
    }
    async function decide(approve) {
      const payload = { id, comment: comment.value }
      if (approve) {
        if (d.stale && !$('rv-confirm').checked) return alert('请先确认已对照最新版本。')
        Object.assign(payload, {
          body: body.value,
          ticket: d.ticket,
          confirmed: !!d.stale,
          merge_id,
          path: $('rv-path')?.value,
        })
      }
      const buttons = dialog.querySelectorAll('.rv-foot button')
      buttons.forEach((b) => (b.disabled = true))
      try {
        const r = await api(approve ? 'review/approve' : 'review/reject', payload)
        if (body.isConnected) dialog.close()
        toast(!approve ? '已拒绝，原文保持不变' : memory ? '已保存个人记忆' : '已写入 ' + r.result.path)
        await sync()
      } catch (err) {
        if (!body.isConnected) return
        buttons.forEach((b) => (b.disabled = false))
        $('rv-reload').hidden = false
        alert(err.message)
      }
    }
    $('rv-reject').onclick = () => decide(false)
    if (!d.blocked) $('rv-approve').onclick = () => decide(true)
  }
  document.addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-rv]')
    if (!b) return
    const { rv, item } = b.dataset
    b.disabled = true
    try {
      if (rv === 'access') await access()
      else if (rv === 'remote') await remoteSettings(grants)
      else if (rv === 'revoke') {
        if (!confirm('撤销后该客户端将无法再访问此库。已有草稿会保留。确认撤销？')) return
        await api('access/revoke', { id: item })
        await access()
      } else if (rv === 'demo') {
        const results = await api('access/demo')
        state = results.some((r) => r.state === 'pending') ? 'pending' : results[0].state
        offset = 0
        await sync()
        await redraw()
        toast(results.every((r) => r.reused) ? '已载入原有示例和审核记录' : '已载入示例草稿，可逐条核对')
      } else if (rv === 'inspect') await inspect(item)
      else if (rv === 'forget') {
        if (!confirm('确认从共享记忆中移除「' + b.dataset.key + '」？审核历史会保留。')) return
        await api('review/forget', { key: b.dataset.key, rev: Number(b.dataset.rev) })
        await sync()
      } else {
        if (rv === 'state') {
          state = b.dataset.state
          offset = 0
        } else offset = Math.max(0, offset + (rv === 'next' ? 30 : -30))
        await redraw()
      }
    } catch (err) {
      if ($('popup').open && $('rv-error')) alert(err.message)
      else toast(err.message)
    } finally {
      b.disabled = false
    }
  })
  return {
    page,
    banner,
    reset: () => {
      state = 'pending'
      offset = 0
    },
    stamp: () => token,
    count: () => pending,
    receive: (data, index) => {
      model = index
      token = data.reviewToken
      pending = data.pending
      demo = data.demo
    },
  }
}
