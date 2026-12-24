import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync,existsSync} from 'node:fs'
import {uid} from '../web/model.js'
import {notebooks,parseBook} from '../web/books.js'
import {assemble,makeSheet,splitText,pack,freshBlock} from '../web/blocks.js'
import {docFields} from '../web/editor.js'
import {markdown} from '../web/view.js'
import {chartSpec} from '../web/visuals.js'
const data=file=>JSON.parse(readFileSync(new URL(file,import.meta.url)))
test('http_workspace_ids',()=>{
 const descriptor=Object.getOwnPropertyDescriptor(crypto,'randomUUID')
 try{
  Object.defineProperty(crypto,'randomUUID',{value:undefined,configurable:true})
  const ids=Array.from({length:32},uid)
  assert.equal(new Set(ids).size,ids.length)
  for(const id of ids)assert.match(id,/^[a-f0-9]{32}$/)
 }finally{
  if(descriptor)Object.defineProperty(crypto,'randomUUID',descriptor)
  else delete crypto.randomUUID
 }
})
test('long_markdown',()=>{
 const prose='## 原问题\r\n\r\n一段完整正文 🌿\r\n\r\n```python\r\nprint(1)\r\n\r\nprint(2)\r\n```\r\n\r\n$$\r\nu=t/T\r\n$$\r\n\r\n'+('三段式笔记示例'.repeat(90)+'\r\n\r\n').repeat(20)
 const sheet=makeSheet({id:'test',text:prose,kind:'note'})
 assert.equal(assemble(sheet.rows).text,prose)
 assert.equal(sheet.rows.filter(r=>r.source.includes('print(')).length,1)
 assert.equal(sheet.rows.filter(r=>r.source.includes('$$')).length,1)
 const saved=docFields(sheet)
 assert.equal(saved.body,prose)
 assert.deepEqual(splitText(saved.body,'old',saved.blocks).map(p=>p.id),sheet.rows.map(c=>c.id))
 const c=freshBlock('code','knowledge')
 sheet.rows.splice(2,0,c)
 sheet.mixed=true
 const {book}=docFields(sheet)
 assert.ok(book.cells.length>6)
 assert.equal(book.cells.find(x=>x.cell_type==='code').metadata.thoughtflow_topic,'knowledge')
 assert.equal(book.cells.filter(x=>x.cell_type==='markdown').map(x=>x.source).join(''),prose)
})
test('roundtrip',()=>{
 const book=parseBook(JSON.stringify(data('../examples/B01.ipynb')))
 const c=book.cells.find(c=>c.cell_type==='code')
 c.outputs=[{output_type:'stream',text:'test',name:'stdout'}]
 book.metadata.custom={flag:true}
 book.cells[0].attachments={'sample.png':{'image/png':'YWJj'}}
 notebooks.set('test',book)
 const copied=pack(makeSheet({id:'test',kind:'notebook'}))
 assert.deepEqual(copied.metadata,book.metadata)
 assert.deepEqual(copied.cells.map(c=>c.id),book.cells.map(c=>c.id))
 assert.deepEqual(copied.cells.find(x=>x.id===c.id).outputs,c.outputs)
 assert.deepEqual(copied.cells[0].attachments,book.cells[0].attachments)
})
test('renderers',()=>{
 const output=markdown('$$x^2$$\n\n<img src=1 onerror=alert()>\n\n![示意](attachment:test.png)',{'test.png':{'image/png':'YWJj'}})
 assert.match(output,/katex/)
 assert.doesNotMatch(output,/<img src=1/)
 assert.match(output,/data:image\/png/)
 assert.match(markdown('```mermaid\ngraph TD\n A-->B\n```'),/data-viz="mermaid"/)
 assert.equal(chartSpec('{"labels":["A","B"],"series":[{"data":[2,3]}]}').type,'line')
 assert.throws(()=>chartSpec('{"type":"unknown"}'))
})
test('kernel_assets',()=>{
 const base='../web/kernel/'
 const index=data(base+'pyodide-lock.json').packages
 const seen=new Set()
 function check(name){
  if(seen.has(name))return
  seen.add(name)
  assert.ok(existsSync(new URL(base+index[name].file_name,import.meta.url)))
  index[name].depends.forEach(check)
 }
 check('numpy')
 check('matplotlib')
})

