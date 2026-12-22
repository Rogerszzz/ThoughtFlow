import {I,e,tag,btn,ico,head,part,fmt,ago,area,input,field,select,empty,formEnd,markdown,badge} from './view.js'
import {decorate,releaseCharts} from './visuals.js'
import {mount,tags} from './editor.js'
import {parseBook,contents} from './books.js'
import {showOutputs} from './notebook-view.js'
import {uid} from './model.js'

const $=id=>document.getElementById(id)
const nav=[['home','今日学习','Home'],['notes','我的笔记','NotebookText'],['search','检索与资料','Search'],['graph','知识图谱','Waypoints'],['cards','结论卡片','Layers'],['lab','实验记录','FlaskConical'],['history','讨论与整理','MessagesSquare'],['settings','设置与接入','Settings2']]
const types={note:'笔记',stage:'阶段讨论',source:'资料',card:'结论',concept:'知识点',run:'实验',goal:'能力目标',review:'自评',analysis:'分析',directive:'学习记录'}
const icons={note:'NotebookPen',stage:'MessagesSquare',source:'Files',card:'Layers',concept:'Waypoints',run:'FlaskConical',goal:'Target',review:'CheckSquare',analysis:'Sparkles',directive:'History'}
const states={queued:'排队中',running:'分析中',superseded:'已被新版替代',retry_wait:'等待重试',done:'已完成',failed:'失败',cancelled:'已取消',confirmed:'已确认',proposed:'待确认',deferred:'已暂缓',rejected:'已拒绝',active:'进行中',paused:'已暂停',completed:'已完成',closed:'已关闭'}
const dims={intuition:'直觉理解',variables:'变量关系',limits:'适用条件',application:'实际应用',derivation:'推导过程'}
const button=(id,label,icon='',cls='quiet')=>btn(id,e(label),icon,cls)
const primary=(id,label,icon)=>button(id,label,icon,'primary')
const link=(id,label,icon)=>button(id,label,icon,'text')
const openBtn=(a,title='查看原文')=>link('open:'+a.id,title,'ArrowUpRight')
const add=primary('new','新建笔记','Plus'),upload=button('upload','导入','FileUp','line')
const actions=(...items)=>'<div class="actions">'+items.join('')+'</div>'
const panel=t=>'<section class="panel">'+t+'</section>'
const group=t=>'<div class="group">'+t+'</div>'
const chipTags=a=>(a.tags||[]).map(t=>button('tag:'+encodeURIComponent(t),t,'','chip')).join('')
const clean=k=>!!k&&!['示例','样例'].includes(k)
const clock=a=>ago(Date.parse(a.updated_at))
const pick=r=>r.id+':'+r.rev
const list=(items,msg='暂无记录')=>items.length?items.map(row).join(''):empty(msg)
const name=id=>B.concepts.find(c=>c.id===id)?.title||[...B.notes,...B.stages].find(c=>c.id===id)?.title||'查看原文'
function row(a){
 return `<div class="item">${badge(icons[a.kind]||'File',a.kind)}<div class="flex1"><button class="itemTitle" data-a="open:${a.id}">${e(a.title)}</button>
 <div class="meta">${a.format==='ipynb'?'Notebook':types[a.kind]} · ${e(clock(a))} ${a.locator?' · '+e(a.locator):''} ${chipTags(a)}</div>
 ${a.summary?`<div class="abstract">${e(a.summary.replace(/^#{1,6} +/gm,'').replaceAll('**',''))}</div>`:''}</div>${ico('open:'+a.id,'ChevronRight','查看')}</div>`
}
function refs(a){
 return (a.refs||[]).map(r=>`<div class="quote"><p>${e(r.quote)}</p>
 ${link('ref:'+pick(r)+':'+encodeURIComponent(r.locator),'v'+r.rev+' · '+r.locator.replace(/^(单元 \d+) · .+$/,'$1'),'Quote')}</div>`).join('')
}
const tip=t=>'<p class="hint">'+e(t)+'</p>'
const newGoal=link('goal','添加目标','Plus')
const check=(name,label,checked=false,attrs='')=>`<label class="check"><input type="checkbox" name="${name}" ${checked?'checked':''} ${attrs}>${e(label)}</label>`
let B,editor,current,page='home',query={q:'',tag:'',kind:'',offset:0},submit,thread=uid(),dialogue=[],timer,version=0,selected='',activeRequest=false
async function api(action,d={}){
 const r=await fetch('/v2/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-ThoughtFlow':'local'},body:JSON.stringify(d)})
 const data=await r.json()
 if(!r.ok)throw Error(data.error||'操作失败')
 return data
}
function toast(t){
 const el=$('notice')
 clearTimeout(timer);el.textContent=t;el.classList.add('visible')
 timer=setTimeout(()=>el.classList.remove('visible'),4200)
}
function close(){ $('modal').close();$('modal').innerHTML='';submit=null }
function dialog(title,body,fn,label='保存'){
 const d=$('modal')
 d.innerHTML=`<div class="part"><h2>${e(title)}</h2>${ico('close','X','关闭')}</div>`+(fn?`<form id="entry">${body}${formEnd(label)}</form>`:body)
 submit=fn
 if(!d.open)d.showModal()
 d.scrollTop=0;decorate(d)
}
async function protect(){
 if(editor){await editor.flush();if(editor.isDirty())throw Error('请等待运行或保存结束')}
}
function chrome(){
 const pending=B.edges.filter(r=>r.state==='proposed'&&!r.stale).length
 const selected=current?({note:'notes',run:'lab',card:'cards',concept:'graph',stage:'history'}[current.kind]||'search'):page
 $('side').innerHTML=`<button class="brand" data-a="nav:home"><img src="./mark.svg" alt="" width="36" height="36">ThoughtFlow</button>${button('new','新建笔记','Plus','primary wide')}
 <nav>${nav.map(([k,t,i])=>btn('nav:'+k,t+(k==='graph'&&pending?' <b class="num">'+pending+'</b>':''),i,'nav '+(k===selected?'active':''))).join('')}</nav>
 <div class="local">${I('HardDrive')} 本机知识库 <small>v${e(B.version)}</small></div>`
 $('bar').innerHTML=ico('menu','Menu','展开导航','mobile')+`<span class="crumb">${nav.find(n=>n[0]===selected)?.[1]||'学习记录'}${current?'　/　'+e(current.title):''}</span>`+
 button('nav:search','搜索知识库','Search','searchBtn')+
 button('chat','问 AI','Sparkles','soft')+ico('refresh','RefreshCw','刷新')
}
function home(){
 const r=B.recommendation
 const blank=!Object.keys(B.counts).length
 const pending=B.edges.filter(a=>a.state==='proposed'&&!a.stale).length
 const hero=`<article class="hero"><div><div class="eyebrow">${I('Compass',17)} ${r?'今日推荐  /  '+r.action:blank?'第一次使用':'继续学习'}</div>
 <h2>${e(r?.question||(blank?'从一个还没想透的问题开始':'今天想弄清什么问题？'))}</h2>
 <p>${e(r?r.title+' · '+r.why:blank?'写下你的理解，或者打开时间缩放示例，看看两次讨论如何关联到同一份笔记。':'打开最近的笔记，或写下一段新的讨论。')}</p>
 ${r?actions(primary('open:'+r.target,r.kind==='stage'?'回到这段讨论':r.kind==='concept'&&r.target===r.id?'查看知识点':'打开对应笔记','BookOpen'),button('predict','写下预测','PenLine','line'),button('feedback:'+r.id+':defer','暂时搁置')):
 actions(add,blank?button('demo','体验轨迹缩放示例','FlaskConical','line'):button('stage','记录讨论','MessagesSquare','line'))}
 </div><div class="orbit" aria-hidden="true"><i></i><i></i><i></i><i></i></div></article>`
 return head('今日学习',upload+button('stage','记录讨论','MessagesSquare','line'),fmt())+hero+
 `<div class="columns"><section>${part('最近笔记',link('nav:notes','全部笔记','ChevronRight'))}${panel(list(B.notes.slice(0,4),'新建或导入 Markdown、Notebook 后会显示在这里。'))}
 ${part('最近的讨论',link('nav:history','全部讨论','ChevronRight'))}${panel(list(B.stages.slice(0,3),'可手动记录，或在设置中接入 AI。'))}</section>
 <section>${part('等待你确认','','Inbox')}${panel(`<div class="task">${link('nav:graph','图谱关系','Waypoints')}<b>${pending}</b></div><div class="task">${link('nav:history','讨论草稿','MessagesSquare')}<b>${B.drafts.length}</b></div>`)}
 ${part('能力目标',newGoal)}${panel(B.goals.filter(g=>g.state!=='closed').map(g=>goal(g)).join('')||empty('写下想独立完成的事。'))}
 ${B.paused.length?part('稍后再学')+panel(B.paused.map(a=>`<div class="task">${openBtn({id:a.parent},a.title)}${link('feedback:'+a.parent+':resume','恢复')}</div>`).join('')):''}</section></div>`
}
function goal(g){
 const buttonFor=(op,name)=>link('changeGoal:'+pick(g)+':'+op,name)
 return `<div class="goal">${tag(states[g.state])}<h3>${e(g.title)}</h3>${tip(g.body||'')}${actions(g.state==='active'?buttonFor('completed','完成')+buttonFor('paused','暂停'):buttonFor('active','启用'),buttonFor('closed','关闭'),g.parent?openBtn({id:g.parent},'回到笔记'):'')}</div>`
}
async function search(){
 const kinds=[['','全部类型'],...Object.entries(types).slice(0,7)]
 const results=await api('query',{...query,limit:31})
 return head('检索与资料',upload+add,'检索正文、代码、标题和标签。点击标签可以汇总同一主题的材料。')+
 `<form class="filters" id="find">${input('q','搜索一个概念或问题',query.q,'aria-label="检索词"')}${select('kind',kinds,query.kind,'aria-label="类型"')}${input('tag','精确标签',query.tag,'aria-label="标签"')}<button class="primary">${I('Search')} 检索</button>${button('reset','清空')}</form>`+
 (query.tag?part('专题 · '+e(query.tag),link('compare','并排核对讨论','GitCompare')):'')+
 panel(list(results.slice(0,30),'没有匹配内容，试试减少检索词或移除标签。'))+
 actions(query.offset?button('prev','上一页','ChevronLeft'):'',results.length>30?button('next','下一页','ChevronRight'):'')
}
function graphs(){
 const confirmed=B.edges.filter(a=>a.state==='confirmed'&&!a.stale)
 const items=B.concepts, ids=new Set(confirmed.flatMap(a=>[a.src,a.dst]))
 const cleanList=items.filter(c=>ids.has(c.id))
 const graph=cleanList.slice(0,18)
 const pos=id=>{const i=graph.findIndex(c=>c.id===id);return i<0?null:[135+(i%3)*232,55+Math.floor(i/3)*95]}
 const svg=graph.length?`<svg class="network" viewBox="0 0 735 ${Math.ceil(graph.length/3)*95+15}" aria-label="已确认关系">${confirmed.map(a=>{
  const x=pos(a.src),y=pos(a.dst)
  return x&&y?`<path d="M ${x} Q ${(x[0]+y[0])/2} ${(x[1]+y[1])/2-42} ${y}"/>`:''
 }).join('')}${graph.map(c=>`<g transform="translate(${pos(c.id)})" role="button" tabindex="0" data-a="open:${c.id}"><rect x="-96" y="-20" width="192" height="40" rx="13"/><text text-anchor="middle" y="5">${e(c.title.slice(0,12))}</text></g>`).join('')}</svg>`:tip('确认关系后，相连的知识点会出现在这里。')
 const edges=B.edges.map(a=>{
  const op=(v,t)=>button('decide:'+pick(a)+':'+v,t,'',v==='confirmed'?'primary':'quiet')
  return `<div class="edge">${tag(a.stale?'来源有新版':states[a.state])}
   ${actions(openBtn({id:a.src},name(a.src)),e(a.title)+' →',openBtn({id:a.dst},name(a.dst)))}
   ${tip(a.reason)}${refs(a)}${actions(...(['proposed','deferred'].includes(a.state)?
   [!a.stale?op('confirmed','确认关系'):link('analyze:'+a.refs[0].id,'重新分析','RefreshCw'),op('rejected','拒绝'),a.state==='proposed'?op('deferred','暂缓'):'']:[]),a.rev>1&&!a.updated_evidence?op('undo','撤回上次决定'):'')}</div>`
 }).join('')
 return head('知识图谱',button('link','手动关联','Link2','line')+primary('concept','新知识点','Plus'),'只展示经你确认且来源仍为当前版本的连线。点开知识点可按语境自评。')+
 panel(svg+part('独立知识点')+actions(...items.filter(c=>!ids.has(c.id)).map(c=>button('open:'+c.id,c.title,'CircleDashed','soft'))))+
 part('关系与依据',button('refresh','更新','RefreshCw'))+panel(edges||empty('尚无关系候选。可以在同一份笔记中添加两个知识点后分析。'))
}

async function history(){
 const jobs=B.jobs.map(j=>`<div class="task"><div>${tag(j.status==='succeeded'?'完成':states[j.status]||j.status)}${openBtn({id:j.target},j.reason+' · v'+j.rev)}${j.detail?tip(j.detail):''}</div>
 ${['queued','retry_wait','running'].includes(j.status)?link('cancel:'+j.id,'取消'):link('analyze:'+j.target,'重新分析')}</div>`).join('')
 return head('讨论与整理',primary('stage','记录讨论','Plus'),'每份材料单独留档。笔记停写 3 分钟后进入整理，手动分析可立即排队。')+
 (B.drafts.length?part('私有草稿')+panel(B.drafts.map(d=>`<div class="task">${e(B.clients.find(c=>c.id===d.client)?.name)} 交来的片段 ${link('draft:'+d.id,'核对内容')}</div>`).join('')):'')+
 `<div class="columns"><section>${part('阶段材料',link('type:stage','全部','ChevronRight'))}${panel(list(B.stages))}</section><section>${part('最近的任务',button('refresh','更新','RefreshCw'))}${panel(jobs||empty('暂无分析任务'))}</section></div>`+
 part('我的学习记录')+panel(list((await api('timeline')).map(a=>({...a,summary:a.body||''}))))
}
const modes=[['A','A · 手动提交'],['B','B · 每次先问'],['C','C · 自动草稿'],['D','D · 自动归档']]
function settings(){
 const cfg=B.config
 return head('设置与接入','','本地写作、检索和实验无需登录 GPT 账号。网页不验证身份，所有能访问工作台的人都能读写知识库和管理客户端。')+
 part('学习助手')+
 panel(`<form id="settings">${field('本库自动化程度',select('level',[[0,'L0 · 手动分析'],[1,'L1 · 自动分析并预览'],[2,'L2 · 保留独立整理记录'],[3,'L3 · 另提供一步学习建议']],cfg.level))}
 ${field('OpenAI 兼容模型',select('model',B.profiles.map(m=>[m,m]),cfg.model))}
 ${tip(B.endpoint?'配置地址为 '+B.endpoint:'未配置模型地址，自动整理仅使用本地摘录和关键词匹配。配置方法见 README。')}
 ${check('auto_model','允许后台分析将每份待处理材料的前 6,500 字发送到上述地址，含历史资料的手动重分析。',cfg.auto_model,B.connected?'':'disabled')}
 ${check('chat_archive','收录站内讨论。主动结束或空闲 15 分钟后，保存最近 12 轮问题及每次回答的前 800 字。',cfg.chat_archive)}
 ${tip('修改设置将取消未完成的分析任务。对话每次发送当前问题和你明确选择的引文。')}<button class="primary">保存设置</button></form>`)+
 part('MCP 客户端',actions(button('client','添加本机客户端','Plug','line'),
   B.mcp_url?primary('remote','添加远程客户端','Plus'):''))+
 panel((B.mcp_url?tip('远程接入 · Streamable HTTP')+'<pre>'+e(B.mcp_url)+'</pre>'+
   tip('每个设备或 AI 单独创建一个客户端。远程提交只生成草稿，在“讨论与整理”核对后采纳。'):
   tip('当前仅提供本机 stdio 接入。'))+
   tip('开启读取后，仍需在每份内容中授权具体版本。修订后需重新授权。')+
   (B.clients.filter(c=>c.enabled).map(c=>`<div class="task"><div>${e(c.name)}　${tag(c.resource?(c.resource===B.mcp_url?'远程':'旧入口'):'本机')} ${tag(modes.find(m=>m[0]===c.mode)[1])} ${tag(c.readable?'可逐项授权':'仅提交')}</div>${
     actions(c.resource&&c.resource===B.mcp_url?link('pair:'+c.id,'OAuth 配对码'):'',
       c.mode==='B'?link('ticket:'+c.id,'单次许可'):'',link('revoke:'+c.id,'撤销客户端'))}</div>`).join('')||empty('尚无外部客户端')))
}
function sourceBody(a){
 if(a.book)return a.book.cells.map((c,i)=>`<div class="origin" data-loc="单元 ${i+1} · ${c.id}"><small>单元 ${i+1} · ${c.id}</small>${c.cell_type==='markdown'?markdown(contents(c.source),c.attachments):'<pre>'+e(contents(c.source))+'</pre>'+showOutputs(c)}</div>`).join('')
 if(a.kind==='source')return tip('原文件校验值 SHA-256　'+a.digest)+(a.missing?.length?tip('未提取文字的位置有 '+a.missing.join('、')):'')+a.parts.map(p=>`<div class="origin" data-loc="${e(p.at)}"><small>${e(p.at)}</small><pre>${e(p.text)}</pre></div>`).join('')
 if(['note','stage','run','analysis','concept'].includes(a.kind))return (a.body||'').split(/\r?\n/).map((s,i)=>!s.trim()?'':`<div class="origin" data-loc="第 ${i+1} 行"><small>第 ${i+1} 行</small><pre>${e(s)}</pre></div>`).join('')
 return `<div class="prose">${markdown(a.body||'')}</div>`
}
async function detail(d,loc){
 const a=current=d.asset,old=a.rev!==d.latest||!!loc
 const editing=a.kind==='note'&&!old
 const grantable=!old&&['note','stage','card','concept','run','goal'].includes(a.kind)&&B.clients.some(c=>c.enabled&&c.readable)
 const citable=['note','source','stage','run','analysis','concept'].includes(a.kind)
 const bar=actions(ico('back','ChevronLeft','返回'),tag((types[a.kind]||'记录')+' · v'+a.rev),editing?`<span id="saved">已保存 · v${a.rev}</span>${button('download','下载','Download','quiet note-export')}<button class="soft" id="record-run" data-a="run" ${!a.book?'hidden':''}>${I('FlaskConical')}归档实验</button>`:'',old?link('open:'+a.id,'打开当前版'):'',
 a.kind==='card'?(!old?button('amend','修订结论','PenLine','soft'):'')+button('evidence','导出结论与出处','Download','line'):'',citable?button('card','记下结论','BookmarkPlus','line'):'',!old&&citable&&a.kind!=='analysis'?button('analyze:'+a.id,'分析本次','Sparkles','soft'):'',grantable?button('share','授权','KeyRound'):'')
 const header=editing?'<section id="edit"></section>':panel(head(a.title,'',fmt(Date.parse(a.updated_at),true))+
 actions(chipTags(a),!old&&Object.keys(types).slice(0,7).includes(a.kind)?link('retag','修改标签'):'',a.kind==='concept'?link('rate','自评理解','ClipboardCheck'):'')+
 (a.origin?tip('原讨论定位　'+a.origin.conversation_key+' / '+a.origin.segment_key+' · 修订 '+a.origin.revision):'')+
 (a.kind==='run'?tip('运行环境　'+a.environment+'　输入　'+a.params+'　记录输出 '+a.output_count+' 项')+(a.concept?openBtn({id:a.concept},'关联知识点'):''):'')+
 (a.kind==='analysis'?tip('整理方式　'+a.method):'')+
 (a.kind==='card'&&a.rev>1?actions(link('ref:'+a.id+':'+(a.rev-1)+':%E5%8E%86%E5%8F%B2','查看上一版','History'),e(a.reason||'标签更新')):'')+
 (a.kind==='goal'?goal(a):sourceBody(a))+(a.condition?tip('适用条件　'+a.condition):'')+
 (a.ratings?tip(Object.keys(dims).map(k=>dims[k]+' · '+({clear:'清楚',partial:'部分清楚',unsure:'不稳'}[a.ratings[k]]||'未评')).join('　')):'')+
 (a.refs?.length?part('来源与版本')+refs(a):'')+(a.parent&&!a.refs?.length?openBtn({id:a.parent},'回到关联内容'):''))
 const assoc=a.tags?.find(clean)
 let around=''
 if(!old&&assoc){
  const nearby=await api('query',{tag:assoc,limit:9})
  around=part('同一专题 · '+e(assoc),link('compare:'+encodeURIComponent(assoc),'核对讨论','GitCompare'))+panel(list(nearby.filter(r=>r.id!==a.id).slice(0,5),'还没有其他同标签材料。'))
 }
 const analyses=d.analyses.map(r=>`<section class="analysis">${tag(r.refs[0].rev===a.rev?r.method:'旧版本 · '+r.method)}
 <p>${e(r.body)}</p>${r.suggestion?tip('条件 · '+r.suggestion):''}${r.question?tip('再想一步 · '+r.question):''}
 ${r.names?.length&&r.refs[0].rev===a.rev?tip('候选知识点，确认后加入图谱')+actions(...r.names.filter(n=>!d.linked.some(c=>c.kind==='concept'&&c.title===n)).map(n=>button('adopt:'+r.id+':'+encodeURIComponent(n),n,'Plus','soft'))):''}${refs(r)}${openBtn(r,'查看并引用')}</section>`).join('')
 const aside=part('相关知识与记录',link('concept','加知识点','Plus'))+panel(list(d.linked,'可在此添加知识点，分别记录掌握程度。'))+around+
 (['note','source','stage','concept','run'].includes(a.kind)?part('整理结果',link('refresh','更新','RefreshCw'))+panel(analyses||empty('尚无分析结果。任务进度可在讨论与整理中查看。')):'')
 $('main').innerHTML=bar+`<div class="document ${old?'historic':''}"><div>${old?tip('只读快照 · v'+a.rev+'　当前版本为 v'+d.latest+'　'+loc):''}${header}
 ${!old&&citable?actions(link('feedback:'+a.id+':done','本轮结束','Check'),link('feedback:'+a.id+':defer','暂时搁置','Clock3'),link('goal','添加能力目标','Target')):''}</div>${!old?'<aside>'+aside+'</aside>':''}</div>`
 decorate($('main'))
 if(editing)editor=mount(a,d.linked.filter(c=>c.kind==='concept'),api,toast)
 if(loc){
  const match=[...document.querySelectorAll('[data-loc]')].find(p=>p.dataset.loc===loc)
  if(match){match.classList.add('highlight');match.scrollIntoView({block:'center'})}
 }
}
async function view(to='home',id='',rev,loc=''){
 await protect()
 const v=++version
 const [board,doc]=await Promise.all([api('board'),id?api('get',{id,rev}):null])
 if(v!==version)return
 close();editor?.dispose();editor=null;releaseCharts()
 B=board;current=doc?.asset;page=to;chrome()
 document.body.classList.remove('menu')
 $('main').className=doc?'docpage':''
 window.scrollTo(0,0)
 if(doc)return detail(doc,loc)
 let out=''
 if(to==='home')out=home()
 if(to==='notes')out=head('我的笔记',upload+add,'先写文字，插入可执行代码后自动保存为 Notebook。')+panel(list(B.notes,'在这里新建你的第一份学习笔记。'))+link('type:note','检索所有笔记','Search')
 if(to==='graph')out=graphs()
 if(to==='search')out=await search()
 if(to==='settings')out=settings()
 if(to==='history')out=await history()
 if(to==='cards')out=head('结论卡片',link('type:card','检索全部','Search'),'每条结论都保留当时的原文与版本。选中材料原文，点击「记下结论」。')+panel(list(await api('query',{kind:'card'}),'还没有卡片。打开一份笔记、讨论或实验即可记录。'))
 if(to==='lab')out=head('实验记录',upload,'打开笔记插入代码，或导入 .ipynb。只有你主动归档的观察才会成为实验记录。')+part('最近的实验笔记')+panel(list(B.notes.filter(n=>n.format==='ipynb')))+part('已归档的观察',link('type:run','全部记录'))+panel(list(B.runs))
 if(v===version)$('main').innerHTML=out
}
const reload=()=>view(page,current?.id)
const openDoc=id=>view(page,id)
const capture=()=>({target:current.id,rev:current.rev})
const titleField=(label='标题',val='')=>field(label,input('title','',val,'required maxlength="200"'))
const tagField=(val=[])=>field('专题与标签',input('tags','用逗号分隔，例如 轨迹规划，控制理论',val.join('，')))
const rawQuote=()=>field('逐字引文（同一行、段落或单元内）',area('quote','请粘贴原文中的一句话',selected.slice(0,900),3,'required maxlength="900"'))
const choices=()=>B.concepts.map(c=>[c.id,c.title+' · '+(c.parent?name(c.parent):'独立')])
const doAction=async(act,d,msg)=>{await api(act,d);await reload();if(msg)toast(msg)}
const fileToString=file=>new Promise((resolve,reject)=>{
 const reader=new FileReader()
 reader.onload=()=>resolve(reader.result.split(',')[1])
 reader.onerror=()=>reject(Error('文件读取失败'));reader.readAsDataURL(file)
})
async function uploadFiles(files){
 const ids=[],errs=[]
 for(let f of files){
  try{
   if(f.size>16*1024*1024)throw Error('当前支持 16 MiB 以内的文件')
   let r
   const data={title:f.name.replace(/\.[^.]+$/,'')||f.name}
   if(/\.ipynb$/i.test(f.name))r=await api('save',{...data,book:parseBook(await f.text())})
   else if(/\.md$/i.test(f.name))r=await api('save',{...data,body:await f.text()})
   else r=await api('upload',{name:f.name,data:await fileToString(f)})
   ids.push(r.id)
  }catch(e){errs.push(f.name+' · '+e.message)}
 }
 if(ids.length===1)await openDoc(ids[0])
 else if(ids.length){query={q:'',kind:'',tag:'',offset:0};await view('search')}
 if(errs.length)dialog('成功 '+ids.length+' 份，以下文件未导入',errs.map(tip).join(''))
}
async function compare(tag){
 const stages=await api('query',{kind:'stage',tag,limit:8})
 if(!stages.length)return dialog('专题讨论',tip('当前标签下没有讨论。可先在「记录讨论」中填写相同的标签。'))
 const docs=await Promise.all(stages.map(s=>api('get',{id:s.id})))
 dialog('对照讨论 · '+tag,tip('按归档先后排列最近 8 段材料。检查条件改变时，结论是否仍然适用。')+`<div class="compare">${docs.reverse().map(({asset:a})=>`<article>${openBtn(a,a.title)}${a.origin.claims.map(c=>`<h3>${e(c.statement)}</h3>${tip('条件　'+(c.condition||'未说明'))}${tip('依据　'+(c.basis||'待补全'))}${tip(c.refs.join(' · '))}`).join('')}${a.origin.questions.map(tip).join('')}${a.origin.open.map(tip).join('')}</article>`).join('')}</div>`)
}


function chat(){
 dialog('问 AI',tip((B.config.chat_archive?'已开启阶段收录，空闲 15 分钟后归档。':'当前对话不自动存档。')+' 每次只发送本次问题和填写的引文。')+
 `<div id="messages">${dialogue.map(([q,a])=>`<strong>${e(q)}</strong><div class="prose">${markdown(a)}</div>`).join('')}</div>`+
 (B.connected?tip(B.config.model+' · '+B.endpoint)+(current?field('引文（可选）',area('quote','从当前内容选择，最多 3000 字',selected,2,'maxlength="3000"')):'')+field('本次问题',area('question','还有哪里没想清楚？','',3,'required')):tip('尚未设置模型地址。可以先记录讨论，或按 README 配置本机模型。'))+
 actions(button('stage','手动记录','PenLine'),...(dialogue.length?[link('forget','清空对话'),B.config.chat_archive?link('archive','结束并收录'):'']:[])),
 B.connected?async d=>{
  const payload={thread,question:d.question,confirm:true}
  if(d.quote?.trim())Object.assign(payload,capture(),{quote:d.quote})
  const x=await api('chat',payload);if(payload.thread!==thread)return
  dialogue.push([d.question,x.answer]);selected=''
  if($('modal').open&&$('messages'))chat()
 }:null,'确认发送')
}
async function action(key){
 const [act,id,arg,extra]=key.split(':')
 if(act.startsWith('nb'))return editor?.action(act,id)
 if(act==='download')return editor.download()
 if(act==='menu')return document.body.classList.toggle('menu')
 if(act==='close')return close()
 if(act==='back')return view(page)
 if(act==='nav')return view(id)
 if(act==='refresh')return reload()
 if(act==='open')return openDoc(id)
 if(act==='ref')return view(page,id,+arg,decodeURIComponent(extra))
 if(['tag','type','reset'].includes(act)){
  query={q:'',kind:act==='type'?id:'',tag:act==='tag'?decodeURIComponent(id):'',offset:0}
  return view('search')
 }
 if(act==='next'||act==='prev'){query.offset+=act==='next'?30:-30;return view('search')}
 if(act==='compare')return compare(id?decodeURIComponent(id):query.tag)
 await protect()
 switch(act){
 case 'demo':return doAction('demo',{},'已加入合成示例。开始前，请先写下自己的判断。')
 case 'upload':return $('file').click()
 case 'new':return dialog('新建笔记',titleField()+field('我想搞清的问题（可选）',area('question','','',2))+tagField(),async d=>{
  const x=await api('save',{...d,tags:tags(d.tags),body:''});await openDoc(x.id);editor.action('nbEdit')
 },'开始写作')
 case 'stage':return dialog('记录一段讨论',titleField('这次讨论了什么',dialogue.at(-1)?.[0]?.slice(0,80)||'')+field('起始问题',area('question','',dialogue.at(-1)?.[0]||'',2,'required'))+field('这条结论来自',select('speaker',[['assistant','AI 回答'],['user','我的观点'],['source','参考资料'],['unknown','尚待核对']]))+
 field('阶段结论',area('statement','',dialogue.at(-1)?.[1]?.slice(0,1200)||'',3))+field('成立条件',input('condition'))+field('推理依据或反例',area('basis','','',2))+field('来源定位',input('where','文章页码、对话名称或轮次'))+field('下次要问',input('next'))+tagField(),async d=>{
  const x=await api('stage',{title:d.title,conversation_key:thread,segment_key:uid(),questions:[{text:d.question}],claims:d.statement?[{...d,refs:d.where?[d.where]:[]}]:[],open:d.next?[d.next]:[],topic_hints:tags(d.tags)})
  await openDoc(x.id)
 })
 case 'retag':return dialog('修改标签',tagField(current.tags),d=>doAction('retag',{id:current.id,base:current.rev,tags:tags(d.tags)}))
 case 'evidence':{
  const r=await api('evidence',{id:current.id,rev:current.rev})
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([r.markdown],{type:'text/markdown;charset=utf-8'}))
  a.download='ThoughtFlow-'+current.id+'-v'+current.rev+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1200)
  return
 }
 case 'adopt':{
  const name=decodeURIComponent(arg)
  return dialog('确认知识点',tip('在「'+current.title+'」下加入「'+name+'」，保留当前原文的版本与位置。')+field('我的理解（可选）',area('description')),d=>doAction('adopt',{analysis:id,name,...d}),'确认加入')
 }
 case 'amend':{
  const choices=(await api('query',{limit:100})).filter(x=>['note','run','stage','source','concept'].includes(x.kind)).map(x=>[pick(x),x.title+' · v'+x.rev])
  return dialog('修订结论 · 保留 v'+current.rev,titleField('标题',current.title)+field('修订后的结论',area('conclusion','',current.body,3,'required'))+
   field('适用条件与例外',area('condition','',current.condition,2))+field('为什么修订',input('reason','新条件、反例或实验结果','','required'))+
   field('补充来源（可选，最近的材料）',select('origin',[['','沿用现有来源'],...choices]))+
   field('新增的逐字引文',area('quote','补充来源时填写该版本的原文','',2)),async d=>{
    const [target,rev]=d.origin.split(':')
    if(!target&&d.quote)throw Error('请先选择补充来源')
    await doAction('amend',{...d,id:current.id,base:current.rev,target,rev:+rev},'已保留新旧结论与依据')
   },'保存新版本')
 }
 case 'card':return dialog('记下结论',tip('将保留「'+current.title+'」的 v'+current.rev+' 快照和原文位置。')+titleField()+rawQuote()+field('我的结论',area('conclusion','','',3,'required'))+field('适用条件与例外',area('condition','','',2))+tagField(current.tags),async d=>openDoc((await api('card',{...d,...capture(),tags:tags(d.tags)})).id))
 case 'run':{
  const cells=current.book.cells.map((c,i)=>[c,i]).filter(([c])=>c.cell_type==='code').map(([c,i])=>[c.id,'单元 '+(i+1)+' · '+contents(c.source).slice(0,60)])
  if(!cells.length)return toast('先加入可执行代码。')
  return dialog('归档我的实验',field('关联代码',select('cell',cells))+field('环境',input('environment','','浏览器 Python','required'))+
   field('输入参数',input('params','如 左侧 2 倍，右侧 3 倍','','required'))+field('观察与解释',area('observation','什么和预测不一样？','',4,'required'))+check('confirmed','我已亲自运行并核对结果。',false,'required'),async d=>openDoc((await api('run',{...d,...capture(),confirmed:!!d.confirmed})).id),'归档')
 }
 case 'concept':return dialog('添加知识点',tip(current?'语境为「'+current.title+'」。同名知识点在不同笔记中分别记录。':'将创建一个独立知识点。')+field('知识点',input('name','','','required maxlength="90"'))+field('用自己的话解释',area('description')),d=>doAction('concept',{...d,target:current?.id},'已添加'))
 case 'link':return dialog('手动确认关系',field('起点',select('x',choices()))+field('关系',select('relation',[['related_to','相关'],['requires','依赖'],['supports','支持'],['challenges','质疑']]))+field('终点',select('y',choices()))+field('引文所在笔记或讨论',select('target',[...B.notes,...B.stages].map(a=>[a.id,a.title])))+rawQuote()+field('判断理由',input('reason','','','required')),d=>doAction('link',d),'确认写入图谱')
 case 'rate':return dialog('我对「'+current.title+'」的理解',Object.entries(dims).map(([k,t])=>field(t,select(k,[['','尚未判断'],['unsure','不稳'],['partial','部分清楚'],['clear','清楚']],B.reviews[current.id]?.[k]))).join('')+field('补充依据',area('comment','','',2)),d=>doAction('feedback',{target:current.id,action:'rate',ratings:Object.fromEntries(Object.keys(dims).map(k=>[k,d[k]||null])),comment:d.comment},'已记录自评'))
 case 'predict':return dialog('写下预测',tip(B.recommendation.question)+field('我的判断',area('memo','','',4,'required')),d=>doAction('feedback',{target:B.recommendation.id,action:'predicted',memo:d.memo},'预测已记录到「讨论与整理」。'))
 case 'feedback':return doAction('feedback',{target:id,action:arg},'已更新学习安排')
 case 'decide':return doAction('decide',{items:[{id,base:+arg,action:extra}]},'已保留本次决定和依据')
 case 'analyze':{
  const a=(await api('get',{id})).asset
  await api('analyze',{id,rev:a.rev});toast('已加入队列，请在「讨论与整理」查看进度。');return
 }
 case 'cancel':return doAction('cancel',{id})
 case 'goal':return dialog('能力目标',titleField('希望独立做到什么')+field('如何判断完成',area('criteria','','',3)),d=>doAction('goal',{...d,target:current?.id}))
 case 'changeGoal':return doAction('goal',{id,base:+arg,state:extra})
 case 'remote':return dialog('添加远程客户端',field('名称',input('name','例如 个人电脑上的 OpenCode','','required maxlength="60"'))+
  tip('只接收讨论草稿。请不要发送聊天全文或敏感内容。')+check('readable','允许逐项授权读取，初始无可读材料。'),async d=>{
   const result=await api('client',{name:d.name,mode:'C',remote:true,readable:!!d.readable})
   await reload()
   dialog('连接 '+d.name,tip('Streamable HTTP 地址')+'<pre>'+e(B.mcp_url)+'</pre>'+
    tip('支持请求头的客户端使用下方配置。令牌只显示一次，请保存在设备的密钥设置里。')+
    '<pre>Authorization: Bearer '+e(result.token)+'</pre>'+
    tip('ChatGPT 请选 OAuth 动态注册。开始连接后，在本页对应客户端生成配对码，无需向 ChatGPT 发送令牌。'))
  })
 case 'pair':return dialog('OAuth 配对码',tip('只在你刚刚发起的 ThoughtFlow 授权页填写。10 分钟内有效，只可使用一次。配对成功后替换此客户端的旧 OAuth 连接。')+
  '<pre>'+e((await api('grant',{client:id,action:'pair'})).code)+'</pre>')
 case 'client':return dialog('添加本机客户端',field('名称',input('name','例如 本地研究助手','','required'))+field('阶段材料收录方式',select('mode',modes,'C'))+check('readable','允许逐项授权读取，初始无可读材料。'),async d=>{
  const result=await api('client',{...d,readable:!!d.readable});await reload();dialog('保存客户端令牌',tip('仅显示一次。请为该客户端配置环境变量 THOUGHTFLOW_CLIENT_TOKEN。')+'<pre>'+e(result.token)+'</pre>')
 },'生成令牌')
 case 'ticket':return dialog('单次许可',tip('仅用于这个客户端，10 分钟内有效。')+'<pre>'+e((await api('grant',{client:id,action:'ticket'})).ticket)+'</pre>')
 case 'revoke':if(confirm('撤销客户端令牌及其全部读取授权？'))return doAction('grant',{action:'revoke',client:id});return
 case 'share':{
  const d=await api('get',{id:current.id,rev:current.rev})
  return dialog('当前版本 · v'+current.rev,tip('授权后该客户端可搜索及读取本文本。修改后需重新授权。')+
   B.clients.filter(c=>c.readable&&c.enabled).map(c=>`<div class="task">${e(c.name)}${d.grants.includes(c.id)?button('grant:'+c.id+':unshare','撤回权限'):button('grant:'+c.id+':share','授权读取','KeyRound','line')}</div>`).join(''))
 }
 case 'grant':await api('grant',{...capture(),action:arg,client:id});return action('share')
 case 'draft':{
  if(arg)return doAction('draft',{id,action:arg})
  const x=await api('draft',{id,action:'inspect'})
  return dialog(x.title,'<pre>'+e(JSON.stringify(x,null,2))+'</pre>'+actions(primary('draft:'+id+':accept','收录'),button('draft:'+id+':drop','丢弃')))
 }
 case 'chat':return chat()
 case 'archive':case 'forget':{
  const r=await api(act==='archive'?'close-chat':'forget-chat',{thread})
  thread=uid();dialogue=[]
  if(r.id)return openDoc(r.id)
  return close()
 }
 }
}
const fail=err=>{console.error(err);if($('modal').open){$('error')?.remove();const m=document.createElement('p');m.id='error';m.textContent=err.message;$('modal').append(m);m.scrollIntoView()}else toast(err.message)}
document.addEventListener('pointerdown',ev=>{
 if(ev.target.closest('button')&&!$('modal').open)selected=String(getSelection()||'')
},true)
document.addEventListener('click',ev=>{
 if(ev.target.closest('[data-clip-code]'))return
 const b=ev.target.closest('[data-a]')
 if(!b||b.disabled)return
 action(b.dataset.a).catch(fail)
})
document.addEventListener('keydown',ev=>{
 if(ev.key==='Enter'&&ev.target.matches('g[data-a]'))action(ev.target.dataset.a).catch(fail)
 if((ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==='s'&&editor){ev.preventDefault();editor.flush().catch(fail)}
})
document.addEventListener('submit',async ev=>{
 ev.preventDefault()
 if(activeRequest)return
 const f=ev.target,d=Object.fromEntries(new FormData(f))
 const b=ev.submitter
 if(b)b.disabled=true
 activeRequest=true
 try{
  if(f.id==='entry')await submit(d)
  if(f.id==='find'){query={...d,offset:0};await view('search')}
  if(f.id==='settings')await doAction('settings',{...d,level:+d.level,auto_model:!!d.auto_model,chat_archive:!!d.chat_archive},'设置已保存')
 }catch(err){fail(err)}
 finally{activeRequest=false;if(b)b.disabled=false}
})
$('file').onchange=async ev=>{
 const files=[...ev.target.files];ev.target.value=''
 try{await uploadFiles(files)}catch(err){fail(err)}
}
window.addEventListener('beforeunload',ev=>{if(editor?.isDirty()){ev.preventDefault();ev.returnValue=''}})
view().catch(err=>{$('main').textContent=err.message})

