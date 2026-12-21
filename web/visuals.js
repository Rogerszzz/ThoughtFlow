const palette=['#545ade','#0f9987','#de8b21','#2e8bbc','#fa8dad','#b7e678','#ffa48a','#de91f3']
const str=(v,n=100)=>String(v??'').slice(0,n)
const fail=()=>{throw Error('请检查图表类型、标签及各组数值。')}
export function chartSpec(source){
 if(source.length>100000)fail()
 let input
 try{input=JSON.parse(source)}catch{throw Error('图表需要 JSON，请检查引号和逗号。')}
 if(!input||typeof input!=='object')fail()
 const type=input.type||'line'
 if(!['line','bar','pie','doughnut','scatter'].includes(type))fail()
 const data=input.datasets||input.series||input.data?.datasets,labels=input.labels||input.data?.labels
 if(!Array.isArray(data)||!data.length||data.length>12)fail()
 const xy=type==='scatter',circle=['pie','doughnut'].includes(type)
 if(!xy&&(!Array.isArray(labels)||!labels.length||labels.length>1500))fail()
 const datasets=data.map((item,i)=>{
  if(!Array.isArray(item?.data)||!item.data.length||item.data.length>1500||(!xy&&item.data.length!==labels.length))fail()
  const values=item.data.map(v=>{
   if(xy){
    const x=v?.x??v?.[0],y=v?.y??v?.[1]
    if(!Number.isFinite(x)||!Number.isFinite(y))fail()
    return {x,y}
   }
   if(v!==null&&!Number.isFinite(v))fail()
   return v
  })
  return {data:values,label:str(item.name||item.label||'数据 '+(i+1)),backgroundColor:circle?palette:palette[i%8],borderColor:circle?'#fff':palette[i%8],borderWidth:type==='bar'?0:2,pointRadius:xy||values.length<32?3:0,pointHitRadius:8,borderRadius:type==='bar'?5:0}
 })
 return {type,datasets,labels:xy?undefined:labels.map(x=>str(x)),title:str(input.title),x:str(input.xLabel||input.xTitle),y:str(input.yLabel||input.unit||input.yTitle),circle}
}
const charts=new Map()
export function releaseCharts(){
 for(const [node,chart] of charts)if(!node.isConnected){chart.destroy();charts.delete(node)}
}
export async function drawChart(target,source){
 const {Chart}=await import('./lib/chart.js')
 const spec=chartSpec(source)
 if(!target.isConnected)return
 const frame=document.createElement('div'),canvas=document.createElement('canvas')
 frame.className='plotFrame';frame.append(canvas)
 canvas.role='img';canvas.setAttribute('aria-label',spec.title||'数据图表')
 const detail=document.createElement('details'),title=document.createElement('summary'),raw=document.createElement('pre')
 title.textContent='查看图表数据'
 raw.textContent=source;detail.append(title,raw)
 target.replaceChildren(frame,detail)
 const axis=text=>({title:{display:!!text,text,color:'#4c5a74'},grid:{color:'#edf0f7'},ticks:{color:'#697895',maxTicksLimit:9}})
 const opts={animation:false,responsive:true,maintainAspectRatio:false,color:'#44516d',plugins:{legend:{labels:{usePointStyle:true,boxHeight:8,padding:15}},title:{display:!!spec.title,text:spec.title,color:'#29334f',font:{size:15}}}}
 if(!spec.circle)opts.scales={x:axis(spec.x),y:axis(spec.y)}
 const chart=new Chart(canvas,{type:spec.type,data:{labels:spec.labels,datasets:spec.datasets},options:opts})
 charts.set(canvas,chart)
}
let initialized,serial=0,queue=Promise.resolve()
async function runMermaid(node,source){
 if(source.length>14000||/%%\{|^\s*---|<\s*\/?[a-z!]|(?:^|\n)\s*(?:click|linkStyle|classDef|style)\s|url\s*\(|https?:\/\/|javascript:|@import|(?:^|\s)(?:img|icon)\s*:/im.test(source))throw Error('请使用不含外部资源、样式指令和交互脚本的 Mermaid 图。')
 initialized??=import('./lib/mermaid.js').then(({default:m})=>{
   m.initialize({startOnLoad:false,securityLevel:'strict',suppressErrorRendering:true,theme:'neutral',fontFamily:'system-ui, sans-serif',htmlLabels:false,flowchart:{htmlLabels:false,useMaxWidth:false},maxTextSize:14000,maxEdges:160})
   return m
 })
 const m=await initialized
 if(!node.isConnected)return
 const diagramId='zgraph'+(++serial)
 const tmp=document.createElement('div')
 tmp.className='drawingBench';node.after(tmp)
 try{
  const {svg}=await m.render(diagramId,source,tmp)
  const {sanitize}=await import('./lib/sanitize.js')
  const clean=sanitize.sanitize(svg,{USE_PROFILES:{svg:true,svgFilters:true},ADD_TAGS:['style','marker'],ADD_ATTR:['xmlns:xlink','marker-end','marker-start','dominant-baseline'],FORBID_TAGS:['a','foreignObject','image','script','animate','set']})
  const xml=new DOMParser().parseFromString(clean,'image/svg+xml')
  const root=xml.documentElement
  if(root.nodeName!=='svg'||xml.querySelector('parsererror'))throw Error('图形无效')
  root.setAttribute('xmlns','http://www.w3.org/2000/svg')
  const dims=(root.getAttribute('viewBox')||'').split(/[ ,]+/).map(Number)
  if(dims.length===4&&dims[2]>0&&dims[3]>0){
    root.setAttribute('width',String(Math.ceil(dims[2])))
    root.setAttribute('height',String(Math.ceil(dims[3])))
  }
  const out=new XMLSerializer().serializeToString(root)
  const img=new Image();img.alt='Mermaid 图示';img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(out)
  await img.decode()
  return img
 }finally{tmp.remove()}
}
export function diagram(node,source){
 const rendered=queue.then(()=>runMermaid(node,source))
 queue=rendered.catch(()=>{})
 return rendered
}
// Only visible diagrams need the rendering libraries. Keep the original
// fence visible on error, so that its author can edit or recover the source.
const watch=typeof IntersectionObserver!=='undefined'&&new IntersectionObserver(entries=>{
 for(const entry of entries)if(entry.isIntersecting){
  watch.unobserve(entry.target)
  renderFigure(entry.target)
 }
},{rootMargin:'450px'})
async function renderFigure(target){
 const src=target.textContent
 try{
  if(target.dataset.viz==='chart')return await drawChart(target,src)
  const img=await diagram(target,src)
  if(img&&target.isConnected)target.replaceChildren(img)
 }catch(error){
  if(!target.isConnected)return
  const msg=document.createElement('small')
  msg.className='nb-msg'
  msg.textContent=target.dataset.viz==='chart'?error.message:'请检查 Mermaid 语法，使用不带外部资源的图。'
  target.prepend(msg)
 }
}
export function decorate(parent){
 for(const target of parent.querySelectorAll('.viz:not([data-mounted])')){
  target.dataset.mounted='true'
  if(watch)watch.observe(target)
  else renderFigure(target)
 }
 for(const b of parent.querySelectorAll('[data-clip-code]'))b.onclick=async()=>{
  try{await navigator.clipboard.writeText(b.closest('.codeBlock').querySelector('code').textContent);b.textContent='已复制'}catch{b.textContent='请手动复制'}
 }
}
export function forgetFigures(parent){
 if(watch)for(const item of parent.querySelectorAll('.viz'))watch.unobserve(item)
 for(const canvas of parent.querySelectorAll('.viz canvas')){
  charts.get(canvas)?.destroy();charts.delete(canvas)
 }
}
