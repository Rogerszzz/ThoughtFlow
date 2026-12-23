import {
  forceSimulation,
  forceCenter,
  forceManyBody,
  forceCollide,
  forceLink,
  forceX,
  forceY,
} from 'd3-force'
import { btn, esc, icon } from './ui.js'
import { leaf } from './model.js'

const views = new Map()
const limit = 420
const size = (n) => 5.5 + Math.min(8, Math.sqrt(n.adjacent.size) * 2.4)
const clamp = (v, min, max) => Math.max(min, Math.min(max, v))

export function mapPanel(model, focus = null, large = false) {
  const local = !!focus
  const total = local ? 1 + focus.adjacent.size : model.nodes.length
  const dirs = model.dirs.slice(0, 5)
  return `<section class="panel map ${local ? 'mini' : ''} ${large ? 'max' : ''}">
    <header><div class="map-heading"><h2>${local ? '局部图谱' : '知识图谱'}</h2>
      <small>${total} 篇笔记${local ? '' : ' · ' + model.edges.length + ' 条关联'}</small></div>
      ${btn(large ? 'home' : 'graph', large ? 'Minimize2' : 'Maximize2', large ? '返回首页' : '展开图谱', large ? '收起' : local ? '' : '展开')}</header>
    <div class="plane">
      ${
        total
          ? `<svg class="net" role="group" aria-label="笔记关系图，可以拖动、缩放和打开笔记"></svg>
      <div class="map-tools">
        ${btn('zoom-out', 'Minus', '缩小')}<button class="pct" data-action="fit" aria-label="适应画布">100%</button>
        ${btn('zoom-in', 'Plus', '放大')}<i></i>${btn('fit', 'Scan', '复位图谱')}</div>
      <div class="map-tip" hidden></div>
      ${total > limit ? `<span class="cap">显示关联最多的 ${limit} 篇，搜索可查全部</span>` : ''}
      ${
        local
          ? ''
          : `<div class="legend">${dirs.map((dir) => `<span title="${esc(dir)}"><i style="background:${model.nodes.find((n) => n.dir === dir).color}"></i>${esc(leaf(dir))}</span>`).join('')}
        ${model.dirs.length > dirs.length ? `<span>另 ${model.dirs.length - dirs.length} 个目录</span>` : ''}</div>`
      }`
          : `<div class="first"><div class="first-art">${icon('Waypoints')}</div><h2>写下第一篇笔记</h2>
        <p>在这里新建，或把 Markdown 文件放进 <code>knowledge/</code>。<br>用 <code>[[笔记名]]</code> 连接不同的主题。</p>
        ${btn('new', 'Plus', '新建第一篇笔记', '新建笔记', 'primary')}</div>`
      }
    </div>
  </section>`
}

function layout(model, focus, vertical) {
  const selected = model.nodes
    .filter((n) => !focus || n === focus || focus.adjacent.has(n.id))
    .sort((a, b) => Number(b === focus) - Number(a === focus) || b.adjacent.size - a.adjacent.size)
    .slice(0, limit)
  const ids = new Set(selected.map((n) => n.id))
  const edges = model.edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => ({ ...e }))
  const groups = [...new Set(selected.map((n) => n.dir))]
  const spread = Math.max(125, Math.sqrt(selected.length) * 38)
  const points = selected.map((n, i) => {
    const a = (groups.indexOf(n.dir) * 2 * Math.PI) / groups.length - 2.45
    const group = groups.length === 1 || focus ? 0 : spread
    const gx = Math.cos(a) * group,
      gy = Math.sin(a) * group
    const fields = focus && n === focus ? { fx: 0, fy: 0 } : {}
    return { ...n, x: gx + Math.cos(i * 2.4) * 55, y: gy + Math.sin(i * 2.4) * 55, gx, gy, ...fields }
  })
  forceSimulation(points)
    .stop()
    .force(
      'link',
      forceLink(edges)
        .id((n) => n.id)
        .distance(focus ? 125 : 100)
        .strength(0.37)
    )
    .force('repel', forceManyBody().strength(-1150))
    .force('collide', forceCollide(44))
    .force('x', forceX((n) => n.gx).strength(vertical ? 0.16 : 0.075))
    .force('y', forceY((n) => n.gy).strength(vertical ? 0.07 : 0.12))
    .force('center', forceCenter(0, 0))
    .tick(180)
  return { points, edges }
}

export function attachMap(plane, model, focus, open) {
  const svg = plane.querySelector('.net')
  if (!svg) return () => {}
  const compact = !!focus
  const vertical = plane.clientHeight > 1.25 * plane.clientWidth
  const { points, edges } = layout(model, focus, vertical)
  const key = (focus?.id || 'global') + '/' + vertical
  const cam = views.get(key) || { zoom: 1, x: 0, y: 0, offsets: new Map() }
  if (views.size > 40) views.delete(views.keys().next().value)
  views.set(key, cam)
  const tip = plane.querySelector('.map-tip')
  svg.innerHTML =
    `<g class="lines">${edges.map(() => '<line/>').join('')}</g>` +
    points
      .map(
        (n) => `<g class="point" data-id="${n.id}" tabindex="0" role="link" aria-label="${esc(n.path)}"
       style="color:${n.color}"><circle class="halo"/><circle class="dot"/><circle fill="transparent" r="16"/>
       <text>${esc(n.title.length > 21 ? n.title.slice(0, 20) + '…' : n.title)}</text></g>`
      )
      .join('')
  const lines = svg.querySelectorAll('line')
  svg.querySelectorAll('.point').forEach((el, i) => {
    const point = points[i]
    point.el = el
    point.label = el.querySelector('text')
    point.labelWidth = point.label.getComputedTextLength()
  })
  const xs = points.map((n) => n.x),
    ys = points.map((n) => n.y)
  const left = Math.min(...xs),
    right = Math.max(...xs),
    top = Math.min(...ys),
    bottom = Math.max(...ys)
  let hover, frame, width, height, cx, cy
  function paint() {
    frame = 0
    width = plane.clientWidth
    height = plane.clientHeight
    cx = width / 2
    cy = (height - (compact ? 34 : 48)) / 2
    const inset = Math.min(width * 0.155, compact ? 62 : 100)
    const sx = (width - 2 * inset) / Math.max(right - left, 210)
    const sy = (cy * 2 - (compact ? 68 : 105)) / Math.max(bottom - top, 190)
    const z = cam.zoom
    plane.querySelector('.pct').textContent = Math.round(z * 100) + '%'
    for (const p of points) {
      const move = cam.offsets.get(p.id) || { x: 0, y: 0 }
      p.px = cx + cam.x + (move.x + (p.x - (left + right) / 2) * sx) * z
      p.py = cy + cam.y + (move.y + (p.y - (bottom + top) / 2) * sy) * z
      p.r = size(p) * clamp(Math.sqrt(z), 0.68, 1.45) * (compact ? 0.72 : 1)
      p.el.setAttribute('transform', `translate(${p.px} ${p.py})`)
      p.el.classList.toggle('dim', !!hover && hover !== p && !hover.adjacent.has(p.id))
      p.el.classList.toggle('hot', p === hover || p.id === focus?.id)
      p.el.firstElementChild.setAttribute('r', p.r + 5)
      p.el.children[1].setAttribute('r', p.r)
    }
    edges.forEach(({ source: a, target: b }, i) => {
      const line = lines[i]
      for (const [k, v] of Object.entries({ x1: a.px, y1: a.py, x2: b.px, y2: b.py }))
        line.setAttribute(k, v)
      const touches = hover === a || hover === b
      line.setAttribute('class', hover ? (touches ? 'active' : 'dim') : '')
      if (touches) line.style.stroke = hover.color
      else line.style.stroke = ''
    })
    const boxes = points.map((p) => [p.px - p.r, p.py - p.r, p.px + p.r, p.py + p.r])
    const sorted = hover ? [hover, ...points.filter((p) => p !== hover)] : points
    for (const p of sorted) {
      const half = p.labelWidth / 2 + 3,
        gap = p.r + 13
      const choices = [
        [0, gap],
        [0, -gap],
        [half + gap - 7, 0],
        [-half - gap + 7, 0],
      ]
      let shown = false
      for (const [dx, dy] of choices) {
        const x = p.px + dx,
          y = p.py + dy
        const rect = [x - half, y - 9, x + half, y + 9]
        if (
          p !== hover &&
          (rect[0] < 2 ||
            rect[1] < 2 ||
            rect[2] > width - 2 ||
            rect[3] > height - 3 ||
            boxes.some((b) => rect[0] < b[2] && rect[2] > b[0] && rect[1] < b[3] && rect[3] > b[1]))
        )
          continue
        boxes.push(rect)
        p.label.setAttribute('x', dx)
        p.label.setAttribute('y', dy)
        shown = true
        break
      }
      p.label.style.display = shown ? '' : 'none'
    }
    tip.hidden = !hover
    if (hover) {
      tip.textContent = hover.path + ' · ' + hover.adjacent.size + ' 条关联'
      tip.style.left = clamp(hover.px - tip.offsetWidth / 2, 5, width - tip.offsetWidth - 5) + 'px'
      tip.style.top = (hover.py < 60 ? hover.py + 44 : hover.py - 55) + 'px'
    }
  }
  const queue = () => {
    if (!frame) frame = requestAnimationFrame(paint)
  }
  function zoom(factor, x = cx, y = cy) {
    const z = clamp(cam.zoom * factor, 0.32, 5),
      ratio = z / cam.zoom
    cam.x = (cam.x + cx - x) * ratio + x - cx
    cam.y = (cam.y + cy - y) * ratio + y - cy
    cam.zoom = z
    queue()
  }
  const hit = (target) => points.find((p) => p.id === target.closest('[data-id]')?.dataset.id)
  svg.onwheel = (e) => {
    e.preventDefault()
    const rect = svg.getBoundingClientRect()
    zoom(Math.exp(-clamp(e.deltaY, -120, 120) * 0.0026), e.clientX - rect.left, e.clientY - rect.top)
  }
  const fingers = new Map()
  let drag
  const center = () => {
    const [u, v] = [...fingers.values()]
    return { x: (u.x + v.x) / 2, y: (u.y + v.y) / 2, d: Math.max(1, Math.hypot(u.x - v.x, u.y - v.y)) }
  }
  svg.onpointerdown = (e) => {
    if (e.button !== 0) return
    fingers.set(e.pointerId, { x: e.clientX, y: e.clientY })
    svg.setPointerCapture(e.pointerId)
    drag = { startX: e.clientX, startY: e.clientY, node: hit(e.target), moved: fingers.size > 1 }
    svg.classList.add('drag')
  }
  svg.onpointermove = (e) => {
    const last = fingers.get(e.pointerId)
    if (!last || !drag) {
      hover = hit(e.target)
      queue()
      return
    }
    const prev = fingers.size > 1 ? center() : null
    fingers.set(e.pointerId, { x: e.clientX, y: e.clientY })
    if (prev) {
      const next = center(),
        rect = svg.getBoundingClientRect()
      cam.x += next.x - prev.x
      cam.y += next.y - prev.y
      zoom(next.d / prev.d, next.x - rect.left, next.y - rect.top)
    } else {
      if (Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) > 4) drag.moved = true
      if (!drag.moved) return
      const dx = e.clientX - last.x,
        dy = e.clientY - last.y
      if (drag.node) {
        const pos = cam.offsets.get(drag.node.id) || { x: 0, y: 0 }
        cam.offsets.set(drag.node.id, { x: pos.x + dx / cam.zoom, y: pos.y + dy / cam.zoom })
      } else {
        cam.x += dx
        cam.y += dy
      }
    }
    hover = null
    queue()
  }
  svg.onpointerup = svg.onpointercancel = (e) => {
    fingers.delete(e.pointerId)
    if (fingers.size) {
      drag.node = null
      drag.moved = true
      return
    }
    svg.classList.remove('drag')
    const node = drag && !drag.moved && drag.node
    drag = null
    if (node && e.type === 'pointerup') open(node.id)
  }
  svg.onpointerleave = svg.onfocusout = () => {
    hover = null
    queue()
  }
  svg.onfocusin = (e) => {
    hover = hit(e.target)
    queue()
  }
  svg.onkeydown = (e) => {
    if (['Enter', ' '].includes(e.key) && hit(e.target)) {
      e.preventDefault()
      open(hit(e.target).id)
    }
  }
  plane.querySelector('.map-tools').onclick = (e) => {
    const action = e.target.closest('button')?.dataset.action
    if (action === 'fit') {
      cam.zoom = 1
      cam.x = cam.y = 0
      cam.offsets.clear()
      queue()
    } else if (action) zoom(action === 'zoom-in' ? 1.25 : 0.8)
  }
  const observer = new ResizeObserver(queue)
  observer.observe(plane)
  paint()
  return () => {
    observer.disconnect()
    cancelAnimationFrame(frame)
  }
}
