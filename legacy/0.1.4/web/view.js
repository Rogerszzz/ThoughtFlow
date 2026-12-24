import icons from './icons.js'
import {MarkdownIt,katex,highlight} from './lib/markdown.js'
export const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
export const I=(name,size=18,fill='none')=>`<svg aria-hidden="true" class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="${fill}" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8">${icons[name]||icons.Circle}</svg>`
export const btn=(act,txt,icon='',cl='plain',title='')=>`<button type="button" data-a="${e(act)}" class="${cl}" ${title?`title="${e(title)}" aria-label="${e(title)}"`:''}>${icon?I(icon):''}${txt}</button>`
export const ico=(act,icon,t,cl='')=>btn(act,'',icon,'square '+cl,t)
export const tag=(txt,cl='')=>`<span class="tag ${cl}">${e(txt)}</span>`
export const badge=(icon,tone='blue',size=20)=>`<span class="badge ${tone}">${I(icon,size)}</span>`
export const field=(label,control,cl='')=>`<label class="field ${cl}"><span>${label}</span>${control}</label>`
export const input=(name,ph='',v='',opts='')=>`<input name="${name}" placeholder="${e(ph)}" value="${e(v)}" ${opts}>`
export const area=(name,ph='',v='',rows=4,opts='')=>`<textarea name="${name}" rows="${rows}" placeholder="${e(ph)}" ${opts}>${e(v)}</textarea>`
export const select=(name,list,value='',attrs='')=>`<select name="${name}" ${attrs}>${list.map(x=>`<option value="${e(x[0])}" ${String(x[0])===String(value)?'selected':''}>${e(x[1])}</option>`).join('')}</select>`
export const formEnd=(text,icon='Check',extra='')=>`<div class="actions formend">${extra}${btn('close','取消','','line')}<button type="submit" class="primary">${I(icon)}${text}</button></div>`
export const empty=(txt,action='')=>`<div class="empty">${e(txt)}${action}</div>`
export const head=(title,action='',sub='')=>`<div class="heading"><div><h1>${e(title)}</h1>${sub?`<p>${e(sub)}</p>`:''}</div><div class="actions">${action}</div></div>`
export const part=(title,tools='',icon='')=>`<div class="part"><h2>${icon?I(icon,20):''}${title}</h2>${tools}</div>`
export const fmt=(time=Date.now(),hour=false)=>new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',...(hour?{hour:'2-digit',minute:'2-digit'}:{weekday:'long'})}).format(time).replace('日星期','日 星期')
export const ago=time=>{let m=Math.floor((Date.now()-time)/60000);return m<=0?'刚刚':m<60?m+' 分钟前':m<1440?Math.floor(m/60)+' 小时前':m<2880?'昨天':m<10080?Math.floor(m/1440)+' 天前':fmt(time,true)}
const md=new MarkdownIt({html:false,linkify:false,breaks:true})
const esc=md.utils.escapeHtml
function tex(raw,block){
 try{
  if(raw.length>6000)throw Error()
  return katex.renderToString(raw.trim(),{displayMode:block,throwOnError:true,trust:false,strict:'ignore',maxExpand:400,maxSize:32,output:'htmlAndMathml'})
 }catch{return '<code class="badFormula" title="请检查公式语法">'+esc(raw)+'</code>'}
}
// Math is parsed alongside Markdown tokens, leaving inline and fenced code untouched.
md.inline.ruler.before('escape','inline_math',(state,silent)=>{
 const a=state.pos,s=state.src
 const left=['$$','\\(','\\[','$'].find(l=>s.startsWith(l,a))
 if(!left||left==='$'&&/\s/.test(s[a+1]))return false
 const end=left==='\\('? '\\)':left==='\\['?'\\]':left
 let b=s.indexOf(end,a+left.length)
 while(b>0&&s[b-1]==='\\')b=s.indexOf(end,b+end.length)
 if(b<=a+left.length||b+end.length>state.posMax)return false
 const value=s.slice(a+left.length,b)
 if(left==='$'&&(/[\n]|\s$/.test(value)||/[0-9]/.test(s[b+1])))return false
 if(!silent){
  const token=state.push('formula','',0)
  token.content=value;token.block=left==='$$'||left==='\\['
 }
 state.pos=b+end.length
 return true
})
md.block.ruler.before('fence','block_math',(s,start,last,silent)=>{
 const first=s.src.slice(s.bMarks[start]+s.tShift[start],s.eMarks[start]).trim()
 const left=first.slice(0,2)
 if(left!=='$$'&&left!=='\\[')return false
 const end=left==='$$'?'$$':'\\]'
 let i=start,raw=first.slice(2)
 while(!raw.endsWith(end)&&++i<last&&raw.length<6200)raw+='\n'+s.src.slice(s.bMarks[i]+s.tShift[i],s.eMarks[i]).trimEnd()
 if(!raw.endsWith(end))return false
 if(!silent){const token=s.push('formula','',0);token.block=true;token.content=raw.slice(0,-2);token.map=[start,i+1];s.line=i+1}
 return true
},{alt:['paragraph','blockquote','list']})
md.renderer.rules.formula=(ts,i)=>tex(ts[i].content,ts[i].block)
md.renderer.rules.fence=(tokens,i)=>{
 const t=tokens[i],lang=t.info.trim().split(/\s+/)[0].toLowerCase().slice(0,30)
 if(['chart','mermaid'].includes(lang))return '<div class="viz" data-viz="'+lang+'"><pre>'+esc(t.content)+'</pre></div>'
 if(['latex','math','tex'].includes(lang))return tex(t.content,true)
 let code=esc(t.content)
 const kind=lang==='c++'?'cpp':lang
 try{
  if(t.content.length<=40000&&kind&&highlight.getLanguage(kind))code=highlight.highlight(t.content,{language:kind,ignoreIllegals:true}).value
 }catch{}
 return '<div class="codeBlock"><div><small>'+esc(lang||'代码')+'</small><button type="button" data-clip-code>复制代码</button></div><pre><code>'+code+'</code></pre></div>'
}
// Only cut between top-level Markdown constructs. A list, table, display
// formula, fenced snippet or quoted passage stays whole, including blank lines.
export function paragraphOffsets(raw){
 const offsets=[0],tokens=[]
 for(const m of raw.matchAll(/\r\n?|\n/g))offsets.push(m.index+m[0].length)
 const env={}
 md.block.parse(raw.replace(/\r\n?/g,'\n'),md,env,tokens)
 return tokens.filter(t=>!t.level&&t.map&&t.nesting!==-1).map(t=>offsets[t.map[0]]).filter(Number.isFinite)
}
md.renderer.rules.image=(tokens,i,opts,env)=>{
 const t=tokens[i],src=t.attrGet('src')
 let image=src||''
 if(image.startsWith('attachment:')){
  let key=image.slice(11)
  try{key=decodeURIComponent(key)}catch{}
  const data=env?.attachments?.[key]
  for(const type of ['image/png','image/jpeg','image/gif','image/webp']){
   if(data?.[type]){image='data:'+type+';base64,'+(Array.isArray(data[type])?data[type].join(''):String(data[type])).replace(/\s/g,'');break}
  }
 }
 if(/^data:image\/(?:png|jpeg|gif|webp);base64,[a-zA-Z0-9+/]+=*$/.test(image))return `<img class="nb-plot" loading="lazy" src="${e(image)}" alt="${e(t.content)}">`
 return e('[图片] '+t.content)
}
md.renderer.rules.link_open=(ts,i)=>{const href=ts[i].attrGet('href');return /^https?:\/\//i.test(href)?`<a href="${e(href)}" rel="noreferrer noopener" target="_blank">`:'<a>'}
export const markdown=(raw,attachments)=>md.render(raw,{attachments})