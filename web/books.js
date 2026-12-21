import {uid} from './model.js'
export const notebooks=new Map()
export const contents=v=>Array.isArray(v)?v.join(''):typeof v==='string'?v:''
export const sourceText=b=>b.cells.map(c=>contents(c.source)).join('\n\n')
export const newCell=(cell_type='code',source='')=>({
 id:uid(),cell_type,metadata:{},source,...(cell_type==='code'?{execution_count:null,outputs:[]}:{}),
})
export const blankBook=()=>({
 cells:[newCell('markdown'),newCell()],
 metadata:{kernelspec:{name:'python3',display_name:'Python 3',language:'python'},language_info:{name:'python'}},
 nbformat:4,nbformat_minor:5
})
export function parseBook(raw){
 let b
 try{b=JSON.parse(raw.replace(/^\uFEFF/,''))}catch{throw Error('文件内容不是有效的 Notebook JSON。')}
 if(b?.nbformat!==4||!Array.isArray(b.cells))throw Error('请使用 Jupyter 4.x 笔记格式（nbformat 4）。')
 if(b.cells.length>3000)throw Error('每篇最多支持 3000 个单元。')
 const multiline=v=>typeof v==='string'||Array.isArray(v)&&v.every(k=>typeof k==='string')
 const obj=v=>!!v&&typeof v==='object'&&!Array.isArray(v)
 const ids=new Set()
 if(!obj(b.metadata))b.metadata={}
 if(!Number.isInteger(b.nbformat_minor))b.nbformat_minor=5
 for(const [i,c] of b.cells.entries()){
  if(!obj(c)||!['markdown','code','raw'].includes(c.cell_type)||!multiline(c.source))throw Error('第 '+(i+1)+' 个单元格式有误，请检查原文件。')
  if(!obj(c.metadata))c.metadata={}
  if(b.nbformat_minor>=5&&(typeof c.id!=='string'||!/^[a-zA-Z0-9_-]{1,64}$/.test(c.id)||ids.has(c.id)))c.id=uid()
  ids.add(c.id)
  if(c.cell_type==='code'){
   if(c.outputs==null)c.outputs=[]
   if(!Array.isArray(c.outputs)||!c.outputs.every(obj))throw Error('第 '+(i+1)+' 个单元的输出格式有误。')
   if(!Number.isInteger(c.execution_count))c.execution_count=null
  }
 }
 return b
}
export const language=b=>String(b.metadata?.language_info?.name||b.metadata?.kernelspec?.language||b.metadata?.kernelspec?.name||'python').slice(0,40)
export const pythonBook=b=>/^python(?:3(?:\.\d+)*)?$/i.test(language(b))
