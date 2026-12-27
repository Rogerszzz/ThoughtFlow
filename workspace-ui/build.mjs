import { build } from 'esbuild'
import { mkdir, rm, copyFile, cp, readdir, readFile, writeFile } from 'node:fs/promises'

const vd = 'node_modules/vditor/dist'
const katex = 'node_modules/katex/dist'
await rm('dist', { recursive: true, force: true })
await mkdir('dist/vendor/dist/js/highlight.js/styles', { recursive: true })
for (const [from, to] of [
  ['index.html', 'index.html'],
  [vd + '/index.min.js', 'vendor/vditor.js'],
  [vd + '/index.css', 'vendor/vditor.css'],
  [vd + '/js/icons/ant.js', 'vendor/icons.js'],
  [vd + '/js/lute/lute.min.js', 'vendor/lute.js'],
  [vd + '/js/mermaid/mermaid.min.js', 'vendor/mermaid.js'],
  ['src/mermaid-frame.js', 'vendor/mermaid-frame.js'],
  [vd + '/js/i18n/zh_CN.js', 'vendor/zh.js'],
  [vd + '/css/content-theme/light.css', 'vendor/light.css'],
  [vd + '/js/highlight.js/styles/github.min.css', 'vendor/dist/js/highlight.js/styles/github.min.css'],
  [katex + '/contrib/mhchem.min.js', 'vendor/mhchem.js'],
  [katex + '/katex.min.css', 'vendor/katex.css'],
])
  await copyFile(from, 'dist/' + to)
await cp(katex + '/fonts', 'dist/vendor/fonts', { recursive: true })
await build({
  entryPoints: ['src/app.js'],
  outdir: 'dist',
  bundle: true,
  target: 'es2022',
  minify: true,
  legalComments: 'eof',
})

// Keep the distribution usable with no CDN. Include licenses for shipped packages.
const { packages } = JSON.parse(await readFile('package-lock.json'))
// Vditor ships Mermaid inside its own distribution, outside the npm dependency tree.
const notices = ['mermaid 11.17.2', await readFile('src/mermaid.LICENSE.txt', 'utf8')]
for (const [folder, spec] of Object.entries(packages)) {
  if (!folder || spec.dev) continue
  const files = (await readdir(folder)).filter((f) => /^licen[sc]e(\.|$)/i.test(f))
  notices.push(folder.slice('node_modules/'.length) + ' ' + spec.version)
  for (const file of files) notices.push(await readFile(folder + '/' + file, 'utf8'))
}
await writeFile('dist/licenses.txt', notices.join('\n\n'))
console.log('ThoughtFlow · 已生成本地网页和 Vditor 资源')
