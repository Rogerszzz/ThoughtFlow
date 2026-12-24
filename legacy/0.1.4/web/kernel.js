const relay=`<!DOCTYPE html><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob:; worker-src blob:; connect-src 'none';">
<script>
window.onmessage=function(e){
 if(e.source!==parent||!e.ports.length)return
 window.onmessage=null
 const port=e.ports[0]
 try{
  const url=URL.createObjectURL(new Blob([e.data],{type:'text/javascript'}))
  const w=new Worker(url)
  w.onerror=event=>port.postMessage({error:event.message||'无法启动隔离内核'})
  w.onmessage=event=>port.postMessage(event.data)
  port.onmessage=event=>event.data.type==='quit'?w.terminate():w.postMessage(event.data)
  port.postMessage({id:0,value:'[]'})
 }catch(err){port.postMessage({error:String(err)})}
}
</script>`
const resources=new Map()
async function get(name){
 if(!resources.has(name))resources.set(name,(async()=>{
   const r=await fetch(new URL('./kernel/'+name,import.meta.url))
   if(!r.ok)throw Error('无法加载内核资源 '+name)
   return name.endsWith('.js')?r.text():r.arrayBuffer()
 })().catch(e=>{resources.delete(name);throw e}))
 return resources.get(name)
}
const load=async names=>Object.fromEntries(await Promise.all(names.map(async name=>[name,await get(name)])))
export class NotebookKernel {
 count=0
 libraries=new Set()
 stopped=false
 requestId=0
 async init(){
  const assets=await load(['pyodide.js','pyodide.asm.js','worker.js','pyodide.asm.wasm','python_stdlib.zip','pyodide-lock.json'])
  this.index=JSON.parse(new TextDecoder().decode(assets['pyodide-lock.json'])).packages
  const script=['pyodide.js','pyodide.asm.js','worker.js'].map(k=>{const src=assets[k];delete assets[k];return src}).join('\n')
  if(this.stopped)throw Error('已停止')
  const host=this.host=document.createElement('iframe')
  host.hidden=true
  host.setAttribute('sandbox','allow-scripts')
  host.title='隔离的 Python 环境'
  const {port1,port2}=new MessageChannel()
  this.port=port1
  const ready=this.send(null)
  host.onload=()=>host.contentWindow?.postMessage(script,'*',[port2])
  host.srcdoc=relay
  document.body.appendChild(host)
  await ready
  await this.send({type:'boot',files:assets})
 }
 send(message){
  if(this.stopped)return Promise.reject(Error('已停止'))
  const id=this.requestId++
  return new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>reject(Error('等待超过 45 秒，内核已重置。')),45000)
   this.abort=()=>{clearTimeout(timer);reject(Error('已停止'))}
   this.port.onmessage=({data})=>{
    if(!data||data.id!==id&&data.id!==undefined)return
    if(typeof data.value!=='string'&&typeof data.error!=='string')return
    clearTimeout(timer)
    this.port.onmessage=null
    if(data.error||data.value?.length>16000000)reject(Error(String(data.error||'结果过大').slice(0,420)))
    else resolve(data.value)
   }
   if(message)this.port.postMessage({...message,id})
  })
 }
 async install(name){
  const wanted=new Set()
  const add=n=>{
   if(wanted.has(n)||this.libraries.has(n))return
   wanted.add(n);this.index[n].depends.forEach(add)
  }
  add(name)
  const files=await load([...wanted].map(n=>this.index[n].file_name))
  await this.send({type:'library',name,files})
  wanted.forEach(n=>this.libraries.add(n))
 }
 async run(source,status){
  if(!this.port){status('启动 Python…');await this.init()}
  const needed=/\b(?:from|import)\s+matplotlib\b/.test(source)?'matplotlib':/\b(?:from|import)\s+numpy\b/.test(source)?'numpy':null
  if(needed&&!this.libraries.has(needed)){
   status(needed==='numpy'?'加载 NumPy…':'加载绘图库…')
   await this.install(needed)
  }
  status('正在运行')
  const count=++this.count
  const outputs=JSON.parse(await this.send({type:'run',source,count}))
  if(!Array.isArray(outputs)||outputs.length>2000||outputs.some(o=>!o||typeof o!=='object'))throw Error('单元返回内容无效。')
  return {count,outputs}
 }
 close(){
  this.stopped=true
  this.abort?.()
  this.port?.postMessage({type:'quit'})
  this.port?.close()
  this.host?.remove()
 }
}
