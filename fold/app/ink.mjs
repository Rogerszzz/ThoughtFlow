export function escape(text) {
  return String(text ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
}
export function formula(text, block=false) {
  if(text.length>3000) return '<code>'+escape(text)+'</code>'
  try {
    return window.katex.renderToString(text, {displayMode:block, trust:false, strict:'ignore', throwOnError:true, maxSize:10, maxExpand:500})
  } catch {
    return '<code class="math-fallback" title="公式无法排版，已保留源文">'+escape(text)+'</code>'
  }
}
const md = window.markdownit({html:false, linkify:false, breaks:true, typographer:false, maxNesting:24})
md.renderer.rules.image = (tokens,i) => {
  const token = tokens[i]
  return '<span class="reference">▧ '+escape(token.content || '图片')+' · '+escape(token.attrGet('src'))+'</span>'
}
// 资料路径是引用。渲染器本身不会访问文件、远端链接或外部图片。
md.renderer.rules.link_open = (tokens,i) => {
  const href=tokens[i].attrGet('href')
  if (/^https?:\/\//i.test(href)) return '<a target="_blank" rel="noopener noreferrer" href="'+escape(href)+'">'
  return '<a title="'+escape(href)+'">'
}
md.inline.ruler.before('escape', 'math', (state, silent)=>{
  const start=state.pos, input=state.src
  const open=input.startsWith('$$',start)?'$$':input.startsWith('$',start)?'$':input.startsWith('\\(',start)?'\\(':input.startsWith('\\[',start)?'\\[':''
  if(!open) return false
  const close=({'\\(':'\\)','\\[':'\\]'})[open]||open
  const from=start+open.length
  if(open==='$' && /\s/.test(input[from])) return false
  let to=input.indexOf(close,from)
  while(to!==-1 && input[to-1]==='\\') to=input.indexOf(close,to+close.length)
  if(to<=from || to>=state.posMax || (open==='$' && /[\s]/.test(input[to-1]))) return false
  if(!silent) {
    const token=state.push('math','',0)
    token.content=input.slice(from,to)
    token.block=open==='$$'||open==='\\['
  }
  state.pos=to+close.length
  return true
})
md.renderer.rules.math=(tokens,i)=>formula(tokens[i].content,tokens[i].block)
const fence = md.renderer.rules.fence
md.renderer.rules.fence=(tokens,i,...args)=>tokens[i].info.trim()==='math' ? formula(tokens[i].content,true) : fence(tokens,i,...args)
export function ink(text) {
  try { return md.render(text) } catch { return '<pre>'+escape(text)+'</pre>' }
}
export function paragraph(text, extra='') {
  return '<div class="ink '+extra+'">'+ink(text)+'</div>'
}
