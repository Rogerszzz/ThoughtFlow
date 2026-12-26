import hljs from 'highlight.js/lib/core'
import nginx from 'highlight.js/lib/languages/nginx'
import python from 'highlight.js/lib/languages/python'
import c from 'highlight.js/lib/languages/c'
import cpp from 'highlight.js/lib/languages/cpp'
import matlab from 'highlight.js/lib/languages/matlab'
import bash from 'highlight.js/lib/languages/bash'
import shell from 'highlight.js/lib/languages/shell'
import powershell from 'highlight.js/lib/languages/powershell'
import cmake from 'highlight.js/lib/languages/cmake'
import makefile from 'highlight.js/lib/languages/makefile'
import dockerfile from 'highlight.js/lib/languages/dockerfile'
import json from 'highlight.js/lib/languages/json'
import yaml from 'highlight.js/lib/languages/yaml'
import ini from 'highlight.js/lib/languages/ini'
import xml from 'highlight.js/lib/languages/xml'
import javascript from 'highlight.js/lib/languages/javascript'
import typescript from 'highlight.js/lib/languages/typescript'
import css from 'highlight.js/lib/languages/css'
import sql from 'highlight.js/lib/languages/sql'
import markdown from 'highlight.js/lib/languages/markdown'
import diff from 'highlight.js/lib/languages/diff'
import csharp from 'highlight.js/lib/languages/csharp'
import dos from 'highlight.js/lib/languages/dos'

// A single offline language list for Vditor, the picker and all Markdown views.
const catalog = [
  ['nginx', 'Nginx', nginx, 'nginxconf'],
  ['python', 'Python', python, 'py'],
  ['c', 'C', c, 'h'],
  ['cpp', 'C++', cpp, 'c++', 'cxx', 'hpp', 'cc'],
  ['matlab', 'MATLAB', matlab],
  ['bash', 'Bash', bash, 'sh', 'zsh'],
  ['shell', 'Shell', shell, 'console'],
  ['powershell', 'PowerShell', powershell, 'ps1', 'pwsh'],
  ['cmake', 'CMake', cmake],
  ['makefile', 'Makefile', makefile, 'make'],
  ['dockerfile', 'Dockerfile', dockerfile, 'docker'],
  ['json', 'JSON', json],
  ['yaml', 'YAML', yaml, 'yml'],
  ['ini', 'INI', ini],
  ['toml', 'TOML', ini],
  ['xml', 'XML', xml],
  ['html', 'HTML', xml],
  ['javascript', 'JavaScript', javascript, 'js'],
  ['typescript', 'TypeScript', typescript, 'ts'],
  ['css', 'CSS', css],
  ['sql', 'SQL', sql],
  ['markdown', 'Markdown', markdown, 'md'],
  ['diff', 'Diff', diff, 'patch'],
  ['csharp', 'C#', csharp, 'c#', 'cs'],
  ['bat', 'Batch', dos, 'dos'],
  ['', '纯文本', null, 'plain', 'plaintext', 'text', 'txt'],
]
const byName = new Map()
export const languages = catalog.map(([id, label, grammar, ...aliases]) => {
  if (grammar) hljs.registerLanguage(id, grammar)
  const entry = { id, label, aliases }
  for (const name of [id, label, ...aliases]) byName.set(name.toLowerCase(), entry)
  return entry
})
export const language = (name) => byName.get(name.normalize('NFKC').toLowerCase())
export const hints = [...byName.keys()].filter((name) => name && name !== '纯文本')

// Detection is opt-in and advisory. Do not guess while typing or on page load.
export function suggestLanguage(text) {
  if (!text.trim()) return
  const best = hljs.highlightAuto(text.slice(0, 4096))
  if (best.relevance >= 3 && best.relevance > (best.secondBest?.relevance ?? 0))
    return language(best.language)
}

// No guessing on unlabelled, unsupported or unusually large samples.
// Returning '' lets markdown-it escape the original text.
export function highlight(text, name) {
  const id = language(name)?.id
  if (!id || text.length > 50000) return ''
  try {
    const grammar = id === 'shell' && !/^\s*[$#%>]\s/m.test(text) ? 'bash' : id
    return hljs.highlight(text, { language: grammar, ignoreIllegals: true }).value
  } catch {
    return ''
  }
}
