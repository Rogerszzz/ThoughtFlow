import { createServer } from 'node:net'
import { join } from 'node:path'
import { hash, Problem } from './format.mjs'

// 锁的生命周期由操作系统管理，不用保存进程号，也不探测或终止其他进程。
export async function reserve(root) {
  const path = process.platform === 'win32' ? root.toLowerCase() : root
  const key = 'fold-' + hash(path).slice(0, 30)
  const name =
    process.platform === 'win32'
      ? '\\\\.\\pipe\\' + key
      : process.platform === 'linux'
        ? '\0' + key
        : join(root, '.fold.sock')
  const lock = createServer((socket) => socket.destroy())
  try {
    await new Promise((resolve, reject) => {
      lock.once('error', reject)
      lock.listen({ path: name, exclusive: true }, () => {
        lock.off('error', reject)
        resolve()
      })
    })
  } catch (error) {
    if (['EADDRINUSE', 'EACCES'].includes(error.code))
      throw new Problem(
        409,
        '这个折页目录已在使用，或当前用户无法取得独占访问。请使用已打开的终端地址，或换一个空目录。'
      )
    throw error
  }
  return () => new Promise((done) => lock.close(done))
}
