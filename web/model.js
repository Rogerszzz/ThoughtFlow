export const uid=()=>crypto.randomUUID().replaceAll('-','')
export const getNodes=s=>s.nodes
export const hasNode=(s,n,id)=>n.nodes.includes(id)&&Object.hasOwn(s.nodes,id)
