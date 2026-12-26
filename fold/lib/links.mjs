import { append, utf8 } from './disk.mjs'
import { roles, guard, checkId, uuid, localStamp } from './format.mjs'
import { join } from 'node:path'
const actions=[...roles,'dismiss','reset']
const filename='对照关系.jsonl'
export async function links(root,warnings) {
  const latest=new Map()
  const lines=(await utf8(join(root,filename))).split('\n')
  let bad=0
  for(const line of lines) {
    if(!line.trim()) continue
    try {
      const event=JSON.parse(line)
      if(!uuid.test(event.a)||!uuid.test(event.b)||!actions.includes(event.role)) throw new Error()
      latest.set([event.a,event.b].sort().join('/'),event)
    } catch { bad++ }
  }
  if(bad) warnings.push(`对照关系中有 ${bad} 行无法读取，未修改文件。`)
  return [...latest.values()]
}
export async function link(lib,data) {
  const {a,b,role,aRev,bRev}=data
  guard(checkId(a)!==checkId(b) && actions.includes(role),'请选两条不同的记录和对照关系')
  const {entries}=await lib.scan()
  const x=lib.requireSource(entries,a,aRev)
  const y=lib.requireSource(entries,b,bRev)
  guard(x.kind==='note' && y.kind==='note','判断笔记保留原有的引用关系')
  const event={a,b,aRev,bRev,role,at:localStamp(lib.clock())}
  await append(join(lib.root,filename),'\n'+JSON.stringify(event)+'\n')
  return event
}
