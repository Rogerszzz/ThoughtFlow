import { escape as h, paragraph } from './ink.mjs'
import { icon } from './icons.mjs'
import { button, tool, roles, dayLabel, stamp, closeText } from './ui.mjs'
import { questionOf, labels, searchItems } from './recall.mjs'

const titles={journal:'随手记',questions:'问题簿',book:'判断册'}
const date = at => {
  const value = new Date(at)
  return `${value.getMonth()+1} 月 ${value.getDate()} 日　星期${'日一二三四五六'[value.getDay()]}`
}
const brand=`<div class="logo"><img src="/mark.svg" alt="" width="37" height="37"><strong>折页</strong></div>`
function navigation(s) {
  const pages=[['journal','write'],['questions','question'],['book','book']]
  const roots=s.entries.filter(x=>x.kind==='note' && questionOf(x) && s.recall.links(x.id).length)
  return `<aside id="rail">
    ${brand}
    <nav aria-label="主导航">
      <button type="button" data-action="search" class="search" aria-label="搜索">${icon('search')}<span>搜索</span> <kbd>Ctrl K</kbd></button>
      ${pages.map(([key,name])=>button(key,name,titles[key],s.page===key?'nav active':'nav')).join('')}
    </nav>
    ${roots.length && !s.demo?`<div class="rail-threads"><p>最近对照</p>${roots.slice(0,4).map(x=>`<button data-action="thread" data-id="${x.id}"><span></span><b>${h(questionOf(x))}</b></button>`).join('')}</div>`:''}
    <div class="rail-end">
      <a href="${s.demo?'/':'/demo/'}" class="nav demo-switch" aria-label="${s.demo?'回到个人库':'跨日演练'}">${icon(s.demo?'exit':'play')}<span>${s.demo?'回到个人库':'跨日演练'}</span></a>
      ${button('locate','disk',s.demo?'虚构演示库':'本机资料库','nav')}
    </div>
  </aside>`
}
function composer(s) {
  const ref=s.reply?.item
  return `<form id="compose">
    ${s.parked.length?button('parked','retry','切换到另一条未保存的草稿','light'):''}
    ${ref?`<div class="reply"><div class="reply-head">${roles(s.reply.role,'reply','补记关系')}<span>${stamp(ref)}</span>${tool('cancel-reply','close','取消关联')}</div><p>${closeText(ref.text)}</p></div>`:''}
    <textarea id="entry" aria-label="随手记" rows="3" placeholder="${ref?'补上一条新观察，原话会一直保留。':'此刻，你在想什么？'}" maxlength="40000" spellcheck="false">${h(s.draft)}</textarea>
    <div id="preview" hidden></div>
    <div class="composer-bar">
      ${tool('formula','formula','插入公式')+tool('code','code','插入代码块')+tool('link','link','引用本地资料')+tool('preview','eye','预览 Markdown')}
      <span class="stretch"></span><kbd>Ctrl ↵</kbd><button class="primary" id="submit" ${s.draft.trim()?'':'disabled'}>${ref?'补记':'记下'} ${icon('save',16)}</button>
    </div>
  </form>`
}
function blankCover() {
  return `<span class="eyebrow">${icon('history',17)} 再想一次</span>
    <h2>换个条件，<br>答案会变吗？</h2>
    <p>先写下你的判断，再翻开过去的依据。</p>
    <a class="demo-link" href="/demo/">用五分钟走过三周 ${icon('next',16)}</a>`
}
function cover(s) {
  const item=s.page==='book'?s.entries.find(x=>x.kind==='judgment'):s.cue
  if(!item) return blankCover()
  const question=questionOf(item)
  const count=s.recall.links(item.id).length
  const copy=question?(count?'先给一个新条件，再展开沿途留下的依据。':'现在可以补一条观察，或给这个问题换一个条件。'):'把这句话留作起点。下次做判断时，可以回来对照。'
  return `<div class="eyebrow">${icon('history',17)} ${h(dayLabel(item.at,s.now))} · ${question?'再想一次':'第一处线索'} ${s.questions.length>1 && s.page!=='book'?tool('shuffle','retry','换一道问题'):''}</div>
    <h2>${closeText(question||item.text,78)}</h2><p>${copy}</p>
    <div class="cover-actions">${button('study','split','换个条件','primary',item.id)}${button(count?'thread':'reply',null,count?'看对照':'补观察','quiet',item.id)}</div>`
}
function hint(s) {
  const tip=s.tip
  if(!tip) return ''
  const other=tip.item
  return `<section class="recall">
    <div class="eyebrow">${icon('link',16)} ${dayLabel(other.at,s.now)}也提到「${h(tip.words.join('、'))}」${tool('dismiss','close','忽略这次关联',other.id)}</div>
    <p>${closeText(questionOf(other)||other.text,120)}</p>
    <div class="group">${button('compare-tip','split','对照两句','light',other.id)}${button('choose-tip',null,'手选原话','quiet',tip.latest.id)}</div>
  </section>`
}
export function row(s,item,showDate=false) {
  const links=s.recall.links(item.id)
  const parent=item.ref && s.recall.byId.get(item.ref)
  const edge=links.find(x=>x.item.id===parent?.id)
  const revised=links.some(x=>x.role==='corrects'&&!x.reverse)
  return `<article class="row" id="n-${item.id}">
    <header><time>${showDate?stamp(item):item.at.slice(11,16)}</time>
      ${item.kind==='judgment'?'<span class="badge">判断</span>':revised?'<span class="badge">有修订</span>':questionOf(item)?'<span class="badge">疑问</span>':''}
      <span class="stretch"></span>
      ${tool('locate','files','查看磁盘原文',item.id)}
    </header>
    ${parent&&edge?`<button class="parent-line" data-action="thread" data-id="${parent.id}">${icon('link',14)}${labels[edge.role]} · ${closeText(parent.text,50)}</button>`:''}
    ${item.kind==='judgment'?`<h3>${h(item.question)}</h3>${item.condition?`<p class="condition">${closeText(item.condition)}</p>`:''}${paragraph(item.answer)}`:paragraph(item.text)}
    <footer>${item.kind==='judgment'?button('judgment','book','展开判断','quiet',item.id):button('reply','plus','接着记','quiet',item.id)}
      ${button('study','split','换个条件','quiet',item.id)}
      ${button('thread','link',links.length?links.length+' 条对照':'找对照','quiet',item.id)}
    </footer>
  </article>`
}
function empty(s) {
  const [heading,detail]={
    journal:['从一句话开始','一个疑问、一条观察，或一句暂时没想明白的话。<br>不需要标题，记下后就可以离开。'],
    questions:['这里留给还想再问一次的事','随记中的问句会自动出现在这里。<br>没有问号的原话也可以直接「换个条件」。'],
    book:['留住判断，也留住依据','从一条随记点「换个条件」。<br>只有你预览并确认的判断才会进入这里。']
  }[s.page]
  return `<section class="first"><div class="mini-line"></div><h3>${heading}</h3><p>${detail}</p>${s.page==='journal'?'':button('journal','write','去记一句','light')}</section>`
}
function question(s,x) {
  const links=s.recall.links(x.id)
  return `<article id="n-${x.id}" class="question-row">
    <span class="hint">${stamp(x)} ${links.length?' · '+links.length+' 条对照':''}</span>
    <h3>${h(questionOf(x))}</h3>
    <div class="group">${button('study','split','换个条件','light',x.id)}${button('thread','link','看对照','quiet',x.id)}${button('reply','plus','接着记','quiet',x.id)}</div>
  </article>`
}
export function timeline(s) {
  const items=s.page==='questions'?s.questions:s.entries.filter(x=>x.kind===(s.page==='book'?'judgment':'note'))
  if(!items.length) return empty(s)
  const entries=s.filter?searchItems(items,s.filter):items
  if(!entries.length) return '<p class="first">没有匹配的记录，换个词试试。</p>'
  let day=''
  return entries.slice(0,s.max).map(x=>{
    if(s.page==='questions') return question(s,x)
    const key=x.at.slice(0,10)
    const title=key===day?'':`<h3 class="day">${key===s.now.slice(0,10)?'今天':key.replaceAll('-',' / ')}</h3>`
    day=key
    return title+row(s,x)
  }).join('')+(entries.length>s.max?button('more','down','更早的记录','light load'):'')
}
function demoIntro(s) {
  const scenario=s.scenarios?.[s.scenario]
  const item=s.recall.byId.get(scenario?.id)
  if(!item) return ''
  const links=s.recall.links(item.id).filter(x=>x.item.kind==='note')
  return `<div class="demo-intro">
    <div class="tabs">${s.scenarios.map((x,i)=>button('scenario',null,x.label,i===s.scenario?'light':'flat',i)).join('')}</div>
    <div class="demo-scene">
      <div><span class="tag">三周前 · 提问</span><h2>${h(questionOf(item))}</h2></div>
      <div><span class="tag">随后 · ${links.length} 条记录</span><p>测量、观察和不同意见先折在背面。</p></div>
      <div><span class="tag now">今天 · 新条件</span><h3>${h(scenario.change)}</h3></div>
      <div class="group">${button('try','split','先做判断','primary',item.id)}${button('thread','eye','直接看原话','quiet',item.id)}</div>
    </div>
  </div>`
}
export function desk(s) {
  const guide=s.demo && s.page==='journal' && s.guide && s.scenarios?.length
  const heading=guide?'用五分钟，走过三周':titles[s.page]
  const side=guide?`<span class="eyebrow">${icon('fold',17)} 折页演练</span><h2>先想，再翻开。</h2><p>所有情境都来自虚构的跨日记录。你的练习只保存在演示库。</p>${button('unguided','write','自由试用演示库','light')}`:cover(s)
  return `${navigation(s)}<main>${s.demo?`<div class="demo-line">${icon('play',16)} 虚构演示库 <a href="/">回到个人库 ${icon('next',15)}</a></div>`:''}
    <div class="top"><h1>${heading}</h1>${s.page==='journal'&&!guide?`<div class="date">${date(s.now)}</div>`:''}
    ${s.demo && !guide?button('guided','play','继续演练','light'):''}</div>
    ${s.warnings.map(w=>`<p class="warning">${h(w)}</p>`).join('')}
    <div class="grid"><section id="paper">
      ${guide?demoIntro(s):`${s.page==='journal'?composer(s)+hint(s):`<input class="filter" type="search" id="filter" aria-label="筛选${heading}" placeholder="筛选${heading}…" value="${h(s.filter)}">`}<div id="list">${timeline(s)}</div>`}
    </section>
    <aside id="side"><section class="cover"><img src="/hills.svg" alt="" width="420" height="194"><div class="cover-inner">${side}</div></section></aside>
    </div>
  </main>`
}
