import { $, api, esc, toast } from './ui.js'

const days = ['一', '二', '三', '四', '五', '六', '日']
const beijing = (timestamp) =>
  new Date(timestamp).toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })

export function graphControls(mentor, sync) {
  let status = {},
    pending = false
  function update(next = status) {
    status = next
    const text = document.querySelector('.map-status')
    const start = document.querySelector('[data-action=graph-start]')
    if (start) start.disabled = !!status.running || pending
    if (!text) return
    const { running, generated, lastRefresh, stale, result, progress } = status
    const hint =
      running || pending
        ? progress || '正在刷新…'
        : [
            stale && '待刷新',
            lastRefresh
              ? '上次刷新 ' + beijing(lastRefresh)
              : generated
                ? '上次生成 ' + beijing(generated)
                : '尚未生成',
            result,
          ]
            .filter(Boolean)
            .join(' · ')
    if (text.textContent !== hint) text.textContent = hint
    text.classList.toggle('stale', !!stale)
  }
  async function start() {
    if (pending || status.running) return
    pending = true
    update()
    try {
      status = await api('graph/start')
      await sync(false, true)
    } catch (e) {
      toast(e.message)
    } finally {
      pending = false
      update()
    }
  }
  function settings(panel) {
    const { mode, time, weekday, ai, due } = status
    const profile = mentor.current(),
      stamp = mentor.stamp()
    const ready = profile && (!profile.requiresKey || profile.hasKey)
    panel.innerHTML = `<header><h2>图谱刷新</h2><button class="plain" data-action="graph-start">立即刷新图谱</button></header>
      <p class="map-status" role="status"></p>
      <form id="graph-form">
      <div class="pref-row">
      <label>刷新频率<select name="mode">
        <option value="manual">仅手动刷新</option><option value="daily">每日自动刷新</option><option value="weekly">每周自动刷新</option>
      </select></label>
      <label>每周执行日<select name="weekday">${days.map((d, i) => `<option value="${i + 1}">星期${d}</option>`).join('')}</select></label>
      <label>执行时间（北京时间）<input name="time" type="time" required value="${esc(time)}"></label>
      </div><p class="muted">刷新前同步目录，再生成笔记引用关系。服务运行期间可按计划刷新，随时可手动执行。${due ? '当前计划下次执行于 ' + esc(beijing(due)) + '。' : ''}</p>
      <h3>AI 推断关联</h3>
      ${ready ? `<p class="endpoint">${esc(profile.name)} · ${esc(profile.model)} · ${esc(profile.base)}</p>` : '<p>请先配置可用的 <a href="#settings/models">AI 模型</a>。</p>'}
      <label class="check"><input type="checkbox" name="ai" ${ai ? 'checked' : ''} ${!ready && !ai ? 'disabled' : ''}>启用 AI 关联</label>
      <label class="check"><input type="checkbox" name="consent" required autocomplete="off">允许每次手动或定时刷新时向此模型发送候选笔记的标题、正文摘要和已有关系编号。每次最多 3 批，每批最多 48 篇，每篇摘要最多 240 字。</label>
      <small>AI 只在已有笔记间建议关联，理由保存在图谱中。不会写入 Markdown 或插入双链。</small>
      <p role="alert" class="form-error"></p>
      <div class="foot">
      <button class="primary" type="submit">保存图谱设置</button></div>
    </form>`
    update()
    const form = $('graph-form')
    const fields = form.elements
    fields.mode.value = mode
    fields.weekday.value = weekday
    form.onchange = () => {
      for (const [field, visible] of [
        [fields.weekday, fields.mode.value === 'weekly'],
        [fields.time, fields.mode.value !== 'manual'],
        [fields.consent, fields.ai.checked],
      ]) {
        field.disabled = field.parentElement.hidden = !visible
      }
      if (!fields.ai.checked) fields.consent.checked = false
    }
    form.onchange()
    form.onsubmit = async (event) => {
      event.preventDefault()
      const save = form.querySelector('[type=submit]')
      save.disabled = true
      try {
        if (fields.ai.checked && (!ready || mentor.stamp() !== stamp))
          throw Error('模型配置已变更或不可用，请重新确认模型后再授权。')
        const saved = await api('graph/settings', {
          mode: fields.mode.value,
          time: fields.time.value || time,
          weekday: Number(fields.weekday.value),
          ai: fields.ai.checked,
          consent: fields.ai.checked && fields.consent.checked,
          mentorToken: stamp,
        })
        update(saved)
        if (form.isConnected) settings(panel)
        toast('图谱设置已保存')
      } catch (e) {
        form.querySelector('.form-error').textContent = e.message
      } finally {
        save.disabled = false
      }
    }
  }
  return { update, start, settings }
}
