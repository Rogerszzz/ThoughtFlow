import { escape as h, paragraph } from './ink.mjs'
import { icon } from './icons.mjs'
import { labels, questionOf, searchItems } from './recall.mjs'
import { button, tool, roles, stamp, closeText } from './ui.mjs'
import { followUps, planOf } from './lineage.mjs'

export function sourceActions({ s, modal, dialog, api, refresh, toast, render, go }) {
  const find = (id) => s.recall.byId.get(id)
  const $ = (selector) => modal.querySelector(selector)
  let pending
  function picker(anchor, choose, exclude = []) {
    dialog(
      '手选原话',
      `<input type="search" aria-label="查找依据" placeholder="查找关键词，空格分隔" id="pick-query"><div class="picks"></div>`
    )
    const query = $('#pick-query')
    query.focus()
    let size = 20
    function list() {
      const records = searchItems(s.entries, query.value).filter(
        (x) => x.id !== anchor && !exclude.includes(x.id)
      )
      $('.picks').innerHTML =
        records
          .slice(0, size)
          .map(
            (item) =>
              `<button class="result" type="button" data-pick="${item.id}"><small>${stamp(item)} · ${item.kind === 'judgment' ? '判断' : '随记'}</small>${closeText(item.text, 155)}</button>`
          )
          .join('') || '<p class="hint">没有其他匹配的记录。</p>'
      if (records.length > size)
        $('.picks').insertAdjacentHTML(
          'beforeend',
          '<button class="light load" data-pick="more">加载更多</button>'
        )
    }
    query.oninput = () => {
      size = 20
      list()
    }
    $('.picks').onclick = (e) => {
      const id = e.target.closest('[data-pick]')?.dataset.pick
      if (id === 'more') {
        size += 20
        list()
      } else if (id) {
        modal.close()
        choose(find(id))
      }
    }
    list()
  }
  async function setLink(a, b, role) {
    if (!a || !b) throw new Error('请重新读取磁盘原文。')
    const event = await api('link', {
      a: a.id,
      b: b.id,
      aRev: a.rev,
      bRev: b.rev,
      role,
      undo: role === 'reset' ? s.undo?.id : undefined,
    })
    await refresh()
    modal.close()
    render()
    if (role === 'dismiss') {
      s.undo = { a, b, id: event.id }
      toast('已忽略这两句的关联，原话保留。', false, 'undo-link')
    } else {
      s.undo = null
      toast(role === 'reset' ? '已恢复原来的设置' : '对照关系已保存')
    }
  }
  function compare(a, b, role = 'related', reason = '') {
    pending = { a, b }
    dialog(
      '对照两句',
      `<div class="duo">
      <section><span class="tag">${stamp(a)}</span>${paragraph(a.text)}</section>
      <section><span class="tag now">${stamp(b)}</span>${paragraph(b.text)}</section></div>
      <p class="hint">${h(reason || '相似的词不代表观点一致。关系由你来定，随时可以撤回。')}</p>
      <label class="relation-picker">后一句与前一句的关系 ${roles(role, 'compare', '对照关系')}</label>
      <div class="actions">${button('remove-link', null, '忽略这对', 'flat')}${button('accept-link', 'check', '记下关系', 'primary')}</div>`
    )
  }
  function thread(id) {
    const root = find(id)
    if (!root) return
    const manual = s.recall.links(id).sort((x, y) => x.item.at.localeCompare(y.item.at))
    const possible = s.recall.matches(root, 3).filter((x) => x.item.kind === 'note')
    const card = ({ item, role, words, stale, reverse }) => `<section class="source-line">
      <div class="group"><small>${stamp(item)}</small>${role ? `<span class="badge">${role === 'judgment' ? '判断记录' : (reverse ? '本条对它 · ' : '') + h(labels[role])}</span>` : ''}
        ${stale ? '<span class="badge warn">原文有变化</span>' : ''}
        <span class="stretch"></span>${tool('locate', 'files', '查看磁盘原文', item.id)}</div>
      ${paragraph(item.text)}
      ${words ? `<small>仅据共同词「${h(words.join('、'))}」</small>` : ''}
      <div class="group end">${item.kind === 'judgment' ? button('judgment', 'book', '展开判断', 'quiet', item.id) : root.kind === 'judgment' ? button('goto', 'next', '看原文', 'quiet', item.id) : button('compare', 'link', role ? '修改关系' : '对照两句', 'quiet', id + ':' + item.id)}</div>
    </section>`
    dialog(
      '原话与对照',
      `<div class="source-focus"><span class="tag">${stamp(root)}</span>${paragraph(root.text)}</div>
      <div class="group thread-buttons">
        ${button('study', 'split', '换个条件', 'primary', id)}
        ${button('reply', 'plus', '接着记', 'light', id)}
        ${root.kind === 'note' ? button('choose-tip', 'link', '手选原话', 'quiet', id) : ''}
        ${button('locate', 'files', '磁盘原文', 'quiet', id)}
      </div>
      ${manual.length ? '<h3 class="day">已有对照</h3>' + manual.map(card).join('') : ''}
      ${possible.length ? '<h3 class="day">也许有关 · 尚未确认</h3>' + possible.map(card).join('') : ''}
      ${!possible.length && !manual.length ? '<p class="hint">还没有其他线索。下次可以直接补一条观察，也可以手选没有共同词的原话。</p>' : ''}`,
      'wide'
    )
  }
  function judgment(id, fresh = false) {
    const item = find(id)
    if (!item) return
    const linked = s.history.trail(id).filter((x) => x.id !== id)
    const later = followUps(s.recall, id)
    dialog(
      '判断 · ' + stamp(item),
      `<div class="judgment">
      ${fresh === true ? '<p class="saved-message">已存入判断册，原话保留在原处。</p>' : ''}
      <h2>${h(item.question)}</h2>
      ${item.before || item.condition ? `<div class="condition-pair">${item.before ? `<div><span class="tag">过去的前提</span>${paragraph(item.before)}</div>` : ''}${item.condition ? `<div><span class="tag now">这次的条件</span>${paragraph(item.condition)}</div>` : ''}</div>` : ''}
      ${item.prediction ? `<div class="saved-field"><span class="tag">展开前的预测</span>${paragraph(item.prediction)}</div>` : ''}
      <div class="saved-field answer"><span class="tag">目前的判断</span>${paragraph(item.answer)}</div>
      ${item.probe ? `<div class="saved-field"><span class="tag">只改变一个前提</span>${paragraph(item.probe)}</div>` : ''}
      ${item.next ? `<div class="saved-field"><span class="tag">下次怎么验证</span>${paragraph(item.next)}</div>` : ''}
      ${
        planOf(item) || later.length
          ? `<section class="follow-ups">
        <div class="between"><span class="tag">后来补的记录</span>${button('reply', 'plus', '记录结果', 'light', id)}</div>
        ${later.length ? later.map((x) => `<button class="result" data-action="goto" data-id="${x.item.id}"><small>${stamp(x.item)} · ${x.stale ? '原判断已改动' : labels[x.role]}</small>${closeText(x.item.text, 220)}</button>`).join('') : '<p class="hint">新观察会单独记在随记里，保留这次判断的原貌。</p>'}
      </section>`
          : ''
      }
      ${item.calculation ? '<details><summary>复算记录</summary>' + paragraph(item.calculation) + '</details>' : ''}
      <h3 class="day">引用时的原话</h3>
      ${item.sources
        .map((ref) => {
          const current = find(ref.id)
          const changed = !current || current.rev !== ref.rev
          const role = ref.role === 'origin' ? '起点' : ref.role === 'judgment' ? '旧判断' : labels[ref.role]
          return `<section class="source-line">
          <div class="group"><span class="badge">${role}</span>${changed ? '<span class="badge warn">' + (current ? '原文已变动' : '原文已移走') + '</span>' : ''}<span class="stretch"></span>${current ? button(current.kind === 'judgment' ? 'judgment' : 'thread', 'next', '看原话', 'quiet', ref.id) : ''}</div>
          ${paragraph(ref.text)}${changed && current ? `<details><summary>比较现在的原文</summary>${paragraph(current.text)}</details>` : ''}</section>`
        })
        .join('')}
      ${linked.length ? '<h3 class="day">同一起点的判断</h3>' + linked.map((x) => `<button class="result" data-action="judgment" data-id="${x.id}"><small>${stamp(x)}</small>${closeText(x.answer)}</button>`).join('') : ''}
      </div><footer class="actions sticky">${s.history.trail(id).length > 1 ? button('trail', 'history', '判断沿革', 'light', id) : ''}${button('locate', 'files', '磁盘原文', 'flat', id)}${button('study', 'split', '再换个条件', 'primary', id)}</footer>`,
      'wide'
    )
  }
  const actions = {
    thread,
    judgment,
    'choose-tip': (id) =>
      picker(
        id,
        (other) => compare(find(id), other),
        s.entries.filter((x) => x.kind === 'judgment').map((x) => x.id)
      ),
    'compare-tip': () =>
      compare(
        s.tip.item,
        s.tip.latest,
        'related',
        s.tip.via
          ? `中间线索来自 ${stamp(s.tip.via)} 的记录「${s.tip.via.text.slice(0, 150)}」。当时你把它与旧问题放在一起。`
          : `两句都提到「${s.tip.words.join('、')}」。这只是字面线索，关系由你判断。`
      ),
    compare: (key) => {
      const [id, other] = key.split(':')
      const edge = s.recall.links(id).find((x) => x.item.id === other)
      compare(find(edge?.reverse ? other : id), find(edge?.reverse ? id : other), edge?.role)
    },
    dismiss: () => setLink(s.tip.item, s.tip.latest, 'dismiss'),
    'undo-link': () => setLink(s.undo.a, s.undo.b, 'reset'),
    'accept-link': () => setLink(pending.a, pending.b, $('[data-role=compare]').value),
    'remove-link': () => setLink(pending.a, pending.b, 'dismiss'),
    goto: (id) => go(id),
  }
  return { picker, actions }
}
