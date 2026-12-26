import http from 'node:http'
import { join, extname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { readFile } from 'node:fs/promises'
import { guard, Problem } from './format.mjs'
import { openLibrary } from './library.mjs'
import { prepareRoot } from './disk.mjs'
import { example } from './example.mjs'
import { link } from './links.mjs'
import { preview, saveJudgment } from './judgments.mjs'
import { reserve } from './instance.mjs'

const app = fileURLToPath(new URL('../app/', import.meta.url))
const types = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2',
  '.png': 'image/png',
}
function send(res, status, data, type = 'application/json; charset=utf-8') {
  res.writeHead(status, { 'Content-Type': type })
  res.end(Buffer.isBuffer(data) ? data : JSON.stringify(data))
}
async function payload(req, origin) {
  guard(req.headers.origin === origin && req.headers['x-fold'] === '1', '请从折页本机页面操作', 403)
  guard(/^application\/json(?:\s*;|$)/i.test(req.headers['content-type'] ?? ''), '需要 JSON', 415)
  const chunks = []
  let length = 0
  for await (const chunk of req) {
    length += chunk.length
    guard(length <= 1024 * 1024, '一次发送的文字太多了', 413)
    chunks.push(chunk)
  }
  let data
  try {
    data = JSON.parse(Buffer.concat(chunks).toString('utf8'))
  } catch {}
  guard(data && typeof data === 'object' && !Array.isArray(data), '请求格式有误')
  return data
}
async function handle(req, res, libraries, port) {
  const host = '127.0.0.1:' + port
  const origin = 'http://' + host
  res.setHeader('X-Content-Type-Options', 'nosniff')
  res.setHeader('Referrer-Policy', 'no-referrer')
  res.setHeader('Cross-Origin-Resource-Policy', 'same-origin')
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader(
    'Content-Security-Policy',
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; connect-src 'self'"
  )
  guard(
    req.headers.host === host && (!req.headers.origin || req.headers.origin === origin),
    '请使用终端里显示的本机地址',
    403
  )
  guard(['same-origin', 'none', undefined].includes(req.headers['sec-fetch-site']), '已拒绝外部页面访问', 403)
  const url = new URL(req.url, origin)
  const match = url.pathname.match(/^\/api\/(personal|demo)\/([a-z]+)$/)
  if (match) {
    const [, scope, action] = match
    const lib = await libraries[scope]()
    guard(lib, '没有这个资料库', 404)
    if (req.method === 'GET' && action === 'index') {
      return send(
        res,
        200,
        await lib.run((x) => x.index(url.searchParams.has('refresh'), url.searchParams.get('known')))
      )
    }
    guard(req.method === 'POST', '不支持的请求方式', 405)
    const data = await payload(req, origin)
    guard(data.library === lib.id, '资料库已经切换，请重新打开页面。输入内容仍在本页。', 409)
    if (action === 'record') return send(res, 200, await lib.run((x) => x.record(data)))
    if (action === 'link') return send(res, 200, await lib.run((x) => link(x, data)))
    if (action === 'preview') return send(res, 200, await lib.run((x) => preview(x, data)))
    if (action === 'save') return send(res, 200, await lib.run((x) => saveJudgment(x, data)))
    throw new Problem(404, '没有这个操作')
  }
  guard(req.method === 'GET', '不支持的请求方式', 405)
  const file = ['/', '/demo', '/demo/'].includes(url.pathname) ? 'index.html' : url.pathname.slice(1)
  guard(
    /^(?:[a-zA-Z0-9_-]+\/)*[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)+$/.test(file) && types[extname(file)],
    '页面不存在',
    404
  )
  return send(res, 200, await readFile(join(app, file)), types[extname(file)])
}
// 直接独占绑定即检查，避免先探测再占用之间的竞争。
async function bind(server, port) {
  return new Promise((resolve, reject) => {
    const onError = (error) => {
      server.off('listening', onListen)
      reject(error)
    }
    const onListen = () => {
      server.off('error', onError)
      resolve()
    }
    server.once('error', onError).once('listening', onListen)
    server.listen({ host: '127.0.0.1', port, exclusive: true })
  })
}
export async function serve({ data, port, clock } = {}) {
  guard(!port || (Number.isInteger(port) && port >= 18100 && port <= 18199), '端口应在 18100–18199 之间')
  const { root } = await prepareRoot(data)
  const release = await reserve(root)
  try {
    return await start(root, port, clock, release)
  } catch (e) {
    await release()
    throw e
  }
}
async function start(root, port, clock, release) {
  const personal = await openLibrary(join(root, 'personal'), 'personal', clock)
  let demo
  const libraries = { personal: () => personal, demo: () => (demo ??= example(root, clock)) }
  const server = http.createServer((req, res) => {
    handle(req, res, libraries, server.address()?.port).catch((error) => {
      if (error instanceof Problem) send(res, error.status, { error: error.message, ...error.extra })
      else if (error.code === 'ENOENT') send(res, 404, { error: '没有找到文件，请刷新再试。' })
      else {
        console.error('读写失败', error.code || error.name)
        send(res, 500, { error: '读写失败，请检查磁盘空间、权限和文件是否被占用。输入仍在本页。' })
      }
    })
  })
  for (let n = port || 18100; n <= (port || 18199); n++) {
    try {
      await bind(server, n)
    } catch (error) {
      if (['EADDRINUSE', 'EACCES'].includes(error.code)) continue
      throw error
    }
    let stopping
    const close = () => (stopping ??= new Promise((done) => server.close(done)).then(release))
    return { root, url: 'http://127.0.0.1:' + n, close }
  }
  throw new Problem(409, '端口已占用。请省略 --port 或选择 18100–18199 内的其他空闲端口。')
}
