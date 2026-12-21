import {writing} from './writing.js'
import {notebooks,contents,blankBook,pythonBook} from './books.js'
import {makeSheet,pack,assemble} from './blocks.js'
import {paperHeading,workBody} from './notebook-view.js'
import {NotebookKernel} from './kernel.js'
import {e,btn} from './view.js'

const $=id=>document.getElementById(id)
export const tags=s=>s.split(/[,，、]/).map(a=>a.trim()).filter(Boolean)
export function docFields(sheet){
 if(sheet.mixed)return {book:pack(sheet)}
 const {text,spans}=assemble(sheet.rows)
 return {body:text,blocks:spans,attachments:Object.fromEntries(sheet.rows.filter(r=>r.attachments).map(r=>[r.id,r.attachments]))}
}
export function mount(a,links,api,toast){
 const n={...a,kind:a.book?'notebook':'note',text:a.body||'',blockMap:a.blocks,nodes:[a.id,...links.map(c=>c.id)]}
 const nodes=Object.fromEntries([n,...links].map(c=>[c.id,[c.title]]))
 notebooks.clear()
 if(a.book)notebooks.set(a.id,a.book)
 else if(Object.keys(a.attachments||{}).length)
  notebooks.set(a.id,{...blankBook(),cells:Object.entries(a.attachments).map(([id,attachments])=>({id,attachments}))})
 const sheet=makeSheet(n)
 const root=$('edit')
 root.innerHTML=`<div class="nb-work" data-work data-standalone><article class="nb-paper">
  ${paperHeading(n)}<input id="issue" maxlength="1200" aria-label="待解问题" value="${e(a.question)}" placeholder="留下一个问题，下次从这里继续…">
  ${workBody(n,true)}</article></div>`
 let kernel=new NotebookKernel(),busy=false,timer,dirty=false,serial=Promise.resolve(),saving=0,disposed=false
 const status=t=>{if(!disposed)$('saved').textContent=t}
 const mark=instant=>{
  clearTimeout(timer); dirty=true;status('正在编辑')
  timer=setTimeout(()=>flush().catch(err=>toast(err.message)),instant===true?280:900)
 }
 for(let id of ['nb-title','nb-tags','issue'])$(id).oninput=mark
 function snapshot(){
  return structuredClone({id:n.id,title:$('nb-title').value.trim(),tags:tags($('nb-tags').value),question:$('issue').value,...docFields(sheet)})
 }
 function flush(){
  clearTimeout(timer)
  if(!dirty)return serial
  const d=snapshot()
  dirty=false; saving++;status('正在保存…')
  const send=async()=>{
   try{
    const r=await api('save',{...d,base:a.rev,replace_book:!!a.book&&!d.book})
    for(const k of ['book','body','blocks','attachments'])delete a[k]
    Object.assign(a,d,r);n.title=a.title
    if(!dirty&&saving===1)status('已保存 · v'+r.rev)
    $('record-run').hidden=!a.book
   }catch(err){dirty=true;status('尚未保存 · 可先下载副本');throw err}
   finally{saving--}
  }
  serial=serial.then(send,send)
  return serial
 }
 const restart=()=>{kernel.close();kernel=new NotebookKernel();$('nb-engine').textContent='Python 3'}
 async function run(i,advance=false){
  if(busy||!pythonBook(sheet.base))return
  const c=sheet.rows[i],engine=kernel
  if(c?.cell_type!=='code')return
  const code=contents(c.source)
  busy=true;root.querySelector('[data-work]').classList.add('busy')
  try{
   const res=await engine.run(code,msg=>{if(!disposed)$('nb-engine').textContent=msg})
   if(engine!==kernel||disposed||code!==contents(c.source)||!sheet.rows.includes(c))return false
   c.outputs=res.outputs;c.execution_count=res.count
   delete c.metadata.thoughtflow_output_stale;delete c.metadata.zhiyu_output_stale
   w.showResult(sheet.rows.indexOf(c));mark(true)
   if(advance)w.next(sheet.rows.indexOf(c))
   return !res.outputs.some(o=>o.output_type==='error')
  }catch(err){if(engine===kernel&&!disposed){toast(err.message);restart()}return false}
  finally{busy=false;if(!disposed){root.querySelector('[data-work]').classList.remove('busy');$('nb-engine').textContent='Python 3'}}
 }
 const w=writing({sheet,n,ui:{ctx:''},state:()=>({nodes}),toast,mark,flush:()=>flush().catch(e=>toast(e.message)),run,busy:()=>busy,finish:()=>{}})
 function download(){
  const d=snapshot(),b=d.book
  let raw=b?JSON.stringify(b,null,2):d.body
  if(!b)for(const map of Object.values(d.attachments))for(const [name,items] of Object.entries(map)){
   const [mime,val]=Object.entries(items)[0]||[]
   if(/^image\/(png|jpeg|webp|gif)$/.test(mime))raw=raw.replaceAll('(attachment:'+name+')','(data:'+mime+';base64,'+contents(val)+')')
  }
  const el=document.createElement('a')
  el.href=URL.createObjectURL(new Blob([raw],{type:'application/octet-stream'}))
  el.download=(d.title||'副本').replace(/[\\/<>:"|?*]/g,'_')+(b?'.ipynb':'.md')
  el.click();setTimeout(()=>URL.revokeObjectURL(el.href),2000)
 }
 async function action(act,arg){
  if(act==='nbInfo')return toast('浏览器内核支持 Python、NumPy 和 Matplotlib。仅运行可信代码，关闭笔记会清空变量。')
  if(['nbStop','nbRestart'].includes(act)){restart();return toast('内核已重置')}
  if(act==='nbAll'){
   if(busy||!confirm('将依次运行所有 Python 单元。仅运行你信任的代码。'))return
   for(let i=0;i<sheet.rows.length;i++)if(sheet.rows[i].cell_type==='code'&&!await run(i))break
   return
  }
  return w.action(act,arg)
 }
 return {flush,action,download,isDirty:()=>dirty||saving||busy,dispose(){disposed=true;clearTimeout(timer);w.dispose();kernel.close();notebooks.clear()}}
}
