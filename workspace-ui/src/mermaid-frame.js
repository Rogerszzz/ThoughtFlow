// This classic script runs only inside the opaque-origin rendering frame.
// Accept source over a private port, never as part of the frame's HTML.
const engine = globalThis.mermaid
if (engine) {
  engine.initialize({
    startOnLoad: false,
    securityLevel: 'strict',
    suppressErrorRendering: true,
    htmlLabels: false,
    fontFamily: 'system-ui, sans-serif',
    theme: 'base',
    themeVariables: {
      primaryColor: '#e7f5ef',
      primaryBorderColor: '#38846f',
      primaryTextColor: '#153f37',
      lineColor: '#4f726b',
      secondaryColor: '#e5eff9',
      tertiaryColor: '#faf5e9',
    },
    // Diagram directives must not change the renderer's policy or inject styles.
    // Optional keys are absent from the default config. Keep labels as SVG text.
    secure: [...Object.keys(engine.mermaidAPI.getConfig()), 'htmlLabels', 'dompurifyConfig', 'themeCSS'],
  })
}
let serial = 0
window.addEventListener('message', ({ source, ports, data }) => {
  if (source !== parent || !ports[0] || data !== 'connect') return
  ports[0].onmessage = render
}, { once: true })

async function render({ target: port, data }) {
  const root = document.getElementById('diagram')
  try {
    if (!engine) return port.postMessage({ error: '图表组件加载失败，请刷新后重试。' })
    const { svg } = await engine.render('tfDiagram' + ++serial, data, root)
    port.postMessage({ svg })
  } catch (error) {
    const line = /(?:on line|at line)\s+(\d+)/i.exec(error.message)?.[1]
    port.postMessage({ error: line
      ? `Mermaid 语法错误，请检查图表第 ${line} 行附近。`
      : '无法绘制 Mermaid 图表，请检查图表类型和语法。' })
  } finally {
    root.replaceChildren()
  }
}
