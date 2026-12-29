// A missing average is a gap. Empty event counts are real zeroes.
const svgText = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')

function scale(peak) {
  const size = 10 ** Math.floor(Math.log10(peak / 3))
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(n => n * size * 3 >= peak) * size
  return Math.max(1, Math.ceil(step))
}

export function chart(host, {values, labels, ticks, narrow, axis, format, active, future, select}) {
  const w = host.clientWidth, h = host.clientHeight
  const n = values.length, monthly = !!future, last = n - 1
  const peak = Math.max(1, ...values), step = scale(peak)
  const rows = Math.min(peak, 3)
  const scales = Array.from({length:rows+1}, (_,i) => axis(step * (rows-i)))
  const context = document.createElement('canvas').getContext('2d')
  const style = getComputedStyle(host)
  context.font = [style.fontWeight, style.fontSize, style.fontFamily].join(' ')
  const textWidth = items => Math.ceil(Math.max(...items.map(s => context.measureText(s).width)))
  const left = Math.min(w * .42, textWidth(scales) + 13)
  const right = w - 9, width = right - left, bottom = h - 29, top = 14
  const x = i => monthly || !last ? left + width * (i + .5) / n : left + width * i / last
  const y = v => bottom - v / (rows * step) * (bottom - top)
  const grid = scales.map((s, i) => {
    const row = y(step * (rows - i))
    return `<path class="guide" d="M${left} ${row}H${right}"/>
      <text x="${left-9}" y="${row+4}" text-anchor="end">${svgText(s)}</text>`
  }).join('')
  if (monthly && textWidth(ticks)+6 > width/n) ticks = narrow
  const count = monthly ? n : Math.min(n, 7, Math.max(2, Math.floor(width / Math.max(54, textWidth(ticks)+15))))
  const dates = Array.from({length:count}, (_, index) => {
    const i = count === 1 ? 0 : Math.round(last * index / (count - 1))
    const align = monthly || !last ? 'middle' : i === 0 ? 'start' : i === last ? 'end' : 'middle'
    return `<text class="tick" text-anchor="${align}" x="${x(i)}" y="${h - 5}">${svgText(ticks[i])}</text>`
  }).join('')
  let marks = ''
  if (monthly) {
    const bar = Math.min(28, width / n * .66)
    marks = values.map((value, i) => {
      const height = Math.max(value ? 3 : 1, bottom - y(value))
      return `<rect class="bar${future[i] ? ' future' : ''}" rx="${Math.min(5,height/2)}"
        x="${x(i)-bar/2}" y="${bottom-height}" width="${bar}" height="${height}"/>`
    }).join('')
  } else {
    for (let i=0; i<n; i++) {
      if (values[i] == null) continue
      const start = i
      let path = `M${x(i)} ${y(values[i])}`
      while (values[i+1] != null) {
        i++
        path += ` L${x(i)} ${y(values[i])}`
      }
      marks += `<path fill="url(#wash)" d="${path} L${x(i)} ${bottom} L${x(start)} ${bottom} Z"/>
        <path d="${path}" fill="none" stroke="var(--accent)" stroke-linejoin="round" stroke-width="2.7"/>`
      if (n <= 8 || i === start) {
        for (let j=start; j<=i; j++) marks += `<circle class="spot" cx="${x(j)}" cy="${y(values[j])}" r="3.5"/>`
      }
    }
  }
  host.innerHTML = `<svg width="100%" height="100%" viewBox="0 0 ${w} ${h}" aria-hidden="true" direction="ltr">
    <defs>
      <linearGradient id="wash" x1="0" x2="0" y1="0" y2="1">
        <stop stop-color="var(--accent)" stop-opacity=".30"/><stop offset="1" stop-color="var(--accent)" stop-opacity=".01"/>
      </linearGradient>
      <pattern id="prepaid" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
        <rect width="6" height="6" fill="var(--orange)" opacity=".34"/><path stroke="var(--orange)" stroke-width="4" d="M0 0V6"/>
      </pattern>
    </defs>${grid}${dates}${marks}
    <g class="cursor"><path stroke="var(--accent)" stroke-width="1.25" stroke-dasharray="3 4"/>
      <circle r="9" fill="var(--accent)" opacity=".22"/><circle class="spot" r="5"/></g>
    </svg><output hidden></output>`
  const datesShown = [...host.querySelectorAll('.tick')]
  const boxes = datesShown.map(el=>el.getBBox())
  let edge = boxes[0].x + boxes[0].width
  for (let i=1; i<boxes.length-1; i++) {
    const {x,width} = boxes[i]
    const gap = monthly ? 3 : 8
    if (x < edge+gap || x+width > boxes.at(-1).x-gap) datesShown[i].remove()
    else edge = x+width
  }
  const tip = host.querySelector('output'), cursor = host.querySelector('.cursor')
  const bars = host.querySelectorAll('.bar')
  host.setAttribute('aria-valuemin', '1')
  host.setAttribute('aria-valuemax', n)
  let current = active ?? last
  function highlight(i, show) {
    if (!monthly && !show) {
      while (i > 0 && values[i] == null) i--
    }
    current = i
    host.setAttribute('aria-valuenow', i + 1)
    host.setAttribute('aria-valuetext', labels[i] + ' · ' + format(values[i]))
    if (monthly) {
      bars.forEach((bar, k) => bar.classList.toggle('selected', k === i))
      datesShown.forEach((tick,k)=>tick.classList.toggle('selected',k === i))
      cursor.setAttribute('visibility', 'hidden')
      select(i)
      return
    }
    const px = x(i), py = y(values[i])
    cursor.querySelectorAll('circle').forEach(dot=>dot.setAttribute('visibility',values[i] == null?'hidden':'visible'))
    cursor.setAttribute('transform', `translate(${px} ${py})`)
    cursor.querySelector('path').setAttribute('d', show ? `M0 ${top-py}V${bottom-py}` : '')
    tip.hidden = !show
    if (!show) return
    tip.textContent = labels[i] + ' · ' + format(values[i])
    tip.style.left = Math.max(0, Math.min(px - tip.offsetWidth/2, w - tip.offsetWidth)) + 'px'
    tip.style.top = (py > tip.offsetHeight + 13 ? py-tip.offsetHeight-13 : py+13) + 'px'
  }
  const point = event => {
    const pos = (event.clientX - host.getBoundingClientRect().left - left) / width
    const index = monthly ? Math.floor(pos * n) : Math.round(pos * last)
    return Math.max(0, Math.min(index, last))
  }
  host.onpointerdown = event => {
    if (event.button !== 0) return
    host.setPointerCapture(event.pointerId)
    highlight(point(event), true)
  }
  host.onpointermove = event => {
    if (event.buttons || (!monthly && event.pointerType === 'mouse')) highlight(point(event), true)
  }
  host.onpointerleave = event => {
    if (!monthly && event.pointerType === 'mouse') highlight(last, false)
  }
  host.onblur = () => { if (!monthly) highlight(last, false) }
  host.onkeydown = event => {
    const keys = {ArrowLeft:current-1, ArrowDown:current-1, ArrowRight:current+1, ArrowUp:current+1,
      Home:0, End:last, Escape:active ?? last}
    if (!Object.hasOwn(keys, event.key)) return
    event.preventDefault()
    highlight(Math.min(last, Math.max(0, keys[event.key])), event.key !== 'Escape')
  }
  highlight(current, false)
}
