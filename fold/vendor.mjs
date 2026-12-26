// 只有开发者更新离线渲染组件时才需要 npm，用户无需编译或安装包。
import { readFile, writeFile, mkdir, readdir, copyFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
const here = fileURLToPath(new URL('./', import.meta.url))
const dep = name => join(here, 'node_modules', name)
const output = join(here,'app','vendor')
await mkdir(join(output,'fonts'), {recursive:true})
for (const name of ['katex','markdown-it']) {
  await copyFile(join(dep(name),'LICENSE'), join(output,name+'.LICENSE.txt'))
  const file = name+'.min.js'
  const source = await readFile(join(dep(name),'dist',file), 'utf8')
  await writeFile(join(output,file), source.replace(/\n?\/\/# sourceMappingURL=.*$/m, '').trimEnd()+'\n')
}
const katex = join(dep('katex'),'dist')
const css = await readFile(join(katex,'katex.min.css'),'utf8')
await writeFile(join(output,'katex.min.css'),css.replace(/,url\([^)]+\.(?:woff|ttf)\) format\("[^"]+"\)/g,'').trimEnd()+'\n')
for (const name of await readdir(join(katex,'fonts'))) {
  if (name.endsWith('.woff2')) await copyFile(join(katex,'fonts',name),join(output,'fonts',name))
}
