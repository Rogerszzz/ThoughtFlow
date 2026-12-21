import {notebooks,contents,pythonBook,language} from './books.js'
import {e,I,btn,ico,badge,tag,empty,markdown,ago,head} from './view.js'

const msg=txt=>`<small class="nb-msg">${e(txt)}</small>`
const textResult=(v,err=false)=>`<pre class="nb-output-text ${err?'nb-error':''}">${e(String(v).replace(/\x1b\[[\d;?]*[a-zA-Z]/g,'').slice(0,100000))}${String(v).length>100000?'\n… 完整内容保留在文件中':''}</pre>`
export function showOutputs(c){
 return (c.outputs||[]).slice(0,150).map(o=>{
  if(o.output_type==='stream')return textResult(contents(o.text),o.name==='stderr')
  if(o.output_type==='error')return textResult((Array.isArray(o.traceback)?o.traceback.join('\n'):'')||[o.ename,o.evalue].join(' · '),true)
  const d=o.data||{}
  for(const type of ['image/png','image/jpeg','image/webp','image/gif']){
   const data=contents(d[type]).replace(/\s/g,'')
   if(data&&/^[\w/+]+=*$/.test(data))return `<img class="nb-plot" loading="lazy" src="data:${type};base64,${data}" alt="代码运行图像">`
  }
  for(const key of ['text/markdown','text/latex'])if(d[key])return `<div class="prose">${markdown(contents(d[key]))}</div>`
  if(d['text/plain'])return textResult(contents(d['text/plain']))
  return msg('已保留此输出。请在 Jupyter 中查看交互内容。')
 }).join('')+(c.outputs?.length>150?msg('其余输出保留在文件中。'):'')
}
export function paperHeading(n){
 return `<div class="nb-heading"><input id="nb-title" aria-label="笔记标题" maxlength="120" placeholder="未命名笔记" value="${e(n.title)}">
 <label>${I('Tags',17)}<input id="nb-tags" value="${e(n.tags.join('，'))}" aria-label="专题与标签" maxlength="160" placeholder="添加专题或标签，用逗号分隔"></label></div>`
}
export function toolbar(n,standalone=false){
 const b=notebooks.get(n.id),py=!b||pythonBook(b)
 return `<div class="nb-toolbar" role="toolbar" aria-label="笔记工具">
 ${btn('nbPick','插入'+I('ChevronDown',14),'Plus','quiet add-trigger')}
 ${py?btn('nbAdd:code','可执行代码','CodeXml','soft live-add'):btn('nbAdd:code','代码','CodeXml','soft live-add')}
 <i></i><div class="writing-extra">${ico('nbAdd:formula','Braces','插入公式')}${ico('nbAdd:image','Image','插入图片')}</div>
 <div class="edit-history">${ico('nbUndo','RotateCcw','撤销','square doc-undo')}${ico('nbRedo','RefreshCw','重做','square doc-redo')}</div>
 <div class="nb-runtime push">${py?btn('nbAll','运行全部','Play','quiet nb-all')+btn('nbStop','停止','Square','quiet danger nb-stop'):''}
 ${btn('nbInfo',`<span id="nb-engine">${py?'Python 3':e(language(b))}</span>`,'Cpu','quiet','内核信息')}${py?ico('nbRestart','RefreshCcw','重启内核'):''}</div>
 ${standalone?'':btn('nbDone','完成','Check','text inline-done')}
 </div>`
}
export function workBody(n,standalone=false){
 const b=notebooks.get(n.id)
 if(n.kind==='notebook'&&!b)return empty('未读到本地副本。请检查浏览器存储或重新导入。')
 return `${toolbar(n,standalone)}
 ${!b||n.kind!=='notebook'?'':!pythonBook(b)?msg('当前语言支持阅读与编辑。请下载并在对应的 Jupyter 内核中运行。'):n.imported?msg('已保留原文件的输出。请仅运行来源可信的代码。'):''}
 <div class="nb-list" id="nb-list"></div>
 <div class="nb-foot">${btn('nbEnd:markdown','文字','Plus','quiet')}${btn('nbEnd:code','代码实验','CodeXml','quiet')}${btn('nbEnd:menu','更多','Ellipsis','quiet')}
 <small class="push nb-keys">Shift + Enter 运行并前进</small></div>`
}
