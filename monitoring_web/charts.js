// Preserve empty time buckets. A break must never be shown as zero traffic.
export function plot(box, data, series, unit, locale, missing) {
  const {start, now, step, points} = data
  const fmt = new Intl.NumberFormat(locale, {maximumFractionDigits: 2})
  const time = stamp => new Date(stamp * 1000).toLocaleString(locale, now - start > 86400
    ? {day:'2-digit', month:'2-digit'} : {hour:'2-digit', minute:'2-digit', hour12:false})
  const font = parseFloat(getComputedStyle(box).fontSize)
  const w = Math.max(175, box.clientWidth), h = 146, left = Math.max(44,font*3.1), right = w - 9
  const x = t => left + (Math.max(start,t) - start) / (now-start) * (right-left)
  const values = points.flatMap(p => series.map(([k]) => p[k])).filter(Number.isFinite)
  if (!values.length) {
    box.innerHTML = `<div class="blank">${missing}</div>`
    return
  }
  const max = Math.max(1, ...values)
  const round = 10 ** Math.floor(Math.log10(max))
  const top = Math.ceil(max / round) * round
  const y = n => h - (h-10)*n/top
  const axis = Array.from({length:5}, (_,i) => {
    const n = i*top/4
    return `<path d="M${left} ${y(n)}H${right}" stroke="var(--line)" stroke-dasharray="3 4"/>
      <text x="${left-8}" y="${y(n)+4}" text-anchor="end">${fmt.format(n)}</text>`
  }).join('')
  const marks = w < 16*font ? 2 : w < 360 ? 3 : 5
  const times = Array.from({length:marks}, (_,i) => {
    const stamp = start + i*(now-start)/(marks-1)
    return `<text x="${x(stamp)}" y="169" text-anchor="${!i?'start':i===marks-1?'end':'middle'}">${time(stamp)}</text>`
  }).join('')
  const lines = series.map(([field,,color],i) => {
    let chunks = [], prior = 0
    for (const p of points) {
      if (!Number.isFinite(p[field])) continue
      if (p.stamp - prior > step || !chunks.length) chunks.push([])
      chunks.at(-1).push([x(p.stamp), y(p[field])])
      prior = p.stamp
    }
    const ink = `var(--${color})`
    return `<defs><linearGradient id="wash${i}" x2="0" y2="1">
      <stop stop-color="${ink}" stop-opacity=".29"/><stop offset="1" stop-color="${ink}" stop-opacity=".01"/>
      </linearGradient></defs>` + chunks.map(row => {
      const d = 'M'+row.join(' L')
      return `<path d="${d}V${h}H${row[0][0]}Z" fill="url(#wash${i})"/>
      <path d="${d}" fill="none" stroke="${ink}" stroke-width="2.2" stroke-linejoin="round"/>
      <circle cx="${row.at(-1)[0]}" cy="${row.at(-1)[1]}" r="3" fill="${ink}"/>`
    }).join('')
  }).join('')
  box.innerHTML = `<svg width="100%" height="177" aria-hidden="true">${axis}${times}${lines}
    <path class="guide" stroke="var(--muted)" stroke-dasharray="4 2"/></svg><output hidden></output>`
  box.tabIndex = 0
  box.setAttribute('role','slider')
  box.setAttribute('aria-valuemin','0')
  box.setAttribute('aria-valuemax',String(points.length-1))
  const tip = box.querySelector('output'), guide = box.querySelector('.guide')
  let selected = points.length-1
  function select(index, show=true) {
    selected = Math.min(points.length-1, Math.max(0,index))
    const p = points[selected], pos = x(p.stamp)
    const details = series.map(([k,name]) => name+' '+(p[k] == null ? '—' : fmt.format(p[k])+' '+unit))
    tip.textContent = [new Date(p.stamp*1000).toLocaleString(locale),...details].join('\n')
    box.setAttribute('aria-valuenow',String(selected))
    box.setAttribute('aria-valuetext',tip.textContent)
    if (!show) return
    tip.hidden = false
    tip.style.left = Math.max(0, Math.min(w-tip.offsetWidth,pos-tip.offsetWidth/2))+'px'
    guide.setAttribute('d',`M${pos} 0V${h}`)
  }
  select(selected,false)
  box.onpointermove = box.onpointerdown = e => {
    const local = e.clientX - box.getBoundingClientRect().left
    const dist = p => Math.abs(x(p.stamp)-local)
    select(points.reduce((best,p,i) => dist(p)<dist(points[best]) ? i : best,0))
  }
  box.onkeydown = e => {
    if (['ArrowLeft','ArrowRight'].includes(e.key)) {
      e.preventDefault()
      select(selected + (e.key==='ArrowRight' ? 1 : -1))
    }
    if (e.key==='Escape') box.onblur()
  }
  box.onblur = box.onpointerleave = () => {tip.hidden=true; guide.removeAttribute('d')}
}
