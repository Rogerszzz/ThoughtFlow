import './remote.css'
import { $, api, esc, popup, icon, toast } from './ui.js'

const grants = { notes: '读取笔记', submit: '提交草稿', memory: '读取记忆' }
const setup = `<h2>远程接入尚未启用</h2>
  <p>只在本机使用时，可以继续通过「新建令牌」连接。需要跨设备连接时，请先停止工作台，在项目目录配置独立的 MCP 入口。</p>
  <code class="remote-command">python scripts/remote_mcp.py configure --root "&lt;工作区&gt;" --origin https://mcp.example.com --redirect-uri "&lt;完整回调地址&gt;"</code>
  <p>替换示例地址和占位符，按文档配置 HTTPS 转发后重启工作台。请勿将本机网页管理端口对外开放。</p>`

function scopeLabels(scopes, labels) {
  return scopes
    .map((key) => labels[key])
    .filter(Boolean)
    .join(' · ')
}

function pairing({ redirects }, labels) {
  return `<h3>为可信客户端授权</h3>
  <p>在客户端发起 OAuth 连接，核对授权页上的完整回调地址。仅在地址完全一致时生成配对码。</p>
  <form id="remote-pair">
    <fieldset><legend>允许的回调地址</legend>${redirects.map((uri) => `<label class="check"><input type="radio" name="redirect_uri" value="${esc(uri)}" required ${redirects.length === 1 ? 'checked' : ''}><span>${esc(uri)}</span></label>`).join('')}</fieldset>
    <fieldset><legend>最多允许的权限</legend><div class="rv-grants">${Object.entries(labels)
      .map(
        ([key, text]) =>
          `<label class="check"><input type="checkbox" name="scopes" value="${key}" ${key === 'memory' ? '' : 'checked'}>${text}</label>`
      )
      .join('')}</div></fieldset>
    <small>客户端指定权限时，只授予它请求且你在此勾选的部分。未指定时按勾选项授权。读取笔记会开放全库正文、图谱概览、关联来源和推断理由。读取记忆会开放全部已确认记忆，修改仍需逐条审核。</small>
    <div class="foot"><button type="submit" class="primary">生成一次性配对码</button></div>
  </form>`
}

function copyButton(button, field) {
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(field.value ?? field.textContent)
      button.textContent = '已复制'
    } catch {
      if (field.select) field.select()
      else {
        const range = document.createRange()
        range.selectNodeContents(field)
        const selection = window.getSelection()
        selection.removeAllRanges()
        selection.addRange(range)
      }
      button.textContent = '请手动复制'
    }
  }
}

function revealCode({ code, expires_in }, origin, request, labels) {
  const dialog = popup(
    '一次性配对码',
    `<div class="rv-dialog remote">
    <p>请在 ${Math.ceil(expires_in / 60)} 分钟内回到客户端刚才打开的授权页，核对地址后填入配对码。仅可使用一次。</p>
    <dl><dt>授权页前缀</dt><dd>${esc(origin)}/oauth/authorize</dd>
    <dt>回调地址</dt><dd>${esc(request.redirect_uri)}</dd>
    <dt>权限上限</dt><dd>${scopeLabels(request.scopes, labels)}</dd></dl>
    <p>请保留原页面的完整请求参数。单独打开上方地址无法完成授权。</p>
    <label>配对码<input readonly id="remote-code" autocomplete="off" spellcheck="false"></label>
    <small id="remote-hint" role="status">关闭后无法再查看。请勿将配对码发送给 AI 或粘贴到聊天窗口。</small>
    <div class="foot"><button type="button" data-action="close" class="plain">完成</button>
      <button type="button" class="primary" id="remote-copy-code">复制配对码</button></div></div>`
  )
  const input = $('remote-code'),
    copy = $('remote-copy-code'),
    hint = $('remote-hint')
  input.value = code
  copyButton(copy, input)
  const timer = setTimeout(() => {
    input.value = ''
    copy.disabled = true
    hint.textContent = '配对码已过期，请重新生成。'
  }, expires_in * 1000)
  dialog.addEventListener(
    'close',
    () => {
      clearTimeout(timer)
      input.value = ''
      if (input.isConnected) dialog.replaceChildren()
    },
    { once: true }
  )
}

function pair(info) {
  const dialog = popup(
    'OAuth 配对',
    `<div class="rv-dialog remote">
      ${pairing(info, grants)}
      <p role="alert" id="remote-error" class="form-error"></p></div>`
  )
  const error = $('remote-error')
  const active = () => dialog.open && error.isConnected
  const report = (message) => {
    if (!active()) return
    error.textContent = message
    error.scrollIntoView({ block: 'nearest' })
  }
  const form = $('remote-pair')
  form.onsubmit = async (e) => {
    e.preventDefault()
    const data = new FormData(form)
    const request = { redirect_uri: data.get('redirect_uri'), scopes: data.getAll('scopes') }
    if (!request.scopes.some((key) => key === 'notes' || key === 'memory'))
      return report('请至少勾选读取笔记或读取记忆。')
    const button = form.querySelector('button')
    button.disabled = true
    try {
      const result = await api('remote/pair', request)
      if (active()) revealCode(result, info.origin, request, grants)
    } catch (e) {
      button.disabled = false
      report(e.message)
    }
  }
}

function issue(remote, url, refresh) {
  const show = (title, body) =>
    popup(
      title,
      `<div class="rv-dialog">${body}<p role="alert" class="form-error" id="token-error"></p></div>`
    )
  const report = (message) => {
    $('token-error').textContent = message
  }
  const dialog = show(
    '新建令牌',
    `<p class="muted">每个客户端使用独立令牌。通过 MCP 提交的修改需在草稿审核中批准。</p>
    <form id="rv-issue"><label>客户端名称<input name="name" required maxlength="50" placeholder="如 OpenCode" autocomplete="off"></label>
    <div class="rv-grants">${Object.entries(grants)
      .map(
        ([key, label]) =>
          `<label class="check"><input type="checkbox" name="scopes" value="${key}" ${key !== 'memory' ? 'checked' : ''}>${label}</label>`
      )
      .join('')}</div>
    ${remote.enabled ? `<label class="check"><input type="checkbox" name="remote" autocomplete="off">同时允许从远程 MCP 地址使用此令牌</label>` : ''}
    <small>读取笔记会开放全库正文、图谱概览、关联来源和推断理由。开启记忆权限后，客户端可以读取全部已确认记忆。提交草稿只适用于勾选的类别。</small>
    <div class="foot"><button class="primary" type="submit">生成令牌</button></div></form>`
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
      refresh()
      if (!dialog.open || !form.isConnected) return
      show(
        '连接 ' + data.get('name'),
        `<label>${allowRemote ? '本机 MCP 地址' : '本机 MCP 地址（令牌仅限本机）'}<input readonly value="${esc(url)}"></label>
      ${allowRemote ? `<label>远程 MCP 地址<input readonly value="${esc(remote.origin)}/mcp"></label>` : ''}
      <label>访问令牌（仅显示一次）<input id="rv-secret" type="password" readonly autocomplete="off"></label>
      <small>在客户端将令牌设置为 Bearer 凭据。使用 stdio 时，通过环境变量 THOUGHTFLOW_MCP_TOKEN 提供。请勿写入笔记或提交到仓库。</small>
      <div class="foot"><button id="rv-reveal" class="plain">显示</button><button class="primary" id="rv-copy">复制令牌</button></div>`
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
          if (input.isConnected) $('rv-copy').textContent = '已复制'
        } catch {
          if (!input.isConnected) return
          input.type = 'text'
          input.select()
          report('请手动复制选中的令牌。')
        }
      }
    } catch (err) {
      if (form.isConnected) {
        form.querySelector('button').disabled = false
        report(err.message)
      }
    }
  }
}

export async function connections(panel) {
  const [local, remote] = await Promise.all([api('access/clients'), api('remote/status')])
  if (!panel.isConnected) return
  const url = location.origin + '/mcp'
  const clients = [...local, ...(remote.clients || [])]
  const endpoint = (id, name, address) => `<div class="remote-endpoint">
    <h3>${name}</h3>
    <div><code id="${id}-url">${esc(address)}</code>
    <button class="plain" id="${id}-copy-url" aria-label="复制${name}">复制地址</button></div></div>`
  panel.innerHTML = `<header><h2>MCP 接入</h2><span class="kind">${remote.enabled ? '远程已启用' : '仅本机'}</span></header>
    <p>在客户端选择 Streamable HTTP，复制对应地址。外部 AI 提交的内容需要你在 <a href="#review">草稿审核</a> 中确认。</p>
    <div class="pref-methods">
      ${remote.enabled ? endpoint('remote', '远程 MCP 地址', remote.origin + '/mcp') : ''}
      ${endpoint('local', '本机 MCP 地址', url)}
    </div>
    <h3>选择授权方式</h3>
    <div class="pref-methods">
      <section><h3>${icon('Link2')} OAuth 配对</h3>
        <p>适合支持 OAuth 的远程客户端。先在客户端发起连接，再核对回调地址和权限。</p>
        <button id="pair" class="plain">${remote.enabled ? '配置配对' : '查看启用步骤'} ${icon('ChevronRight')}</button></section>
      <section><h3>${icon('Network')} 独立令牌</h3>
        <p>适合本机应用和私有隧道。令牌默认仅限本机，可单独授权远程访问。</p>
        <button class="plain" id="issue">新建令牌 ${icon('Plus')}</button></section>
    </div>
    <header><h3>已授权的客户端 · ${clients.length}</h3>
      <button class="plain" id="reload-clients">${icon('RefreshCw')} 刷新列表</button></header>
    ${
      clients
        .map(
          (c) => `<div class="rv-client">
      <div><strong>${esc(c.name)}</strong>
      <small>${c.redirect_uri ? 'OAuth · ' + esc(c.redirect_uri) : c.remote ? '令牌 · 本机与远程' : '令牌 · 仅本机'}</small>
      <small>${scopeLabels(c.scopes, grants)}${c.created ? ' · ' + esc(new Date(c.created).toLocaleDateString('zh-CN')) : ''}</small></div>
      <button class="plain" data-revoke="${esc(c.id)}" data-method="${c.redirect_uri ? 'remote' : 'access'}">撤销</button>
      </div>`
        )
        .join('') || '<p>尚未授权客户端。</p>'
    }`
  const refresh = () => connections(panel).catch((e) => toast('无法刷新客户端列表 · ' + e.message))
  $('reload-clients').onclick = refresh
  copyButton($('local-copy-url'), $('local-url'))
  if (remote.enabled) copyButton($('remote-copy-url'), $('remote-url'))
  $('pair').onclick = () => (remote.enabled ? pair(remote) : popup('远程接入', setup))
  $('issue').onclick = () => issue(remote, url, refresh)
  for (const button of panel.querySelectorAll('[data-revoke]')) {
    button.onclick = async () => {
      if (!confirm('撤销后该客户端将无法再访问此库。已提交的草稿会保留。确认撤销？')) return
      button.disabled = true
      try {
        await api(button.dataset.method + '/revoke', { id: button.dataset.revoke })
        await refresh()
      } catch (e) {
        button.disabled = false
        toast(e.message)
      }
    }
  }
}
