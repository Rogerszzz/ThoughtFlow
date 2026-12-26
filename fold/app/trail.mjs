import { compareSources, followUps } from './lineage.mjs'
import { paragraph, escape as h } from './ink.mjs'
import { icon } from './icons.mjs'
import { button, closeText, stamp } from './ui.mjs'
import { labels } from './recall.mjs'

export function openTrail(s, dialog, id) {
  const choices = s.history.trail(id)
  if (choices.length < 2) return
  const original = s.history.origin(id)
  let a = 0,
    b = choices.length - 1
  const selector = (key, value) =>
    `<select aria-label="${key === 'left' ? '较早的判断' : '较晚的判断'}" class="trail-choose" data-side="${key}">${choices.map((x, i) => `<option value="${i}" ${i === value ? 'selected' : ''}>第 ${i + 1} 次 · ${stamp(x)}</option>`).join('')}</select>`
  const field = (name, text) =>
    text ? `<div class="trail-field"><span class="tag">${name}</span>${paragraph(text)}</div>` : ''
  function panel(item, key, index) {
    return `<section class="trail-panel">
      ${selector(key, index)}
      ${field('这次的题面', item.question)}
      ${field('过去的前提', item.before)}
      ${field('当时的条件', item.condition || '沿用原条件')}
      ${field('展开前的预测', item.prediction)}
      ${field('当时的判断', item.answer)}
      ${field('验证问题', item.probe)}
      ${field('下一步', item.next)}
      ${followUps(s.recall, item.id)
        .map(
          (x) =>
            `<div class="trail-field"><span class="tag">后来补记 · ${stamp(x.item)} · ${x.stale ? '原判断已改动' : labels[x.role]}</span><p>${closeText(x.item.text, 160)}</p></div>`
        )
        .join('')}
      ${button('judgment', 'book', '展开这一页', 'light', item.id)}
    </section>`
  }
  function differences() {
    const diff = compareSources(choices[a], choices[b])
    const changes = [
      ['本次新增', diff.added],
      ['版本或标注有变', diff.changed],
      ['本次未引用', diff.removed],
    ]
    return (
      changes
        .map(([title, items]) =>
          items.length
            ? `<h3 class="day">${title}</h3>${items.map((x) => `<p class="trail-source"><span class="badge">${h(labels[x.role] || '原话')}</span>${closeText(x.text, 160)}</p>`).join('')}`
            : ''
        )
        .join('') || '<p class="hint">这两次引用的其他原话相同。可以比较条件和判断本身。</p>'
    )
  }
  function paint() {
    dialog(
      '判断沿革',
      `<section class="trail">
      <div class="trail-start">${icon('history', 17)} 起点 · ${original ? stamp(original) + ' · ' : ''}${closeText(original?.text || choices[0].sources[0]?.text || choices[0].question, 145)}</div>
      <div class="trail-pair">${panel(choices[a], 'left', a)}${panel(choices[b], 'right', b)}</div>
      ${differences()}
      <div class="actions">${button('study', 'split', '从后一次再试', 'primary', choices[b].id)}</div>
    </section>`,
      'wide trail-dialog'
    )
    for (const select of document.querySelectorAll('.trail-choose')) {
      select.onchange = () => {
        const i = Number(select.value)
        if (select.dataset.side === 'left') {
          a = i
          if (a === b) b = a === choices.length - 1 ? a - 1 : a + 1
        } else {
          b = i
          if (a === b) a = b === 0 ? 1 : b - 1
        }
        if (a > b) [a, b] = [b, a]
        paint()
      }
    }
  }
  paint()
}
