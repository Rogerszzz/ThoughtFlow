import {paragraphOffsets} from './view.js'
import {newCell,contents,notebooks,blankBook} from './books.js'
import {uid} from './model.js'

// Editable paragraphs are finer-grained than notebook cells. Offsets live
// next to the Markdown or in cell metadata, never in the user's prose.
const validId=id=>typeof id==='string'&&/^[\w-]{1,64}$/.test(id)
const md=c=>c.cell_type==='markdown'
const data=c=>contents(c.source)
const breaks=(text)=>[...new Set([0,...paragraphOffsets(text)])].filter(x=>x<text.length||x===0)
function layout(text,spans){
 let pos=0
 if(!Array.isArray(spans)||!spans.length)return
 if(spans.length>12000)return
 const seen=new Set()
 for(const span of spans){
  if(!Array.isArray(span)||!validId(span[0])||seen.has(span[0])||!Number.isInteger(span[1])||!Number.isInteger(span[2])||span[2]<0||span[1]<0||span[1]>span[2])return
  seen.add(span[0])
  pos+=span[2]
 }
 if(pos===text.length)return spans
}
export function splitText(text,base='m',spans=null){
 const saved=layout(text,spans),offsets=saved?[]:breaks(text)
 if(offsets.length>1&&!text.slice(0,offsets[1]).trim())offsets.splice(1,1)
 let cur=0
 const pieces=saved||offsets.map((start,i)=>{
  const end=offsets[i+1]??text.length
  const len=text.slice(start,end).match(/\s*$/)[0].length
  return [i?base.slice(0,49)+'-'+start.toString(36):base,end-start-len,end-start]
 })
 return pieces.map(([id,len,step])=>{
  const main=text.slice(cur,cur+len),gap=text.slice(cur+len,cur+step)
  cur+=step
  return {...newCell('markdown',main),id,gap}
 })
}
export function assemble(rows){
 let text=''
 const spans=[]
 rows.forEach((r,i)=>{
  const src=data(r),next=rows[i+1]
  const end=r.gap??(next?'\n\n':'')
  const gap=next&&end===''?'\n\n':end
  text+=src+gap
  spans.push([r.id,src.length,src.length+gap.length])
 })
 return {text,spans}
}
export function makeSheet(n){
 const saved=notebooks.get(n.id)
 if(n.kind==='notebook'&&!saved)return null
 const rows=[]
 const base=saved||blankBook()
 if(n.kind==='notebook'){
  const used=new Set()
  base.cells.forEach((original,i)=>{
   const id=validId(original.id)?original.id:'old-'+n.id+'-'+i
   const c={...original,id,metadata:{...original.metadata}}
   const parts=md(c)?splitText(data(c),id,c.metadata.thoughtflow_parts):[c]
   for(const p of parts){
    if(used.has(p.id))p.id=uid()
    used.add(p.id)
    if(md(c)){
     p.metadata={...c.metadata};delete p.metadata.thoughtflow_parts
     if(c.attachments)p.attachments=c.attachments
     p.group=id
    }
    rows.push(p)
   }
  })
 }else{
  const parts=splitText(n.text,'m-'+n.id,n.blockMap)
  const images=new Map((saved?.cells||[]).map(c=>[c.id,c.attachments]))
  for(const p of parts){if(images.has(p.id))p.attachments=images.get(p.id);rows.push(p)}
 }
 if(!rows.length)rows.push(newCell('markdown'))
 return {base,rows,mixed:n.kind==='notebook',initial:n.text,initialTitle:n.title,initialDate:n.updated}
}
const attached=r=>!!r.attachments&&Object.keys(r.attachments).length>0
// Keep imported cells separate. For a prose document, group paragraphs by
// section rather than emitting hundreds of single-paragraph Jupyter cells.
export function pack(sheet){
 const cells=[],ids=new Set()
 let batch=[],size=0
 function emit(){
  if(!batch.length)return
  const {text,spans}=assemble(batch),{gap,group,separate,...first}=batch[0]
  const metadata={...first.metadata}
  if(spans.length>1||batch[0].gap)metadata.thoughtflow_parts=spans
  const c={...first,source:text,metadata}
  if(attached(first))c.attachments={...first.attachments}
  cells.push(c)
  batch=[];size=0
 }
 for(const row of sheet.rows){
  if(!md(row)){emit();cells.push({...row,metadata:{...row.metadata}});continue}
  const last=batch.at(-1)
  if(last&&(row.group!==last.group||row.metadata.thoughtflow_observation!==last.metadata.thoughtflow_observation||row.attachments!==last.attachments||!row.group&&(size+data(row).length>1900||/^#{1,6}\s/m.test(data(row))||row.separate)))emit()
  batch.push(row)
  size+=data(row).length
 }
 emit()
 for(const c of cells){if(ids.has(c.id))c.id=uid();ids.add(c.id)}
 return {...sheet.base,cells}
}
export const templates={
 markdown:'',heading:'## ',formula:'$$\n\n$$',snippet:'```python\n\n```',
 mermaid:'```mermaid\nflowchart LR\n    A[问题] --> B[假设]\n    B --> C[实验]\n    C --> D[结论]\n```',
 chart:'```chart\n{\n  "type": "line",\n  "title": "实验对比",\n  "labels": ["1", "2", "3", "4"],\n  "series": [\n    {"name": "实测值", "data": [1, 3, 4, 6]}\n  ]\n}\n```'
}
export function freshBlock(type,topic){
 const c=newCell(type==='code'?'code':'markdown',templates[type]||'')
 if(topic&&type==='code')c.metadata.thoughtflow_topic=topic
 return c
}
export function textSafeForSplit(row){
 return md(row)&&!attached(row)&&!/^(\s{0,3}([`~]{3}|\$\$|>|\\\[|[-*+]\s|\d+[.)]\s|\|)| {4}|\t)/m.test(data(row))&&!/\n\s*:?-{3,}\s*\|/.test(data(row))
}
