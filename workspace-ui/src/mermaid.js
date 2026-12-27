import DOMPurify from 'dompurify'

// Mermaid needs real browser layout to measure labels. Keep its working DOM
// outside the workspace, with no same-origin access, forms, images or fetch.
let frame, ready
function renderer() {
  if (frame) return ready
  frame = document.createElement('iframe')
  frame.setAttribute('sandbox', 'allow-scripts')
  frame.setAttribute('aria-hidden', 'true')
  frame.tabIndex = -1
  frame.style.cssText = 'position:fixed;left:-200vw;top:0;width:100vw;visibility:hidden;border:0'
  frame.srcdoc = `<!doctype html>
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'unsafe-inline'">
    <div id="diagram"></div>
    <script src="/vendor/mermaid.js"></script>
    <script src="/vendor/mermaid-frame.js"></script>`
  // A sandbox has an opaque origin. Only transfer the initial port with "*".
  // The diagram text itself travels over that port, never a window broadcast.
  const { port1, port2 } = new MessageChannel()
  ready = new Promise((resolve) => {
    frame.onload = () => {
      frame.onload = null
      frame.contentWindow.postMessage('connect', '*', [port2])
      resolve(port1)
    }
  })
  document.body.append(frame)
  return ready
}

function draw(text) {
  return new Promise((resolve, reject) => {
    const channel = renderer()
    const timer = setTimeout(() => {
      channel.then((port) => port.close())
      frame.remove()
      frame = ready = null
      reject(Error('图表绘制超时，请刷新或简化图表后重试。'))
    }, 20000)
    channel.then((port) => {
      port.onmessage = ({ data }) => {
        clearTimeout(timer)
        port.onmessage = null
        if (data.error) reject(Error(data.error))
        else resolve(data.svg)
      }
      port.postMessage(text)
    })
  })
}

// Treat the result as an inert image. Never insert diagram markup, click
// handlers or Mermaid's bindFunctions into a note or an unapproved draft.
function diagramImage(markup) {
  const fragment = DOMPurify.sanitize(markup, {
    USE_PROFILES: { svg: true, svgFilters: true },
    FORBID_TAGS: ['a', 'image', 'foreignObject'],
    FORBID_ATTR: ['href', 'xlink:href'],
    RETURN_DOM_FRAGMENT: true,
  })
  const svg = fragment.querySelector('svg')
  const box = svg?.viewBox.baseVal
  if (!box?.width || !box.height) throw Error('无法读取图表尺寸，请检查源码。')
  svg.setAttribute('width', Math.ceil(box.width))
  svg.setAttribute('height', Math.ceil(box.height))
  const blob = new Blob([new XMLSerializer().serializeToString(svg)], { type: 'image/svg+xml' })
  return {
    url: URL.createObjectURL(blob),
    width: Math.ceil(box.width),
    height: Math.ceil(box.height),
    alt: svg.querySelector('title')?.textContent || 'Mermaid 图表',
  }
}

// The source preview replaces its entire DOM after each edit. Reuse unchanged
// diagrams, serialize the shared renderer and skip obsolete queued previews.
const active = new Map()
let queue = Promise.resolve()
function acquire(text) {
  let item = active.get(text)
  if (!item) {
    item = { users: 0, text }
    item.result = queue.then(async () => {
      if (!item.users) return
      try {
        return diagramImage(await draw(text))
      } catch (error) {
        return { error: error.message }
      }
    })
    queue = item.result.then(() => {})
    active.set(text, item)
  }
  item.users++
  return item
}

customElements.define('tf-mermaid', class extends HTMLElement {
  async connectedCallback() {
    const view = this.querySelector('.tf-diagram-view')
    const text = this.querySelector('pre > code')?.textContent
    const fail = (message) => {
      view.classList.add('tf-diagram-error')
      view.textContent = message
      this.querySelector('details').open = true
    }
    if (!text?.trim()) return fail('请填写 Mermaid 图表源码。')
    if (text.length > 50000) return fail('图表超过 5 万字符，已保留源码。')
    if (/<\s*(?:img|image)\b|@\{[^}]*?\bimg\s*:|@import\b|\burl\s*\(\s*[^#\s]/i.test(text))
      return fail('图表不支持加载外部图片或样式，已保留源码。')
    const item = this.item = acquire(text)
    const result = await item.result
    if (!this.isConnected || item !== this.item) return
    if (result.error) return fail(result.error)
    const image = new Image()
    image.className = 'tf-diagram'
    image.alt = result.alt
    image.width = result.width
    image.height = result.height
    image.onerror = () => fail('图表无法显示，请查看源码。')
    image.src = result.url
    view.replaceChildren(image)

    // Wide graphs start at a readable scale with local horizontal scrolling.
    const fit = document.createElement('button')
    fit.type = 'button'
    fit.hidden = true
    fit.textContent = '适应宽度'
    fit.onclick = () => {
      fit.textContent = image.classList.toggle('fit') ? '原始大小' : '适应宽度'
    }
    this.querySelector('.tf-copy').before(fit)
    this.resize = new ResizeObserver(([entry]) => {
      fit.hidden = entry.contentRect.width >= result.width
    })
    this.resize.observe(view)
  }

  disconnectedCallback() {
    this.resize?.disconnect()
    const item = this.item
    this.item = null
    if (!item) return
    item.users--
    // A single innerHTML assignment disconnects old blocks before attaching replacements.
    queueMicrotask(() => {
      if (item.users || active.get(item.text) !== item) return
      active.delete(item.text)
      item.result.then((image) => {
        if (image?.url) URL.revokeObjectURL(image.url)
      })
    })
  }
})
