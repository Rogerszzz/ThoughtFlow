import './settings.css'
import { api, esc, icon, toast } from './ui.js'
import { connections } from './remote.js'

const sections = [
  ['models', 'Sparkles', 'AI 模型', '模型'],
  ['mcp', 'Link2', 'MCP 接入', 'MCP'],
  ['graph', 'Network', '图谱刷新', '图谱'],
  ['mentor', 'Clock3', '导师定时', '导师'],
  ['backup', 'DatabaseBackup', '数据备份', '备份'],
]

// Each section owns its own controls. Unrelated syncs should never reset edits.
export function settingsPage(key, mentor, graph) {
  const section = sections.find(([id]) => id === key) || sections[0]
  const selected = section[0]
  const show = {
    models: mentor.models,
    mcp: connections,
    graph: graph.settings,
    mentor: mentor.schedule,
    backup: backups,
  }
  return {
    html: `<section class="preferences">
      <h1>系统设置</h1>
      <div class="pref-tabs" role="navigation" aria-label="设置分类">${sections
        .map(
          ([id, symbol, title, short]) =>
            `<a href="#settings/${id}" aria-label="${title}" ${selected === id ? 'aria-current="page"' : ''}>
          ${icon(symbol)}<span>${title}</span><span>${short}</span></a>`
        )
        .join('')}</div>
      <div id="pref-panel" class="panel"></div>
    </section>`,
    mount: async (panel) => {
      panel.innerHTML = '<p role="status" class="muted">正在读取设置…</p>'
      try {
        await show[selected](panel)
      } catch (e) {
        panel.innerHTML = `<p class="form-error" role="alert">${esc(e.message)}</p>
          <button class="plain" data-action="retry-settings">重新读取</button>`
      }
    },
  }
}

async function backups(panel) {
  const status = await api('backup/status')
  if (!panel.isConnected) return
  const { managed, daily, days, weeks, months, message } = status
  if (!managed) {
    panel.innerHTML = `<h2>自动备份</h2>
      <p class="pref-note">${esc(message || '无法管理备份，请确认运行方式或稍后重试。')}</p>
      <button class="plain" data-action="retry-settings">重新读取</button>`
    return
  }
  const summary = (at) => (at ? '每天 ' + at + ' · 北京时间' : '已关闭')
  panel.innerHTML = `<header><h2>自动备份</h2>
    <span class="kind">${esc(summary(daily))}</span></header>
    <form id="backup-form">
      <p>备份时工作台会短暂停止，完成后自动恢复。建议选择不常编辑笔记的时段。</p>
      <div class="pref-row">
        <label class="check"><input type="checkbox" name="enabled" ${daily ? 'checked' : ''}>启用每日备份</label>
        <label>执行时间（北京时间）<input type="time" name="daily" required value="${esc(daily || '03:30')}"></label>
      </div>
      <h3>定时备份保留策略</h3>
      <p>按北京时间分别保留每天、每周和每月最新的一份。相同的备份只占一份空间。</p>
      <div class="pref-row retention">
        <label>天数<input type="number" name="days" min="1" max="365" required value="${esc(days)}"></label>
        <label>周数<input type="number" name="weeks" min="1" max="52" required value="${esc(weeks)}"></label>
        <label>月数<input type="number" name="months" min="1" max="120" required value="${esc(months)}"></label>
      </div>
      <p class="pref-note">保存后，下一次清理将使用新策略。手动备份和安装备份长期保留。</p>
      <p role="alert" class="form-error"></p>
      <div class="foot"><button type="submit" class="primary">保存备份策略</button></div>
    </form>`
  const form = panel.querySelector('form')
  const fields = form.elements
  fields.enabled.onchange = () => {
    fields.daily.disabled = fields.daily.parentElement.hidden = !fields.enabled.checked
  }
  fields.enabled.onchange()
  form.onsubmit = async (event) => {
    event.preventDefault()
    const error = form.querySelector('.form-error')
    error.textContent = ''
    const submit = form.querySelector('button')
    submit.disabled = true
    try {
      const result = await api('backup/settings', {
        daily: fields.enabled.checked ? fields.daily.value : null,
        days: fields.days.valueAsNumber,
        weeks: fields.weeks.valueAsNumber,
        months: fields.months.valueAsNumber,
      })
      if (!result.managed) throw Error(result.message || '未能保存备份策略')
      if (form.isConnected) {
        panel.querySelector('.kind').textContent = summary(result.daily)
        toast('备份策略已保存')
      }
    } catch (e) {
      error.textContent = e.message
    } finally {
      submit.disabled = false
    }
  }
}
