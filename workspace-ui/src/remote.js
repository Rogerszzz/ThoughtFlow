import './remote.css'
import { $, api, esc, popup } from './ui.js'

const setup = `<h2>远程接入尚未启用</h2>
  <p>只在本机使用时，可以继续通过「连接 AI」签发令牌。需要跨设备连接时，请先停止工作台，在项目目录配置独立的 MCP 入口。</p>
  <code class="remote-command">python scripts/remote_mcp.py configure --root "&lt;工作区&gt;" --origin https://mcp.example.com --redirect-uri "&lt;完整回调地址&gt;"</code>
  <p>替换示例地址和占位符，按文档配置 HTTPS 转发后重启工作台。请勿将本机网页管理端口对外开放。</p>`

function scopeLabels(scopes, labels) {
  return scopes
    .map((key) => labels[key])
    .filter(Boolean)
    .join(' · ')
}

function settings({ origin, redirects, clients, port }, labels) {
  const grants = clients
    .map(
      (client) => `<div class="rv-client">
    <div><strong>${esc(client.name)}</strong>
      <small>${esc(client.redirect_uri)}</small>
      <small>${scopeLabels(client.scopes, labels)} · ${esc(new Date(client.created).toLocaleDateString('zh-CN'))}</small>
    </div>
    <button type="button" class="plain" data-revoke="${esc(client.id)}">撤销</button></div>`
    )
    .join('')
  return `<div class="remote-endpoint">
    <h2>远程 MCP 地址</h2>
    <div><code id="remote-url">${esc(origin)}/mcp</code><button type="button" class="plain" id="remote-copy-url">复制地址</button></div>
    <small>客户端选择 Streamable HTTP。HTTPS 代理只连接本机的 ${esc(port)} 端口。</small>
  </div>
  <h3>为可信客户端授权</h3>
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
  </form>
  <div class="remote-clients"><h3>已授权的 OAuth 连接 · ${clients.length}</h3>
    ${grants || '<p class="muted">完成授权后，重新打开此页即可查看或撤销连接。</p>'}</div>`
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

export async function remoteSettings(labels) {
  const dialog = popup(
    '远程接入',
    `<div class="rv-dialog remote">
    <div id="remote-main"><p class="muted">正在读取配置…</p></div>
    <p role="alert" id="remote-error" class="form-error"></p></div>`
  )
  const main = $('remote-main'),
    error = $('remote-error')
  const active = () => dialog.open && main.isConnected
  const report = (message) => {
    if (!active()) return
    error.textContent = message
    error.scrollIntoView({ block: 'nearest' })
  }
  try {
    const info = await api('remote/status')
    if (!active()) return
    if (!info.enabled) {
      main.innerHTML = setup
      return
    }
    main.innerHTML = settings(info, labels)
    copyButton($('remote-copy-url'), $('remote-url'))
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
        if (active()) revealCode(result, info.origin, request, labels)
      } catch (e) {
        button.disabled = false
        report(e.message)
      }
    }
    for (const button of main.querySelectorAll('[data-revoke]')) {
      button.onclick = async () => {
        if (!confirm('确认撤销这条 OAuth 连接？已提交的草稿会保留。')) return
        button.disabled = true
        try {
          await api('remote/revoke', { id: button.dataset.revoke })
          if (active()) await remoteSettings(labels)
        } catch (e) {
          button.disabled = false
          report(e.message)
        }
      }
    }
  } catch (e) {
    if (active()) main.replaceChildren()
    report(e.message)
  }
}
