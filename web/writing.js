import {I,e,markdown} from './view.js'
import {contents,pythonBook,newCell,language} from './books.js'
import {showOutputs} from './notebook-view.js'
import {freshBlock,splitText,textSafeForSplit} from './blocks.js'
import {uid,getNodes,hasNode} from './model.js'
import {createEditor} from './lib/editor.js'
import {decorate,forgetFigures} from './visuals.js'

const $=k=>document.getElementById(k)
const rowEl=i=>$('nb-list')?.children[i]
const value=c=>contents(c.source)
const md=c=>c?.cell_type==='markdown'
const resize=t=>{t.style.height='auto';t.style.height=t.scrollHeight+4+'px'}
const render=(c,py)=>md(c)?'<div class="prose nb-render" tabindex="0">'+(markdown(value(c),c.attachments)||'<span class="blank-block">在这里写下想法…</span>')+'</div>':c.cell_type==='raw'?'<pre class="nb-raw" tabindex="0">'+e(value(c))+'</pre>':''
const tool=(key,name,icon,hint='')=>`<button type="button" data-op="${key}" class="pop-choice">${I(icon,17)}<span>${name}${hint?'<small>'+hint+'</small>':''}</span></button>`
const addMenu=py=>[
 ['markdown','正文','Text'],['heading','小标题','Hash'],['code',py?'可执行代码':'代码','CodeXml',py?'Python · Shift + Enter':'本地内核运行'],
 ['formula','公式','Braces','LaTeX'],['image','图片','Image'],['mermaid','流程图','Workflow','Mermaid'],
 ['chart','数据图表','ChartColumn'],['snippet','静态代码','FileCode','仅展示，不运行']
].map(a=>tool(...a)).join('')
const editable=c=>!c.attachments||!/^!\[.*\]\(attachment:[^)]+\)\s*$/.test(value(c))
const types={formula:3,snippet:10,heading:3}
const editableSplit=c=>textSafeForSplit(c)&&!value(c).includes('$$')
const maxRows=12000

// A mounted document owns its paragraph nodes, composition, and CodeMirror
// instances. Structural changes move nodes by stable ID, never repaint a page.
export function writing({sheet,n,ui,state,toast,mark,flush,run,busy,finish}){
 const list=$('nb-list'),work=list.closest('[data-work]'),bar=work.querySelector('.nb-toolbar')
 const full=work.hasAttribute('data-standalone'),py=pythonBook(sheet.base)
 const nodes=new Map(),editors=new Map(),undo=[],redo=[]
 const life=new AbortController(),signal=life.signal
 let current=0,openText=null,popover,coalesce='',lastChange=0,ready=false
 const rows=()=>sheet.rows
 const active=()=>rows()[current]
 const item=id=>rows().find(c=>c.id===id)
 const pos=id=>rows().findIndex(c=>c.id===id)
 const textEl=()=>openText&&nodes.get(openText)?.querySelector('textarea')
 const typing=()=>work.classList.contains('is-editing')
 const undoBtn=bar.querySelector('.doc-undo'),redoBtn=bar.querySelector('.doc-redo')
 const top=()=>document.querySelector('.topbar').offsetHeight+(bar.offsetHeight||0)+10
 const historyState=()=>{undoBtn.disabled=!undo.length;redoBtn.disabled=!redo.length}
 function highlight(i){
  const el=rowEl(i)
  if(!el)return
  rowEl(current)?.classList.remove('selected')
  el.classList.add('selected');current=i
 }
 function status(){
  if(active()&&sheet.mixed!==work.classList.contains('has-code')&&window.scrollY>100){
   const before=list.getBoundingClientRect().top
   work.classList.toggle('has-code',sheet.mixed)
   window.scrollBy(0,list.getBoundingClientRect().top-before)
  }
  work.classList.toggle('has-code',sheet.mixed)
  const label=sheet.mixed?'下载 .ipynb':'下载 Markdown'
  const exp=document.querySelector('.note-export')
  if(exp){
   if(full)exp.innerHTML=I('Download')+label
   else{exp.title=label;exp.setAttribute('aria-label',label)}
  }
  historyState()
 }
 function enable(){
  if(typing())return
  const before=list.getBoundingClientRect().top
  work.classList.add('is-editing')
  const link=document.querySelector('.note-edit')
  if(link)link.innerHTML=I('Check')+'完成编辑'
  if(window.scrollY>80)window.scrollBy(0,list.getBoundingClientRect().top-before)
 }
 function reveal(el,margin=84){
  if(!el)return
  const rect=el.getBoundingClientRect()
  if(rect.top<top()-12)window.scrollBy(0,rect.top-top()-10)
  else if(rect.top>innerHeight-margin)window.scrollBy(0,Math.min(rect.top-top()-10,rect.top-innerHeight+margin+45))
 }
 function closeMenu(returnFocus=false){
  if(!popover)return
  const {panel,anchor}=popover
  anchor?.setAttribute('aria-expanded','false')
  if(returnFocus)anchor?.focus({preventScroll:true})
  panel.remove();popover=null
 }
 function menu(anchor,html,action,label){
  if(!anchor)return
  if(popover?.anchor===anchor)return closeMenu()
  closeMenu()
  const panel=document.createElement('div')
  panel.className='doc-popover'
  panel.setAttribute('role','group');panel.setAttribute('aria-label',label)
  panel.innerHTML=html
  panel.onpointerdown=ev=>ev.preventDefault()
  panel.onclick=ev=>{
   const option=ev.target.closest('[data-op]')
   if(!option)return
   ev.stopPropagation()
   closeMenu()
   action(option.dataset.op)
  }
  panel.onkeydown=ev=>{
   if(!['ArrowDown','ArrowUp'].includes(ev.key))return
   ev.preventDefault()
   const links=[...panel.querySelectorAll('button')],i=links.indexOf(document.activeElement)
   links[(i+(ev.key==='ArrowUp'?-1:1)+links.length)%links.length].focus()
  }
  anchor.setAttribute('aria-expanded','true')
  document.body.append(panel)
  const r=anchor.getBoundingClientRect(),h=panel.offsetHeight,w=panel.offsetWidth
  panel.style.left=Math.max(10,Math.min(r.left,innerWidth-w-12))+'px'
  panel.style.top=Math.max(8,r.bottom+h+10<innerHeight?r.bottom+5:Math.min(innerHeight-h-8,r.top-h-5))+'px'
  popover={panel,anchor}
  if(document.activeElement===anchor)panel.querySelector('button')?.focus({preventScroll:true})
 }
 function snapshot(){
  const cm=editors.get(active()?.id),t=textEl()
  const textSelection=t&&[t.selectionStart,t.selectionEnd]
  const codeSelection=cm?.hasFocus&&cm.state.selection.main
  return {cells:rows().map(r=>({...r,metadata:{...r.metadata}})),mixed:sheet.mixed,
   current,openText,textSelection,codeSelection,scroll:window.scrollY}
 }
 function checkpoint(key=''){
  const now=Date.now()
  if(!key||key!==coalesce||now-lastChange>850){
   undo.push(snapshot())
   if(undo.length>38)undo.shift()
  }
  coalesce=key;lastChange=now;redo.length=0;historyState()
 }
 function back(forward=false){
  if(busy())return toast('请等待本次运行结束。')
  const from=forward?redo:undo,to=forward?undo:redo
  if(!from.length)return
  const before=snapshot(),saved=from.pop()
  to.push(before);coalesce=''
  closeMenu()
  sheet.rows=saved.cells;sheet.mixed=saved.mixed
  openText=saved.openText
  const different=new Set()
  const old=new Map(before.cells.map(c=>[c.id,c]))
  for(const c of rows()){
   const r=old.get(c.id)
   if(!r||value(c)!==value(r)||r.cell_type!==c.cell_type||r.outputs!==c.outputs||r.metadata.thoughtflow_topic!==c.metadata.thoughtflow_topic)different.add(c.id)
  }
  different.add(openText);different.add(before.openText);openText=null
  sync(saved.current,different)
  if(saved.openText&&item(saved.openText)){
   write(pos(saved.openText),saved.textSelection?.[0],false)
   if(saved.textSelection)textEl()?.setSelectionRange(...saved.textSelection)
  }else if(saved.codeSelection){
   const cm=editors.get(active()?.id),sel=saved.codeSelection
   if(cm){
    const bound=x=>Math.min(cm.state.doc.length,x)
    cm.dispatch({selection:{anchor:bound(sel.anchor),head:bound(sel.head)}})
    cm.focus()
   }
  }
  window.scrollTo(0,saved.scroll)
  mark(true)
 }
 function trackChange(c,v){
  if(v===value(c))return
  checkpoint('text:'+c.id);c.source=v
  if(c.outputs?.length){
   c.metadata.thoughtflow_output_stale=true
   nodes.get(c.id).querySelector('.nb-state').textContent='代码已改动，以下为上次运行结果'
  }
  mark()
 }
 function refreshText(id){
  const c=item(id),el=nodes.get(id)
  if(!el||!c||c.cell_type==='code')return
  const area=el.querySelector('.nb-body')
  forgetFigures(area)
  el.classList.remove('typing')
  area.innerHTML=render(c,py)
  decorate(area)
 }
 function finishText(){
  if(openText===null)return
  const id=openText
  openText=null;coalesce=''
  refreshText(id)
 }
 function openAt(el,at){
  if(typeof at!=='number')at=el.value.length
  el.focus({preventScroll:true});el.setSelectionRange(at,at)
 }
 function write(i,at,scroll=true){
  const c=rows()[i],el=rowEl(i)
  if(!c||!el)return
  enable();highlight(i)
  if(c.cell_type==='code'){
   finishText()
   editors.get(c.id)?.focus()
   if(scroll)reveal(el,170)
   return
  }
  if(openText!==c.id){
   const y=el.getBoundingClientRect().top
   finishText();openText=c.id
   const body=el.querySelector('.nb-body')
   forgetFigures(body)
   body.innerHTML=`<textarea class="nb-text" spellcheck="false" rows="1" aria-label="文字单元 ${i+1}" placeholder="写下想法，支持 Markdown 和公式…"></textarea>`
   el.classList.add('typing')
   const t=body.querySelector('textarea')
   t.value=value(c);resize(t)
   t.onbeforeinput=()=>checkpoint('text:'+c.id)
   t.oninput=()=>{trackChange(c,t.value);resize(t)}
   t.onkeydown=ev=>textKey(ev,c,t)
   t.onpaste=ev=>{
    const image=[...ev.clipboardData.files].find(f=>f.type.startsWith('image/'))
    if(image){ev.preventDefault();addImage(c.id,image);return}
    const source=ev.clipboardData.getData('text/plain')
    if(!source.includes('\n')||!editableSplit(c)||busy())return
    const full=t.value.slice(0,t.selectionStart)+source+t.value.slice(t.selectionEnd)
    const parts=splitText(full,c.id)
    if(parts.length<2)return
    ev.preventDefault()
    if(rows().length+parts.length>maxRows)return toast('段落数量已达上限，请分篇导入。')
    checkpoint()
    const index=pos(c.id)
    parts.forEach((p,k)=>{if(k)p.id=uid()})
    parts[0].metadata={...c.metadata}
    parts.at(-1).gap+=c.gap||''
    openText=null;rows().splice(index,1,...parts)
    const target=index+parts.length-1
    sync(target,new Set([c.id]));mark(true);write(target)
   }
   if(ready&&window.scrollY>80&&y>=0)window.scrollBy(0,el.getBoundingClientRect().top-y)
  }
  const t=textEl()
  if(t)openAt(t,at)
  if(scroll&&el.offsetHeight<innerHeight*.8)reveal(el)
 }
 function textKey(ev,c,t){
  if(ev.isComposing||ev.defaultPrevented)return
  const i=pos(c.id),a=t.selectionStart,b=t.selectionEnd
  if(ev.key==='Escape'||ev.key==='Enter'&&(ev.ctrlKey||ev.metaKey)){
   ev.preventDefault();finishText();highlight(i);return
  }
  if(ev.key==='Enter'&&ev.shiftKey){ev.preventDefault();finishText();next(i);return}
  if(busy())return
  if(ev.key==='Enter'&&editableSplit(c)){
   ev.preventDefault()
   if(rows().length>=maxRows)return
   const tail=t.value.slice(b)
   checkpoint()
   c.source=t.value.slice(0,a)
   const after={...newCell('markdown',tail),gap:c.gap,group:c.group}
   c.gap='\n\n'
   finishText();rows().splice(i+1,0,after)
   sync(i+1);mark();write(i+1,0)
  }else if(ev.key==='Backspace'&&a===0&&b===0&&i>0){
   if(!t.value){ev.preventDefault();remove(i,true)}
   else if(editableSplit(c)&&editableSplit(rows()[i-1])){ev.preventDefault();merge(i,'')}
  }else if(ev.key==='ArrowUp'&&a===0&&b===0&&i>0&&!ev.shiftKey){
   ev.preventDefault();write(i-1)
  }else if(ev.key==='ArrowDown'&&a===b&&b===t.value.length&&rows()[i+1]&&!ev.shiftKey){
   ev.preventDefault();write(i+1,0)
  }
 }
 function topic(c){
  const key=hasNode(state(),n,c.metadata.thoughtflow_topic)?c.metadata.thoughtflow_topic:n.nodes[0],label=key===n.id?n.title:getNodes(state())[key]?.[0]||n.title
  return `<button type="button" class="topic-pick" title="关联知识点" aria-label="关联知识点">${I('Link2',14)}<span class="clip">${e(label)}</span></button>`
 }
 function chooseTopic(c,anchor){
  const entries=Object.entries(getNodes(state())).filter(([id])=>hasNode(state(),n,id))
  menu(anchor,'<small class="menu-name">记录实验对应的知识点</small>'+entries.map(([id,[name]])=>tool(id,e(name),id===(c.metadata.thoughtflow_topic||n.nodes[0])?'Check':'Link2')).join(''),key=>{
   checkpoint();c.metadata.thoughtflow_topic=key;anchor.outerHTML=topic(c);mark(true)
  },'关联知识点')
 }
 function codeHTML(c,i){
  return `<div class="nb-body"><div class="nb-cellbar">
  ${py?'<button class="exec-btn" aria-label="运行第 '+(i+1)+' 个单元" title="运行此单元 · Ctrl + Enter">'+I('Play',14)+'运行</button>':''}
  <span class="lang">${e(language(sheet.base)==='python'?'Python':language(sheet.base))}</span>
  <span class="nb-count">[${c.execution_count??' '}]</span>${topic(c)}
  <button class="local-more square" aria-label="代码操作" title="代码操作">${I('Ellipsis',18)}</button></div>
  <div class="nb-code"></div>
  <div class="nb-state" role="status">${c.metadata.thoughtflow_output_stale?'代码已改动，以下为上次运行结果':''}</div>
  <div class="nb-output">${showOutputs(c)}</div>
  <div class="exec-bottom"><button class="add-observation text">${I('PencilLine',14)}写下观察</button>${py?'<small>Shift + Enter 运行并前进</small>':''}</div></div>`
 }
 function newNode(c,i){
  const el=document.createElement('section'),code=c.cell_type==='code'
  el.className='nb-cell '+(code?'is-code':'is-text')
  el.dataset.block=c.id
  el.innerHTML=`<div class="block-rail"><button class="block-add" aria-haspopup="true" aria-expanded="false" title="在下方插入">${I('Plus',16)}</button>${!code?'<button class="local-more" title="段落操作" aria-label="段落操作">'+I('GripVertical',16)+'</button>':''}</div>`+
   (code?codeHTML(c,i):'<div class="nb-body">'+render(c,py)+'</div>')
  nodes.set(c.id,el)
  const index=()=>Number(el.dataset.index)
  el.onpointerdown=ev=>{
   if(ev.target.closest('button')){ev.preventDefault();return}
   highlight(index())
   if(code)finishText()
  }
  el.onfocusin=()=>highlight(index())
  el.onclick=ev=>{
   const i=index(),r=rows()[i],b=ev.target.closest('button')
   if(b?.matches('.block-add'))return addChoice(b,i+1)
   if(b?.matches('.local-more'))return options(b,i)
   if(b?.matches('.exec-btn'))return run(i)
   if(b?.matches('.topic-pick'))return chooseTopic(r,b)
   if(b?.matches('.add-observation'))return observe(i)
   if(code||b||ev.target.closest('a,textarea,details,summary')||!getSelection().isCollapsed)return
   if(!typing()&&ev.detail<2)return
   if(!ev.target.closest('.nb-render,.nb-raw'))return
   let at=value(r).length
   const hit=document.caretPositionFromPoint?.(ev.clientX,ev.clientY)
   const content=el.querySelector('.nb-render,.nb-raw')
   if(hit&&content.contains(hit.offsetNode)){
    try{
     const range=document.createRange()
     range.selectNodeContents(content);range.setEnd(hit.offsetNode,hit.offset)
     const visible=content.textContent,offset=value(r).indexOf(visible)
     if(offset>=0)at=offset+range.toString().length
    }catch{}
   }
   write(i,at,false)
  }
  el.onkeydown=ev=>{
   if(ev.target.matches('.nb-render,.nb-raw')&&ev.key==='Enter'&&!ev.isComposing){ev.preventDefault();write(index())}
  }
  return el
 }
 function attachEditor(el,c,i){
  const ix=()=>Number(el.dataset.index)
  const cm=createEditor(el.querySelector('.nb-code'),value(c),i,v=>{
   const row=rows()[ix()]
   if(row?.id===c.id){enable();trackChange(row,v)}
  },adv=>run(ix(),adv),py)
  editors.set(c.id,cm)
 }
 function dispose(id){
  const el=nodes.get(id)
  if(el){forgetFigures(el);el.remove()}
  editors.get(id)?.destroy()
  editors.delete(id);nodes.delete(id)
 }
 function sync(focus=current,different=new Set()){
  const alive=new Set(rows().map(c=>c.id))
  for(const id of nodes.keys())if(!alive.has(id)||different.has(id))dispose(id)
  const fresh=[]
  let at=list.firstElementChild
  rows().forEach((c,i)=>{
   let el=nodes.get(c.id)
   if(!el){el=newNode(c,i);fresh.push([el,c,i])}
   if(at!==el)list.insertBefore(el,at)
   else at=at.nextElementSibling
   if(el.dataset.index!==String(i)){
    el.dataset.index=i
    el.id='nb-cell-'+i
    el.querySelector('.block-add').setAttribute('aria-label','在第 '+(i+1)+' 段后插入')
    el.querySelector('.exec-btn')?.setAttribute('aria-label','运行第 '+(i+1)+' 个单元')
    el.querySelector('.cm-content')?.setAttribute('aria-label','代码单元 '+(i+1))
   }
   el.classList.toggle('selected',i===focus)
  })
  for(const [el,c,i] of fresh){
   if(c.cell_type==='code')attachEditor(el,c,i)
   decorate(el)
  }
  current=Math.min(Math.max(0,focus),rows().length-1)
  highlight(current);status()
 }
function addChoice(anchor,at){
  menu(anchor,addMenu(py),type=>insert(type,at),'在此插入')
 }
 function selectedIndex(){
  const activeEl=rowEl(current)
  if(activeEl){
   const r=activeEl.getBoundingClientRect()
   if(r.bottom>top()&&r.top<innerHeight-65)return current
  }
  return Math.max(0,rows().findIndex((c,i)=>rowEl(i).getBoundingClientRect().bottom>top()+30))
 }
 function chooseFile(after){
  const picker=document.createElement('input')
  picker.type='file';picker.accept='image/png,image/jpeg,image/gif,image/webp'
  picker.onchange=()=>{if(picker.files[0])addImage(after,picker.files[0])}
  picker.click()
 }
 async function addImage(after,file){
  if(file.size>4*1024*1024||!/^image\/(png|jpeg|gif|webp)$/.test(file.type))return toast('请使用 4 MB 以内的 PNG、JPEG、GIF 或 WebP 图片。')
  try{
   const content=await new Promise((ok,no)=>{
    const fr=new FileReader();fr.onload=()=>ok(fr.result.split(',')[1]);fr.onerror=no;fr.readAsDataURL(file)
   })
   if(!list.isConnected||!item(after))return
   const name=uid()+'.'+file.type.split('/')[1]
   const c=newCell('markdown','!['+file.name.replace(/[[\]\r\n\\]/g,'').slice(0,80)+'](attachment:'+name+')')
   c.attachments={[name]:{[file.type]:content}}
   insert('picture',pos(after)+1,c)
  }catch{toast('图片未能读入，请重新选择。')}
 }
 function insert(type,at,provided){
  if(busy())return toast('请等当前程序运行结束，或先停止运行。')
  if(rows().length>=maxRows)return toast('本篇段落太多，请分篇编辑。')
  if(type==='image')return chooseFile(rows()[at-1]?.id)
  if(type==='code'&&!sheet.mixed)flush()
  enable();checkpoint()
  const topic=hasNode(state(),n,ui.ctx)?ui.ctx:n.nodes[0]
  const c=provided||freshBlock(type,topic)
  const prev=rows()[at-1]
  const replace=prev&&md(prev)&&!value(prev)&&rows().length===1&&type!=='markdown'
  finishText()
  if(replace)rows().splice(--at,1,c)
  else rows().splice(at,0,c)
  if(c.cell_type==='code')sheet.mixed=true
  sync(at);mark(true)
  if(type==='picture'){reveal(rowEl(at),220);return}
  if(type==='chart'||type==='mermaid'||type==='copy'){
   reveal(rowEl(at),220)
   if(!provided)toast('点击图表编辑内容，按 Ctrl + Enter 预览。')
   return
  }
  write(at,types[type])
 }
 function observe(i){
  if(md(rows()[i+1])&&(!value(rows()[i+1])||rows()[i+1].metadata.thoughtflow_observation===rows()[i].id)){
   if(!rows()[i+1].metadata.thoughtflow_observation)rows()[i+1].metadata.thoughtflow_observation=rows()[i].id
   write(i+1);return
  }
  const c=newCell('markdown')
  c.metadata.thoughtflow_observation=rows()[i].id
  insert('markdown',i+1,c)
  if(textEl())textEl().placeholder='写下实验观察、适用条件或下一步想验证的问题…'
 }
 function next(i){
  if(rows()[i].cell_type==='code'&&rows()[i].metadata.thoughtflow_topic)return observe(i)
  if(i+1===rows().length)return insert(md(rows()[i])?'markdown':'code',i+1)
  const r=rows()[i+1]
  if(md(r)&&value(r)){finishText();highlight(i+1);reveal(rowEl(i+1));rowEl(i+1).querySelector('.nb-render')?.focus({preventScroll:true})}
  else write(i+1)
 }
 function merge(i,join='\n\n'){
  const a=rows()[i-1],b=rows()[i]
  if(!a||!b||!md(a)||!md(b)||a.attachments||b.attachments)return
  checkpoint()
  const at=value(a).length
  a.source=value(a)+join+value(b);a.gap=b.gap
  openText=null;rows().splice(i,1)
  sync(i-1,new Set([a.id]));mark(true);write(i-1,at)
 }
 function remove(i,fromKey=false){
  checkpoint();finishText()
  rows().splice(i,1)
  if(!rows().length)rows().push(newCell('markdown'))
  const focus=Math.max(0,Math.min(rows().length-1,fromKey?i-1:i))
  sync(focus);mark(true)
  if(fromKey)write(focus)
  else toast('已删除，可在工具栏撤销。')
 }
 function split(i){
  const c=rows()[i],at=textEl()?.selectionStart
  if(!at||at>=value(c).length||c.id!==openText)return toast('先把光标放到文字中间，再选择拆分。')
  checkpoint()
  const tail={...newCell('markdown',value(c).slice(at)),gap:c.gap,separate:true}
  c.source=value(c).slice(0,at);c.gap='\n\n'
  openText=null;rows().splice(i+1,0,tail)
  sync(i+1,new Set([c.id]));mark(true);write(i+1,0)
 }
 function options(anchor,i){
  const c=rows()[i],p=rows()[i-1],code=c.cell_type==='code'
  const items=[
   !code&&['write','编辑原文','PencilLine'],openText===c.id&&editableSplit(c)&&['split','在光标处拆分','Split'],
   md(c)&&md(p)&&!c.attachments&&!p.attachments&&['merge','与上一段合并','Layers2'],
   i>0&&['up','上移','ChevronUp'],rows()[i+1]&&['down','下移','ChevronDown'],
   ['duplicate','复制到下方','Copy'],code&&c.outputs?.length&&['clear','清除输出','RotateCcw'],
   (!c.outputs?.length&&!c.attachments)&&['convert',code?'转为文字':'转为可执行代码','RefreshCw'],
   ['remove','删除','Trash2']
  ].filter(Boolean)
  menu(anchor,items.map(arr=>tool(...arr)).join(''),op=>{
   if(busy())return toast('请等待本次运行结束。')
   enable()
   if(op==='write')return write(i)
   if(op==='split')return split(i)
   if(op==='merge')return merge(i)
   if(op==='remove')return remove(i)
   if(op==='duplicate'){
    const copy={...structuredClone(c),id:uid()}
    delete copy.group
    return insert('copy',i+1,copy)
   }
   checkpoint();finishText()
   if(op==='clear'){
    c.outputs=[];c.execution_count=null;delete c.metadata.thoughtflow_output_stale
    showResult(i);mark(true);return
   }
   if(op==='convert'){
    const converted={...newCell(code?'markdown':'code',c.source),id:c.id,metadata:{...c.metadata}}
    if(!code){
     const match=value(c).match(/^\s*(?:```|~~~)[^\n]*\n([\s\S]*?)\n(?:```|~~~)\s*$/)
     if(match)converted.source=match[1]
     converted.metadata.thoughtflow_topic=n.nodes[0]
     sheet.mixed=true
    }
    rows()[i]=converted
    sync(i,new Set([c.id]));mark(true);write(i);return
   }
   const at=op==='up'?i-1:i+1
   rows().splice(i,1);rows().splice(at,0,c)
   sync(at);mark(true);reveal(rowEl(at))
  },'内容操作')
 }
 function showResult(i){
  const c=rows()[i],el=rowEl(i)
  if(!el)return
  const output=el.querySelector('.nb-output')
  forgetFigures(output);output.innerHTML=showOutputs(c);decorate(output)
  el.querySelector('.nb-count').textContent='['+(c.execution_count??' ')+']'
  el.querySelector('.nb-state').textContent=c.metadata.thoughtflow_output_stale?'代码已改动，以下为上次运行结果':''
 }
 function action(act,arg){
  if(act==='nbUndo'||act==='nbRedo')return back(act==='nbRedo')
  if(act==='nbDone'){
   if(busy())return toast('请先停止或等待当前单元运行结束。')
   if(full)return
   finishText();flush();finish()
  }
  if(act==='nbPick')return addChoice(bar.querySelector('.add-trigger'),selectedIndex()+1)
  if(act==='nbEnd'&&arg==='menu')return addChoice(work.querySelector('[data-a="nbEnd:menu"]'),rows().length)
  if(act==='nbAdd'||act==='nbEnd')return insert(arg,act==='nbEnd'?rows().length:selectedIndex()+1)
  if(act==='nbEdit'){
   if(typing()&&!full)return action('nbDone')
   enable()
   const first=selectedIndex()
   if(md(rows()[first])&&editable(rows()[first]))write(first,undefined,false)
  }
 }
 function init(){
  if(full)work.classList.add('is-editing')
  sync();ready=true
  for(const el of [bar,work.querySelector('.nb-foot')])el.addEventListener('pointerdown',ev=>{if(ev.target.closest('button'))ev.preventDefault()},{signal})
  document.addEventListener('pointerdown',ev=>{
   if(popover&&!popover.panel.contains(ev.target)&&!popover.anchor.contains(ev.target))closeMenu()
   if(openText&& !nodes.get(openText)?.contains(ev.target)&&!ev.target.closest('button,.doc-popover,.nb-toolbar,.nb-cell'))finishText()
  },{signal})
  document.addEventListener('keydown',ev=>{
   if(ev.key==='Escape'&&popover){ev.preventDefault();closeMenu(true);return}
   if(!typing()||ev.isComposing||$('modal').open||!(ev.ctrlKey||ev.metaKey)||ev.target.matches('input,select'))return
   const key=ev.key.toLowerCase()
   if(key==='z'||key==='y'){
    ev.preventDefault();ev.stopPropagation()
    back(key==='y'||ev.shiftKey)
   }
  },{capture:true,signal})
  window.addEventListener('resize',()=>{closeMenu();if(textEl())resize(textEl())},{signal})
  window.addEventListener('scroll',()=>closeMenu(),{passive:true,signal})
 }
 function disposeAll(){
  closeMenu()
  life.abort();forgetFigures(list)
  for(const cm of editors.values())cm.destroy()
  nodes.clear();editors.clear()
 }
 init()
 return {action,dispose:disposeAll,highlight,showResult,next,write,finishText,work,insert,enable}
}
