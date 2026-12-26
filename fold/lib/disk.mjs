// 所有输入路径均在服务端构造。正文所在目录不接受联接、软链接或多重硬链接。
import { lstat, mkdir, open, readdir, readFile, realpath, link, unlink } from 'node:fs/promises'
import { join, resolve, dirname, parse, sep } from 'node:path'
import { randomUUID } from 'node:crypto'
import { guard, Problem, uuid } from './format.mjs'

export async function inspect(path) {
  try {
    return await lstat(path)
  } catch (e) {
    if (e.code === 'ENOENT') return null
    throw e
  }
}
export async function directory(path, create = false) {
  const stat = await inspect(path)
  if (!stat && create) {
    try {
      await mkdir(path)
    } catch (e) {
      if (e.code !== 'EEXIST') throw e
    }
    return directory(path)
  }
  guard(
    stat?.isDirectory() && !stat.isSymbolicLink(),
    '目录已移动或是链接，已停止操作。请检查折页数据目录。',
    409
  )
  return stat
}
export async function plain(path) {
  const stat = await inspect(path)
  guard(
    !stat || (stat.isFile() && stat.nlink === 1 && !stat.isSymbolicLink()),
    '已跳过链接或非常规文件。请使用普通 Markdown 文件。',
    409
  )
  return stat
}
export async function utf8(path) {
  const stat = await plain(path)
  if (!stat) return ''
  const bytes = await readFile(path)
  try {
    return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes)
  } catch {
    throw new Problem(409, '文件并非有效的 UTF-8，已保留原件。请先在外部编辑器转换编码。')
  }
}
export async function append(path, text) {
  await plain(path)
  const handle = await open(path, 'a', 0o600)
  try {
    await handle.writeFile(text, 'utf8')
    await handle.sync()
  } finally {
    await handle.close()
  }
}
// 新文件只在完整落盘后出现。link 的目标已存在时不会覆盖它。
export async function createNew(path, text) {
  const temp = join(dirname(path), '.' + randomUUID() + '.tmp')
  const handle = await open(temp, 'wx', 0o600)
  try {
    try {
      await handle.writeFile(text, 'utf8')
      await handle.sync()
    } finally {
      await handle.close()
    }
    try {
      await link(temp, path)
    } catch (e) {
      if (e.code === 'EEXIST') throw new Problem(409, '目标文件已存在，未覆盖。请刷新后重试。')
      if (!['EPERM', 'ENOSYS', 'EOPNOTSUPP', 'ENOTSUP'].includes(e.code)) throw e
      // 不支持硬链接的卷仍以独占方式创建，决不替换已有文件。
      const out = await open(path, 'wx', 0o600)
      try {
        await out.writeFile(text, 'utf8')
        await out.sync()
      } finally {
        await out.close()
      }
    }
  } finally {
    await unlink(temp).catch(() => {})
  }
}
export async function prepareRoot(location, kind = 'fold') {
  const path = resolve(location)
  const { root } = parse(path)
  guard(path !== root, '请指定一个独立空目录')
  let current = root
  for (const part of path.slice(root.length).split(sep).filter(Boolean)) {
    current = join(current, part)
    await directory(current, true)
  }
  const marker = join(path, '.fold.json')
  const markerStat = await plain(marker)
  if (!markerStat) {
    guard(
      (await readdir(path)).length === 0,
      '此目录已有其他文件。请另选一个空目录，不会导入或改写已有资料。',
      409
    )
    await createNew(marker, JSON.stringify({ kind, format: 1, id: randomUUID() }) + '\n')
  }
  const info = await checkRoot(path, kind)
  return { root: await realpath(path), id: info.id }
}
export async function checkRoot(root, kind, id) {
  await directory(root)
  let info
  try {
    info = JSON.parse(await utf8(join(root, '.fold.json')))
  } catch {}
  guard(
    info?.kind === kind && info.format === 1 && uuid.test(info.id) && (!id || id === info.id),
    '资料库标记已变化，已停止读写。请找回原目录后重启折页。',
    409
  )
  return info
}
