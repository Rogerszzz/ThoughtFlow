// Notebook and discussion IDs must also work on HTTP origins without randomUUID.
export const uid=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),
 b=>b.toString(16).padStart(2,'0')).join('')
export const getNodes=s=>s.nodes
export const hasNode=(s,n,id)=>n.nodes.includes(id)&&Object.hasOwn(s.nodes,id)
