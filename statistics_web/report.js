import {icon} from '/monitoring/icons.js'
import {chart} from './chart.js'

const paths = {
  title:'M4 19V9M12 19V4M20 19v-7',
  payments:'M3 5h18v14H3z M3 10h18M7 15h3',
  marketing:'M3 9h6l11-5v16L9 15H3zM6 15l1 5h3l-1-5M9 9v6',
  calendar:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M7 3v4m10-4v4M3 10h18m-14 5h2m4 0h3',
  table:'M4 4h16v16H4z M4 10h16M4 15h16M11 4v16',
  help:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M12 11v5m0-9v.3',
  down:'m6 9 6 6 6-6',
  trend:'M3 17l6-6 4 4 8-9m-6 0h6v6',
  sales:'M5 8h14l2 13H3L5 8ZM9 10V6a3 3 0 0 1 6 0v4',
  orders:'M5 3l2 2 2-2 3 2 3-2 2 2 2-2v18l-2-2-2 2-3-2-3 2-2-2-2 2V3ZM9 10h6m-6 4h4',
  average:'M3 12h18M7 7h10M7 17h10',
  trials:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 7v5l3 2',
  promos:'M3 3h8l10 10-8 8L3 11V3Zm5 5h.2',
  coupons:'M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4V5ZM15 5v2m0 4v2m0 4v2',
  registrations:'M4 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0M1 21q0-6 7-6t7 6M16 9h6m-3-3v6'
}
function glyph(name, size=20) {
  if (!paths[name]) return icon(name, size)
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="${name === 'title' ? 3.6 : 1.8}" stroke-linecap="round" stroke-linejoin="round"
    aria-hidden="true"><path d="${paths[name]}"/></svg>`
}
const escape = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const tool = (action, symbol, label, disabled=false) =>
  `<button class="iconBtn" data-action="${action}" aria-label="${escape(label)}" title="${escape(label)}" ${disabled?'disabled':''}>${glyph(symbol)}</button>`
const metrics = {
  payments:['receipts','sales','orders','average'], users:['registrations','buyers','first_buyers','trials'],
  referrals:['referrals','referral_buyers'], promos:['promo_uses','visits'], coupons:['coupon_uses','issued']
}
const nameKeys = {referrals:'invited',promo_uses:'uses',coupon_uses:'uses'}
const symbols = {receipts:'payments',buyers:'users',first_buyers:'sales',referrals:'registrations',referral_buyers:'users',
  promo_uses:'promos',coupon_uses:'coupons',issued:'tx',visits:'links'}
const isMoney = key => ['receipts','sales','average','income'].includes(key)
const value = (p, key) => key === 'average' ? (p.orders ? Math.round(p.sales / p.orders) : null) :
  key === 'income' ? p.amount : p[key]

function calendar(data) {
  const {locale,labels:dates} = data
  const date = (iso,options) => new Date(iso.slice(0,10)+'T00:00:00Z').toLocaleDateString(locale,
    {timeZone:'UTC',calendar:'gregory',...options})
  const full = iso => date(iso,{day:'numeric', month:'long',year:'numeric'})
  const month = iso => date(iso,{month:'long',year:'numeric'})
  const unit = data.unit || 'month'
  const labels = dates.map(s => {
    if (unit === 'hour') {
      const hour = s.slice(11,16)
      return dates.filter(d=>d.slice(11,16) === hour).length > 1 ? hour+' UTC'+s.slice(16) : hour
    }
    if (unit === 'year') return s.slice(0,4)
    return unit === 'month' ? month(s) : full(s)
  })
  const ticks = dates.map((s,i) => {
    if (unit === 'hour' || unit === 'year') return labels[i].slice(0,5)
    if (unit === 'month') return date(s,{month:'short',year:dates.length > 12 ? '2-digit' : undefined}).replace(/\.$/,'')
    return date(s, data.period === 'week' ? {weekday:'short'} : {day:'numeric',month:'short'})
  })
  function range() {
    if (!data.unit) return month(dates[0])+' – '+month(dates.at(-1))
    if (data.start === data.end) return full(data.start)
    const options = {day:'numeric',month:'short',year:'numeric',calendar:'gregory',timeZone:'UTC'}
    const fmt = new Intl.DateTimeFormat(locale,options)
    return fmt.formatRange ? fmt.formatRange(new Date(data.start),new Date(data.end)) : full(data.start)+' – '+full(data.end)
  }
  const narrow = data.unit ? null : dates.map(s=>date(s,{month:'narrow'}))
  return {labels, ticks, narrow, range:range()}
}


function numbers(locale, currency, metric) {
  const number = n => n.toLocaleString(locale)
  const money = (minor, code=currency) => (minor/100).toLocaleString(locale, {
    style:'currency',currency:code,minimumFractionDigits:minor%100 ? 2 : 0, maximumFractionDigits:2
  })
  const format = (v, key=metric) => v == null ? '—' : isMoney(key) ? money(v) : number(v)
  const percent = (part,total) => total ? (part / total).toLocaleString(locale,{style:'percent',maximumFractionDigits:1}) : '—'
  const axis = v => (isMoney(metric) ? v / 100 : v).toLocaleString(locale,{
    notation:'compact', maximumFractionDigits:v < 1000 ? 2 : 1
  })
  return {number,money,format,percent,axis}
}

function details(data, state, group, t, {number,money,percent}) {
  const {mode, expanded, index} = state, a = group.totals
  const row = (key, val, count) => `<div class="row datum"><span>${t[key]}${count?' · '+number(count):''}</span><b>${val}</b></div>`
  function card(key, symbol, content) {
    return `<section class="card"><h2>${glyph(symbol)}${t[key]}</h2>${content}</section>`
  }
  function list(items, render, blank) {
    if (!items.length) return `<div class="blank">${blank}</div>`
    return items.slice(0, expanded ? items.length : 5).map(render).join('') +
      (items.length <= 5 ? '' : `<button class="expand" data-action="more" aria-expanded="${expanded}">
        ${expanded ? t.less : t.more+' ('+number(items.length)+')'}${glyph('down',16)}</button>`)
  }
  function tariffs(items, sales) {
    const count = mode === 'payments' && state.metric === 'orders'
    const plans = count ? items.slice().sort((a,b)=>b.orders-a.orders) : items
    const total = count ? a.orders : sales
    return card('tariffs','master',list(plans, item => {
      const name = escape(item.name || t.unknown)
      const measure = count ? item.orders : item.amount
      const price = money(item.amount), purchases = t.orders+' · '+number(item.orders)
      return `<div class="rank"><div class="row"><b><bdi>${name}</bdi></b><strong>${count?purchases:price}</strong></div>
        <small class="planMeta">${item.days?`<span>${number(item.days)} ${t.days}</span>`:''}
          <span>${count?price:purchases}</span><span>${percent(measure,total)}</span></small>
        <progress aria-label="${name}" value="${measure}" max="${total||1}"></progress></div>`
    }, mode === 'income' ? t.noIncome : t.noTariffs))
  }
  function ratio(title, count, base, left, right) {
    return card(title,'trend',`<strong class="ratio">${percent(count,base)}</strong>
      <progress aria-label="${t[title]}" value="${count}" max="${base||1}"></progress>`+
      row(left,number(base))+row(right,number(count)))
  }
  if (mode === 'income') {
    const p = group.points[index]
    return tariffs(p.tariffs,p.amount)+`<section class="card example">${glyph('help')}<p>${t.example}</p></section>`
  }
  if (mode === 'payments') return tariffs(group.tariffs,a.sales)+card('breakdown','payments',
    row('external',money(a.sales-a.balance))+row('balance',money(a.balance))+row('topups',money(a.topups),a.topup_orders)+
    row('renewals',number(a.renewals)))
  if (mode === 'users') return ratio('conversion',a.converted,a.registrations,'registrations','converted')+
    card('buyers','users',row('first_buyers',number(a.first_buyers))+row('returning',number(a.buyers-a.first_buyers)))
  if (mode === 'referrals') return card('rewards','network',data.rewards.length ? data.rewards.map(r =>
    `<div class="rank"><div class="row"><b>${t.level} ${number(r.level)}</b>
     <strong>${[r.amount || !r.days ? money(r.amount,r.currency) : '', r.days ? number(r.days)+' '+t.days : ''].filter(Boolean).join(' · ')}</strong>
     </div><small>${t.payments} · ${number(r.orders)}</small></div>`).join('') : `<div class="blank">${t.noRewards}</div>`)
  if (mode === 'promos') return ratio('links',a.conversions,a.visits,'visits','conversions')+
    card('codes','promos',list(data.promos,p => `<div class="rank"><div class="row"><b><bdi>${escape(p.name)}</bdi></b>
      <strong>${t.uses} · ${number(p.uses)}</strong></div><small>${t.visits} · ${number(p.visits)}${p.visits?' ('+percent(p.conversions,p.visits)+')':''}
      ${p.free?'　'+t.free+' · '+number(p.free):''}</small>
      <progress aria-label="${escape(p.name)}" value="${p.uses}" max="${a.promo_uses||1}"></progress></div>`,t.noCodes))
  return card('sources','coupons',list(data.coupons,c => `<div class="rank"><div class="row"><b>${t[c.name]}</b>
    <strong>${t.uses} · ${number(c.uses)}</strong></div><small>${t.issued} · ${number(c.issued)}${c.free?'　'+t.free+' · '+number(c.free):''}</small>
    </div>`,t.noCoupons))
}


function report(data, state, t, updatePager) {
  const {mode} = state
  const monthly = mode === 'income', metric = monthly ? 'income' : state.metric || metrics[mode][0]
  const group = data.currencies?.find(c => c.currency === state.currency) ||
    data.currencies?.find(c => c.points.some(p=>p.orders || p.topup_orders)) || data.currencies?.[0] || data
  const {points, totals, currency} = group
  const fmt = numbers(data.locale, currency, metric)
  const {money,format,axis} = fmt
  const {labels,ticks,narrow,range} = calendar(data)
  const label = key => t[nameKeys[key] || key]
  const values = points.map(p=>value(p,metric))
  const hasData = monthly ? points.some(p=>p.orders) : metrics[mode].some(key=>value(totals,key))
  const heading = index => `<div class="caption">${monthly ? labels[index] : label(metric)}</div>
    <strong>${format(monthly ? values[index] : value(totals,metric))}</strong>`
  const wide = !monthly && metrics[mode].some(key=>format(value(totals,key),key).length>11)
  const buttons = monthly ? '' : `<div class="metrics${wide?' wide':''}">${metrics[mode].map(key =>
    `<button data-metric="${key}" aria-pressed="${metric===key}">
      <span>${glyph(symbols[key] || key,16)}${label(key)}</span>
      <b>${format(value(totals,key),key)}</b></button>`).join('')}</div>`
  function split(i) {
    const point = points[i]
    return `<div><small>${t.earlier}</small><b>${money(point.earlier)}</b></div>
      <div><small>${t.fresh}</small><b>${money(point.amount - point.earlier)}</b></div>`
  }
  const future = monthly ? data.labels.map(s=>s>data.current) : null
  const extra = monthly ? `<div class="keys">${future.every(Boolean)?'':`<span><i></i>${t.paid}</span>`}
      ${future.some(Boolean)?`<span class="prepaid"><i></i>${t.future}</span>`:''}</div>
      <div class="parts">${split(state.index)}</div>` : buttons
  const panel = () => details(data,state,group,t,fmt)
  const content = `<div class="split">
      <section class="summary visual ${metric}">
        <div class="row lead"><div class="keyFigure" aria-live="polite">${heading(state.index)}</div>
          <div class="tools">${tool('help','help',t.help)}${tool('table','table',t.table)}</div>
        </div>
        ${hasData ?
          `<div class="plot" role="slider" tabindex="0" aria-label="${label(metric)}" dir="ltr"></div>` :
          `<div class="nothing">${glyph('title',26)}${t.empty}</div>`}
        ${extra}
      </section>
      <div id="details">${panel()}</div>
    </div>`
  function select(index) {
    if (index === state.index) return
    state.index = index
    updatePager()
    document.querySelector('.keyFigure').innerHTML = heading(index)
    document.querySelector('.parts').innerHTML = split(index)
    document.querySelector('#details').innerHTML = panel()
    fitAmount()
  }
  function fitAmount() {
    const amount = document.querySelector('.keyFigure strong')
    amount.style.fontSize = ''
    if (amount.scrollWidth > amount.clientWidth) {
      const size = parseFloat(getComputedStyle(amount).fontSize)
      amount.style.fontSize = Math.max(15,Math.floor(size*amount.clientWidth/amount.scrollWidth))+'px'
    }
  }
  function draw() {
    fitAmount()
    const plot = document.querySelector('.plot')
    if (plot) chart(plot, {values,labels,ticks,narrow,axis,format,active:monthly ? state.index : null,future,select})
  }
  function table() {
    return `<h3>${label(metric)}</h3><table><tbody>${labels.map((date,i)=>
      `<tr><th scope="row">${date}</th><td>${format(values[i])}</td></tr>`).join('')}</tbody></table>`
  }
  return {content,range,draw,panel,table,currency}
}

export {report, escape, tool, glyph}
