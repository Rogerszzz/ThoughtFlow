import { escape as h, paragraph } from './ink.mjs'
import { icon } from './icons.mjs'
import { button, tool, roles, stamp, textField } from './ui.mjs'
import { questionOf } from './recall.mjs'
import { fromEvidence, createBench } from './workbench.mjs'
import { mountProbe } from './probe.mjs'
import { planOf } from './lineage.mjs'

export function studySession({ s, shell, modal, api, dialog, refresh, render, picker, showJudgment, toast }) {
  let draft,
    bench,
    shown,
    saving = false
  function begin(id, condition = '', guided = false) {
    const root = s.recall.byId.get(id)
    if (!root) throw new Error('请刷新后再试，原话已不在当前库。')
    modal.close()
    document.querySelector('#toast').className = ''
    const question = questionOf(root)
    draft = {
      id: crypto.randomUUID(),
      root,
      question,
      condition,
      initial: condition,
      prediction: '',
      answer: '',
      next: '',
      before: '',
      choices: new Map(),
      open: false,
      scroll: window.scrollY,
      skipped: false,
      originText: question,
      guided,
      givens: s.recall
        .links(id)
        .filter((x) => x.role === 'given' && !x.stale && !x.reverse)
        .map((x) => x.item),
    }
    bench = shown = null
    s.studying = true
    predict()
  }
  function heading(stage) {
    const current = stage === 1 ? '先判断' : stage === 2 ? '再对照' : '留成一页'
    return `<header class="study-header">
      ${button('leave', 'back', '返回', 'flat')}
      <div class="steps" aria-label="${current}">${['先判断', '再对照', '留成一页'].map((key, i) => `<span class="${stage > i + 1 ? 'done' : stage === i + 1 ? 'current' : ''}"><b>${stage > i + 1 ? icon('check', 14) : '0' + (i + 1)}</b>${key}</span>`).join('')}</div>
      <span class="scope">${icon(s.demo ? 'play' : 'disk', 16)} ${s.demo ? '虚构演示库' : '本机资料库'}</span>
    </header>`
  }
  function bindFields(root) {
    for (const input of root.querySelectorAll('[data-field]')) {
      input.oninput = () => {
        draft[input.dataset.field] = input.value
      }
    }
  }
  function paint(content) {
    shell.className = 'studying'
    shell.innerHTML = content
    window.scrollTo({ top: 0 })
    bindFields(shell)
  }
  function predict() {
    const q = draft.question
    paint(`${heading(1)}<div class="prediction">
      <section class="prediction-paper">
        <span class="eyebrow">${icon('split', 17)} 换个条件</span>
        ${q ? `<h1>${h(q)}</h1>${button('rename-question', 'edit', '改写题面', 'quiet')}` : ''}
        <label class="field" id="qfield" ${q ? 'hidden' : ''}><span>想重新判断什么？</span><input data-field="question" aria-label="问题" maxlength="300" value="${h(q)}" placeholder="只写问题，把旧答案留到下一步"></label>
        ${!q ? '<p class="hint">这条随记没有独立的问句。给自己出一道题，原话仍会保留。</p>' : ''}
        ${
          draft.givens.length
            ? `<details class="known" ${draft.guided ? 'open' : ''}><summary>只看题面 · ${draft.givens.length} 条已知信息</summary>
          ${draft.givens.map((x) => `<small>${stamp(x)} · 原话</small>${paragraph(x.text)}`).join('')}</details>`
            : ''
        }
        ${textField('condition', '这次的条件', '哪一个前提和以前不同？也可以沿用原条件。', draft.condition)}
        <div class="guess">
          ${textField('prediction', '我的预测', '先写一句你现在的判断。还不确定也可以。', draft.prediction, 3, 6000)}
          ${button('unsure', null, '还说不准', 'quiet')}
        </div>
        <div class="actions">${button('skip', null, '跳过预测', 'flat')}${button('reveal', 'book', '展开依据', 'primary')}</div>
      </section>
      <aside class="folded"><div class="folded-top"><img src="/mark.svg" width="35" height="35" alt=""><span>折页</span></div>
        <div><p>旧的依据<br>先折在背面。</p><small>${stamp(draft.root).slice(0, 10)} · 起点</small></div>
        <img class="mountains" src="/hills.svg" alt="">
      </aside>
    </div>`)
    shell
      .querySelector(
        q ? (draft.condition ? '[data-field=prediction]' : '[data-field=condition]') : '[data-field=question]'
      )
      .focus({ preventScroll: true })
  }
  function add(item, role = 'related', accepted = true, reason = '') {
    if (item.id !== draft.root.id && !draft.choices.has(item.id))
      draft.choices.set(item.id, { item, role, accepted, reason })
  }
  function reveal(skip = false) {
    if (!draft.question.trim()) return shell.querySelector('[data-field=question]').focus()
    if (!skip && !draft.prediction.trim()) {
      shell.querySelector('[data-field=prediction]').focus()
      toast('先写一句预测，或点「还说不准」。')
      return
    }
    if (skip && draft.prediction.trim()) {
      dialog(
        '跳过这次预测？',
        `<p>这段预测不会保存到判断中。你也可以直接带着它展开依据。</p><div class="actions">${button('force-skip', null, '仍然跳过', 'flat')}${button('keep-guess', 'book', '保留并展开', 'primary')}</div>`
      )
      return
    }
    draft.skipped = skip
    draft.open = true
    const root = draft.root
    if (draft.trigger) add(draft.trigger, 'related', true, '从这条新记录开始对照')
    const linked = s.recall.links(root.id).sort((a, b) => a.item.at.localeCompare(b.item.at))
    for (const x of linked) {
      const accepted = !x.stale && !x.reverse && x.role !== 'open' && draft.choices.size < 8
      const note = x.stale
        ? '关联后原文有变化，请核对再引用'
        : x.role === 'open'
          ? '待核实的说法 · 默认不引用'
          : ''
      add(x.item, x.reverse || x.stale ? 'related' : x.role, accepted, note)
    }
    // 旧判断的来源可以再次核对。旧版内容仍留在旧判断的快照里。
    if (root.kind === 'judgment') {
      for (const source of root.sources) {
        const item = s.recall.byId.get(source.id)
        if (item) add(item, 'related', false, source.rev === item.rev ? '曾被引用' : '原文已变动')
      }
      const first = s.history.origin(root.id)
      if (first)
        for (const x of s.recall.links(first.id)) {
          if (!x.reverse && x.item.kind === 'note')
            add(
              x.item,
              x.stale ? 'related' : x.role,
              false,
              x.stale ? '与起点关联后已修改' : x.item.at > root.at ? '上次判断后补充的原话' : '起点的其他线索'
            )
        }
    }
    for (const match of s.recall.matches(root, 3))
      add(match.item, 'related', false, '仅据共同词：' + match.words.join('、'))
    if (linked.length === 0 && draft.condition.trim()) {
      for (const match of s.recall.matches({ id: root.id, text: draft.condition }, 2))
        add(match.item, 'related', false, '与新条件都提到：' + match.words.join('、'))
    }
    const selected = selectedItems()
    const suggested = fromEvidence(selected)
    draft.sheetItem = selected.find((x) => x.id === suggested.id)
    bench = createBench(suggested.source, draft.condition)
    if (root.kind === 'judgment') {
      draft.before = root.condition || ''
      draft.from = root
    }
    const old = [...draft.choices.values()].find((x) => x.role === 'context' && x.accepted)
    if (old && !draft.before && old.item.text.length <= 500) {
      draft.before = old.item.text
      draft.from = old.item
    }
    unfold()
  }
  function selectedItems() {
    return [draft.root, ...[...draft.choices.values()].filter((x) => x.accepted).map((x) => x.item)]
  }
  function sourceCard(item, choice) {
    const isRoot = item.id === draft.root.id
    const accepted = isRoot || choice.accepted
    const hasCalc = fromEvidence([item]).source
    return `<section class="evidence ${accepted ? 'cited' : ''}" data-evidence="${item.id}">
      <header class="group"><small>${stamp(item)}</small>
        ${
          isRoot
            ? '<span class="badge">起点</span>'
            : `<span class="stretch"></span>${item.kind === 'judgment' ? '<span class="badge">旧判断</span>' : roles(choice.role, item.id, '这条依据的关系')}
          <label class="cite"><input type="checkbox" data-cite="${item.id}" ${accepted ? 'checked' : ''}> 引用</label>`
        }
      </header>
      ${choice?.reason ? `<p class="hint">${h(choice.reason)}</p>` : ''}
      ${paragraph(item.text)}
      ${isRoot && planOf(item) ? `<div class="prior-plan"><span class="tag">上次想验证</span>${paragraph(planOf(item))}</div>` : ''}
      <div class="evidence-tools">${button('use-before', 'quote', '取作旧前提', 'quiet', item.id)}
        ${hasCalc ? button('use-sheet', 'scale', '代入复算', 'quiet', item.id) : ''}
        ${tool('locate', 'files', '查看磁盘原文', item.id)}
      </div>
    </section>`
  }
  function drawSources() {
    const el = shell.querySelector('#evidence')
    el.innerHTML =
      sourceCard(draft.root) + [...draft.choices.values()].map((x) => sourceCard(x.item, x)).join('')
    for (const x of el.querySelectorAll('[data-cite]'))
      x.onchange = () => {
        const choice = draft.choices.get(x.dataset.cite)
        choice.accepted = x.checked
        x.closest('section').classList.toggle('cited', x.checked)
        updateCount()
      }
    for (const x of el.querySelectorAll('[data-role]'))
      x.onchange = () => {
        const choice = draft.choices.get(x.dataset.role)
        choice.role = x.value
        choice.accepted = true
        x.closest('section').classList.add('cited')
        x.closest('section').querySelector('[data-cite]').checked = true
        updateCount()
      }
    updateCount()
  }
  function updateCount() {
    shell.querySelector('#cite-count').textContent = `将引用 ${selectedItems().length} 条原话`
    labelBefore()
  }
  function labelBefore() {
    const from = draft.from
    const exact =
      draft.before && from && (from.kind === 'judgment' ? from.condition : from.text)?.includes(draft.before)
    const current = from && selectedItems().find((x) => x.id === from.id)
    shell.querySelector('#before-source').textContent = exact
      ? current?.rev === from.rev
        ? '摘自 ' + stamp(from).slice(5, 10)
        : '先前摘录 · 请核对'
      : draft.before
        ? '我的表述'
        : ''
  }
  function updateBefore() {
    labelBefore()
    mountProbe(shell.querySelector('#probe'), draft)
  }
  function unfold() {
    const { question, condition, prediction, skipped, before, answer, next } = draft
    paint(`${heading(2)}<div class="unfold">
      <h1>${h(question)}</h1>
      <div class="reflection">
        <div class="left-page">
          <div class="between"><h2>原话与线索</h2>${button('add-evidence', 'plus', '手选原话', 'light')}</div>
          <p class="hint">只引用你选中的内容。选中原文的一段，也可以把它取作旧前提。</p>
          <div id="evidence"></div>
        </div>
        <div class="right-page">
          <div class="pair-editor">
            <label><span class="tag">过去的前提</span><small id="before-source"></small><textarea data-field="before" aria-label="过去的前提" maxlength="4000" placeholder="取一句依据，或写下当时默认的条件">${h(before)}</textarea></label>
            ${icon('next')}
            <div><span class="tag now">这次的条件</span>${paragraph(condition || '沿用原条件')}</div>
          </div>
          <div class="between prediction-label"><span class="tag">${skipped ? '已跳过预测' : '展开前的预测'}</span>${button('jump-answer', 'edit', '写下判断', 'quiet')}</div>
          ${skipped ? '' : `<div class="guess-copy">${paragraph(prediction)}</div>`}
          <div id="bench" class="bench"></div>
          <div id="probe"></div>
          <div class="conclusion">
            ${textField('answer', '现在，怎么判断？', '哪里仍然成立，哪里需要修正？', answer, 3, 20000)}
            ${textField('next', '下一步怎么验证（可选）', '可以是一条实验计划，或一个值得追问的问题。', next, 2, 6000)}
            <div class="actions"><small id="cite-count"></small><span class="stretch"></span>${button('review', 'eye', '预览判断', 'primary')}</div>
          </div>
        </div>
      </div>
    </div>`)
    bench.mount(shell.querySelector('#bench'))
    updateBefore()
    shell.querySelector('[data-field=before]').addEventListener('input', updateBefore)
    drawSources()
  }
  function payload() {
    const { id, question, condition, before, prediction, skipped, answer, next } = draft
    const sources = selectedItems().map((x) => ({
      id: x.id,
      rev: x.rev,
      role: draft.choices.get(x.id)?.role || 'origin',
    }))
    return {
      id,
      question,
      condition,
      before,
      prediction: skipped ? '' : prediction,
      answer,
      next,
      probe: draft.probe || '',
      sources,
      calculation: bench.snapshot(),
    }
  }
  function conflict(error) {
    if (!error.changed) throw error
    const old = selectedItems().find((x) => x.id === error.changed)
    const current = error.current
    const isRoot = draft.root.id === error.changed
    draft.conflict = { old, current, isRoot }
    dialog(
      '原文已变化',
      `<div class="warning">没有写入判断。你的草稿和磁盘里的内容都还在。</div>
      <div class="duo"><section><span class="tag">刚才引用的内容</span>${paragraph(old.text)}</section>
      <section><span class="tag now">当前磁盘原文</span>${current ? paragraph(current.text) : '<p>原文已移走，或编号不再唯一。</p>'}</section></div>
      <div class="actions">${button('return-edit', null, '回草稿', 'flat')}${current ? button('update-source', 'retry', '用新版重新对照', 'primary') : isRoot ? button('copy-draft', 'copy', '复制草稿', 'light') : button('drop-source', null, '去掉这条引用', 'light')}</div>`
    )
  }
  async function preview() {
    if (!draft.answer.trim()) {
      shell.querySelector('[data-field=answer]').focus()
      return toast('请先写下一句现在的判断。')
    }
    const data = payload()
    // 源算式已换版或被取消引用时，不能让旧参数悄悄跟随新快照归档。
    const source = draft.sheetItem
    if (data.calculation && source && bench.source === fromEvidence([source]).source) {
      const current = selectedItems().find((x) => x.id === source.id)
      const fresh = current ? fromEvidence([current]).source : ''
      if (fresh !== bench.source) {
        draft.newSheet = current
        return dialog(
          '复算依据已变化',
          `<p class="warning">${current ? '原话里的算式已经改变。' : '这条算式的来源已取消引用。'}判断仍是草稿，请选择要用的版本。</p>
          <div class="duo"><section><span class="tag">草稿算式 · 已采用</span>${paragraph(data.calculation)}</section>
            <section><span class="tag now">${current ? '新版原话' : '本次引用'}</span>${fresh ? '<pre>' + h(fresh) + '</pre>' : '<p>没有这段算式。</p>'}</section></div>
          <div class="actions">${button('close', null, '回草稿', 'flat')}${button('detach-sheet', null, '保留为独立算式', 'light')}
            ${fresh ? button('use-new-sheet', 'retry', '用新版重新复算', 'primary') : button('discard-sheet', null, '移除复算', 'primary')}</div>`,
          'wide'
        )
      }
    }
    if (
      data.calculation &&
      (draft.detachedSheet || !source || bench.source !== fromEvidence([source]).source)
    ) {
      data.calculation = '本页单独采用的算式，按下列参数复算。\n\n' + data.calculation
    }
    let result
    try {
      result = await api('preview', data)
    } catch (e) {
      return conflict(e)
    }
    shown = { ...data, at: result.at, revision: result.revision }
    const section = (label, text) =>
      text
        ? `<section class="saved-field"><span class="tag">${h(label)}</span>${paragraph(text)}</section>`
        : ''
    dialog(
      '留成一页',
      `<div class="preview-document">
      <p class="hint">新建一篇判断笔记，引用 ${data.sources.length} 条原话。原文件不会改动。</p>
      <h2>${h(data.question)}</h2>
      ${data.question !== questionOf(draft.root) ? '<p class="hint">保留做预测时的题面。引用快照中会另附当前原话。</p>' : ''}
      ${section('过去的前提', data.before)}${section('这次的条件', data.condition)}${section('展开前的预测', data.prediction)}
      ${section('目前的判断', data.answer)}${section('只改变一个前提', data.probe)}${section('下次怎么验证', data.next)}
      ${!data.calculation && bench.source ? '<p class="hint">未采用试算值，这次不会写入复算结果。</p>' : ''}
      ${bench.trial ? '<p class="hint">只写入已采用的参数，临时试算不写入。</p>' : ''}
      ${section('复算', data.calculation)}
      <details><summary>将引用的原话 · ${data.sources.length}</summary>${selectedItems()
        .map((x) => paragraph(x.text))
        .join('')}</details>
      <details><summary>查看完整 Markdown</summary><pre>${h(result.markdown)}</pre></details>
      </div><div class="actions sticky">${button('close', 'edit', '继续改', 'flat')}${button('confirm', 'check', '存入判断册', 'primary')}</div>`,
      'wide'
    )
  }
  function useSheet(item) {
    const source = item ? fromEvidence([item]).source : ''
    draft.sheetItem = item
    draft.detachedSheet = false
    bench = createBench(source, draft.condition)
    bench.mount(shell.querySelector('#bench'))
    if (item && draft.choices.has(item.id)) draft.choices.get(item.id).accepted = true
    drawSources()
    shell.querySelector('#bench').scrollIntoView({ block: 'center' })
  }
  async function confirm() {
    if (saving || !shown) return
    saving = true
    try {
      const item = await api('save', shown)
      await refresh()
      modal.close()
      leave(true)
      s.page = 'book'
      s.max = 30
      s.offset = 0
      s.filter = ''
      render()
      showJudgment(item.id, true)
    } catch (e) {
      conflict(e)
    } finally {
      saving = false
    }
  }
  function leave(force = false) {
    if (
      !force &&
      (draft.open ||
        draft.question !== draft.originText ||
        draft.prediction ||
        draft.condition !== draft.initial)
    ) {
      dialog(
        '先离开这次对照？',
        `<p>原话都在。尚未存入判断册的预测和草稿将放弃。</p><div class="actions">${button('discard', null, '放弃本次', 'flat')}${button('close', null, '继续思考', 'primary')}</div>`
      )
      return
    }
    const scroll = draft.scroll
    s.studying = false
    shell.className = ''
    modal.close()
    draft = bench = shown = null
    render()
    window.scrollTo({ top: scroll })
  }
  const actions = {
    study: (id) => begin(id),
    'study-tip': () => {
      const { item, latest } = s.tip
      begin(item.id, latest.text.length <= 4000 ? latest.text : '')
      draft.trigger = latest
    },
    try: (id) => begin(id, s.scenarios[s.scenario].change, true),
    leave: () => leave(),
    discard: () => leave(true),
    'rename-question': (_, el) => {
      el.hidden = true
      shell.querySelector('.prediction-paper h1').hidden = true
      shell.querySelector('#qfield').hidden = false
      shell.querySelector('[data-field=question]').focus()
    },
    unsure: () => {
      const input = shell.querySelector('[data-field=prediction]')
      if (!input.value.trim()) input.value = draft.prediction = '还说不准'
      input.focus()
    },
    reveal: () => reveal(),
    skip: () => reveal(true),
    'jump-answer': () => {
      const answer = shell.querySelector('[data-field=answer]')
      answer.focus({ preventScroll: true })
      answer.scrollIntoView({ block: 'center', behavior: 'auto' })
    },
    'force-skip': () => {
      modal.close()
      draft.prediction = ''
      reveal(true)
    },
    'keep-guess': () => {
      modal.close()
      reveal()
    },
    'add-evidence': () =>
      picker(
        draft.root.id,
        (item) => {
          add(item)
          drawSources()
          shell.querySelector(`[data-evidence="${item.id}"]`)?.scrollIntoView({ block: 'center' })
        },
        [...draft.choices.keys()]
      ),
    'use-before': (id, el) => {
      const selection = window.getSelection()
      const source = el.closest('section').querySelector('.ink')
      const selected =
        source.contains(selection.anchorNode) && source.contains(selection.focusNode)
          ? selection.toString().trim()
          : ''
      const item = draft.choices.get(id)?.item || draft.root
      const area = shell.querySelector('[data-field=before]')
      const value = selected || item.text
      if (value.length > 4000) return toast('这段太长，请先选中作为前提的一句。')
      area.value = draft.before = value
      draft.from = item
      updateBefore()
      if (draft.choices.has(id)) draft.choices.get(id).accepted = true
      drawSources()
      area.focus()
    },
    'use-sheet': (id) => useSheet(draft.choices.get(id)?.item || draft.root),
    'use-new-sheet': () => {
      modal.close()
      useSheet(draft.newSheet)
    },
    'discard-sheet': () => {
      modal.close()
      useSheet(null)
    },
    'detach-sheet': () => {
      modal.close()
      draft.detachedSheet = true
      draft.sheetItem = null
      return preview()
    },
    review: preview,
    confirm,
    'return-edit': () => modal.close(),
    'update-source': () => {
      const { current, isRoot } = draft.conflict
      if (isRoot) draft.root = current
      else draft.choices.get(current.id).item = current
      shown = null
      modal.close()
      drawSources()
      updateBefore()
      toast('已更新引用。请核对前提和算式，再重新预览。')
    },
    'drop-source': () => {
      draft.choices.delete(draft.conflict.old.id)
      shown = null
      modal.close()
      drawSources()
      updateBefore()
    },
    'copy-draft': async () => {
      await navigator.clipboard.writeText(
        [draft.question, draft.condition, draft.prediction, draft.answer, draft.next]
          .filter(Boolean)
          .join('\n\n')
      )
      toast('草稿已复制')
    },
  }
  return {
    actions,
    dirty: () =>
      Boolean(
        draft &&
          (draft.open ||
            draft.prediction ||
            draft.condition !== draft.initial ||
            draft.question !== draft.originText)
      ),
  }
}
