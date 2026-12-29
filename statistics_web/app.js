import {report, escape, tool, glyph} from './report.js'

const $ = selector => document.querySelector(selector)
const root = document.documentElement, dialog = $('dialog'), main = $('main')
const tabs = ['payments','users','marketing']
const periods = ['day','week','month','quarter','year','all']
const state = {tab:'payments',mode:'payments',period:'month',date:null,month:null,currency:null,index:null,
  expanded:false,metric:null}
let tg, data, view, requestId = 0, authenticated = false
let packs, t

function theme(mode) {
  root.dataset.theme = mode
  const color = getComputedStyle(root).getPropertyValue('--bg').trim()
  $('meta[name=theme-color]').content = color
  try { localStorage.setItem('monitor.theme',mode) } catch {}
  try { tg?.setHeaderColor?.(color) } catch {}
}
try { if (localStorage.getItem('monitor.theme') === 'light') theme('light') } catch {}

async function api(url, body) {
  const options = {cache:'no-store',signal:AbortSignal.timeout(20000)}
  if (body) {
    const csrf = document.cookie.split('; ').find(s => s.startsWith('__Host-yadreno_csrf='))?.split('=')[1]
    options.method = 'POST'
    options.headers = {'Content-Type':'application/json','X-CSRF-Token':csrf || ''}
    options.body = JSON.stringify(body)
  }
  const response = await fetch(url,options)
  if (!response.ok) throw new Error([401,403].includes(response.status)?'denied':'offline')
  return response.json()
}

function header() {
  $('header').innerHTML = `<div class="brand"><div class="logo">${glyph('title',24)}</div>
    <div><b>Yadreno<span>VPN</span></b><small>${t.title}</small></div></div>
    <div class="tools">${tool('refresh','reload',t.refresh)}
    ${tool('theme',root.dataset.theme==='dark'?'sun':'moon',t.theme)}</div>`
  $('nav').innerHTML = authenticated ? tabs.map(tab =>
    `<button data-tab="${tab}" ${state.tab===tab?'aria-current="page"':''}>${glyph(tab,22)}<span>${t[tab]}</span></button>`).join('') : ''
}

function canMove(direction) {
  if (data[direction]) return true
  if (state.mode !== 'income') return false
  return direction === 'previous' ? state.index > 0 : state.index < data.labels.length-1
}

function updatePager() {
  for (const direction of ['previous','next']) {
    const button = $('.pager [data-action='+direction+']')
    if (button) button.disabled = !canMove(direction)
  }
}

function filters() {
  const monthly = state.mode === 'income', all = !monthly && state.period === 'all'
  const modes = state.tab === 'payments' ? ['payments','income'] :
    state.tab === 'marketing' ? ['referrals','promos','coupons'] : []
  const choices = modes.map(mode => `<button aria-pressed="${state.mode===mode}" data-mode="${mode}">
      ${mode==='income'?glyph('trend',17):''}${mode==='payments'?t.overview:t[mode]}</button>`).join('')
  const currencies = data.currencies?.length > 1 ?
    `<button class="currency" data-action="currency">${escape(view.currency)}${glyph('down',15)}</button>` : ''
  return `<div class="row heading"><h1>${t[state.tab]}</h1>
    <div class="pager">
      ${all?'':tool('previous','back',t.previous,!canMove('previous'))}
      <button class="period" data-action="${monthly?'current':'period'}">
        ${monthly?t.current:t[state.period]}${monthly?'':glyph('down',16)}</button>
      ${all?'':tool('next','next',t.next,!canMove('next'))}
    </div>
    </div>
    <div class="row dates">${glyph('calendar',16)}<span>${view.range}</span>${currencies}</div>
    ${choices?`<div class="choices">${choices}</div>`:''}`
}

function render() {
  view = report(data,state,t,updatePager)
  header()
  main.innerHTML = `${filters()}${view.content}<footer>${escape(data.timezone)}</footer>`
  view.draw()
  backButton()
}

function fail(error) {
  const denied = error.message === 'denied'
  if (denied) authenticated = false
  dialog.close()
  dialog.replaceChildren()
  data = view = null
  backButton()
  header()
  main.innerHTML = `<section class="center">${glyph(denied?'entry':'incidents',45)}<h2>${t.title}</h2>
    <p>${denied?t.denied:t.offline}</p><button class="primary" data-action="refresh">${t.retry}</button></section>`
}

async function refresh() {
  const id = ++requestId
  main.setAttribute('aria-busy','true')
  const monthly = state.mode === 'income'
  const section = monthly ? 'income' : state.tab
  const query = new URLSearchParams()
  if (!monthly) query.set('period',state.period)
  const anchor = monthly ? state.month : state.date
  if (anchor) query.set('date',anchor)
  try {
    const result = await api('/api/v1/admin/statistics/'+section+'?'+query)
    if (id !== requestId) return
    data = result
    t = packs[data.locale] || packs.en
    root.lang = data.locale
    root.dir = data.direction
    document.title = t.title+' · YadrenoVPN'
    if (monthly && !data.labels[state.index]) state.index = data.labels.indexOf(data.focus)
    render()
  } catch (error) {
    if (id === requestId) fail(error)
  } finally {
    if (id === requestId) main.removeAttribute('aria-busy')
  }
}

async function start() {
  try {
    packs ||= await api('./strings.json')
    t = packs[navigator.language] || packs[navigator.language.split('-')[0]] || packs.en
    if (!window.Telegram?.WebApp && location.hash.includes('tgWebAppData=')) {
      await new Promise((ok,fail) => {
        const sdk = document.createElement('script')
        sdk.onload = ok
        sdk.onerror = fail
        sdk.src = 'https://telegram.org/js/telegram-web-app.js'
        document.head.append(sdk)
      })
    }
    tg = window.Telegram?.WebApp
    if (!tg?.initData) throw new Error('denied')
    tg.ready()
    tg.expand()
    theme(root.dataset.theme)
    tg.BackButton?.onClick(back)
    await api('/api/v1/auth/telegram',{init_data:tg.initData})
    authenticated = true
    await refresh()
  } catch (error) {
    if (t) fail(error)
    else main.innerHTML = `<section class="center"><h2>YadrenoVPN</h2>
      <button data-action="refresh" class="primary" aria-label="Reload">${glyph('reload')}</button></section>`
  }
}


function showDialog(kind, content) {
  dialog.innerHTML = `<div class="row"><h2 id="dialogTitle">${t[kind]}</h2>${tool('close','close',t.close)}</div>${content}`
  dialog.showModal()
  dialog.scrollTop = 0
  tg?.BackButton?.show()
}
function choose(kind, items, selected) {
  showDialog(kind,items.map(key=>`<button class="option" data-${kind}="${escape(key)}" aria-pressed="${selected===key}">
    ${kind==='period'?t[key]:escape(key)}${selected===key?glyph('check'):''}</button>`).join(''))
}
function back() {
  if (dialog.open) dialog.close()
  else if (state.mode === 'income') switchTo('payments','payments')
}
function backButton() {
  if (state.mode === 'income' && data) tg?.BackButton?.show()
  else tg?.BackButton?.hide()
}
dialog.addEventListener('close',backButton)
dialog.addEventListener('click',event=>{
  if (event.target === dialog) {
    const rect = dialog.getBoundingClientRect()
    if (event.clientX<rect.left || event.clientX>rect.right || event.clientY<rect.top || event.clientY>rect.bottom) dialog.close()
  }
})
function switchTo(tab, mode) {
  const local = tab==='marketing' && state.tab===tab && data && !main.hasAttribute('aria-busy')
  Object.assign(state,{tab,mode,metric:null,expanded:false})
  if (mode === 'income') {
    state.month = state.date ? data?.end : null
    state.index = null
  }
  window.scrollTo(0,0)
  if (local) render()
  else refresh()
}

document.addEventListener('click',event => {
  const button = event.target.closest('button')
  if (!button || button.disabled) return
  const {tab,mode,action,metric,period,currency} = button.dataset
  if (action === 'theme') {
    theme(root.dataset.theme==='dark'?'light':'dark')
    header()
    $('[data-action=theme]').focus({preventScroll:true})
    return
  }
  if (action === 'refresh') return authenticated ? refresh() : start()
  if (tab) return switchTo(tab,tab==='marketing'?'referrals':tab)
  if (!data || main.hasAttribute('aria-busy')) return
  if (mode && mode !== state.mode) return switchTo(state.tab,mode)
  if (action === 'close') return dialog.close()
  if (action === 'period') return choose('period',periods,state.period)
  if (action === 'currency') return choose('currency',data.currencies.map(c=>c.currency),view.currency)
  if (action === 'help') return showDialog('help',`<p>${t[state.mode+'Help']}</p><small>${escape(data.timezone)}</small>`)
  if (action === 'table') return showDialog('table',view.table())
  if (action === 'more') {
    state.expanded = !state.expanded
    $('#details').innerHTML = view.panel()
    $('[data-action=more]').focus({preventScroll:true})
    return
  }
  if (currency || metric) {
    dialog.close()
    if (currency) state.currency = currency
    if (metric) state.metric = metric
    render()
    $(metric ? `[data-metric="${metric}"]` : '[data-action=currency]')?.focus({preventScroll:true})
    return
  }
  if (period || ['previous','next','current'].includes(action)) {
    dialog.close()
    state.expanded = false
    if (period) Object.assign(state,{period,date:null})
    else if (state.mode==='income' && action==='current') Object.assign(state,{month:null,index:null})
    else if (state.mode==='income') {
      const step = action==='next' ? 1 : -1
      if (data.labels[state.index+step]) {
        state.index += step
        render()
        $('.pager [data-action='+action+']')?.focus({preventScroll:true})
        return
      }
      state.month = data[action]
      state.index = step === 1 ? 0 : data.labels.length-1
    }
    else state.date = data[action]
    refresh()
  }
})
let resize
window.addEventListener('resize',()=>{clearTimeout(resize);resize=setTimeout(()=>view?.draw(),80)})
document.addEventListener('visibilitychange',()=>{
  if (!document.hidden && authenticated && data) refresh()
})
start()
