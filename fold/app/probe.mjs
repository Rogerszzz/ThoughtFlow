import { clauses, singleChange } from './experiment.mjs'
import { escape as h } from './ink.mjs'
import { button } from './ui.mjs'

// 不解释句意。只让作者亲自选两边的片段，决定哪些条件保持不变。
export function mountProbe(root,draft) {
  const old=clauses(draft.before)
  const fresh=clauses(draft.condition)
  if(!old.length || !fresh.length || (old.length<2&&fresh.length<2) || draft.before.length>1000 || draft.condition.length>1000) {
    root.replaceChildren()
    return
  }
  const choices=(which,options,index)=>options.map((text,i)=>`<button type="button" data-pick-${which}="${i}" aria-pressed="${index===i}">${h(text)}</button>`).join('')
  let a=0,b=0
  function paint(open) {
    root.innerHTML=`<details class="probe" ${open?'open':''}>
      <summary>如果一次只改一个前提？</summary>
      <p class="hint">各选一句做替换。其余旧条件先保持不变。</p>
      <div class="chips"><small>原来</small>${choices('old',old,a)}</div>
      <div class="chips"><small>换成</small>${choices('new',fresh,b)}</div>
      <p class="trial-text">${h(singleChange(draft.before,draft.condition,a,b))}</p>
      ${button('take-probe','plus','留作验证问题','light')}
    </details>
    <label class="field saved-probe" ${draft.probe?'':'hidden'}><span>只改一个前提 · 我的验证问题</span>
      <textarea aria-label="我的验证问题" rows="3" maxlength="6000">${h(draft.probe||'')}</textarea>
    </label>`
    for(const el of root.querySelectorAll('[data-pick-old]')) el.onclick=()=>{a=Number(el.dataset.pickOld);paint(true)}
    for(const el of root.querySelectorAll('[data-pick-new]')) el.onclick=()=>{b=Number(el.dataset.pickNew);paint(true)}
    root.querySelector('textarea').oninput=e=>{draft.probe=e.target.value}
    root.querySelector('[data-action=take-probe]').onclick=()=>{
      draft.probe=singleChange(draft.before,draft.condition,a,b)
      paint(false)
      root.querySelector('textarea').focus()
    }
  }
  paint(false)
}
