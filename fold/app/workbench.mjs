import { sheet, extractSheet } from './calc.mjs'
import { escape as h } from './ink.mjs'
import { button, tool } from './ui.mjs'
import { icon } from './icons.mjs'

export function fromEvidence(items) {
  for (const item of items) {
    const code = extractSheet(item.calculation || item.text)
    if (code) return { source: code, id: item.id }
  }
  return { source: '', id: '' }
}
import { sweep, scaleFor, unitOf, parameterUnit } from './experiment.mjs'
const fmt = (n) => Number(n.toPrecision(11)).toString()
function numericHints(text) {
  return [
    ...new Set(
      (text.normalize('NFKC').match(/-?(?:\d+\.?\d*|\.\d+)/g) || []).map(Number).filter(Number.isFinite)
    ),
  ].slice(0, 4)
}
function rangeGraphic(scan) {
  const { samples, names } = scan
  const distance = samples.map((p) => (p.relation === null ? null : p.a - p.b))
  const max = Math.max(...distance.filter(Number.isFinite).map(Math.abs)) || 1
  const x = (i) => 5 + (390 * i) / (samples.length - 1)
  const y = (i) => 34 - (27 * distance[i]) / max
  const path = distance
    .map((d, i) =>
      Number.isFinite(d) ? (Number.isFinite(distance[i - 1]) ? 'L' : 'M') + x(i) + ' ' + y(i) : ''
    )
    .join(' ')
  return `<div class="sweep-title">${h(names[0])} − ${h(names[1])}<span>步长 ${fmt(scan.step)}</span></div>
    <svg viewBox="0 0 400 68" class="curve" aria-hidden="true">
      <path stroke="#c2d1c6" stroke-dasharray="4 3" d="M5 34 H395"/>
      <path stroke="#23664e" stroke-width="2.5" stroke-linejoin="round" fill="none" d="${path}"/>
      ${scan.switches
        .slice(0, 12)
        .map(([, p]) => {
          const i = samples.indexOf(p)
          return `<circle cx="${x(i)}" cy="${y(i)}" r="4.8" fill="#d97b42" stroke="#fff" stroke-width="1.5"/>`
        })
        .join('')}
    </svg>
    <div class="sweep-title">${fmt(samples[0].value)}<span>${h(scan.key)}</span>${fmt(samples.at(-1).value)}</div>`
}
export function createBench(source, condition) {
  const hints = numericHints(condition)
  let code = source,
    values = Object.create(null)
  let element,
    base,
    active,
    pinned,
    contrast,
    scan,
    error = ''
  let unit = unitOf(code)
  const $ = (selector) => element.querySelector(selector)
  const inputUnit = (name) => {
    const u = parameterUnit(code, name)
    return u ? ' ' + u : ''
  }
  const describe = (result) =>
    result.inputs.map((x) => x.name + ' = ' + fmt(x.value) + inputUnit(x.name)).join('，')
  const equal = (a, b) => a && b && a.source === b.source
  const unitText = () => (unit ? ' ' + unit : '')
  const nameOf = (row) => base.inputs[Number(row.dataset.param)].name
  function calculate() {
    base = sheet(code)
    active = sheet(code, values)
  }
  function output() {
    const rows = active.outputs
    const allEqual = rows.length > 1 && rows.every((x) => x.value === rows[0].value)
    const other = contrast || base
    const trial = pinned && !equal(pinned, active)
    const heading = pinned ? (trial ? '试算值' : '已采用') : '当前值'
    return `<div class="calc-result">
      <div class="calc-table" style="--cols:${pinned && trial ? 3 : 2}">
        <span>${unit ? '单位 ' + h(unit) : '输出'}</span><span>${contrast ? '对照值' : '原值'}</span>${trial ? '<span>已采用</span>' : ''}<span>${heading}</span>
        ${rows.map((x, i) => `<strong>${h(x.name)}</strong><span>${fmt(other.outputs[i].value)}</span>${trial ? `<span>${fmt(pinned.outputs[i].value)}</span>` : ''}<output data-output="${h(x.name)}" title="${x.value}">${fmt(x.value)}</output>`).join('')}
      </div>
      ${allEqual ? '<div class="equal">当前各项数值相同</div>' : rows.length === 2 && Number.isFinite(rows[0].value - rows[1].value) ? `<div class="equal">${h(rows[0].name)} − ${h(rows[1].name)} = ${fmt(rows[0].value - rows[1].value)}${h(unitText())}</div>` : ''}
      ${contrast ? `<p class="hint">对照 · ${h(describe(contrast))}</p>` : ''}
      ${!rows.length ? '<p class="hint">写一行含变量或运算的表达式，就能看到结果。</p>' : ''}
      ${trial ? `<p class="trial-warning">试算不会改动这次的条件。将保存「${h(describe(pinned))}」。</p>` : ''}
      <div class="bench-actions">
        ${pinned && !trial ? `<span class="included">${icon('check', 15)} 已选入判断</span>` : button('adopt', 'check', pinned ? '改用试算值' : '采用当前值', 'light')}
        ${trial ? button('restore-adopted', null, '返回已选值', 'quiet') : ''}
        ${active.inputs.length && pinned ? button('contrast', null, contrast ? '移除对照' : '留作对照', 'quiet') : ''}
        ${pinned ? button('unpin', null, '不保存复算', 'quiet') : ''}
      </div>
    </div>`
  }
  function fields() {
    return base.inputs
      .map((x, i) => {
        const v = active.inputs[i].value
        const { min, max, step } = scaleFor(x.value, v, hints)
        return `<section class="parameter" data-param="${i}">
        <div class="group"><strong>${h(x.name)}</strong><small>原值 ${fmt(x.value)}${h(inputUnit(x.name))}</small><span class="stretch"></span><input aria-label="${h(x.name)}的数值" class="param-value" type="number" step="any" value="${v}"></div>
        <input aria-label="调节${h(x.name)}" type="range" min="${min}" max="${max}" step="${step}" value="${v}">
        <div class="number-hints">
          ${hints.length ? `<span>条件里的数字</span>${hints.map((n) => `<button type="button" data-set="${n}" title="代入并选入判断">代入 ${n}</button>`).join('')}` : ''}
          ${active.outputs.length === 2 ? '<button type="button" data-sweep>找变化点</button>' : ''}
        </div>
      </section>`
      })
      .join('')
  }
  function doSweep(row) {
    const i = Number(row.dataset.param)
    const x = base.inputs[i]
    const { min, max, sweepStep } = scaleFor(x.value, active.inputs[i].value, hints)
    try {
      scan = sweep(code, values, x.name, min, max, sweepStep)
      scan.index = i
      drawSweep()
    } catch (e) {
      $('.sweep').innerHTML = `<p class="hint">${h(e.message)}</p>`
    }
  }
  function drawSweep() {
    if (!scan) return
    const [a, b] = scan.names
    const sample = (p) =>
      `<button type="button" data-trial="${p.value}">${fmt(p.value)}${h(inputUnit(scan.key))} · ${h(a)} ${h(p.relation)} ${h(b)}</button>`
    $('.sweep').innerHTML = `<div class="scan">
      <div class="group"><strong>比较结果在哪里变化？</strong><span class="stretch"></span>${tool('hide-sweep', 'close', '收起取样')}</div>
      ${rangeGraphic(scan)}
      ${
        scan.switches.length
          ? scan.switches
              .slice(0, 5)
              .map(([p, q]) => `<div class="scan-point">${sample(p)} ${icon('next', 15)} ${sample(q)}</div>`)
              .join('')
          : '<p class="hint">这些取样点的大小关系没有发生切换。</p>'
      }
      <p class="hint">只比较取样点。${scan.samples.some((x) => !x.relation) ? '已跳过不能求值的位置。' : ''}${scan.switches.length ? '点相邻的数值，检查两边的结果。' : ''}</p></div>`
    $('[data-action=hide-sweep]').onclick = () => {
      scan = null
      $('.sweep').replaceChildren()
    }
    for (const b of element.querySelectorAll('[data-trial]'))
      b.onclick = () => {
        const row = $(`[data-param="${scan.index}"]`)
        update(row, b.dataset.trial)
      }
  }
  function update(row, value, adopt = false) {
    const name = nameOf(row)
    try {
      if (value === '' || !Number.isFinite(Number(value))) throw new Error('请填入有限的数值。')
      values[name] = Number(value)
      active = sheet(code, values)
      if (adopt) pinned = active
      if (scan && scan.key !== name) {
        scan = null
        $('.sweep').replaceChildren()
      }
      const range = row.querySelector('[type=range]')
      if (values[name] > Number(range.max)) range.max = value
      if (values[name] < Number(range.min)) range.min = value
      range.value = value
      const input = row.querySelector('.param-value')
      if (document.activeElement !== input) input.value = value
      error = ''
      $('.calc-error').textContent = ''
      $('.calc-code pre').textContent = active.source
      $('.calc-output').innerHTML = output()
    } catch (e) {
      error = e.message
      $('.calc-error').textContent = error
      $('.calc-output').replaceChildren()
      $('.calc-code pre').textContent = '当前输入无法复算'
    }
  }
  function display() {
    error = ''
    try {
      calculate()
    } catch (e) {
      error = e.message
    }
    element.innerHTML = `<div class="bench-head"><h3>${icon('scale')} 复算</h3>
      ${button('bench-reset', 'retry', '试算原值', 'quiet')}${tool('bench-edit', 'code', '修改算式')}</div>
      <div class="calc-code"><pre>${h(error ? code : active.source)}</pre></div>
      ${error ? '' : fields()}
      <div class="sweep"></div>
      <div class="calc-error" role="alert">${h(error)}</div>
      <div class="calc-output" aria-live="polite">${error ? '' : output()}</div>`
    $('[data-action=bench-edit]').onclick = editor
    $('[data-action=bench-reset]').onclick = () => {
      values = Object.create(null)
      scan = null
      display()
    }
    for (const row of element.querySelectorAll('.parameter')) {
      row.oninput = (e) => update(row, e.target.value)
      row.onclick = (e) => {
        if (e.target.closest('[data-sweep]')) return doSweep(row)
        const set = e.target.closest('[data-set]')
        if (set) update(row, set.dataset.set, true)
      }
    }
    $('.calc-output').onclick = (e) => {
      const action = e.target.closest('[data-action]')?.dataset.action
      if (!action) return
      if (action === 'adopt') pinned = active
      if (action === 'contrast') contrast = contrast ? null : active
      if (action === 'unpin') {
        pinned = null
        contrast = null
      }
      if (action === 'restore-adopted') {
        values = Object.fromEntries(pinned.inputs.map((x) => [x.name, x.value]))
        scan = null
        return display()
      }
      $('.calc-output').innerHTML = output()
    }
  }
  function editor() {
    element.innerHTML = `<div class="bench-head"><h3>${icon('code')} 写下算式</h3></div>
      <p class="hint">一行一个等式，数字可调。支持 + − × ÷ ^、max、min、sqrt、abs。单位请自行统一。应用后将清除上次选值。</p>
      <textarea aria-label="复算表达式" id="calc-source" spellcheck="false" placeholder="长度 = 8&#10;宽度 = 5&#10;面积 = 长度 * 宽度" rows="5">${h(code)}</textarea>
      <div class="calc-error" role="alert"></div><div class="actions">${button('bench-cancel', null, '取消', 'flat')}${button('bench-apply', 'scale', '复算', 'primary')}</div>`
    const area = $('#calc-source')
    area.focus()
    $('[data-action=bench-cancel]').onclick = () => (code ? display() : empty())
    $('[data-action=bench-apply]').onclick = () => {
      try {
        const next = area.value.trim()
        if (!sheet(next).outputs.length) throw new Error('请写一行含变量或运算的结果。')
        code = next
        values = Object.create(null)
        unit = unitOf(code)
        scan = pinned = contrast = null
        display()
      } catch (e) {
        $('.calc-error').textContent = e.message
      }
    }
  }
  function empty() {
    element.innerHTML = button('bench-start', 'scale', '用算式复算', 'quiet')
    $('button').onclick = editor
  }
  return {
    mount(target) {
      element = target
      code ? display() : empty()
    },
    snapshot() {
      if ($('#calc-source')) throw new Error('请先完成复算，或取消编辑算式。')
      if (error && pinned) throw new Error('试算值无效，请修改参数或点「试算原值」再继续。')
      if (!pinned) return ''
      const other = contrast || base
      const lines = pinned.outputs.map(
        (x, i) => `- ${x.name}：${fmt(other.outputs[i].value)} → ${fmt(x.value)}${unitText()}`
      )
      const heading = contrast ? '对照位置' : '原值'
      const context = other.inputs.length
        ? `${heading}：${describe(other)}。选定值：${describe(pinned)}。`
        : ''
      return [context, '', '```calc', pinned.source, '```', '', ...lines].join('\n').trim()
    },
    get trial() {
      return Boolean(pinned && !equal(pinned, active))
    },
    get source() {
      return code
    },
  }
}
