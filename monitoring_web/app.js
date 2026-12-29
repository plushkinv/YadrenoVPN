import {icon} from './icons.js'
import {plot} from './charts.js'

const $ = s => document.querySelector(s)
const root = document.documentElement, dialog = $('dialog')
let balancerID='', moves=null
const priorities = ['down','missing','warn','stale','checking','unknown','ok']
const periods = [3600,21600,86400,604800]
const base = '/api/v1/admin/monitoring'
const setupUrl = 'https://t.me/YadrenoAdmin_Bot?start=scenario-yadreno_vpn-deploy_vpn_monitoring'
const packs = await fetch('./strings.json').then(r=>r.json())
let locale = navigator.language, t = packs[locale] || packs[locale.split('-')[0]] || packs.en
let mode='', page='overview', filter='all', search='', detail='', seconds=3600, offset=0
let data, chart, tg, offline=false, reading={}, nodes={}, links={}, scroll=0, refreshId=0
const main = $('main')
const html = value => String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const num = (v,unit='') => v==null ? '—' : v.toLocaleString(locale,{maximumFractionDigits:2})+(unit?' '+unit:'')
const volume = bytes => !Number.isFinite(bytes)?'—':bytes >= 1e9 ? num(bytes/1e9,'GB') : num(bytes/1e6,'MB')
const date = stamp => stamp ? new Date(1000*stamp).toLocaleString(locale,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}) : '—'
const duration = s => {
  if(s==null) return '—'
  const parts = [[86400,t.day],[3600,t.hour],[60,t.minute],[1,t.second]], out=[]
  for(const [scale,u] of parts) {
    if(s>=scale) out.push(Math.floor(s/scale)+' '+u)
    s %= scale
  }
  return out.slice(0,2).join(' ') || '0 '+t.second
}
const val = key => reading[key] || {subject:key,state:'unknown',metrics:{}}
const bad = key => ['down','missing','warn','stale'].includes(val(key).state)
const sorted = (list,key) => list.slice().sort((a,b)=>priorities.indexOf(val(key(a)).state)-priorities.indexOf(val(key(b)).state))
const nodeKey = row => 'node:'+row.id, linkKey = row => row.purpose+':'+row.id
const iconBtn = (action,name,title=name) => `<button type="button" class="iconBtn" data-action="${action}" aria-label="${t[title]}">${icon(name)}</button>`
const state = s => `<span class="state ${s}"><i></i>${t[s]}</span>`
const metric = (label,value) => `<div class="metric"><span>${label}</span><b>${value}</b></div>`
const reason = r => t[{latency:'delay',outbound:'errors',tunnel:'tunnel',egress:'mismatch'}[r] || r] || ''
const bool = v => v==null?'—':state(v?'ok':'down')
const pct = m => m.sent ? num(100*(m.lost||0)/m.sent,'%') : '—'
const title = key => {
  const [type,id] = key.split(':')
  if(type==='panel') return '3x-UI'
  const l = links[id]
  if((type==='link' || type==='probe') && l) {
    const path = l.source===l.target ? html(nodes[l.target].name)+' · '+t.local :
      html(nodes[l.source].name)+' → '+html(nodes[l.target].name)
    return path+' · '+profile(l)
  }
  return html(nodes[id]?.name || id)
}
const inGroup = row => data.checks.filter(l=>(l.purpose==='link'?l.source:l.target)===row.id)
const entries = () => data.nodes.filter(n=>n.roles.includes('entry'))
const names = {awg:'AWG',wireguard:'WireGuard',vless:'VLESS',hysteria2:'Hysteria 2',trojan:'Trojan',shadowsocks:'Shadowsocks',vmess:'VMess'}
const packets = l => l?.purpose==='link' && ['awg','wireguard'].includes(l.protocol)
const profile = l => [names[l.protocol],html(l.transport),html(l.selector)].filter(Boolean).join(' · ')
const roles = n => n.roles.map(role=>t[role]).join(' · ')
const empty = text => `<div class="blank">${text}</div>`
const period = s => s<=21600 ? s/3600+' '+t.hour : s/86400+' '+t.day
function applyTheme(mode) {
  root.dataset.theme=mode
  $('meta[name=theme-color]').content = mode==='dark'?'#08151e':'#f3f8f9'
  try {localStorage.setItem('monitor.theme',mode)} catch {}
  tg?.setHeaderColor?.(getComputedStyle(root).getPropertyValue('--bg').trim())
}
try {if(localStorage.getItem('monitor.theme')==='light') applyTheme('light')} catch {}
async function api(url,body) {
  const options = {cache:'no-store',signal:AbortSignal.timeout(12000)}
  if(body) {
    const csrf = document.cookie.split('; ').find(x=>x.startsWith('__Host-yadreno_csrf='))?.split('=')[1]
    Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf||''},body:JSON.stringify(body)})
  }
  const r = await fetch(url,options)
  if(r.status===422 && url.startsWith(base+'/history?')) throw new Error('invalidSubject')
  if(!r.ok) throw new Error([401,403].includes(r.status)?'denied':'offline')
  return r.json()
}
function present(view,key) {
  const [kind,id]=key.split(':')
  const master=view.nodes.find(n=>n.roles.includes('master'))
  if(kind==='panel') return master?.server_id!=null
  if(kind==='link'||kind==='probe') return view.checks.some(l=>linkKey(l)===key)
  const node=view.nodes.find(n=>n.id===id)
  if(kind==='online') return master?.server_id!=null && !!node?.guid
  return !!node
}
function heading() {
  const tabs=['overview','servers','links',...(data.nodes.some(n=>n.policy)?['balancers']:[]),'incidents']
  const count = data.events.filter(e=>!e.ended).length
  $('#head').innerHTML = `<div class="brand"><div class="logo">${icon('pulse',26)}</div>
    <div><b>Yadreno<span>VPN</span></b><small>${t.title}</small></div></div>
    <div class="tools">${iconBtn('theme',root.dataset.theme==='dark'?'sun':'moon','theme')}
    ${iconBtn('alerts','settings')}</div>`
  $('nav').innerHTML = tabs.map(k=>`<button data-tab="${k}" aria-current="${k===page?'page':'false'}">
    ${icon(k,22)}<span>${t[k]}</span>${k==='incidents'&&count&&!offset?'<em>'+count+'</em>':''}</button>`).join('')
}
function summary() {
  const items = data.nodes.filter(n=>!n.passive).map(nodeKey).concat(data.checks.map(linkKey))
  if(reading.panel) items.push('panel')
  const problems = items.filter(bad)
  const problem = sorted(problems,k=>k)[0]
  const at = Math.max(0,...items.map(k=>val(k).stamp||0))
  const live = items.every(k=>val(k).state==='ok')
  const online = val('panel')
  const users = online.state==='ok'?online.metrics:{}
  const up = data.checks.filter(l=>val(linkKey(l)).state==='ok').length
  const label = problems.length?t.problem:live?t.normal:t.checking
  const tone = problems.length?val(problem).state:live?'ok':'checking'
  return `<section class="summary ${tone}"><div class="summaryTop"><div>
    <div class="eyebrow"><i></i>${label}</div><small>${t.lastUpdate} · ${date(at)}</small></div>
    <div class="radar">${icon(live?'check':problems.length?'incidents':'pulse',23)}</div></div>
    <div class="totals">
    <button data-key="panel" ${reading.panel?'':'disabled'}>${icon('users',17)} ${t.users}<strong>${num(users.users)}</strong></button>
    <button data-key="panel" ${reading.panel?'':'disabled'}>${t.keys_online}<strong>${num(users.keys_online)}</strong></button>
    <button data-tab="links">${t.links}<strong>${up}<small> / ${data.checks.length}</small></strong></button>
    </div></section>${problem?`<button class="attention ${tone}" data-key="${problem}">
    ${icon('incidents')}<span><b>${title(problem)}</b><small>${t[tone]}
    · ${duration(data.now-val(problem).since)}</small></span><em>${problems.length}</em>${icon('next')}</button>`:''}`
}
function graphInfo() {
  const [type,id] = detail.split(':')
  const errs = packets(links[id]) ? 'loss' : 'errors'
  const modes = type==='link' ? ['delay',errs,'traffic',...(nodes[links[id]?.source]?.policy?['allocation','score']:[])] : type==='probe'?['delay','errors']:
    type==='node'?['traffic','resources']:type==='panel'?['users']:['traffic']
  const active = modes.includes(mode)?mode:modes[0]
  const [unit,series] = {
    allocation:['%',[['key_share',t.keys_online,'cyan'],['traffic_share',t.share,'orange']]],
    score:['',[['score',t.score,'cyan'],['active',t.keys_online,'orange']]],
    users:['',[['users',t.users,'cyan'],['keys_online',t.keys_online,'orange']]],
    delay:['ms',type==='probe'||errs==='errors'?[['delay',t.delay,'cyan']]:
      [['delay',t.delay,'cyan'],['jitter',t.jitter,'orange']]],
    traffic:['Mbit/s',[['rx',t.rx,'cyan'],['tx',t.tx,'orange']]],
    loss:['%',[['ratio',t.loss,'orange']]],
    errors:['%',[['ratio',t.errors,'orange']]],
    resources:['%',[['cpu',t.cpu,'cyan'],['ram',t.ram,'orange'],['disk',t.disk,'green']]],
  }[active]
  return {modes,active,unit,series}
}
const derived = m => ({...m,ratio:m.sent ? 100*(m.lost||0)/m.sent : null})
function graph() {
  const {modes,active,series,unit} = graphInfo()
  const points = chart?.points||[]
  const last = detail?derived(val(detail).metrics):
    chart && points.at(-1)?.stamp >= chart.now-chart.step*2 ? points.at(-1):{}
  const sum = k => points.some(p=>p[k]!=null)?points.reduce((a,p)=>a+(p[k]||0),0):null
  const head = modes.length===1 ? t[active] : t.timeline
  const buttons = modes.map(k=>`<button data-mode="${k}" aria-pressed="${k===active}">${t[k]}</button>`).join('')
  return `<section class="card chart"><div class="row"><h2>${head}</h2><div class="ranges">
    ${periods.map(s=>`<button data-period="${s}" aria-pressed="${seconds===s}">${period(s)}</button>`).join('')}</div></div>
    ${modes.length>1?`<div class="filters">${buttons}</div>`:''}
    <div class="legend">${series.map(([k,label,c])=>`<div><small class="${c}">${active==='traffic'?icon(k,16):'<i></i>'}${label}</small>
    <strong>${num(last[k])} <small>${unit}</small></strong></div>`).join('')}</div>
    <div class="plot" dir="ltr" aria-label="${t[active]}"></div>
    ${chart?`<div class="foot">${active==='traffic' ?
      metric(t.downVol+' · '+period(seconds),volume(sum('down'))+' ↓ &nbsp; '+volume(sum('up'))+' ↑'):
      metric(t.downtime,duration(chart.downtime))+metric(t.gap,duration(chart.gap))}</div>`:''}</section>`
}
function paintChart() {
  const box = $('.plot')
  if(!box) return
  if(!chart){ box.innerHTML=empty(offline?t.offline:t.noData); return }
  const {series,unit} = graphInfo()
  plot(box,{...chart,points:chart.points.map(derived)},series,unit,locale,t.noData)
}
function strip(r) {
  const s = r.strip||'0'.repeat(30)
  return `<span class="strip" dir="ltr" aria-hidden="true">${[...s].map(v=>`<i class="s${v}"></i>`).join('')}</span>`
}
function linkRow(l) {
  const key = linkKey(l), r=val(key), m=r.metrics
  const networkTime = data.now
  const sample = ['missing','stale'].includes(r.state)?{}:m
  return `<button data-key="${key}" class="linkRow ${r.state}">
    <span class="row"><b>${l.purpose==='probe'?l.source===l.target?t.local:t.probe:html(nodes[l.target].name)}</b>
      <span class="proto">${names[l.protocol]}</span>${state(r.state)}${icon('next',16)}</span>
    <small>${[html(l.transport),html(l.selector),l.purpose==='probe'?date(r.stamp):''].filter(Boolean).join(' · ')}</small>
    <span class="row stats"><span>${r.state==='down'?t.downtime+' '+duration(networkTime-r.since):
      num(sample.delay,'ms')+' · '+(packets(l)?t.loss:t.errors)+' '+pct(sample)}</span>${strip(r)}</span>
    </button>`
}
function group(r,rows) {
  return `<section class="card group"><button class="groupHead" data-key="${nodeKey(r)}">
    <span class="tile">${icon('entry')}</span><span><small>${roles(r)}</small><b>${html(r.name)}</b></span>
    ${state(val(nodeKey(r)).state)}</button>
    ${['probe','link'].map(p=>sorted(rows.filter(l=>l.purpose===p),linkKey).map(linkRow).join('')).join('')}</section>`
}
function groups(list) {
  return `<div class="sectionLine">${page==='overview'?`<h2>${t.links}</h2>`:''}<small>${t.availability} · 30 ${t.minute}</small></div>
    <div class="groups">${list.map(([r,rows])=>group(r,rows)).join('') || empty(t.none)}</div>`
}
function overview() {
  const targets = entries().map(r=>[r,inGroup(r)])
  const score = ([r,list])=>Number(bad(nodeKey(r))||list.some(l=>bad(linkKey(l))))
  targets.sort((a,b)=>score(b)-score(a))
  return `<div class="split"><div>${summary()}${graph()}</div><div>${groups(targets)}</div></div>`
}
function nodeRow(n) {
  const key=nodeKey(n), r=val(key), m=r.metrics
  const metrics=['cpu','ram','disk'].map(k=>`<span>${t[k]} <b>${num(m[k],'%')}</b></span>`).join('')
  return `<button data-key="${key}" class="card server">
    <span class="groupHead"><span class="tile">${icon(n.roles[0])}</span><span><small>${roles(n)}</small><b>${html(n.name)}</b></span>${state(r.state)}</span>
    <span class="row stats">${r.state==='missing'?date(r.stamp):metrics}</span></button>`
}
function incidents(events, paging=false) {
  const totals={}
  for(const event of events) {
    const target=links[event.subject.split(':')[1]]?.target
    if(!event.ended && event.subject.startsWith('link:') && target) totals[target]=(totals[target]||0)+1
  }
  const lines=events.map(event=>{
    const key=event.subject, target=links[key.split(':')[1]]?.target
    const grouped=key.startsWith('link:') && !event.ended && totals[target]>1
    return `<button class="event" data-key="${key}" ${!reading[key]?'disabled':''}><span class="row"><b>${title(key)}</b>
      ${event.interrupted?'':state(event.ended?'ok':event.state)}</span><span>${t[event.state]} · ${reason(event.reason)||t.service}
      ${event.ended&&!event.interrupted?' · '+t.recovery+' '+date(event.ended):''}</span>
      <small>${date(event.started)}${event.interrupted?' – '+date(event.ended):''} · ${duration((event.ended||data.now)-event.started)}
      ${grouped?' · '+t.exit+' × '+totals[target]:''}</small></button>`
  }).join('')
  return `<div class="card events">${lines||empty(paging&&(filter!=='all'||search)?t.none:t.noEvents)}</div>${paging&&(offset||data.more)?`<div class="row paging">
    <button data-step="-100" ${!offset?'disabled':''}>${t.back}</button><button data-step="100" ${!data.more?'disabled':''}>${t.prev}</button></div>`:''}`
}
function listing() {
  const match = name=>name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())
  if(page==='servers') return `<div class="grid">${sorted(data.nodes,nodeKey)
    .filter(n=>match(n.name) && (filter==='all'||(filter==='issues'&&bad(nodeKey(n)))||n.roles.includes(filter)))
    .map(nodeRow).join('') || empty(t.none)}</div>`
  if(page==='links') {
    const targets=entries().map(r=>[r,inGroup(r).filter(l=>(match(r.name)||match(nodes[l.target].name)||match(nodes[l.source].name)||match(l.selector)||match(l.transport)||match(names[l.protocol]))&&
      (filter==='all'||filter===l.protocol||(filter==='issues'&&bad(linkKey(l)))))])
    return groups(targets.filter(([,rows])=>rows.length))
  }
  return incidents(data.events.filter(e=>match(title(e.subject)) && (filter==='all'||(filter==='issues'?!e.ended:e.state===filter))),true)
}
function balancers() {
  const list=data.nodes.filter(n=>n.policy)
  const n=list.find(n=>n.id===balancerID)||list[0]
  if(!n) return empty(t.none)
  const r=val(nodeKey(n)), m=r.metrics
  const live=['ok','warn','down'].includes(r.state) && !offline
  const status=!live?t.unknown:m.policy_error||m.synced===false?t.rejected:
    m.applied===n.policy.revision?t.applied:t.waiting
  const rows=inGroup(n).filter(l=>l.purpose==='link')
  const label=id=>links[id]?html(nodes[links[id].target].name):html(id||t.noRoute)
  const percent=v=>num(v,'%')
  const routes=rows.map(l=>{
    const reading=val(linkKey(l)), a=live&&!['missing','stale'].includes(reading.state)?reading.metrics:{}
    return `<button class="card info allocation" data-key="${linkKey(l)}">
      <div class="row"><b>${label(l.id)}</b>${state(a.ready===false&&reading.state==='ok'?'checking':reading.state)}</div>
      <small>${profile(l)} · ${num(a.delay,'ms')} · ${t.score} ${num(a.score)}</small>
      <div class="row"><span>${t.keys_online} · ${num(a.active)}</span><b>${percent(a.key_share)}</b></div>
      <progress max="100" value="${a.key_share||0}"></progress>
      <div class="row"><span>${t.share} · ${a.volume<1e6?num(a.volume,'B'):volume(a.volume)}</span><b>${percent(a.traffic_share)}</b></div>
      <progress class="bytes" max="100" value="${a.traffic_share||0}"></progress>
      </button>`
  }).join('')
  const events=moves?.switches.map(e=>`<div class="move"><b>${label(e.src)} → ${label(e.dest)} × ${num(e.count)}</b>
    <small>${date(e.stamp)} · ${e.reason==='down'?t.down:reason(e.reason)}</small></div>`).join('')
  return `<div class="filters">${list.length>1?list.map(v=>`<button data-balancer="${v.id}" aria-pressed="${v===n}">${html(v.name)}</button>`).join(''):''}</div>
    <div class="split"><div><section class="card info">
    <div class="row"><button data-key="${nodeKey(n)}"><b>${html(n.name)}</b> ${icon('next')}</button>${state(r.state)}</div>
    <div class="row"><small>${status} · ${num(m.applied)} / ${num(n.policy.revision)}</small>
    <button class="primary" data-policy="${n.id}">${t.policy}</button></div></section>
    <div class="sectionLine"><h2>${t.allocation}</h2><small>${date(r.stamp)}</small></div>${routes||empty(t.noData)}</div>
    <div><div class="sectionLine"><h2>${t.switches}</h2><small>${t.seven}</small></div>
    <div class="card">${events||empty(moves?t.noSwitch:t.checking)}</div>
    ${offset||moves?.more?`<div class="row paging"><button data-step="-100" ${!offset?'disabled':''}>${t.back}</button>
      <button data-step="100" ${moves?.more?'':'disabled'}>${t.prev}</button></div>`:''}</div></div>`
}
function editPolicy(id) {
  const current=nodes[id].policy
  const fields={interval:[5,60,t.second],failures:[1,20],latency:[50,5000,'ms'],window:[60,3600,t.second],
    loss:[1,100,'%'],recovery:[10,3600,t.second],idle:[60,86400,t.second],top:[1,100]}
  dialog.innerHTML=`<form><div class="row"><h2>${t.policy} · ${html(nodes[id].name)}</h2>${iconBtn('close','close')}</div>
    ${Object.entries(fields).map(([k,[lo,hi,unit]])=>`<label>${t[k==='loss'?'lossLimit':k]}${unit?' · '+unit:''}
      <input type="number" required name="${k}" min="${lo}" max="${hi}" value="${current[k]}"></label>`).join('')}
    <p role="alert"></p><button class="primary">${t.save}</button></form>`
  dialog.showModal()
  const form=dialog.querySelector('form')
  form.onsubmit=async e=>{
    e.preventDefault()
    const policy={revision:current.revision}
    for(const [k,v] of new FormData(form)) policy[k]=Number(v)
    form.querySelector('.primary').disabled=true
    try {
      await api(base+'/policy',{node:id,policy})
      dialog.close()
      await refresh()
    }catch(error){
      if(error.message==='denied') failure(error)
      else {form.querySelector('p').textContent=t.rejected;form.querySelector('.primary').disabled=false}
    }
  }
}
function browse() {
  const filters=page==='links'?Object.keys(names).filter(k=>data.checks.some(c=>c.protocol===k)):page==='servers'?['master','entry','exit']:['down','missing','warn']
  return `<div class="search">${icon('search')}<input type="search" aria-label="${t.search}" placeholder="${t.search}" value="${html(search)}"></div>
    <div class="filters">${['all','issues',...filters].map(k=>`<button data-filter="${k}" aria-pressed="${filter===k}">${t[k]||names[k]}</button>`).join('')}</div>
    <div id="list">${listing()}</div>`
}
function details() {
  const [type,id]=detail.split(':'), r=val(detail), m=r.metrics
  const n=nodes[id], l=links[id], isLink=type==='link'
  let fields='', related=''
  const fresh = !['missing','stale'].includes(r.state)
  const flag = k => m[k]==null?'':metric(t[k],bool(fresh?m[k]:null))
  if(isLink||type==='probe'){
    fields=metric(t.delay,num(m.delay,'ms'))+metric(packets(l)?t.loss:t.errors,pct(m))
    if(packets(l)) fields+=metric(t.jitter,num(m.jitter,'ms'))
    if(l.source===l.target) fields+=metric(t.local,t.localHint)
    if(['awg','wireguard'].includes(l.protocol)) fields+=flag('tunnel')+metric(t.handshake,date(m.handshake))
    fields+=flag('internet')+metric(t.egress,html(m.ip||'—'))
    if(m.egress!=null) fields+=metric(t.match,bool(fresh?m.egress:null))
    if(isLink) fields+=metric(t.rx,num(m.rx,'Mbit/s'))+metric(t.tx,num(m.tx,'Mbit/s'))
    related=[...new Set([l.source,l.target])].map(k=>nodeRow(nodes[k])).join('')
  } else if(type==='node'){
    const routes = data.checks.filter(v=>v.target===id && v.purpose==='link' && v.source!==id)
    fields=['cpu','ram','disk'].map(k=>metric(t[k],num(m[k],'%'))).join('')+metric(t.uptime,duration(m.uptime))+
      flag('interfaces')+flag('service')+flag('dns')+flag('internet')+
      metric(t.version,html(m.version||'—'))+metric(t.egress,html(m.ip||'—'))+metric(t.certificate,num(m.tls_days,t.day))
    if(n.roles.includes('entry')){
      fields+=metric(t.keys_online,num(val('online:'+n.id).metrics.keys_online))
      related=group(n,inGroup(n))
    }
    if(n.roles.includes('exit')) related+=entries().filter(v=>routes.some(l=>l.source===v.id))
      .map(v=>group(v,routes.filter(l=>l.source===v.id))).join('')
    if(n.roles.includes('master') && reading.panel) related+=`<button class="card row" data-key="panel">3x-UI ${state(val('panel').state)} ${icon('next')}</button>`
  }
  const events=data.events.filter(e=>e.subject===detail)
  return `<div class="split"><div><section class="card info"><div class="row"><h2>${title(detail)}</h2>${state(r.state)}</div>
    ${r.reason?`<p>${reason(r.reason)} · ${duration(data.now-r.since)}</p>`:''}<div class="fields">
    ${metric(t.lastUpdate,date(r.stamp))+metric(t.last_ok,date(r.last_ok))+fields}</div></section>${type==='node' && n.passive?'':graph()}</div>
    <div>${related}<div class="sectionLine"><h2>${t.incidents}</h2><small>${t.seven}</small></div>${incidents(events)}</div></div>`
}
function setupPrompt() {
  const link=`<a data-action="setup" href="${setupUrl}" rel="noreferrer">${html(t.scenario)}</a>`
  return `<div class="center">${icon('network',44)}<h2>${t.empty}</h2><p>${html(t.setup).replace('{scenario}',link)}</p></div>`
}
function render() {
  const old=document.activeElement, key=old?.dataset
  const focus=old?.matches('input[type=search]')?'.search input':old?.matches('.plot')?'.plot':
    key&&Object.keys(key).length?`[data-${Object.keys(key)[0]}="${Object.values(key)[0]}"]`:null
  const cursor=old?.selectionStart
  heading()
  const back=detail?iconBtn('back','back'):''
  const body=!data.nodes.length?setupPrompt():
    detail?details():page==='overview'?overview():page==='balancers'?balancers():browse()
  main.innerHTML=`<div class="pageHead">${back}<h1>${detail?t.details:t[page]}</h1>
    ${page==='incidents'&&!detail?'<small>'+t.seven+'</small>':''}${iconBtn('reload','reload')}</div>
    ${offline?`<p class="offline" role="alert">${t.offline}</p>`:''}${body}`
  paintChart()
  if(focus && !dialog.open) {
    $(focus)?.focus({preventScroll:true})
    if(cursor!=null) $(focus)?.setSelectionRange(cursor,cursor)
  }
  if(detail) tg?.BackButton?.show()
  else tg?.BackButton?.hide()
}
function failure(e) {
  const denied=e.message==='denied'
  if(data&&!denied){offline=true;render();return}
  data=chart=null
  dialog.close()
  $('#head').replaceChildren()
  $('nav').replaceChildren()
  main.innerHTML=`<div class="center">${icon('network',46)}<h2>${t.title}</h2><p>${denied?t.denied:t.noData}</p>
    <button class="primary" data-action="retry">${t.reload}</button></div>`
}
async function refresh() {
  const id=++refreshId
  try {
    const next=await api(base+'?offset='+(detail?0:offset)+(detail?'&focus='+encodeURIComponent(detail):''))
    if(id!==refreshId) return
    if(detail && !present(next,detail)){
      detail=mode=''
      chart=null
      return refresh()
    }
    if(!detail && page==='balancers'){
      const list=next.nodes.filter(n=>n.policy)
      if(!list.length){page='overview';offset=0;moves=null}
      else {
        if(!list.some(n=>n.id===balancerID)){balancerID=list[0].id;offset=0}
        const history=await api(base+'/switches?node='+encodeURIComponent(balancerID)+'&offset='+offset)
        if(id!==refreshId) return
        moves=history
      }
    }
    const passive=next.nodes.some(n=>n.passive && nodeKey(n)===detail)
    const graphKey=passive?'':detail || (page==='overview'?'network':'')
    let history=null
    if(graphKey){
      try {
        history=await api(base+'/history?subject='+encodeURIComponent(graphKey)+'&seconds='+seconds)
      } catch(e) {
        if(e.message!=='invalidSubject' || !detail || id!==refreshId) throw e
        detail=mode=''
        chart=null
        return refresh()
      }
    }
    if(id!==refreshId) return
    data=next; chart=history; offline=false
    locale=data.locale; t=packs[locale]||packs.en
    root.lang=locale; root.dir=data.direction; document.title=t.title
    reading=Object.fromEntries(data.latest.map(v=>[v.subject,v]))
    nodes=Object.fromEntries(data.nodes.map(v=>[v.id,v]))
    links=Object.fromEntries(data.checks.map(v=>[v.id,v]))
    render()
  } catch(e) {if(id===refreshId) failure(e)}
}
function settings() {
  dialog.innerHTML=`<form><div class="row"><h2>${t.settings}</h2>${iconBtn('close','close')}</div>
    Telegram · ${t.title}
    ${Object.entries(data.alerts).map(([k,v])=>`<label>${t[k]}<input type="checkbox" role="switch" name="${k}" ${v?'checked':''}></label>`).join('')}
    <p role="alert"></p><button class="primary">${t.save}</button></form>`
  dialog.showModal()
  $('form').onsubmit=async e=>{
    e.preventDefault()
    const flags=Object.fromEntries([...dialog.querySelectorAll('input')].map(c=>[c.name,c.checked]))
    $('.primary').disabled=true
    try {
      data.alerts=await api(base+'/alerts',flags)
      dialog.close()
    } catch(e) {
      if(e.message==='denied') failure(e)
      else {$('dialog p').textContent=t.offline; $('.primary').disabled=false}
    }
  }
}
function back() {
  if(dialog.open) {dialog.close();return}
  detail='';chart=null
  render(); window.scrollTo(0,scroll); refresh()
}
document.addEventListener('input',e=>{
  if(e.target.type==='search') {search=e.target.value; $('#list').innerHTML=listing()}
})
document.addEventListener('click',e=>{
  const setup=e.target.closest('a[data-action="setup"]')
  if(setup && !e.defaultPrevented && tg?.openTelegramLink) {
    e.preventDefault()
    return tg.openTelegramLink(setup.href)
  }
  const btn=e.target.closest('button')
  if(!btn) return
  const {tab,key,action,period,filter:f,step}=btn.dataset
  if(action==='retry') return start()
  if(!data) return
  if(key && !present(data,key)) return
  if(action==='theme') {
    applyTheme(root.dataset.theme==='dark'?'light':'dark'); heading(); return
  }
  if(action==='alerts') return settings()
  if(btn.dataset.policy) return editPolicy(btn.dataset.policy)
  if(btn.dataset.balancer){balancerID=btn.dataset.balancer;offset=0;moves=null;render();return refresh()}
  if(action==='close') return dialog.close()
  if(action==='back') return back()
  if(f) {filter=f; render();return}
  if(btn.dataset.mode){mode=btn.dataset.mode;render();return}
  if(tab||key) mode=''
  if(tab) {page=tab;filter='all';detail=search='';offset=0}
  if(key) {if(!detail) scroll=window.scrollY;detail=key}
  if(step) offset=Math.max(0,offset+Number(step))
  if(period) seconds=Number(period)
  if(tab||key||period) {chart=null;render()}
  if(tab||key||step) window.scrollTo(0,0)
  if(tab||key||period||step||action==='reload') refresh()
})
let resize
window.addEventListener('resize',()=>{clearTimeout(resize);resize=setTimeout(paintChart,120)})
async function start(){
  try{
    if(!window.Telegram?.WebApp && location.hash.includes('tgWebAppData=')){
      await new Promise((ok,fail)=>{
        const sdk=document.createElement('script')
        sdk.onload=ok;sdk.onerror=fail
        sdk.src='https://telegram.org/js/telegram-web-app.js'
        document.head.append(sdk)
      })
    }
    tg=window.Telegram?.WebApp
    if(!tg?.initData) throw new Error('denied')
    tg.ready();tg.expand()
    applyTheme(root.dataset.theme)
    tg.BackButton?.onClick(back)
    await api('/api/v1/auth/telegram',{init_data:tg.initData})
    await refresh()
  }catch(e){failure(e)}
}
start()
const poll=()=>{if(data&&!document.hidden&&!dialog.open&&!$('.plot output:not([hidden])')) refresh()}
setInterval(poll,15000)
document.addEventListener('visibilitychange',poll)
