import { parseArgs } from 'node:util'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { serve } from './lib/server.mjs'

try {
  const { values } = parseArgs({
    options: {
      data: { type: 'string' },
      port: { type: 'string' },
      demo: { type: 'boolean' },
      'no-browser': { type: 'boolean' },
      help: { type: 'boolean' },
    },
  })
  if (values.help) {
    console.log('node fold/start.mjs [--data 新目录] [--port 18100] [--no-browser] [--demo]')
  } else {
    if (values.port && !/^181\d\d$/.test(values.port)) throw new Error('请在 18100–18199 之间选择端口。')
    const data = values.data ? resolve(values.data) : fileURLToPath(new URL('./.local/', import.meta.url))
    const service = await serve({ data, port: Number(values.port) })
    const url = service.url + (values.demo ? '/demo/' : '/')
    console.log(
      '折页 · ThoughtFlow\n' + url + '\n资料目录  ' + service.root + '\n输入 q 并回车，或按 Ctrl+C 停止。'
    )
    if (!values['no-browser'] && process.platform === 'win32') {
      const child = spawn('rundll32.exe', ['url.dll,FileProtocolHandler', url], {
        windowsHide: true,
        stdio: 'ignore',
        detached: true,
      })
      child.on('error', () => console.log('请手动打开上面的地址。'))
      child.unref()
    }
    const input = createInterface({ input: process.stdin, terminal: false })
    let closing = false
    async function stop() {
      if (closing) return
      closing = true
      input.close()
      await service.close()
      console.log('折页已停止')
    }
    input.on('line', (line) => {
      if (line.trim().toLowerCase() === 'q') stop()
    })
    for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, stop)
  }
} catch (e) {
  console.error('未能启动折页：' + e.message)
  process.exitCode = 1
}
