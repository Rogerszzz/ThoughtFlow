import { sheet, extractSheet } from './calc.mjs'
import { escape as h } from './ink.mjs'
import { button, tool } from './ui.mjs'
import { icon } from './icons.mjs'

export function fromEvidence(items) {
  for (const item of items) {
    const code=extractSheet(item.calculation||item.text)
    if(code) return { source:code, id:item.id }
  }
  return {source:'',id:''}
}
const fmt=n=>Number(n.toPrecision(10)).toString()
function numericHints(text) {
  return [...new Set((text.normalize('NFKC').match(/-?(?:\d+\.?\d*|\.\d+)/g)||[]).map(Number).filter(Number.isFinite))].slice(0,4)
}
export function createBench(source,condition) {
  const hints=numericHints(condition)
  const values=Object.create(null)
  let code=source
  let element,base,active
  function calculate() {
    base=sheet(code)
    active=sheet(code,values)
  }
  function output() {
    const rows=active.outputs
    const max=Math.max(...rows.map(x=>Math.abs(x.value)),...base.outputs.map(x=>Math.abs(x.value)),1e-9)
    const allEqual=rows.length>1&&rows.every(x=>x.value===rows[0].value)
    return `<div class="calc-result">
      ${rows.map((x,i)=>{
        const prior=base.outputs[i].value
        const width=v=>Math.abs(v)/max*100
        return `<div class="calc-row">
          <strong>${h(x.name)}</strong><div class="bar" aria-hidden="true"><i style="width:${width(prior)}%"></i><b style="width:${width(x.value)}%"></b></div>
          <span>${prior===x.value?'':`<s>${fmt(prior)}</s> → `}<output data-output="${h(x.name)}" title="${x.value}">${fmt(x.value)}</output></span>
        </div>`
      }).join('')}
      ${allEqual?'<span class="equal">当前各项数值相同</span>':''}
      <p class="hint">${rows.length?'条长按绝对值，浅色为原值。请使用一致的单位。':'写一行含变量或运算的表达式，就能看到结果。'}</p>
    </div>`
  }
  function fields() {
    return base.inputs.map((x,i)=>{
      const v=Object.hasOwn(values,x.name)?values[x.name]:x.value
      const scale=Math.max(Math.abs(v),Math.abs(x.value),...hints.map(Math.abs),1)
      const step=scale>=20?1:scale>=2?.1:.01
      const high=Math.max(1,Math.ceil(scale*1.4))
      const low=x.value<0||v<0?-high:0
      return `<section class="parameter" data-param="${i}">
        <div class="group"><strong>${h(x.name)}</strong><span class="stretch"></span><input aria-label="${h(x.name)}的数值" class="param-value" type="number" step="any" value="${v}"></div>
        <input aria-label="调节${h(x.name)}" type="range" min="${low}" max="${high}" step="${step}" value="${v}">
        ${hints.length?`<div class="number-hints"><span>条件中的数字</span>${hints.map(n=>`<button type="button" data-set="${n}">代入 ${n}</button>`).join('')}</div>`:''}
      </section>`
    }).join('')
  }
  function update(element, value, redraw=false) {
    const name=base.inputs[Number(element.dataset.param)].name
    const error=element.closest('.bench').querySelector('.calc-error')
    if(value===''||!Number.isFinite(Number(value))) {
      error.textContent='请填入有限的数值。'
      return
    }
    values[name]=Number(value)
    try {
      active=sheet(code,values)
      error.textContent=''
      if(redraw) display()
      else {
        const range=element.querySelector('[type=range]')
        if(values[name]>Number(range.max)) range.max=value
        if(values[name]<Number(range.min)) range.min=value
        range.value=value
        const input=element.querySelector('.param-value')
        if(document.activeElement!==input) input.value=value
        element.closest('.bench').querySelector('.calc-output').innerHTML=output()
      }
    } catch(e) {
      error.textContent=e.message
      element.closest('.bench').querySelector('.calc-output').innerHTML=''
    }
  }
  function display() {
    let error=''
    try { calculate() } catch(e) {error=e.message}
    element.innerHTML=`<div class="bench-head"><h3>${icon('scale')} 复算</h3>
      ${button('bench-reset','retry','恢复原值','quiet')}${tool('bench-edit','code','修改算式')}</div>
      <div class="calc-code"><pre>${h(code)}</pre></div>
      ${error?'':fields()}
      <div class="calc-error" role="alert">${h(error)}</div>
      <div class="calc-output" aria-live="polite">${error?'':output()}</div>`
    element.querySelector('[data-action=bench-edit]').onclick=editor
    element.querySelector('[data-action=bench-reset]').onclick=()=>{
      for(const k of Object.keys(values)) delete values[k]
      display()
    }
    for(const row of element.querySelectorAll('.parameter')) {
      row.oninput=e=>update(row,e.target.value)
      row.onclick=e=>{
        const set=e.target.closest('[data-set]')
        if(set) update(row,set.dataset.set,true)
      }
    }
  }
  function editor() {
    element.innerHTML=`<div class="bench-head"><h3>${icon('code')} 写下算式</h3></div>
      <p class="hint">一行一个等式，数字可调。支持 + − × ÷ ^ 和 max、min、sqrt、abs。只在本机计算。</p>
      <textarea aria-label="复算表达式" id="calc-source" spellcheck="false" placeholder="长度 = 8&#10;宽度 = 5&#10;面积 = 长度 * 宽度" rows="5">${h(code)}</textarea>
      <div class="calc-error" role="alert"></div><div class="actions">${button('bench-cancel',null,'取消','flat')}${button('bench-apply','scale','复算','primary')}</div>`
    const area=element.querySelector('#calc-source')
    area.focus()
    element.querySelector('[data-action=bench-cancel]').onclick=()=>code?display():empty()
    element.querySelector('[data-action=bench-apply]').onclick=()=>{
      try {
        const newCode=area.value.trim()
        sheet(newCode)
        code=newCode
        for(const k of Object.keys(values)) delete values[k]
        display()
      } catch(e) {element.querySelector('.calc-error').textContent=e.message}
    }
  }
  function empty() {
    element.innerHTML=button('bench-start','scale','用算式复算','quiet')
    element.querySelector('button').onclick=editor
  }
  return {
    mount(target) {element=target;code?display():empty()},
    snapshot(){
      if(element?.querySelector('#calc-source')) throw new Error('请先完成复算，或取消编辑算式。')
      if(!code) return ''
      if(element?.querySelector('.calc-error')?.textContent) throw new Error('复算有误，请更正数值或恢复原值。')
      calculate()
      const lines=active.outputs.map((x,i)=>`- ${x.name}：${base.outputs[i].value===x.value?'':fmt(base.outputs[i].value)+' → '}${fmt(x.value)}`)
      return ['```calc',active.source,'```','',...lines].join('\n')
    },
    get source(){return code}
  }
}
