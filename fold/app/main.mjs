import { escape as h, paragraph } from './ink.mjs'
import { icon } from './icons.mjs'

const $ = (selector, root = document) => root.querySelector(selector)
const shell = $('#shell'), modal = $('#modal')
const demo = location.pathname.startsWith('/demo')
const scope = demo ? 'demo' : 'personal'
const state = { entries:[], page:'journal', draft:'', pending:null, sending:false, query:'', max:30, preview:false }
const find = id => state.entries.find(x=>x.id===id)
const date = (at) => {
  const value = new Date(at)
  return `${value.getMonth()+1} 月 ${value.getDate()} 日　星期${'日一二三四五六'[value.getDay()]}`
}
let toastTimer
function toast(message, error=false) {
  const el = $('#toast')
  clearTimeout(toastTimer)
  el.className = error ? 'error show' : 'show'
  el.textContent = message
  toastTimer = setTimeout(() => el.className='', error?6500:2600)
}
async function api(action, data) {
  let response
  try {
    response=await fetch(`/api/${scope}/${action}`,data ? {
      method:'POST',headers:{'Content-Type':'application/json','X-Fold':'1'},
      body:JSON.stringify({...data,library:state.library})
    }:{cache:'no-store'})
  } catch {
    throw new Error('连接中断。请保持本页打开，检查终端后重试。')
  }
  const result=await response.json()
  if(!response.ok) throw Object.assign(new Error(result.error), result)
  return result
}
function button(action, name, label, cls='flat', id='') {
  return `<button type="button" data-action="${action}" data-id="${h(id)}" class="${cls}">${name?icon(name):''}${h(label)}</button>`
}
function tool(action, name, label, id='') {
  return `<button type="button" class="tool" data-action="${action}" data-id="${h(id)}" title="${h(label)}" aria-label="${h(label)}">${icon(name)}</button>`
}
function dialog(title, content, cls='') {
  modal.className=cls
  modal.innerHTML=`<div class="dialog-title"><h2>${h(title)}</h2>${tool('close','close','关闭')}</div>${content}`
  if (!modal.open) modal.showModal()
}
function locate(item) {
  const path=state.root+(item? (state.root.includes('\\')?'\\'+item.file.replaceAll('/','\\'):'/'+item.file) : '')
  dialog(item?'磁盘原文':'本机资料库',`
    <p>${item?'请用 VS Code 打开以下文件。':'所有文字都保存在这台电脑上。备份时，请复制整个资料库目录。'}</p>
    <code class="filepath">${h(path)}</code>
    <div class="actions">${button('copy-path','copy','复制路径','light',item?.id||'')}${button('refresh','retry','重新读取')}</div>
    <p class="hint">随记按日期合并为 UTF-8 Markdown。请保留每条上方的时间和编号，在下方直接编辑正文。</p>`)
}
function navigation() {
  return `<aside id="rail">
    <div class="logo"><img src="/mark.svg" alt="" width="37" height="37"><strong>折页</strong></div>
    <nav aria-label="主导航">
      <button type="button" data-action="search" class="search">${icon('search')} 搜索 <kbd>Ctrl K</kbd></button>
      ${button('journal','write','随手记','nav active')}
    </nav>
    <div class="rail-end">${button('locate','disk',demo?'虚构演示库':'本机资料库','nav')}</div>
  </aside>`
}
function composer() {
  return `<form id="compose">
    <textarea id="entry" aria-label="随手记" rows="3" placeholder="此刻，你在想什么？" maxlength="40000" spellcheck="false">${h(state.draft)}</textarea>
    <div id="preview" hidden></div>
    <div class="composer-bar">
      ${tool('formula','formula','插入公式')+tool('code','code','插入代码块')+tool('link','link','引用本地资料')+tool('preview','eye','预览 Markdown')}
      <span class="stretch"></span><kbd>Ctrl ↵</kbd><button class="primary" id="submit" ${state.draft.trim()?'':'disabled'}>记下 ${icon('save',16)}</button>
    </div>
  </form>`
}
function homeAside() {
  return `<aside id="side"><section class="cover">
    <img src="/hills.svg" alt="" width="420" height="194">
    <div class="cover-inner">
      <span class="eyebrow">${icon('history',17)} 再想一次</span>
      <h2>换个条件，<br>答案会变吗？</h2>
      <p>先写下你的判断，再翻开过去的依据。</p>
    </div>
  </section></aside>`
}
function row(item) {
  return `<article class="row" id="n-${item.id}">
    <header><time>${item.at.slice(11,16)}</time>${tool('locate','files','查看磁盘原文',item.id)}</header>
    ${paragraph(item.text)}
  </article>`
}
function timeline() {
  const entries=state.entries
  if(!entries.length) return `<section class="first">
    <div class="mini-line"></div>
    <h3>从一句话开始</h3>
    <p>一个疑问、一条观察，或一句暂时没想明白的话。<br>不需要标题，记下后就可以离开。</p>
  </section>`
  let day=''
  return entries.slice(0,state.max).map(x=>{
    const key=x.at.slice(0,10)
    const title=key===day?'':`<h3 class="day">${key===state.now.slice(0,10)?'今天':key.replaceAll('-',' / ')}</h3>`
    day=key
    return title+row(x)
  }).join('')+(entries.length>state.max?button('more','down','更早的记录','light load'):'')
}
function render(focus=false) {
  shell.innerHTML=`${navigation()}<main>
    <div class="top"><h1>随手记</h1><div class="date">${date(state.now)}</div></div>
    ${state.warnings.map(w=>`<p class="warning">${h(w)}</p>`).join('')}
    <div class="grid"><section id="paper">${composer()}<div id="list">${timeline()}</div></section>${homeAside()}</div>
  </main>`
  if(focus) $('#entry')?.focus({preventScroll:true})
}
async function reload(force=false) {
  const data=await api('index'+(force?'?refresh=1':''))
  if(state.library && data.library!==state.library) throw new Error('资料库已切换。请先复制草稿，再刷新本页。')
  Object.assign(state, data)
}
function inputChanged() {
  const el=$('#entry')
  state.draft=el.value
  el.style.height='auto'
  el.style.height=Math.min(360,Math.max(102,el.scrollHeight+1))+'px'
  $('#submit').disabled=state.sending || !state.draft.trim()
}
async function record() {
  if(state.sending || !state.draft.trim()) return
  const text=state.draft
  if(state.pending?.text!==text) state.pending={id:crypto.randomUUID(),text}
  state.sending=true
  $('#submit').disabled=true
  try {
    const item=await api('record',state.pending)
    if(state.draft===text) state.draft=''
    state.pending=null
    state.preview=false
    state.now=item.at
    state.entries=[item,...state.entries.filter(x=>x.id!==item.id)]
    render(true)
    toast('已存至 '+item.file)
  } finally {
    state.sending=false
    if($('#entry')) inputChanged()
  }
}
function insert(before,after,sample='') {
  if(state.preview) togglePreview()
  const el=$('#entry')
  const start=el.selectionStart, end=el.selectionEnd
  const content=el.value.slice(start,end)||sample
  el.setRangeText(before+content+after,start,end,'end')
  el.focus()
  el.setSelectionRange(start+before.length,start+before.length+content.length)
  inputChanged()
}
function togglePreview() {
  state.preview=!state.preview
  const area=$('#entry'), preview=$('#preview')
  area.hidden=state.preview
  preview.hidden=!state.preview
  preview.innerHTML=state.preview?paragraph(state.draft||'还没有内容'):''
  const control=$('[data-action="preview"]')
  control.classList.toggle('selected',state.preview)
  control.title=state.preview?'继续编辑':'预览 Markdown'
  control.setAttribute('aria-label',control.title)
  if(!state.preview) area.focus()
}
function search() {
  dialog('搜索',`<input id="query" placeholder="输入原话、关键词或型号" type="search" aria-label="搜索全部记录"><div id="matches"></div>`)
  $('#query').focus()
  $('#query').oninput=()=>{
    const q=$('#query').value.toLowerCase().trim()
    const hits=state.entries.filter(i=>i.text.toLowerCase().includes(q))
    $('#matches').innerHTML=hits.slice(0,40).map(item=>`<button type="button" class="result" data-action="goto" data-id="${item.id}"><small>${item.at.replace('T',' ')}</small>${h(item.text.slice(0,150))}</button>`).join('')||'<p>没有找到匹配的原话。</p>'
  }
  $('#query').oninput()
}
const actions = {
  close:()=>modal.close(),
  journal:()=>{render(true);window.scrollTo({top:0})},
  search, locate:id=>locate(find(id)),
  'copy-path':async()=>{await navigator.clipboard.writeText($('.filepath').textContent);toast('路径已复制')},
  refresh:async()=>{await reload(true);modal.close();render();toast('已从磁盘重新读取')},
  more:()=>{state.max+=30;$('#list').innerHTML=timeline()},
  goto:id=>{
    modal.close()
    state.max=Math.max(state.max,state.entries.findIndex(x=>x.id===id)+1)
    render()
    const el=$('#n-'+id)
    el?.scrollIntoView({block:'center'})
    el?.classList.add('highlight')
  },
  formula:()=>insert('$','$','F = ma'),
  code:()=>insert('\n```\n','\n```\n'),
  link:()=>insert('`','`','资料路径'),
  preview:togglePreview
}
function report(e) { toast(e.message || '请重试',true) }
document.addEventListener('click',e=>{
  const el=e.target.closest('[data-action]')
  if(el) Promise.resolve().then(()=>actions[el.dataset.action]?.(el.dataset.id,el)).catch(report)
})
document.addEventListener('input',e=>{if(e.target.id==='entry') inputChanged()})
document.addEventListener('submit',e=>{if(e.target.id==='compose'){e.preventDefault();record().catch(report)}})
document.addEventListener('keydown',e=>{
  if(e.isComposing || e.keyCode===229) return
  if((e.ctrlKey||e.metaKey) && e.key==='Enter' && !modal.open && $('#compose')) {
    e.preventDefault()
    record().catch(report)
  } else if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k' && !modal.open) {
    e.preventDefault()
    search()
  }
})
window.addEventListener('beforeunload',e=>{
  if(state.draft.trim()){e.preventDefault();e.returnValue=true}
})
reload().then(()=>render(true)).catch(e=>{shell.innerHTML=`<main><h1>折页</h1><p>${h(e.message)}</p></main>`})
