import './mentor.css'
import { $, api, revisionLabel, btn, esc, popup, icon, toast } from './ui.js'
import { titleOf } from './model.js'
import { renderMarkdown } from './markdown.js'

const summary =
  '发送知识图谱概览、领域分布、最多 96 条关联（包括 AI 推断理由），以及最多 48 篇候选笔记的标题、路径、修订号、修改时间、关联数量和每篇最多 240 字的摘要。'
const fullText = (enabled = false, id = 'allow-text') =>
  `<label class="check"><input type="checkbox" id="${id}" autocomplete="off" ${enabled ? 'checked' : ''}>允许模型按需读取候选笔记全文，最多 3 篇，共 24,000 字。超长笔记跳过。</label>`
const time = (stamp) => stamp?.slice(0, 16).replace('T', ' ')
const ai = (id, label, value = '', cls = 'plain', symbol = '') =>
  `<button class="${cls}" data-ai="${id}" data-value="${esc(value)}">${symbol ? icon(symbol) : ''}${label}</button>`

export function advisor(refresh, go) {
  let state, token, model, demo
  const current = () => state.profiles.find((p) => p.id === state.active)
  const loaded = () => current() && (!current().requiresKey || current().hasKey)
  function keyStatus(profile) {
    if (profile.credentialSource === 'environment') return '使用环境变量'
    if (profile.hasKey) return demo ? '临时密钥' : '密钥已保存'
    return profile.requiresKey ? '待填写密钥' : '免密钥'
  }
  const latest = () => state?.history.find((r) => r.status === 'done')
  const endpoint = () => `<p class="endpoint">${esc(current()?.name)} · ${esc(current()?.base)}</p>`
  const isFresh = (item) => item.refs.every((r) => model.byId.get(r.id)?.rev === r.rev)
  function directions() {
    return (latest()?.topics || []).filter(isFresh).map((item) => ({
      ai: item,
      node: { title: item.title },
      hint: item.summary,
    }))
  }
  function topic(item) {
    return `<section class="advice"><div class="kind">${esc(item.kind)}</div>
      <h3>${esc(item.title)}</h3><p>${esc(item.summary)}</p>
      <h4>推荐依据</h4><p>${esc(item.why)}</p><h4>学习切入点</h4><p>${esc(item.next)}</p>
      <h4>依据笔记</h4><div class="refs">${item.refs
        .map((ref) => {
          const note = model.byId.get(ref.id)
          return note
            ? `<button data-note="${ref.id}">${icon('FileText')}${esc(note.title)}${note.rev !== ref.rev ? ' · 已更新' : ''}</button>`
            : `<small>${esc(ref.title)} · 已移除</small>`
        })
        .join('')}</div></section>`
  }
  function report(record) {
    if (!record) return ''
    const mode = record.trigger === 'daily' ? '每日计划' : '手动分析'
    return `<small>${time(record.time)} · ${mode} · ${esc(record.model)}${record.total != null ? ' · 知识库 ' + record.total + ' 篇' : ''}${record.count ? ' · 参考 ' + record.count + ' 篇笔记' : ''}${record.read ? ' · 读取 ' + record.read + ' 篇全文' : ''}</small>
      ${
        record.status === 'running'
          ? '<p>正在分析，关闭页面后仍可继续。</p>'
          : record.status === 'failed'
            ? `<p class="form-error">${esc(record.error)}</p>`
            : record.topics.map(topic).join('')
      }`
  }
  function page() {
    const p = current(),
      latestRun = state.history[0],
      schedule = state.schedule
    const next = schedule.due ? `每天 ${esc(schedule.time)} · 北京时间` : '尚未启用'
    return `<div class="advisor">
      <section class="intro"><div><h1>${icon('Sparkles')} AI 导师</h1>
        <p>从已有笔记出发，寻找值得深入、串联或拓展的知识。</p></div>
        ${ai(p ? 'run' : 'settings', p ? '立即分析' : '配置模型', '', 'primary', p ? 'Sparkles' : 'Settings2')}</section>
      ${state.fault ? `<p>${esc(state.fault)}</p>` : ''}
      <div class="mentor-grid"><div class="panel reports">
        <header><h2>${icon('Compass')}研究方向</h2>${latestRun ? ai('history', '分析历史', '', 'plain', 'History') : ''}</header>
        ${
          latestRun
            ? report(latestRun)
            : `<div class="mentor-empty">${icon('Waypoints')}<h3>从第一次分析开始</h3>
          <p>${summary}</p><p>结果只保存在导师历史中，不会改写笔记。</p></div>`
        }
      </div><div class="stack"><section class="panel settings">
        <header><h2>${icon('Settings2')}模型</h2>${ai('settings', '管理')}</header>
        <strong>${esc(p?.name || '未配置')}</strong>
        <p>${esc(p?.model || '笔记问答和导师共用当前模型。')}</p>
        ${p ? endpoint() : ''}${p && !loaded() ? `<p class="form-error">${esc(state.credentialError || '请重新填写密钥。')}</p>` : ''}
      </section><section class="panel settings">
        <header><h2>${icon('Clock3')}定时分析</h2>${ai('schedule', '设置')}</header>
        <strong>${next}</strong>
        <p>${schedule.due ? '下次执行 ' + time(schedule.due) : '可设置每天自动整理一次学习方向。'}</p>
        <small>${schedule.due ? (schedule.fullText ? '已授权按需读取全文。' : '仅发送概览和摘要。') : ''}服务运行期间有效，关闭网页不影响计划。</small>
      </section></div></div></div>`
  }

  async function update(action, payload, stamp = token) {
    const dialog = $('popup')
    const status = dialog.open ? $('ai-error') : $('pref-error')
    try {
      await api('ai/' + action, { token: stamp, ...payload })
      if (status?.isConnected && dialog.contains(status)) dialog.close()
      if (action === 'schedule') toast(payload.enabled ? '已启用每日分析' : '已暂停每日分析')
      if (action === 'config') toast('模型配置已更新')
      await refresh()
    } catch (e) {
      if (status?.isConnected) status.textContent = e.message
      else toast(e.message)
      if (e.status === 409) await refresh()
    }
  }
  const errorBox = '<p class="form-error" id="ai-error" role="alert"></p>'
  function settings() {
    go('settings/models')
  }
  function models(panel) {
    panel.innerHTML = `<header><h2>模型配置</h2>${ai('edit', '添加模型', '', 'primary', 'Plus')}</header>
      <p>笔记问答、AI 导师和图谱关联共用当前模型。各项自动任务需分别授权。</p>
      ${state.fault ? `<p class="form-error">${esc(state.fault)}</p>` : ''}
      ${state.credentialError ? `<p class="form-error" role="alert">${esc(state.credentialError)}</p>` : ''}
      <div class="profiles">${
        state.profiles
          .map(
            (p) =>
              `<div><div><b>${esc(p.name)}</b><small>${esc(p.model)} · ${keyStatus(p)}</small><code>${esc(p.base)}</code></div>
       <footer>${p === current() ? '<span class="kind">当前使用</span>' : ai('select', '使用', p.id)}
         ${ai('edit', '编辑', p.id)}${ai('remove', '移除', p.id)}</footer></div>`
          )
          .join('') ||
        `<div class="pref-empty">${icon('Sparkles')}<h3>尚未添加模型</h3>
          <p>添加兼容 OpenAI 的接口后，即可在笔记中提问。</p></div>`
      }</div>
       <p class="pref-note">编辑、切换或移除模型会暂停导师定时分析。${demo ? '示例库的密钥只在本次服务运行期间有效。' : '各模型的密钥独立保存，备份完成或服务重启后仍可使用。'}</p>
       <p id="pref-error" class="form-error" role="alert"></p>`
  }
  function configure(id) {
    const p = state.profiles.find((x) => x.id === id),
      stamp = token
    popup(
      p ? '编辑模型' : '添加模型',
      `<form id="model-form">
      <label>配置名称<input name="name" required maxlength="60" value="${esc(p?.name)}" placeholder="例如，个人学习"></label>
      <label>API 根地址<input name="base" type="url" required value="${esc(p?.base)}" placeholder="http://127.0.0.1:11434/v1"></label>
      <label>模型 ID<input name="model" required maxlength="160" value="${esc(p?.model)}" placeholder="服务提供的模型名"></label>
      <label>API 密钥<input name="key" type="password" maxlength="4096" autocomplete="new-password" placeholder="${p?.hasKey ? '留空保留同一地址的密钥' : '免密钥服务可留空'}"></label>
      <small>${demo ? '示例库不持久保存密钥。' : '密钥以明文保存在服务器的受限配置文件中，不随知识库备份。'}更改 API 根地址会移除原密钥。</small>
      ${p?.credentialSource === 'environment' ? '<small>当前使用环境变量。填写后优先使用此处的密钥。</small>' : ''}
      ${p?.requiresKey && p.credentialSource !== 'environment' ? `<label class="check"><input name="clear" type="checkbox">${p.hasKey ? '清除此模型的密钥' : '改为免密钥'}（仍可使用匹配的环境变量）</label>` : ''}
      <label class="check"><input name="remote" type="checkbox" ${p?.remote ? 'checked' : ''}>允许此 HTTPS 接口接收所选笔记资料</label>
      ${errorBox}<div class="foot">${ai('settings', '返回')}<button class="primary" type="submit">保存并使用</button></div></form>`
    )
    const form = $('model-form')
    $('popup').addEventListener(
      'close',
      () => {
        form.elements.key.value = ''
      },
      { once: true }
    )
    const { base, key, clear, remote } = form.elements
    const placeholder = key.placeholder
    if (clear) {
      clear.onchange = () => {
        key.value = ''
        key.disabled = clear.checked
        key.placeholder = clear.checked ? '保存后清除' : placeholder
      }
    }
    base.oninput = () => {
      remote.checked = false
      key.value = ''
      const changed = p && base.value.trim().replace(/\/+$/, '') !== p.base
      if (clear) {
        clear.checked = false
        clear.disabled = changed
        key.disabled = false
      }
      key.placeholder = changed ? '新地址如需密钥，请重新填写' : placeholder
    }
    form.onsubmit = (e) => {
      e.preventDefault()
      const f = new FormData(form)
      update(
        'config',
        { action: 'save', id, ...Object.fromEntries(f), remote: f.has('remote'), clear: f.has('clear') },
        stamp
      )
    }
    form.querySelector('[data-ai=settings]').type = 'button'
  }
  function confirmRun() {
    if (!loaded()) return settings()
    const stamp = token
    popup(
      '分析知识库',
      `${endpoint()}<p>${summary}</p>${fullText()}<small>模型输出仅作为学习建议，保留最近 30 次分析记录。</small>
      ${errorBox}<div class="foot"><button data-action="close" class="plain">取消</button>
      <button id="start-ai" class="primary">发送并分析</button></div>`
    )
    $('start-ai').onclick = () => update('run', { fullText: $('allow-text').checked }, stamp)
  }
  function schedule(panel) {
    const stamp = token
    const plan = state.schedule
    panel.innerHTML = `<header><h2>导师定时分析</h2>
      <span class="kind">${plan.due ? '每天 ' + esc(plan.time) + ' · 北京时间' : '尚未启用'}</span></header>
      <p>每天自动分析已有知识并推荐学习方向。${plan.due ? '下次执行 ' + esc(time(plan.due)) + '。' : ''}</p>
      ${loaded() ? endpoint() : '<p class="pref-note">请先配置可用模型，并确认密钥有效。</p>'}
      <form id="schedule-form">
      <div class="pref-row"><label>每天执行时间（北京时间）<input id="when" type="time" value="${esc(plan.time)}" required></label></div>
      <h3>授权发送范围</h3><p>${summary}</p>
      ${fullText(plan.due && plan.fullText, 'schedule-text')}
      <p class="pref-note">启用后每天发送勾选范围内的资料。服务重启时最多补一次错过的分析。暂停不会撤回已发出的请求。</p>
      <p class="form-error" id="pref-error" role="alert"></p>
      <div class="foot">${plan.due ? '<button type="button" class="plain" id="pause">暂停计划</button>' : ''}
      ${loaded() ? `<button type="submit" class="primary" id="enable">${plan.due ? '更新计划' : '确认启用'}</button>` : ai('settings', '配置模型', '', 'primary')}</div>
      </form>`
    const form = $('schedule-form')
    const save = async (payload) => {
      const buttons = form.querySelectorAll('button')
      buttons.forEach((b) => (b.disabled = true))
      try {
        await update('schedule', payload, stamp)
      } finally {
        buttons.forEach((b) => (b.disabled = false))
      }
    }
    form.onsubmit = (event) => {
      event.preventDefault()
      if (loaded()) save({ enabled: true, time: $('when').value, fullText: $('schedule-text').checked })
      else settings()
    }
    if ($('pause')) $('pause').onclick = () => save({ enabled: false })
  }
  function chat(doc) {
    if (!loaded()) return settings()
    const stamp = token,
      history = []
    const sel = window.getSelection()
    const selected = document.querySelector('.paper .prose')?.contains(sel.anchorNode)
      ? sel.toString().trim()
      : ''
    const text = selected ? (doc.body.includes(selected) ? selected : '') : doc.body
    popup(
      '问这篇笔记',
      `<h3>${esc(titleOf(doc.path))} · 修订 ${revisionLabel(doc.rev)}</h3>${endpoint()}
      <details ${selected || text.length > 12000 ? 'open' : ''}><summary>${selected ? '选中的原文' : '发送范围'} · 点击核对</summary>
      <label>Markdown 原文片段<textarea id="excerpt" rows="5" maxlength="12000">${esc(text.slice(0, 12000))}</textarea></label></details>
      <div id="conversation"></div><form id="ask-form"><label>我的问题
      <textarea id="ask-text" required maxlength="2000" rows="3" placeholder="从物理意义解释这段内容…"></textarea></label>
      <small>发送标题、上方原文（最多 12000 字）、问题及最近三轮对话。关闭窗口后清空对话。</small>
      ${errorBox}<div class="foot"><span id="waiting"></span><button class="primary" id="send">发送问题</button></div></form>`,
      true
    )
    if (selected && !text)
      $('ai-error').textContent = '所选格式与源码不同，请从 Markdown 源码粘贴对应的原文。'
    const form = $('ask-form'),
      thread = $('conversation')
    form.onsubmit = async (e) => {
      e.preventDefault()
      const question = $('ask-text').value
      $('send').disabled = true
      $('waiting').textContent = '正在思考…'
      $('ai-error').textContent = ''
      try {
        const reply = await api('ai/ask', {
          token: stamp,
          id: doc.id,
          rev: doc.rev,
          question,
          history,
          excerpt: $('excerpt').value,
        })
        if (!form.isConnected) return
        history.push({ question, answer: reply.answer.slice(0, 3000) })
        if (history.length > 3) history.shift()
        thread.insertAdjacentHTML(
          'beforeend',
          `<p class="question">${esc(question)}</p><div class="prose">${renderMarkdown(reply.answer)}</div>
          <button class="plain source-note" data-note="${doc.id}">${icon('FileText')}回到原文 · 修订 ${revisionLabel(doc.rev)}</button>`
        )
        $('ask-text').value = ''
        $('ask-text').focus()
        form.scrollIntoView({ block: 'nearest' })
      } catch (err) {
        if (form.isConnected) $('ai-error').textContent = err.message
      } finally {
        if (form.isConnected) {
          $('send').disabled = false
          $('waiting').textContent = ''
        }
      }
    }
    $('ask-text').focus()
  }
  function history() {
    popup(
      '分析历史',
      state.history
        .map(
          (run) =>
            `<details><summary>${time(run.time)} · ${esc(run.model)} · ${run.status === 'done' ? '完成' : run.status === 'failed' ? '失败' : '运行中'}</summary>${report(run)}</details>`
        )
        .join(''),
      true
    )
  }
  const actions = {
    settings,
    edit: configure,
    select: (id) => update('config', { action: 'select', id }),
    run: confirmRun,
    schedule: () => go('settings/mentor'),
    history,
    remove: (id) => {
      popup(
        '移除配置',
        `<p>移除此模型配置及其密钥，暂停导师定时分析。环境变量、历史分析和笔记会保留。</p>${errorBox}
        <div class="foot">${ai('settings', '返回')}${ai('delete', '确认移除', id, 'primary')}</div>`
      )
    },
    delete: (id) => update('config', { action: 'delete', id }),
  }
  document.addEventListener('click', (e) => {
    const item = e.target.closest('[data-ai]')
    if (item) {
      e.preventDefault()
      actions[item.dataset.ai]?.(item.dataset.value)
    }
  })
  return {
    page,
    models,
    schedule,
    current,
    directions,
    chat,
    detail: (item) => popup('研究方向 · AI 导师', topic(item), true),
    stamp: () => token,
    receive: (data, graph) => {
      if (data.mentor) {
        state = data.mentor
        demo = data.demo
        token = data.mentorToken
      }
      model = graph
    },
  }
}
