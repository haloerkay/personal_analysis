'use strict';
const $=id=>document.getElementById(id),colors=['#13be92','#538bf5','#efae4b','#a488e8'];
let d=window.PULSE;
const RAW_BASE='https://raw.githubusercontent.com/haloerkay/personal_analysis/pulse-data';
const isRemote=location.protocol!=='file:';

function el(tag,cls='',s=''){const n=document.createElement(tag);n.className=cls;n.textContent=s;return n}
function icon(target,k,filled=false){
 const paths={
  search:'M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  moon:'M20.5 14A9 9 0 0 1 10 3a9 9 0 1 0 10.5 11Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5M18.5 18.5L20 20M4 20l1.5-1.5m13-13L20 4',
  save:'M6 3h12v18l-6-4-6 4Z',
  share:'M12 15V2m-5 5 5-5 5 5M5 11H3v10h18V11h-2',
  arrow:'M5 19 19 5H6m13 0v13',
  cal:'M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z'
 };
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(svg.namespaceURI,'path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width',['share','arrow','cal'].includes(k)?15:19);svg.setAttribute('aria-hidden','true');
 path.setAttribute('d',paths[k]);path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1.8');path.setAttribute('fill',filled?'currentColor':'none');
 path.setAttribute('stroke-linejoin','round');path.setAttribute('stroke-linecap','round');svg.append(path);target.prepend(svg)
}

let lastEditionFetchAt=0,pendingFeed=null,editionCheckInFlight=false,uiUpdateNotified=false;
let productsData=d.products||null,productsVersion=d.products_version||'',productsLoading=null,productsFailed=false;
function applyFreshFeed(latest){
 if(!latest||!Array.isArray(latest.stories)||!Array.isArray(latest.sources)||!latest.generated)return false;
 const prevUi=d.ui_version||'',prevProd=productsVersion;
 d=latest;window.PULSE=latest;
 indexVersion=d.generated;
 archiveIndex=d.archive_dates||[];
 archiveCache.clear();
 sources.clear();
 for(const s of d.sources)sources.set(s.id,s.name);
 localDayBuckets.clear();
 for(const s of d.stories){
  const day=s.time.slice(0,10);
  if(!localDayBuckets.has(day))localDayBuckets.set(day,[]);
  localDayBuckets.get(day).push(s);
 }
 saved=saved.map(s=>d.stories.find(r=>r.id===s.id)||s);
 if(d.products){productsData=d.products;productsVersion=d.products_version||'';productsFailed=false}
 else if(d.products_version&&d.products_version!==prevProd){productsData=null;productsVersion=d.products_version;productsFailed=false}
 if(!liveMarket||(d.market?.updated&&(!liveMarket.updated||d.market.updated>=liveMarket.updated))){
  liveMarket=d.market||liveMarket;
 }
 const freshOk=d.sources.filter(s=>s.status==='ok').length;
 $('health').textContent=freshOk+' / '+d.sources.length+' 正常'+(d.pending?' · '+d.pending+' 篇待译':'');
 updateDate();
 renderHealth();
 renderAgenda();
 render();
 if(isRemote&&(d.editions?.length||d.slot))fetch(RAW_BASE+'/editions/index.json?t='+Date.now()).then(r=>r.ok?r.json():[]).then(populateIssues).catch(()=>{});
 if(prevUi&&d.ui_version&&d.ui_version!==prevUi&&!uiUpdateNotified){
  uiUpdateNotified=true;
  toast('界面有新版本，刷新页面即可应用');
 }else{
  toast('已自动同步至 '+d.generated.slice(11,16)+' 最新内容');
 }
 return true;
}
function flushPendingFeed(){
 if(pendingFeed&&!document.querySelector('dialog[open]')){
  const next=pendingFeed;pendingFeed=null;
  if(Date.parse(next.generated)>Date.parse(d.generated))applyFreshFeed(next);
 }
}
async function refreshEdition(force=false){
 if(!isRemote||document.hidden||editionCheckInFlight)return;
 if(!force&&Date.now()-lastEditionFetchAt<30000)return;
 if(todayCST!==getTodayCST()){
  if(selectedDate===todayCST)selectedDate=getTodayCST();
  todayCST=getTodayCST();updateDate();loadArchiveIndex();render();
 }
 editionCheckInFlight=true;
 lastEditionFetchAt=Date.now();
 try{
  const res=await fetch('feed.json?t='+Date.now(),{cache:'no-store'});
  if(!res.ok)return;
  const latest=await res.json();
  if(Date.parse(latest.generated)>Date.parse(d.generated)){
   if(document.querySelector('dialog[open]')){pendingFeed=latest}
   else{applyFreshFeed(latest)}
  }
 }catch{}
 finally{editionCheckInFlight=false}
}
if(isRemote&&location.search.includes('issue=')){
 const clean=new URL(location.href);clean.searchParams.delete('issue');
 history.replaceState(null,'',clean.pathname+clean.search+clean.hash);
}
setInterval(()=>refreshEdition(false),180000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){flushPendingFeed();refreshEdition(false)}});
window.addEventListener('pageshow',e=>{if(e.persisted){flushPendingFeed();refreshEdition(true);if(view==='market')refreshHourlyMarket(false)}});
document.addEventListener('close',flushPendingFeed,true);

function getTodayCST(){
 try{
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
  return `${parts.find(p=>p.type==='year').value}-${parts.find(p=>p.type==='month').value}-${parts.find(p=>p.type==='day').value}`;
 }catch{return d.generated.slice(0,10)}
}
function shiftDate(dayStr,delta){
 const [y,m,day]=dayStr.split('-').map(Number);
 const dt=new Date(Date.UTC(y,m-1,day+delta));
 return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth()+1).padStart(2,'0')}-${String(dt.getUTCDate()).padStart(2,'0')}`;
}
function weekdayLabel(dayStr){
 const [y,m,day]=dayStr.split('-').map(Number);
 return '周'+'日一二三四五六'[new Date(Date.UTC(y,m-1,day)).getUTCDay()];
}

let todayCST=getTodayCST();
const deepTabs=['hot','tools','github','future','market'];
const tabs=[...deepTabs,'feed'];
function currentTab(){
 const tab=location.hash.slice(1).split('/')[0];
 return tabs.includes(tab)?tab:'brief'
}
let view=currentTab(),cat=-1,src='',topicQuery='',mGroup='all',limit=12,expanded=false,saved=[],readIds=new Set(),timer;
let dateMode='day',selectedDate=todayCST,feedSort='time';
let loadingArchive=false,archiveIndex=d.archive_dates||[],archiveCache=new Map();
let calOpen=false,calYear=Number(todayCST.slice(0,4)),calMonth=Number(todayCST.slice(5,7));
let discovery='repos',edition=null,editionRequest=0;
const currentBrief=()=>edition||d;
const dayNames={week:'近 7 日',rolling:'近 24 小时'};
const pendingDays=new Map(),failedDays=new Set();
let indexVersion=d.generated;
let liveMarket=d.market||null,lastMarketFetchAt=0;
const sources=new Map(d.sources.map(s=>[s.id,s.name]));

const MAX_READ_IDS=2000;
try{
 saved=JSON.parse(localStorage.pulseStories||'[]').map(s=>d.stories.find(r=>r.id===s.id)||s);
 const loadedReads=JSON.parse(localStorage.pulseRead||'[]');
 readIds=new Set(Array.isArray(loadedReads)?loadedReads.slice(-MAX_READ_IDS):[]);
 document.documentElement.classList.toggle('dark',localStorage.pulseTheme==='dark');
}catch{}
function persistRead(){
 if(readIds.size>MAX_READ_IDS)readIds=new Set([...readIds].slice(-MAX_READ_IDS));
 try{localStorage.pulseRead=JSON.stringify([...readIds])}catch{}
}
function markRead(id){if(!readIds.has(id)){readIds.add(id);persistRead()}}

function updateSavedBadge(){
 const b=$('savedBadge');b.textContent=String(saved.length);b.hidden=saved.length===0;
 $('savedBtn').classList.toggle('active',view==='saved');
}
function toast(t){$('toast').hidden=false;$('toast').textContent=t;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,2400)}
function theme(){
 const dark=document.documentElement.classList.contains('dark');
 document.querySelector('meta[name=theme-color]').content=dark?'#10141c':'#fdfefe';
 $('theme').replaceChildren();icon($('theme'),dark?'sun':'moon');
}
$('theme').onclick=()=>{document.documentElement.classList.toggle('dark');theme();try{localStorage.pulseTheme=document.documentElement.classList.contains('dark')?'dark':'light'}catch{}};
theme();icon($('searchOpen'),'search');icon($('share'),'share');icon($('calIcon'),'cal');icon($('savedBtn'),'save');updateSavedBadge();

function updateDate(){
 const stamp=currentBrief().generated,day=stamp.slice(0,10);
 $('date').textContent=Number(day.slice(5,7))+' 月 '+Number(day.slice(8))+' 日';
 $('weekday').textContent='星期'+'日一二三四五六'[new Date(day+'T00:00:00Z').getUTCDay()];
 const stampEl=$('stamp');
 stampEl.replaceChildren(stamp.slice(11,16)+(edition?' 发布':' 更新'));
 if(!edition){
  const ageMin=Math.floor((Date.now()-Date.parse(stamp))/60000);
  if(Number.isFinite(ageMin)&&ageMin>=95){
   stampEl.append(' ',el('span','stale-warn','延迟 '+(ageMin/60).toFixed(1)+'h'));
  }
 }
 stampEl.title=stamp.slice(0,16).replace('T',' ')+' 北京时间';
}
const ok=d.sources.filter(s=>s.status==='ok').length;
$('health').textContent=ok+' / '+d.sources.length+' 正常'+(d.pending?' · '+d.pending+' 篇待译':'');

// Seed day buckets from bundled 7-day feed.js
const localDayBuckets=new Map();
for(const s of d.stories){
 const day=s.time.slice(0,10);
 if(!localDayBuckets.has(day))localDayBuckets.set(day,[]);
 localDayBuckets.get(day).push(s);
}


function getArchiveCountMap(){
 const map=new Map();
 for(const [day,list] of localDayBuckets.entries())map.set(day,list.length);
 for(const item of archiveIndex){
  if(item&&item.date)map.set(item.date,Math.max(map.get(item.date)||0,item.readable??item.count??0));
 }
 return map;
}

const filterNames={unread:'只看未读',analysis:'仅看 AI 简析',official:'官方与监管',first:'首次报道',follow:'我的关注',group:'合并同题'};
const filters=Object.fromEntries(Object.keys(filterNames).map(k=>[k,false]));
let archiveSearch=null,archiveBusy=false,archiveFailed=false,calendarPeriod='week7',calendarArea='全部',calendarStars=3;
const follow=new Set();
try{for(const sym of JSON.parse(localStorage.pulseWatch||'[]'))follow.add(sym)}catch{}
const symbolFor=s=>s.tickers||[];
function trend(values){
 const series=values.filter(Number.isFinite).slice(-7);
 if(series.length<2)return el('small','mini','积累中');
 const min=Math.min(...series),span=Math.max(...series)-min||1;
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 120 30');svg.setAttribute('class','spark');
 const line=document.createElementNS(svg.namespaceURI,'polyline');
 line.setAttribute('points',series.map((v,i)=>[i*116/(series.length-1)+2,27-(v-min)/span*24].join(',')).join(' '));
 line.setAttribute('fill','none');line.setAttribute('stroke',series.at(-1)>=series[0]?'var(--up)':'var(--dn)');
 line.setAttribute('stroke-width','2');svg.append(line);svg.setAttribute('aria-label',series.join(' → '));return svg;
}
function marketSeries(it){
 const recorded=Object.values(d.market_history||{}).map(m=>m[it.symbol]).filter(Number.isFinite);
 return (it.trend?.length>1?it.trend:recorded).slice(-7);
}
function stockDetail(it){
 const content=$('inside'),watch=el('button','mini-btn',follow.has(it.symbol)?'取消关注':'＋ 关注');
 watch.onclick=()=>{
  if(follow.has(it.symbol))follow.delete(it.symbol);else follow.add(it.symbol);
  try{localStorage.pulseWatch=JSON.stringify([...follow])}catch{toast('仅本次浏览可用')}
  stockDetail(it);renderMarket()
 };
 const series=marketSeries(it);
 content.replaceChildren(el('h2','',it.label+'　'+Number(it.price).toLocaleString('en-US',{maximumFractionDigits:4})),watch,el('p','hint',(it.source||'')+' · '+(it.time||liveMarket.updated)+' 北京时间'));
 if(series.length>1)content.append(trend(series),el('p','hint','最近 '+series.length+' 个数据点 · '+series.join(' → ')));
 const news=d.stories.filter(s=>symbolFor(s).includes(it.symbol));
 content.append(el('h3','','关联报道 · '+news.length));
 for(const s of news){
  const b=el('button','related',s.time.slice(5,10)+'  '+s.title);
  b.onclick=()=>show(s);content.append(b)
 }
 const more=el('button','mini-btn','搜索全部归档');
 more.onclick=()=>{$('detail').close();openSearch(it.symbol,true)};
 content.append(more);
 if(!$('detail').open)$('detail').showModal()
}
const monthLoads=new Map();
async function monthRows(month){
 const file=d.archive_months?.[month];
 const expected=archiveIndex.filter(e=>e.date.startsWith(month)).reduce((n,e)=>n+(e.readable??0),0);
 if(!file&&d.archive_months&&!expected)return [];
 if(monthLoads.has(month))return monthLoads.get(month);
 const promise=(async()=>{
  const remote=RAW_BASE+'/archive/months/'+month+'.json?v='+encodeURIComponent(indexVersion);
  const base=location.hostname==='127.0.0.1'?'https://haloerkay.github.io/personal_analysis/':'';
  for(const url of file?[base+'months/'+file,remote]:[remote]){
   try{
    const res=await fetch(url);
    if(!res.ok)continue;
    const items=await res.json();
    if(Array.isArray(items)&&items.length>=expected&&items.every(s=>s.time.startsWith(month)))return items
   }catch{}
  }
  throw Error('incomplete month')
 })();
 monthLoads.set(month,promise);
 try{return await promise}catch(e){monthLoads.delete(month);throw e}
}
async function searchArchive(){
 if(archiveBusy){archiveSearch=[];render();return}
 archiveBusy=true;archiveFailed=false;archiveSearch=[];render();
 const months=[...new Set(archiveIndex.map(x=>x.date.slice(0,7)))];
 const all=new Map(d.stories.map(s=>[s.id,s]));
 async function worker(){
  while(months.length){
   const key=months.shift();
   try{
    for(const row of await monthRows(key)){
     if(row.translated===false||!row.id)continue;
     if(!all.has(row.id)||row.time>all.get(row.id).time)all.set(row.id,row);
    }
   }catch{archiveFailed=true}
  }
 }
 await Promise.all([worker(),worker(),worker()]);
 archiveBusy=false;
 if(archiveSearch!==null){
  archiveSearch=[...all.values()];
  if(!archiveSearch.length&&archiveFailed)archiveSearch=d.stories;
  render()
 }
}
function openSearch(term,all=false){
 view='feed';dateMode='week';src='';cat=-1;topicQuery='';limit=12;
 feedSort='time';
 for(const k in filters)filters[k]=false;
 $('searchBox').hidden=false;$('search').value=term;
 if(all)searchArchive();else render();
 $('search').focus();$('searchBox').scrollIntoView({block:'nearest'})
}
const menu=$('feedOptions');
for(const [k,label] of Object.entries(filterNames)){
 const control=el('input');control.type='checkbox';control.id='filter-'+k;
 control.onchange=()=>{filters[k]=control.checked;limit=12;render()};
 const wrap=el('label');wrap.append(control,label);$('switches').append(wrap)
}
for(const s of [...d.sources].sort((a,b)=>a.name.localeCompare(b.name,'zh-CN'))){
 $('feedSource').add(new Option(s.name,s.id))
}
$('feedSource').onchange=()=>{src=$('feedSource').value;limit=12;render()};
$('feedOrder').onchange=()=>{feedSort=$('feedOrder').value;limit=12;render()};
$('applyFilters').onclick=()=>{menu.open=false;menu.querySelector('summary').focus()};
$('resetFeed').onclick=()=>{
 for(const k in filters)filters[k]=false;
 src='';feedSort='time';limit=12;render()
};
$('markDay').onclick=()=>{
 const unread=feedRows().filter(s=>!readIds.has(s.id));
 if(unread.length&&!confirm('将 '+selectedDate+' 的 '+unread.length+' 篇未读报道标为已读？'))return;
 for(const s of unread)readIds.add(s.id);
 menu.open=false;persistRead();render()
};
$('searchHistory').onclick=()=>{menu.open=false;openSearch($('search').value,true)};
$('exitHistory').onclick=()=>{archiveSearch=null;render()};
menu.ontoggle=()=>{if(menu.open)closeCalendar()};
document.addEventListener('click',e=>{if(!menu.contains(e.target))menu.open=false});
function renderOptions(){
 const all=archiveSearch!==null,active=$('activeFilters');
 active.replaceChildren();active.hidden=true;
 $('dateStatus').hidden=view!=='feed';
 if(view!=='feed'){menu.open=false;return}
 $('feedOrder').value=feedSort;$('feedSource').value=src;
 $('dateBar').querySelector('.date-nav').hidden=all;
 $('exitHistory').hidden=!all;
 $('markDay').hidden=all||dateMode!=='day';
 $('markDay').disabled=loadingArchive||failedDays.has(selectedDate);
 $('searchHistory').hidden=all;
 function chip(text,clear){
  const b=el('button','clear-filter',text+' ×');b.onclick=()=>{clear();limit=12;render()};active.append(b)
 }
 for(const [k,label] of Object.entries(filterNames)){
  $('filter-'+k).checked=filters[k];
  if(filters[k])chip(label,()=>filters[k]=false)
 }
 if(src)chip(sources.get(src)||src,()=>src='');
 const count=active.childElementCount;
 $('filterCount').textContent=count?'筛选 '+count:'筛选';
 if(all&&archiveFailed){
  const b=el('button','mini-btn','部分月份加载失败 · 重试');b.onclick=searchArchive;active.append(b)
 }
 active.hidden=!active.childElementCount
}
function coverage(s,container){
 const related=[...(s.coverage||[]),...(s.timeline||[]),...(s.grouped||[])];
 const seen=new Set([s.url]);
 if(s.previous_summary)container.append(el('h4','','上次记录'),el('p','hint',s.previous_summary));
 const box=el('section','box');
 box.append(el('h4','','事件追踪 · 同题来源'));
 for(const item of related.sort((a,b)=>b.time.localeCompare(a.time))){
  if(seen.has(item.url)||!/^https?:\/\//.test(item.url))continue;
  seen.add(item.url);
  const a=el('a','related',item.time.slice(5,16).replace('T',' ')+' · '+(sources.get(item.source)||item.source)+' · '+item.title+' ↗');
  a.href=item.url;a.target='_blank';a.rel='noopener noreferrer';box.append(a)
 }
 if(seen.size>1)container.append(box);
 for(const sym of symbolFor(s)){
  const b=el('button','mini-btn',tickerDisplayName(sym)+' 相关报道');
  b.onclick=()=>{$('detail').close();openSearch(sym,true)};container.append(b)
 }
}
function renderHealth(){
 const u=d.usage,history=d.health_history||[],box=$('quality');
 if(!u){box.hidden=true;return}
 const fail=new Map();
 for(const entry of history)for(const id of entry.failed)fail.set(id,(fail.get(id)||0)+1);
 const daily=history.filter(h=>h.at.slice(0,10)===d.generated.slice(0,10));
 box.replaceChildren(el('summary','','内容质量与 AI 用量'),
  el('p','hint','候选 '+u.candidates+' · 展示 '+u.visible+' · 已分析 '+u.analyzed),
  el('p','hint','本次请求 '+u.requests+' 次，备用模型 '+u.paid+' 次'),
  el('p','hint','今日已记录 '+daily.length+' 次构建 · 备用调用 '+daily.reduce((sum,h)=>sum+h.paid,0)+' 次'),
  el('p','hint','最近 '+history.length+' 次构建 · 信源异常'));
 if(!fail.size)box.append(el('p','hint','暂无异常'));
 for(const [id,n] of [...fail].sort((a,b)=>b[1]-a[1]))box.append(el('p','hint',(sources.get(id)||id)+' · '+n+' 次'))
}
renderHealth();

function tickerDisplayName(sym){
 return {'BTC-USD':'BTC','ETH-USD':'ETH','SOL-USD':'SOL','^DJI':'道指','^NDX':'纳指100','^GSPC':'标普500','000001':'上证','000300':'沪深300','HSI':'恒指','HSTECH':'恒科'}[sym]||sym;
}

function parseMarketAgeMinutes(updatedStr){
 if(!updatedStr||!/^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}/.test(updatedStr))return null;
 const ms=Date.parse(updatedStr.slice(0,16).replace(' ','T')+':00+08:00');
 return Number.isNaN(ms)?null:Math.max(0,Math.floor((Date.now()-ms)/60000));
}
function updateMarketNote(){
 const m=liveMarket;if(!m)return;
 const note=$('marketNote');note.replaceChildren();
 const ageMin=parseMarketAgeMinutes(m.updated);
 if(m.updated)note.append(m.updated.slice(5,16)+' 更新');
 if(ageMin!==null&&ageMin>=95)note.append(' ',el('span','stale-warn','延迟 '+(ageMin/60).toFixed(1)+' 小时'));
}
function renderMarket(){
 const panel=$('marketPanel'),m=liveMarket;
 const hasData=Boolean(m&&((m.items&&m.items.length)||m.fear_greed));
 panel.hidden=(view!=='market');
 if(view!=='market')return;
 const tabs=[['all','全部'],['us','美国股指'],['cn_hk','中国与港股'],['global','全球'],['watch','关注']];
 $('marketTabs').replaceChildren();
 tabs.forEach(([k,label])=>{const b=el('button',mGroup===k?'on':'',label);b.type='button';b.onclick=()=>{mGroup=k;renderMarket()};$('marketTabs').append(b)});
 $('marketStrip').replaceChildren();
 if(!hasData){
  $('marketStrip').append(el('div','market-empty','暂无行情'));
  $('marketNote').textContent='';
  return;
 }
 (m.items||[]).filter(it=>mGroup==='all'||it.group===mGroup||(mGroup==='watch'&&follow.has(it.symbol))).forEach(it=>{
  const card=el('button','tick');card.type='button';card.onclick=()=>stockDetail(it);
  const priceStr=Number(it.price).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:it.symbol==='CNY=X'?4:2});
  const pctVal=it.pct;
  const cls=pctVal==null?'flat':pctVal>0?'up':pctVal<0?'dn':'flat';
  const pctStr=pctVal==null?'—':(pctVal>0?'+'+pctVal.toFixed(2)+'%':pctVal<0?pctVal.toFixed(2)+'%':'0.00%');
  card.append(el('span','tl',it.label),el('span','tp',priceStr),el('span','tc '+cls,pctStr));
  card.title=(it.source||'')+(it.time?' · '+it.time+' 北京时间':'');
  card.append(trend(marketSeries(it)));
  if(it.time)card.append(el('small','mini',it.time));
  $('marketStrip').append(card);
 });
 if(m.fear_greed&&mGroup==='all'){
  const f=m.fear_greed,card=el('div','tick');
  card.append(el('span','tl','恐慌贪婪指数'),el('span','tp',f.value+' / 100'),el('span','tc '+(f.value<=25?'dn':f.value>=75?'up':'flat'),f.label));
  card.title='Alternative.me · '+(f.time||'');
  $('marketStrip').append(card);
 }
 if(mGroup==='watch'&&!$('marketStrip').childElementCount)$('marketStrip').append(el('p','hint','暂无关注'));
 updateMarketNote();
}

async function refreshHourlyMarket(manual=false){
 if(view!=='market')return;
 if(!isRemote){if(manual)toast('本地预览模式使用内置快照');return}
 lastMarketFetchAt=Date.now();
 try{
  const bust=manual?Date.now():Math.floor(Date.now()/60000);
  const resp=await fetch(`${RAW_BASE}/market.json?t=${bust}`,{cache:'no-store'});
  if(!resp.ok)throw new Error('HTTP '+resp.status);
  const remote=await resp.json();
  if(remote&&((remote.items&&remote.items.length)||remote.fear_greed)){
   if(!liveMarket||!liveMarket.updated||remote.updated>liveMarket.updated){
    liveMarket=remote;renderMarket();
    if(manual)toast('已刷新至 '+remote.updated+' 快照');
   }else{
    updateMarketNote();
    if(manual)toast('当前已是最新快照（'+liveMarket.updated+'）');
   }
  }
 }catch{
  updateMarketNote();
  if(manual)toast('暂未获取到最新小时快照，继续显示内置数据');
 }
}
$('marketRefresh').onclick=()=>refreshHourlyMarket(true);
renderMarket();
if(isRemote){
 setInterval(()=>{if(document.visibilityState==='visible')refreshHourlyMarket(false)},10*60*1000);
 document.addEventListener('visibilitychange',()=>{
  if(document.visibilityState==='visible'&&Date.now()-lastMarketFetchAt>60*1000)refreshHourlyMarket(false);
 });
}

async function loadArchiveIndex(){
 if(!isRemote||d.archive_months)return;
 try{
  const resp=await fetch(`${RAW_BASE}/archive/index.json?t=${Math.floor(Date.now()/300000)}`,{cache:'no-store'});
  if(!resp.ok)return;
  const idx=await resp.json();
  if(idx&&Array.isArray(idx.dates)){
   const version=idx.updated?.replace(' ','T').replace(/^(.*T\d\d:\d\d)$/,'$1+08:00');
   if(Date.parse(version)<Date.parse(indexVersion)-60000)return;
   archiveIndex=idx.dates;indexVersion=version||indexVersion;
   render();if(calOpen)renderCalendar()
  }
 }catch{if(view==='feed')toast('归档索引未更新，正在使用随页索引')}
}

function selectSpecificDay(day){
 if(!/^\d{4}-\d{2}-\d{2}$/.test(day))return;
 dateMode='day';selectedDate=day>todayCST?todayCST:day;limit=12;
 calYear=Number(selectedDate.slice(0,4));calMonth=Number(selectedDate.slice(5,7));
 closeCalendar();render();
}
function visibleDays(){
 if(dateMode==='day')return [selectedDate];
 return Array.from({length:dateMode==='week'?7:2},(_,i)=>shiftDate(todayCST,-i));
}
function feedRows(){
 const rows=new Map(),now=Date.now();
 for(const day of visibleDays()){
  const archive=archiveCache.get(day)?.stories||[];
  for(const row of [...archive,...(localDayBuckets.get(day)||[])]){
   const time=Date.parse(row.time);
   if(dateMode==='rolling'&&(time<now-86400000||time>now))continue;
   if(!rows.has(row.id))rows.set(row.id,row);
  }
 }
 return [...rows.values()];
}
async function loadDay(day,version){
 pendingDays.set(day,version);
 try{
  if(d.archive_months){
   const entry=archiveIndex.find(e=>e.date===day);
   const stories=(await monthRows(day.slice(0,7))).filter(s=>s.time.startsWith(day)&&s.translated);
   if(stories.length<entry.readable)throw Error('missing day');
   if(pendingDays.get(day)===version)archiveCache.set(day,{version,stories});
   return
  }
  const res=await fetch(RAW_BASE+'/archive/'+day+'.json?v='+encodeURIComponent(version),{cache:'no-store'});
  if(!res.ok)throw Error('archive');
  const payload=await res.json();
  const expected=archiveIndex.find(e=>e.date===day)?.count;
  if(payload.count<expected)throw Error('stale archive');
  if(payload.date!==day||!Array.isArray(payload.stories)||payload.count!==payload.stories.length)throw Error('archive');
  if(pendingDays.get(day)===version)archiveCache.set(day,{version,stories:payload.stories.filter(s=>s.translated)});
 }catch{if(pendingDays.get(day)===version)failedDays.add(day)}
 finally{
  if(pendingDays.get(day)===version)pendingDays.delete(day);
  if(view==='feed'&&visibleDays().includes(day))render();
 }
}
function loadVisibleDays(){
 const days=visibleDays();
 if(isRemote)for(const day of days){
  const entry=archiveIndex.find(e=>e.date===day);
  if(!entry||failedDays.has(day))continue;
  const version=entry.version||indexVersion;
  if(archiveCache.get(day)?.version!==version&&pendingDays.get(day)!==version)loadDay(day,version);
 }
 loadingArchive=days.some(day=>pendingDays.has(day));
}
function issueLabel(slot){return slot.slice(0,10)+(slot.endsWith('-am')?' 早报':' 晚报')}
function populateIssues(slots){
 for(const slot of slots){
  if(!/^\d{4}-\d\d-\d\d-(am|pm)$/.test(slot))continue;
  if(!Array.from($('edition').options).some(o=>o.value===slot))$('edition').add(new Option(issueLabel(slot),slot));
 }
 $('edition').hidden=$('edition').options.length<2;
}
populateIssues(d.editions||[]);
if(isRemote&&(d.editions?.length||d.slot))fetch(RAW_BASE+'/editions/index.json?t='+Date.now()).then(r=>r.ok?r.json():[]).then(populateIssues).catch(()=>{});
$('edition').onchange=async()=>{
 picksExpanded=false;
 const request=++editionRequest,slot=$('edition').value;
 if(!slot){edition=null;render();return}
 try{
  const res=await fetch(RAW_BASE+'/editions/'+slot+'.json');
  if(!res.ok)throw Error('edition');
  const value=await res.json();
  if(request!==editionRequest)return;
  if(value.slot!==slot||!value.stories||!value.overview)throw Error('edition');
  edition=value;render()
 }catch{
  if(request!==editionRequest)return;
  $('edition').value=edition?.slot||'';toast('历史简报加载失败，请重试')
 }
};

function syncDateBar(){
 $('prevDay').disabled=(dateMode!=='day');
 $('nextDay').disabled=(dateMode!=='day'||selectedDate>=todayCST);
 if(dateMode!=='day')$('dateTriggerText').textContent=dayNames[dateMode];
 else{
  const tag=selectedDate===todayCST?' · 今天':selectedDate===shiftDate(todayCST,-1)?' · 昨天':' · '+weekdayLabel(selectedDate);
  $('dateTriggerText').textContent=(selectedDate.startsWith(todayCST.slice(0,4))?selectedDate.slice(5):selectedDate)+tag;
 }
}
function openCalendar(){menu.open=false;calYear=Number(selectedDate.slice(0,4));calMonth=Number(selectedDate.slice(5,7));calOpen=true;$('calPopover').hidden=false;$('dateTrigger').setAttribute('aria-expanded','true');renderCalendar()}
function closeCalendar(){calOpen=false;$('calPopover').hidden=true;$('dateTrigger').setAttribute('aria-expanded','false')}
function renderCalendar(){
 const pop=$('calPopover');pop.replaceChildren();
 const counts=getArchiveCountMap();
 const yearsSet=new Set([Number(todayCST.slice(0,4)),calYear]);
 for(const k of counts.keys())yearsSet.add(Number(k.slice(0,4)));
 const minKnown=Math.min(...yearsSet);
 for(let y=minKnown-1;y<=Number(todayCST.slice(0,4));y++)yearsSet.add(y);
 const years=[...yearsSet].sort((a,b)=>b-a);

 const head=el('div','cal-head');
 const prevM=el('button','cal-nav','‹');prevM.type='button';prevM.onclick=()=>{if(calMonth===1){calMonth=12;calYear-=1}else calMonth-=1;renderCalendar()};
 const mid=el('div','cal-head-mid');
 const ySel=el('select');ySel.setAttribute('aria-label','选择年份');
 years.forEach(y=>{const o=el('option','',y+'年');o.value=String(y);o.selected=(y===calYear);ySel.append(o)});
 ySel.onchange=()=>{calYear=Number(ySel.value);renderCalendar()};
 const mSel=el('select');mSel.setAttribute('aria-label','选择月份');
 for(let m=1;m<=12;m++){const o=el('option','',m+'月');o.value=String(m);o.selected=(m===calMonth);mSel.append(o)}
 mSel.onchange=()=>{calMonth=Number(mSel.value);renderCalendar()};
 mid.append(ySel,mSel);
 const nextM=el('button','cal-nav','›');nextM.type='button';
 nextM.disabled=(calYear===Number(todayCST.slice(0,4))&&calMonth>=Number(todayCST.slice(5,7)))||calYear>Number(todayCST.slice(0,4));
 nextM.onclick=()=>{if(calMonth===12){calMonth=1;calYear+=1}else calMonth+=1;renderCalendar()};
 head.append(prevM,mid,nextM);pop.append(head);

 const wds=el('div','cal-weekdays');['一','二','三','四','五','六','日'].forEach(w=>wds.append(el('span','',w)));pop.append(wds);
 const grid=el('div','cal-grid');
 const firstDay=new Date(Date.UTC(calYear,calMonth-1,1)).getUTCDay();
 const offset=(firstDay+6)%7;
 const daysInMonth=new Date(Date.UTC(calYear,calMonth,0)).getUTCDate();
 for(let i=0;i<offset;i++)grid.append(el('span','cal-day empty'));
 for(let day=1;day<=daysInMonth;day++){
  const ds=`${calYear}-${String(calMonth).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
  const cnt=counts.get(ds)||0;
  const btn=el('button','cal-day',String(day));btn.type='button';
  if(cnt>0)btn.classList.add('has-data');
  if(ds===todayCST)btn.classList.add('today');
  if(dateMode==='day'&&ds===selectedDate)btn.classList.add('selected');
  if(ds>todayCST)btn.disabled=true;
  btn.title=cnt>0?`${ds} · ${cnt} 篇归档报道`:`${ds} · 暂无归档`;
  btn.onclick=()=>selectSpecificDay(ds);
  grid.append(btn);
 }
 pop.append(grid);
 const allDays=[...counts.keys()].sort();
 const foot=el('div','cal-foot');
 foot.append(el('span','',allDays.length?`已归档 ${allDays.length} 天 · 最早 ${allDays[0].slice(5)}`:'暂无历史归档'));
 pop.append(foot);
 const range=el('div','seg range');
 for(const [key,label] of Object.entries({day:'今天',rolling:'近 24 小时',week:'近 7 日'})){
  const b=el('button',dateMode===key&&(key!=='day'||selectedDate===todayCST)?'on':'',label);
  b.id={day:'btnToday',rolling:'btn24',week:'btnWeek'}[key];
  b.onclick=()=>{dateMode=key;selectedDate=todayCST;limit=12;closeCalendar();render()};
  range.append(b)
 }
 pop.prepend(range);
}

$('dateTrigger').onclick=e=>{e.stopPropagation();calOpen?closeCalendar():openCalendar()};
$('prevDay').onclick=()=>{if(dateMode==='day')selectSpecificDay(shiftDate(selectedDate,-1))};
$('nextDay').onclick=()=>{if(dateMode==='day'&&selectedDate<todayCST)selectSpecificDay(shiftDate(selectedDate,1))};
document.addEventListener('click',e=>{if(calOpen&&!$('calPopover').contains(e.target)&&!e.target.closest('.date-trigger'))closeCalendar()});
$('retryArchive').onclick=()=>{failedDays.clear();loadArchiveIndex();render()};
function hotScoreFor(s){return (dateMode==='week'?s.hot?.score_7d:s.hot?.score_24h)??s.hot?.score??0}
function storyTags(s){return Array.isArray(s.tags)&&s.tags.length?s.tags:[s.category]}

function activeBaseStories(){
 if(view==='saved')return saved;
 if(view==='brief'){
  const issue=currentBrief(),all=new Map(issue.stories.map(s=>[s.id,s]));
  return issue.picks.map(id=>all.get(id)).filter(Boolean);
 }
 return archiveSearch??feedRows();
}

function updateDistribution(baseRows){
 $('legend').replaceChildren();
 const total=baseRows.length;
 $('number').textContent=total;
 $('distLabel').textContent=view==='saved'?'收藏':view==='brief'?'本期精选':archiveSearch!==null?'全部归档':dayNames[dateMode]||selectedDate;
 if(!total){$('ring').style.background='var(--line)';return}
 let pct=0;const parts=d.categories.map((name,i)=>{
  const n=baseRows.filter(s=>storyTags(s).includes(i)).length,start=pct;
  // Conic ring uses primary category so segments sum to 100%
  const primaryN=baseRows.filter(s=>s.category===i).length;
  pct+=100*primaryN/total;
  const b=el('button'),dot=el('i');b.type='button';dot.style.background=colors[i];b.append(dot,name,el('b','',n));b.onclick=()=>choose(i);$('legend').append(b);
  return colors[i]+' '+start+'% '+pct+'%'
 });
 $('ring').style.background='conic-gradient('+parts.join(',')+')';
}

function hasSummary(s){
 return s.summary && s.summary!==s.title && !/^(详见来源原文|点击查看原文|查看原文|详见原文)[。>…\s]*$/.test(s.summary);
}

function saveButton(s){
 const yes=saved.some(v=>v.id===s.id),save=el('button',yes?'save saved':'save');
 save.type='button';save.title=yes?'取消收藏':'收藏';
 save.setAttribute('aria-label',save.title+' · '+s.title);save.setAttribute('aria-pressed',String(yes));icon(save,'save',yes);
 save.onclick=()=>{
  saved=yes?saved.filter(t=>t.id!==s.id):[s,...saved];
  try{localStorage.pulseStories=JSON.stringify(saved);toast(yes?'已取消收藏':'已收藏')}catch{toast('仅本次浏览可用')}
  const inDialog=save.closest('dialog');
  if(inDialog){const replacement=saveButton(s);save.replaceWith(replacement);replacement.focus({preventScroll:true})}
  render();
 };
 return save;
}

// Keep Chinese words together in the headline without changing the copied title.
function headlineButton(text){
 const button=el('button','brief-title');
 if(!Intl.Segmenter){button.textContent=text;return button}
 for(const {segment} of new Intl.Segmenter('zh',{granularity:'word'}).segment(text)){
  button.append(/^[\u3400-\u9fff]{2,6}$/.test(segment)?el('span','word',segment):segment);
 }
 return button;
}

function briefStory(lead,label,featured,day){
 const box=el('section','brief-section');
 const head=el('div','meta');
 const when=lead.time.startsWith(day)?lead.time.slice(11,16):lead.time.slice(5,16).replace('T',' ');
 head.append(el('b','badge',label),el('span','',sources.get(lead.source)||lead.source),el('time','',when),saveButton(lead));
 const heading=el(featured?'h1':'h3'),title=featured?headlineButton(lead.title):el('button','brief-title',lead.title);
 title.onclick=()=>show(lead);heading.append(title);
 box.append(head,heading);
 if(hasSummary(lead))box.append(el('p','brief-fact',lead.summary));
 if(lead.analysis?.impact){
  const impact=el('p','brief-impact');
  impact.append(el('strong','','AI 简析'),lead.analysis.impact);box.append(impact);
 }
 return box
}

function renderOverview(){
 const panel=$('overviewPanel'),agenda=$('agenda'),issue=currentBrief();
 const brief=view==='brief';
 $('share').hidden=!brief||!!edition;
 $('issueBar').hidden=!brief;
 $('allNews').hidden=!brief;
 $('upcoming').hidden=true;
 $('feature').hidden=true;
 $('changeNote').hidden=true;
 panel.hidden=!brief||!issue.overview;
 if(!panel.hidden){
  updateDate();
  const ov=issue.overview,day=issue.generated.slice(0,10);
  const rows=new Map(issue.stories.map(r=>[r.id,r]));
  const sections=ov.sections||d.categories.map((label,category)=>({
   label,category,ids:issue.picks.filter(id=>rows.get(id)?.category===category)
  }));
  const top=rows.get(issue.picks[0]);
  if(top){
   $('feature').hidden=false;
   $('leadCopy').replaceChildren(briefStory(top,d.categories[top.category],true,day));
  }
  panel.replaceChildren();
  const seen=new Set([top?.id]);
  for(const group of sections){
   const articles=[];
   for(const id of [...group.ids,...(group.updates||[])]){
    if(!seen.has(id)&&rows.has(id)){articles.push(rows.get(id));seen.add(id)}
   }
   const [lead,...rest]=articles;
   if(!lead)continue;
   const box=briefStory(lead,group.label,false,day);
   for(const r of rest){
    const btn=el('button','brief-related');
    btn.append(el('span','',r.title),el('small','',sources.get(r.source)||r.source));btn.onclick=()=>show(r);box.append(btn)
   }
   panel.append(box)
  }
  const change=issue.changes;
  if(change&&(change.added.length||change.updated.length)){
   $('changeNote').hidden=false;
   $('changeNote').textContent='较 '+issueLabel(change.slot)+' 新增 '+change.added.length+' 篇，更新 '+change.updated.length+' 篇';
  }
  const next=[...(d.calendar?.events||[]),...(d.calendar?.indicators||[]).filter(e=>e.star>=3)]
   .filter(e=>Date.parse(e.time)>Date.now()&&Date.parse(e.time)<=Date.now()+86400000)
   .sort((a,b)=>a.time.localeCompare(b.time));
  $('upcoming').hidden=!!edition||!next.length;
  $('upcoming').replaceChildren(el('h3','','接下来 24 小时'));
  for(const ev of next.slice(0,4)){
   const btn=el('button','agenda-jump',ev.time.slice(5,16).replace('T',' ')+'  '+ev.title);
   btn.onclick=()=>{calendarPeriod='week7';calendarArea='全部';calendarStars=3;document.querySelector('[data-view=future]').click();
    const event=Array.from($('agenda').querySelectorAll('.event-row')).find(node=>node.textContent.includes(ev.title));
    event?.scrollIntoView({block:'center'})};$('upcoming').append(btn)
  }
 }
 agenda.hidden=view!=='future';

 $('marketPanel').hidden=view!=='market';
 if(!agenda.hidden)renderAgenda();
}

function renderAgenda(){
 const agenda=$('agenda'),cal=d.calendar||{events:[],missing:[]};
 const start=Date.now(),end=start+7*86400000;
 const today=getTodayCST(),weekEnd=shiftDate(today,6-(new Date(today+'T00:00Z').getUTCDay()+6)%7);
 const combined=[...cal.events,...(cal.indicators||[])].sort((a,b)=>a.time.localeCompare(b.time));
 const events=combined.filter(ev=>{
  if(ev.star!=null&&ev.star<calendarStars)return false;
  const date=ev.time.slice(0,10);
  if(calendarArea!=='全部'&&!ev.source.includes(calendarArea))return false;
  if(calendarPeriod==='today'&&date!==today||calendarPeriod==='tomorrow'&&date!==shiftDate(today,1)||calendarPeriod==='week'&&date>weekEnd)return false;
  return (date===today||Date.parse(ev.time)>start)&&Date.parse(ev.time)<=end;
 });
 const title=el('h2','','财经日历'),head=el('div','agenda-head');

 head.append(title,el('span','mini',events.length+' 项 · 北京时间'));
 agenda.replaceChildren(head);
 const controls=el('div','pills');
 for(const [key,name] of Object.entries({today:'今天',tomorrow:'明天',week:'本周',week7:'未来 7 天'})){
  const b=el('button','mini-btn'+(calendarPeriod===key?' on':''),name);
  b.onclick=()=>{calendarPeriod=key;renderAgenda()};controls.append(b)
 }
 const region=el('select','mini-btn');region.setAttribute('aria-label','公告来源');
 for(const area of new Set(['全部',...combined.map(ev=>ev.source)]))region.add(new Option(area==='全部'?'全部信源':area,area));
 region.value=calendarArea;region.onchange=()=>{calendarArea=region.value;renderAgenda()};
 controls.append(region);
 if(cal.indicators?.length){
  const select=el('select','mini-btn');select.setAttribute('aria-label','经济数据重要性');
  for(const [value,label] of [[0,'全部经济数据'],[3,'三星及以上'],[4,'四星及以上'],[5,'仅五星']])select.add(new Option(label,value));
  select.value=String(calendarStars);select.onchange=()=>{calendarStars=Number(select.value);renderAgenda()};controls.append(select)
 }
 agenda.append(controls);
 let day='',group;
 for(const ev of events){
  const date=ev.time.slice(0,10);
  if(day!==date){
   day=date;group=el('section','event-day');
   const label=day===getTodayCST()?'今天':'星期'+'日一二三四五六'[new Date(day+'T00:00:00Z').getUTCDay()];
   group.append(el('h3','',day.slice(5,10).replace('-',' 月 ')+' 日 · '+label));
   agenda.append(group);
  }
  if(ev.star!=null){
   const row=el('div','event-row indicator'),body=el('div');
   body.append(el('strong','',ev.title));
   const figures=el('div','figures');
   for(const [key,label] of [['previous','前值'],['consensus','预期'],['actual','公布'],['revised','修正']]){
    if(key==='revised'&&!ev[key])continue;
    const v=el('span','',label+' ');v.append(el('b','',ev[key]||'—'));figures.append(v)
   }
   body.append(figures);
   row.append(el('time','',ev.time.slice(11,16)),body,el('small','',ev.source+' · '+ev.star+' 星'));
   group.append(row);continue
  }
  const row=el('a','event-row');
  row.href=ev.url;row.target='_blank';row.rel='noreferrer noopener';
  const time=el('time','',ev.time.slice(11,16));time.dateTime=ev.time;
  row.append(time,el('span','',ev.title),el('small','',ev.source+' ↗'));
  group.append(row);
  const topic=ev.title.match(/非农|消费者价格|通胀|美联储|利率|GDP|CPI|PPI|PMI|就业|零售销售|原油|央行|财报/i)?.[0];
  if(topic){
   const news=el('button','mini-btn',topic+' · 相关报道');
   news.onclick=()=>openSearch(topic,true);group.append(news)
  }
 }
 if(!events.length)agenda.append(el('p','empty','当前范围暂无已确认的事件。'));
 const note=el('div','agenda-note');
 note.append(el('span','','日程更新于 '+(cal.asof||d.generated).slice(0,16).replace('T',' ')));
 if(cal.missing.length)note.append(el('span','','本次未获取 · '+cal.missing.join('、')));
 agenda.append(note);
}
setInterval(()=>{if(view==='future')renderAgenda()},60000);

function renderTopicChips(container,withLabel=false){
 const topics=d.hot_topics||[];
 container.replaceChildren();
 if(!topics.length)return false;
 if(withLabel)container.append(el('span','topic-bar-label','焦点话题'));
 topics.slice(0,withLabel?9:8).forEach(t=>{
  const btn=el('button','topic-chip'+(topicQuery===t.query?' on':''));btn.type='button';
  btn.append(el('span','',t.label),el('b','',String(t.count)));
  btn.title=`跨 ${t.sources} 个信源共 ${t.count} 篇报道，点击筛选`;
  btn.onclick=()=>{
   topicQuery=(topicQuery===t.query?'':t.query);
   limit=12;
   if(view==='saved'||view==='brief'){view='feed';dateMode='week'}
   render();$('heading').scrollIntoView({block:'start'});
  };
  container.append(btn);
 });
 return true;
}

function sourcePanel(){
 $('sources').replaceChildren();
 const mkBtn=s=>{
  const b=el('button','source'+(src===s.id?' active':''));b.type='button';const good=s.status==='ok';
  b.append(s.name,el('small','',good?s.count+' 篇':s.error||'未获取'),el('i',good?'ok':'ok fail'));
  b.onclick=()=>choose(-1,s.id);return b;
 };
 const main=[...d.sources].filter(s=>s.status!=='ok'||s.count>0)
  .sort((a,b)=>Number(a.status==='ok')-Number(b.status==='ok')||b.count-a.count);
 const quiet=[...d.sources].filter(s=>s.status==='ok'&&!s.count)
  .sort((a,b)=>a.name.localeCompare(b.name,'zh-CN'));
 for(const s of expanded?main:main.slice(0,6))$('sources').append(mkBtn(s));
 if(expanded&&quiet.length){
  const box=el('details','quiet-sources');
  box.append(el('summary','hint','低频守望源（'+quiet.length+' 个正常 · 暂无新文）'));
  for(const s of quiet)box.append(mkBtn(s));
  $('sources').append(box);
 }
 $('showAll').textContent=expanded?'收起信源 ↑':'查看全部 '+main.length+' 个活跃信源'+(quiet.length?'（+'+quiet.length+' 守望）':'')+' ↓';
}
$('showAll').onclick=()=>{expanded=!expanded;sourcePanel()};
function choose(i,id=''){archiveSearch=null;view='feed';dateMode='week';cat=i;src=id;topicQuery='';$('search').value='';limit=12;syncDateBar();render();$('heading').scrollIntoView({block:'start'})}

function meta(s,compact=false){
 const n=el('div','meta'),time=s.time.startsWith(todayCST)?s.time.slice(11,16):s.time.slice(5,16).replace('T',' ');
 const group=s.productTopics?s.productTopics.map(key=>toolNames[key]).join(' · '):d.categories[s.category];
 const when=el('time','',time);
 if(compact)n.append(when);
 if(!compact||cat<0)n.append(el('span','badge',group));
 n.append(el('span','',sources.get(s.source)||s.source));
 if(!compact)n.append(when);
 return n;
}
function original(s,cls=''){
 const lbl=s.kind==='聚合'?'查看聚合来源':s.kind==='镜像'?'核验官网原文':'查看原文';
 const a=el('a',cls,lbl);a.href=s.url;a.target='_blank';a.rel='noreferrer noopener';icon(a,'arrow');return a
}
function formatAnalysisText(s){
 return [s.title,hasSummary(s)?s.summary:'',s.analysis?'AI 简析 · '+s.analysis.impact:'',s.url].filter(Boolean).join('\n\n');
}
function analysisBlock(title,text,extraCls=''){
 const box=el('div','analysis-item'+(extraCls?' '+extraCls:''));
 box.append(el('h5','',title),el('p','',text));return box;
}
function show(s){
 markRead(s.id);
 const container=$('inside');container.replaceChildren();
 const byline=meta(s);
 byline.append(saveButton(s));
 container.append(byline,el('h2','',s.title));
 if(hasSummary(s))container.append(el('p','detail-summary',s.summary));
 if(s.analysis){
  container.append(analysisBlock('AI 简析',s.analysis.impact));
  if(s.facts_url){
   const facts=el('a','outlink','财务数据 ↗');facts.href=s.facts_url;facts.target='_blank';facts.rel='noreferrer noopener';
   container.append(facts);
  }
 }
 for(const [label,url] of [['Hacker News',s.hot?.hn_url],['Lobsters',s.hot?.lb_url]]){
  if(!url)continue;
  const link=el('a','outlink',label+' 讨论 ↗');link.href=url;link.target='_blank';link.rel='noopener noreferrer';container.append(link);
 }
 const relatedHot=social.focus.filter(g=>g.news.includes(s.id));
 if(relatedHot.length){
  container.append(el('h3','trend-discuss','平台讨论'));
  for(const group of relatedHot.slice(0,3))container.append(el('p','',group.title_zh||group.title),discussionLinks(group));
  container.append(socialCredit())
 }
 coverage(s,container);
 const foot=el('div','rowfoot'),actions=el('div','modal-actions');
 const copyAll=el('button','sec-btn',s.analysis?'复制分析':hasSummary(s)?'复制摘要':'复制标题');copyAll.type='button';
 copyAll.onclick=()=>share(formatAnalysisText(s),'已复制');
 const copyLink=el('button','sec-btn','复制链接');copyLink.type='button';
 copyLink.onclick=()=>share(s.url,'已复制原文链接');
 actions.append(copyAll,copyLink);
 foot.append(actions,original(s,'primary-btn'));
 container.append(foot);
 if(!$('detail').open)$('detail').showModal();
 $('detail').scrollTop=0;
 render();
}
$('close').onclick=()=>$('detail').close();
$('detail').onclick=e=>{if(e.target===$('detail')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close()}};

function buildArticleCard(s,indexNum,isRankedHot=false){
 const isRead=readIds.has(s.id);
 const a=el('article',isRead?'read':''),body=el('div'),ttl=el('button','title',s.title);
 ttl.type='button';ttl.onclick=()=>show(s);
 const info=meta(s,view==='feed'),changes=currentBrief().changes;
 if(view==='brief'&&changes){
  const flag=changes.updated.includes(s.id)?'进展':changes.added.includes(s.id)?'新入选':'';
  if(flag)info.prepend(el('span','badge ai',flag));
 }
 if(s.correction)info.prepend(el('span','badge warn','更正'));

 if(s.grouped?.length)info.append(el('span','badge multi','合并 '+(s.grouped.length+1)+' 篇'));
 if(isRankedHot)info.prepend(el('b','rank',String(indexNum).padStart(2,'0')));
 body.append(info,ttl);
 if(isRankedHot&&s.hot){
  const sc=hotScoreFor(s);
  const hrow=el('div','heat-row');
  const bar=el('span','heat-bar'),fill=el('i');fill.style.width=Math.max(8,Math.min(100,sc))+'%';bar.append(fill);
  hrow.append(bar,el('span','heat-score','热度 '+sc.toFixed(1)),el('span','heat-reasons',(s.hot.reasons||[]).join(' · ')));
  body.append(hrow);
 }
 if(view==='feed')a.classList.add('compact');
 else if(hasSummary(s))body.append(el('p','summary',s.summary));
 if(view==='brief')body.append(original(s,'outlink'));
 a.append(body,saveButton(s));return a;
}

function renderExternalHotPanel(){
 const panel=$('externalHotPanel');
 const inFeed=new Set(d.stories.map(s=>s.url));
 const ext=(d.external_hot||[]).filter(x=>!inFeed.has(x.url)&&!x.matched);
 const discussions=d.stories.filter(s=>s.hot?.hn_url||s.hot?.lb_url);
 panel.hidden=false;panel.replaceChildren();
 const head=el('div','ext-head');
 head.append(el('h3','','Hacker News · Lobsters'));
 panel.append(head);

 const list=el('div','ext-list');
 ext.forEach(item=>{
  const row=el('div','ext-item');
  row.append(el('span','ext-plat'+(item.platform==='Lobsters'?' lb':''),item.platform));
  const mid=el('div');
  const mainTitle=item.title_zh||item.title;
  const tl=el('a','ext-title',mainTitle);tl.href=item.url;tl.target='_blank';tl.rel='noreferrer noopener';
  mid.append(tl);
  const m=el('div','ext-meta');
  m.append(el('span','',`${item.points} 赞 · ${item.comments} 评`),el('span','',(item.time||'').slice(5,16).replace('T',' ')));
  mid.append(m);
  const go=el('a','ext-go','看讨论 ↗');go.href=item.discuss_url||item.url;go.target='_blank';go.rel='noreferrer noopener';
  row.append(mid,go);list.append(row);
 });
 if(!ext.length)list.append(el('p','empty','本期暂无额外讨论。'));
 panel.append(list);
 if(discussions.length)panel.append(el('h3','','已收录报道的讨论'));
 for(const s of discussions){
  const row=el('div','community-row'),b=el('button','',s.title);
  b.onclick=()=>show(s);row.append(b);
  for(const [name,url] of [['HN',s.hot.hn_url],['Lobsters',s.hot.lb_url]]){
   if(!url)continue;
   const link=el('a','outlink',name+' ↗');link.href=url;link.rel='noopener noreferrer';link.target='_blank';row.append(link)
  }
  panel.append(row);
 }
}

const toolNames={all:'全部',models:'模型发布',pricing:'API 价格',coding:'编程工具',agents:'Agent',mcp:'MCP'};
let toolTopic='all',newsLimit=12,rateLimit=30;
function chooseToolTopic(key){
 toolTopic=key;newsLimit=12;rateLimit=30;
 renderTools();
}
for(const [key,label] of Object.entries(toolNames)){
 const button=el('button','',label);
 button.dataset.topic=key;
 button.onclick=()=>chooseToolTopic(key);
 $('toolTopics').append(button);
}
$('toolQuery').oninput=()=>chooseToolTopic(toolTopic);
$('toolMore').onclick=()=>{newsLimit+=12;renderTools()};
$('rateOrder').onchange=()=>{rateLimit=30;renderTools()};
$('rateMore').onclick=()=>{
 if(toolTopic!=='pricing'){chooseToolTopic('pricing');window.scrollTo(0,0)}
 else{rateLimit+=30;renderTools()}
};

function renderRates(prices,products,full){
 const order=$('rateOrder').value;
 $('rateOrder').hidden=!full;
 $('rateTitle').textContent=full?'API 价格 · '+prices.length+' 个模型':'API 价格速览';
 const stamp=products.pricedAt?.slice(5,16).replace('T',' ');
 const cached=products.unavailable?.includes('rates');
 $('rateStamp').replaceChildren('OpenRouter · 美元 / 百万 Token');
 if(stamp)$('rateStamp').append(el('span','',(cached?'上次成功获取 ':'更新于 ')+stamp+' 北京时间'));
 if(full&&order!=='created')prices.sort((a,b)=>a[order]-b[order]);
 const vendors=new Set(['openai','anthropic','google','deepseek','qwen','moonshotai','z-ai','minimax']);
 const shortlist=prices.filter(m=>vendors.delete(m.id.split('/')[0]));
 const rows=full?prices.slice(0,rateLimit):shortlist.length?shortlist:prices.slice(0,8);
 const table=el('table'),head=table.createTHead().insertRow(),body=table.createTBody();
 for(const label of full?['模型','上下文','输入','输出']:['模型','输入','输出'])head.append(el('th','',label));
 for(const model of rows){
  const row=body.insertRow(),link=el('a','',full?model.name:model.name.replace(/^[^:]+: /,''));
  link.href='https://openrouter.ai/'+model.id;
  link.target='_blank';link.rel='noopener noreferrer';link.title=model.id;
  row.insertCell().append(link);
  if(full){
   row.cells[0].append(el('small','',model.id));
   row.insertCell().textContent=model.context?model.context.toLocaleString('en-US'):'—';
  }
  row.insertCell().textContent=model.input;
  row.insertCell().textContent=model.output;
 }
 $('rateList').replaceChildren(prices.length?table:el('p','empty',products.prices?.length?'没有匹配的模型':'暂未获取到报价'));
 if(full)$('rateList').append(el('p','rate-note','文本价格，不含缓存与长上下文附加费用。'));
 $('rateMore').hidden=prices.length<=rows.length;
 $('rateMore').textContent=full?'加载更多报价 ↓':'查看全部 '+prices.length+' 个模型 →';
}

function ensureProducts(retry=false){
 if(productsData&&!retry)return Promise.resolve(productsData);
 if(productsLoading&&!retry)return productsLoading;
 if(!isRemote)return Promise.resolve(productsData);
 productsFailed=false;
 const ver=productsVersion||String(Date.now());
 productsLoading=fetch('products.json?v='+encodeURIComponent(ver),{cache:retry?'no-store':'default'})
  .then(r=>{if(!r.ok)throw new Error('HTTP '+r.status);return r.json()})
  .then(data=>{productsData=data;productsFailed=false;return data})
  .catch(()=>{productsFailed=true;return null})
  .finally(()=>{productsLoading=null;if(view==='tools')renderTools()});
 return productsLoading;
}

function renderTools(){
 const products=productsData||d.products||null,query=$('toolQuery').value.trim().toLowerCase();
 const full=toolTopic==='pricing';
 for(const b of $('toolTopics').children){
  const active=b.dataset.topic===toolTopic;
  b.classList.toggle('on',active);b.setAttribute('aria-pressed',String(active));
 }
 if(!products){
  $('toolHeading').textContent=full?'价格动态':'近期更新';
  $('toolStatus').hidden=true;
  $('toolCount').textContent=productsFailed?'加载失败':'正在加载…';
  $('toolNews').replaceChildren();
  if(productsFailed){
   const btn=el('button','mini-btn','重试加载');btn.type='button';btn.onclick=()=>{ensureProducts(true);renderTools()};
   const box=el('p','empty','暂未获取到 AI 工具与报价数据。 ');box.append(btn);$('toolNews').append(box);
  }else{
   $('toolNews').append(el('p','empty','正在按需加载 AI 工具与 API 报价…'));
   ensureProducts(false);
  }
  $('toolMore').hidden=true;
  $('ratesPanel').hidden=true;
  return;
 }
 const stories=(products.items||[]).filter(s=>(toolTopic==='all'||s.productTopics.includes(toolTopic))&&
  [s.title,s.summary,s.source,sources.get(s.source),s.orig_title].join(' ').toLowerCase().includes(query));
 const prices=(products.prices||[]).filter(m=>(m.id+' '+m.name).toLowerCase().includes(query));
 $('toolHeading').textContent=full?'价格动态':'近期更新';
 const missing=(products.unavailable||[]).filter(key=>key!=='rates');
 $('toolStatus').hidden=!missing.length||full;
 $('toolStatus').textContent=missing.length+' 个官方仓库暂未刷新，以下显示已收录的更新。';
 $('toolCount').textContent='近 30 天 · '+stories.length+' 条';
 $('toolNews').replaceChildren(...stories.slice(0,newsLimit).map((s,i)=>buildArticleCard(s,i+1)));
 if(!stories.length)$('toolNews').append(el('p','empty',query?'没有匹配的更新，试试其他关键词。':'近 30 天暂无相关更新。'));
 $('toolStream').hidden=full&&!stories.length;
 $('toolMore').hidden=stories.length<=newsLimit;
 $('ratesPanel').hidden=!full&&toolTopic!=='all';
 $('toolLayout').classList.toggle('rate-first',full);
 if(!$('ratesPanel').hidden)renderRates(prices,products,full);
}

const chartGroups={
 charts:{xiaohongshu:'小红书',douyin:'抖音热搜',bilibili:'B站'},
 douyin:{'douyin-index-rising':'飙升热点','douyin-challenges':'热门挑战'},
 x:{x:'全球','x-us':'美国'}
};
const videoBoards={'douyin-videos-low-fan':'低粉爆款','douyin-videos-high-like':'高点赞率'};
const boardNames={...chartGroups.charts,...chartGroups.douyin,...videoBoards,x:'X 全球','x-us':'X 美国','bilibili-videos':'B站热门'};
const social=d.social||{boards:{},focus:[],times:{}};
const openCharts=new Set();
const hotTabs=Array.from($('hotTabs').children);
function hotRoute(){
 return hotTabs.find(b=>location.hash==='#hot/'+b.dataset.hot)?.dataset.hot||'charts'
}
let hotPlatform='xiaohongshu',hotMode=hotRoute(),hotTopic='',videoFilter='';
function viewHash(tab){
 if(tab==='hot'&&hotMode!=='charts')return '#hot/'+hotMode;
 return tabs.includes(tab)?'#'+tab:''
}
function trendLink(id,title,label,video){
 const link=el('a','',label),platform=id.split('-')[0];
 const prefix={xiaohongshu:'https://www.xiaohongshu.com/search_result?keyword=',douyin:'https://www.douyin.com/search/',bilibili:'https://search.bilibili.com/all?keyword=',x:'https://x.com/search?q='};
 link.href=platform==='douyin'&&/^[0-9]{15,22}$/.test(video)?'https://www.douyin.com/video/'+video:prefix[platform]+encodeURIComponent(title);
 link.target='_blank';link.rel='noopener noreferrer';return link
}
function chartTime(id){
 const board=social.boards[id];
 return (board?.delayed?'延迟 · ':'')+trendStamp(board?.at)
}
function trendStamp(at){
 if(!at)return '';
 return at.slice(5,16).replace('T',' ')
}
function discussionLinks(group){
 const row=el('div','trend-links');
 for(const hit of group.hits){
  const link=trendLink(hit.platform,hit.title,(boardNames[hit.board]||boardNames[hit.platform])+' #'+hit.rank+' ↗',hit.video);
  link.title=hit.title+' · '+trendStamp(social.times[hit.board]);
  row.append(link)
 }
 return row
}
function socialCredit(){
 const line=el('div','trend-credit mini');
 for(const [txt,url] of [['okdata','https://okdata.online/zh/tools/hot-search/'],['CC BY 4.0','https://creativecommons.org/licenses/by/4.0/']]){
  const a=el('a','',txt);a.href=url;a.rel='noopener noreferrer';a.target='_blank';line.append(a)
 }
 line.append(el('span','','榜单经筛选、合并、排名对比，X 趋势另有翻译与总结'));return line
}
function chartColumn(id,name){
 const board=social.boards[id],box=el('section','trend-column'+(id===hotPlatform?' selected':''));
 const head=el('div','between'),label=el('h3','',name);
 head.append(label,el('span','mini',chartTime(id)));box.append(head);
 if(!board){box.append(el('p','empty','暂未更新'));return box}
 if(board.summary){
  const summary=el('p','trend-summary');
  summary.append(el('strong','','AI 总结'),document.createTextNode(board.summary));
  box.append(summary)
 }
 const expanded=openCharts.has(id);
 for(const item of board.items.slice(0,expanded?50:10)){
  const link=trendLink(id,item.title,'');link.className='trend-row';
  const title=el('span','',item.title_zh||item.title);
  if(item.title_zh&&item.title_zh!==item.title){
   const original=el('bdi','trend-original',item.title);
   title.append(original)
  }
  link.append(el('span','trend-num',String(item.rank).padStart(2,'0')),title);
  const move=item.previous-item.rank;
  if(item.previous===null||item.previous&&move){
   const delta=el('span','trend-change '+(item.previous===null?'fresh':move>0?'rise':'fall'),
    item.previous===null?'新':(move>0?'↑':'↓')+Math.abs(move));
   delta.title=item.previous?'昨日第 '+item.previous+' 名':'昨日未上榜';
   link.append(delta)
  }
  box.append(link)
 }
 if(board.items.length>10){
  const more=el('button','trend-more',expanded?'收起 ↑':'查看前 '+Math.min(50,board.items.length)+' 条 ↓');
  more.setAttribute('aria-expanded',String(expanded));
  more.onclick=()=>{
   if(expanded)openCharts.delete(id);else openCharts.add(id);
   const next=chartColumn(id,name);box.replaceWith(next);
   next.querySelector('.trend-more').focus({preventScroll:true});
   if(expanded)next.scrollIntoView({block:'start'})
  };
  box.append(more)
 }
 return box
}
function renderVideos(panel,top){
 const filter=el('select','mini-btn');
 filter.setAttribute('aria-label','抖音视频榜单');
 filter.add(new Option('全部视频',''));
 for(const [id,name] of Object.entries(videoBoards))filter.add(new Option(name,id));
 filter.value=videoFilter;filter.onchange=()=>{videoFilter=filter.value;renderHot()};
 const times=el('div','trend-times');
 top.append(filter,times);
 const videos=new Map();
 for(const [id,name] of Object.entries(videoBoards)){
  const board=social.boards[id];
  if(!videoFilter||videoFilter===id)times.append(el('span','mini',name+' · '+(chartTime(id)||'暂未更新')));
  for(const item of board?.items||[]){
   const key=item.video||item.title;
   if(!videos.has(key))videos.set(key,{title:item.title,video:item.video,ranks:{}});
   const entry=videos.get(key);
   entry.ranks[id]=item.rank;
   if(item.plays!=null&&(!videoFilter||videoFilter===id))entry.plays=item.plays
  }
 }
 const rank=v=>videoFilter?v.ranks[videoFilter]:Math.min(...Object.values(v.ranks));
 const list=el('div','trend-videos');
 for(const item of [...videos.values()].filter(rank).sort((a,b)=>rank(a)-rank(b))){
  const row=trendLink('douyin',item.title,'',item.video);
  row.className='trend-video';
  const meta=el('div','trend-info');
  for(const [id,n] of Object.entries(item.ranks))meta.append(el('span','',videoBoards[id]+' #'+n));
  if(item.plays!=null)meta.append(el('span','mini',new Intl.NumberFormat('zh-CN',{notation:'compact',maximumFractionDigits:1}).format(item.plays)+' 播放'));
  row.append(el('span','',item.title),meta,el('span','mini',item.video?'↗':'搜索 ↗'));
  list.append(row)
 }
 if(!list.childElementCount)list.append(el('p','empty','暂无视频'));
 panel.append(list)
}
function renderHot(){
 const panel=$('hotContent'),top=el('div','trend-top');
 panel.replaceChildren(top);
 for(const b of hotTabs){
  const active=b.dataset.hot===hotMode;
  b.classList.toggle('on',active);b.setAttribute('aria-pressed',String(active));
  b.onclick=()=>{
   hotMode=b.dataset.hot;
   history.replaceState(null,'',viewHash('hot'));
   renderHot()
  }
 }
 if(chartGroups[hotMode]){
  const group=chartGroups[hotMode];
  if(!group[hotPlatform])hotPlatform=Object.keys(group)[0];
  if(hotMode==='charts'&&Object.values(social.boards).some(b=>b.items.some(i=>'previous' in i)))top.append(el('span','mini','排名较昨日'));
  const grid=el('div','trend-grid'+(hotMode==='charts'?'':' pair')),mobile=el('div','trend-platforms');
  for(const [id,name] of Object.entries(group)){
   const b=el('button',id===hotPlatform?'on':'',name);
   b.setAttribute('aria-pressed',String(id===hotPlatform));
   b.onclick=()=>{hotPlatform=id;renderHot();$('hotContent').querySelector('.trend-platforms .on').focus({preventScroll:true})};mobile.append(b);
   grid.append(chartColumn(id,name))
  }
  mobile.append(el('span','mini',chartTime(hotPlatform)));panel.append(mobile,grid)
 }else if(hotMode==='videos'){
  renderVideos(panel,top)
 }else{
  const filter=el('select','mini-btn');filter.setAttribute('aria-label','筛选关注领域');
  filter.add(new Option('全部领域',''));
  for(const topic of new Set(social.focus.map(g=>g.topic)))filter.add(new Option(topic,topic));
  filter.value=hotTopic;filter.onchange=()=>{hotTopic=filter.value;renderHot()};top.append(filter);
  const list=el('div','trend-focus');
  for(const group of social.focus.filter(g=>!hotTopic||hotTopic===g.topic)){
   const row=el('div','trend-story'),info=el('div','trend-info'),primary=group.hits[0];
   info.append(el('span','',group.topic),el('span','mini',trendStamp(social.times[primary.board])));
   const title=trendLink(primary.platform,primary.title,group.title_zh||group.title,primary.video);title.className='trend-title';
   row.append(info,title,discussionLinks(group));
   for(const id of group.news){
    const story=d.stories.find(s=>s.id===id);if(!story)continue;
    const b=el('button','trend-news','相关报道 · '+story.title);b.onclick=()=>show(story);row.append(b)
   }
   list.append(row)
  }
  if(!list.childElementCount)list.append(el('p','empty','本期暂无相关热点'));
  panel.append(list)
 }
 panel.append(socialCredit())
}

let period='daily',order='gain';
function renderProjects(){
 for(const btn of $('discoverTabs').children){
  btn.classList.toggle('on',btn.dataset.mode===discovery);
  btn.setAttribute('aria-pressed',String(btn.dataset.mode===discovery));
  btn.onclick=()=>{
   discovery=btn.dataset.mode;
   renderProjects()
  };
 }
 $('reposPanel').hidden=discovery!=='repos';$('externalHotPanel').hidden=discovery!=='community';$('researchList').hidden=['repos','community'].includes(discovery);
 if(discovery==='community'){renderExternalHotPanel();return}
 if($('researchList').hidden===false){
  const papers=discovery==='research'?d.stories.filter(s=>s.kind==='研究'):
   d.stories.filter(s=>s.analysis&&s.category===0&&!d.picks.includes(s.id)).sort((a,b)=>(b.hot?.score_7d||0)-(a.hot?.score_7d||0)).slice(0,8);
  $('researchList').replaceChildren(...papers.map((s,i)=>buildArticleCard(s,i+1)));
  if(!papers.length)$('researchList').append(el('p','empty','本期暂无符合该主题的中文内容。'));
  return;
 }
 const projects=d.projects||{},entries=[...(projects[period]||[])].sort((a,b)=>b[order]-a[order]);
 $('ghStamp').textContent=(period==='daily'?'今日':'本周')+' · '+entries.length+' 个项目 · '+(projects.updated||d.generated).slice(0,16).replace('T',' ')+' 北京时间';
 for(const id of ['ghPeriod','ghOrder'])for(const btn of $(id).children){
  const selected=btn.dataset.choice===(id==='ghPeriod'?period:order);
  btn.classList.toggle('on',selected);btn.setAttribute('aria-pressed',String(selected));
  btn.onclick=()=>{if(id==='ghPeriod')period=btn.dataset.choice;else order=btn.dataset.choice;renderProjects()};
 }
 const reading=$('ghReading');
 reading.replaceChildren();
 if(period==='weekly')for(const item of projects.reading||[]){
  if(!/^https:\/\//.test(item.url))continue;
  const link=el('a','',item.title+' ↗');
  link.href=item.url;link.target='_blank';link.rel='noreferrer noopener';reading.append(link);
 }
 reading.hidden=!reading.childElementCount;
 const list=$('repos');list.replaceChildren();
 if(!entries.length)list.append(el('p','empty','本期榜单暂未获取。'));
 entries.forEach((entry,i)=>{
  const a=el('a','repo'),body=el('div'),meta=el('div','repo-meta');
  a.href='https://github.com/'+entry.repo;a.target='_blank';a.rel='noreferrer noopener';
  body.append(el('h3','',entry.repo+' ↗'));
  if(entry.note)body.append(el('p','',entry.note));
  meta.append(el('span','',entry.lang||'未标注语言'),el('span','','★ '+entry.stars.toLocaleString('zh-CN')),el('strong','', (period==='daily'?'今日':'本周')+' +'+entry.gain.toLocaleString('zh-CN')));

  body.append(meta);a.append(el('b','rank',String(i+1).padStart(2,'0')),body);list.append(a);
 });
}
let picksExpanded=false;
$('pickToggle').onclick=()=>{picksExpanded=!picksExpanded;render()};
function render(){
 document.querySelectorAll('#nav button').forEach(b=>{
  b.classList.toggle('active',b.dataset.view===view);
  b.setAttribute('aria-selected',String(b.dataset.view===view));
 });
 const targetHash=viewHash(view);
 $('hotPanel').hidden=view!=='hot';

 $('toolsPanel').hidden=view!=='tools';
 $('githubPanel').hidden=view!=='github';
 if(isRemote&&location.hash!==targetHash){
  history.replaceState(null,'',location.pathname+location.search+targetHash);
 }
 updateSavedBadge();
 $('dateBar').hidden=(view!=='feed');
 $('pickToggle').hidden=view!=='brief';
 $('list').hidden=view==='brief'&&!picksExpanded;
 if(view==='brief'){
  $('pickToggle').textContent=picksExpanded?'收起精选清单 ↑':'查看 '+currentBrief().picks.length+' 篇精选与原文 ↓';
  $('pickToggle').setAttribute('aria-expanded',String(picksExpanded))
 }
 document.querySelector('.body').hidden=deepTabs.includes(view);
 if(view!=='feed'){closeCalendar();menu.open=false}
 syncDateBar();
 renderOverview();
 if(view==='tools'){renderTools();return}
 if(view==='hot'){renderHot();return}
 if(view==='github'){renderProjects();return}
 if(view==='future')return;
 if(view==='market'){
  renderMarket();
  if(Date.now()-lastMarketFetchAt>60000)refreshHourlyMarket();
  return;
 }


 $('sideTopicsPanel').hidden=!renderTopicChips($('sideTopics'),false);
 if(view==='feed'&&archiveSearch===null)loadVisibleDays();

 renderOptions();
 const baseRows=activeBaseStories();

 const q=$('search').value.trim().toLowerCase();
 const activeQ=(q||topicQuery.toLowerCase());
 $('heading').textContent=q?'搜索结果':topicQuery?'话题：'+topicQuery:src?sources.get(src):{brief:edition?'本期要闻':'今日要闻',feed:'新闻动态',saved:'我的收藏'}[view];
 $('filters').hidden=(view==='brief');
 $('filters').replaceChildren();
 ['全部',...d.categories].forEach((name,i)=>{
  const b=el('button',cat===i-1?'on':'',name);b.type='button';
  b.onclick=()=>{cat=i-1;limit=12;render()};
  $('filters').append(b);
 });

 let rows=baseRows.filter(s=>{
  if(view==='feed'){
   if(filters.official&&!['官方','监管'].includes(s.kind))return false;
   if(filters.first&&!s.first_report)return false;
   if(filters.follow&&!symbolFor(s).some(x=>follow.has(x)))return false;
  }
  if(filters.analysis&&view==='feed'&&!s.analysis)return false;
  if(view!=='brief'&&cat>=0&&!storyTags(s).includes(cat))return false;
  if(src&&src!==s.source)return false;
  if(view==='feed'&&feedSort==='multi'&&!(s.hot?.sources_count>=2))return false;
  if(view==='feed'&&filters.unread&&readIds.has(s.id))return false;
  if(!activeQ)return true;
  const hay=[s.title,s.orig_title||'',s.summary,s.source,sources.get(s.source),(s.tickers||[]).join(' '),storyTags(s).map(t=>d.categories[t]).join(' '),s.analysis?Object.values(s.analysis).join(' '):''].join(' ').toLowerCase();
  return hay.includes(activeQ);
 });

 if(view==='feed'&&filters.group){
  const groups=new Map();
  for(const s of [...rows].sort((a,b)=>b.time.localeCompare(a.time))){
   const id=s.event_id||s.id;
   if(!groups.has(id))groups.set(id,{...s,grouped:[]});else groups.get(id).grouped.push(s);
  }
  rows=[...groups.values()];
 }
 if(view==='feed'&&archiveSearch!==null)$('heading').textContent=archiveBusy?'正在搜索…':'全部归档';
 updateDistribution(rows);
 $('list').replaceChildren();


 if(view==='brief'){
  if(picksExpanded)rows.forEach((s,i)=>$('list').append(buildArticleCard(s,i+1)));
  if(!rows.length)$('list').append(el('div','empty','暂无精选报道，可切到「动态」查看全部。'));
  $('more').hidden=true;
 }else{
  const multi=s=>s.hot?.sources_count||1;
  rows.sort((a,b)=>(view==='feed'&&feedSort==='hot'?hotScoreFor(b)-hotScoreFor(a):
   view==='feed'&&feedSort==='multi'?multi(b)-multi(a):0)||b.time.localeCompare(a.time));
  for(const [i,row] of rows.slice(0,limit).entries())$('list').append(buildArticleCard(row,i+1,view==='feed'&&feedSort==='hot'));
  const incomplete=archiveSearch===null&&visibleDays().some(day=>failedDays.has(day));
  $('retryArchive').hidden=!incomplete;
  $('dateStatus').textContent=(incomplete?'归档未完全加载 · ':loadingArchive?'加载中 · ':'')+rows.length+' 篇';
  if(!rows.length){
   const msg=archiveBusy?'正在搜索全部归档…':incomplete?'归档加载不完整':loadingArchive?'加载中…':
    view==='saved'&&!baseRows.length?'暂无收藏':filters.unread?'没有未读报道':'没有匹配的报道';
   $('list').append(el('div','empty',msg));
  }
  $('more').hidden=limit>=rows.length;
 }
 sourcePanel();
}

$('more').onclick=()=>{limit+=12;render()};
$('allNews').onclick=()=>{
 dateMode='week';feedSort='time';
 for(const key in filters)filters[key]=false;
};
$('nav').onclick=e=>{if(e.target.dataset.view){
 if(e.isTrusted&&e.target.dataset.view!==view)history.pushState(null,'',location.pathname+location.search+viewHash(e.target.dataset.view));
 archiveSearch=null;window.scrollTo(0,0);view=e.target.dataset.view;cat=-1;src='';topicQuery='';limit=12;$('search').value='';$('searchBox').hidden=true;render()}};
$('savedBtn').onclick=()=>{window.scrollTo(0,0);view=(view==='saved'?'brief':'saved');cat=-1;src='';topicQuery='';limit=12;$('search').value='';$('searchBox').hidden=true;render()};
$('searchOpen').onclick=()=>{if(view==='tools'){$('toolQuery').focus();return}if(view==='brief'||deepTabs.includes(view)){archiveSearch=null;openSearch('');return}$('searchBox').hidden=false;$('search').focus();$('searchBox').scrollIntoView({block:'nearest'})};
$('search').oninput=()=>{topicQuery='';limit=12;render()};
$('cancel').onclick=()=>{archiveSearch=null;$('searchBox').hidden=true;$('search').value='';topicQuery='';render()};
document.addEventListener('keydown',e=>{
 if(document.querySelector('dialog[open]'))return;
 if(e.key==='Escape'&&menu.open){$('applyFilters').click();return}
 if(e.key==='Escape'&&calOpen){closeCalendar();return}
 if(e.target===$('toolQuery'))return;
 if(e.key==='/'&&e.target!==$('search')){e.preventDefault();$('searchOpen').click()}
 if(e.key==='Escape')$('cancel').click();
});
async function share(text,okMsg='已复制链接'){try{await navigator.clipboard.writeText(text);toast(okMsg)}catch{window.prompt('复制内容',text)}}
$('share').onclick=()=>share(location.protocol==='file:'?'https://haloerkay.github.io/personal_analysis/':location.href,'已复制页面链接');

window.addEventListener('hashchange',()=>{
 const dest=currentTab();
 if(dest==='hot')hotMode=hotRoute();
 if(tabs.includes(dest))$('nav').querySelector('[data-view="'+dest+'"]').click();
 else if(tabs.includes(view))$('nav').querySelector('[data-view="brief"]').click();
});
syncDateBar();
render();
loadArchiveIndex();
refreshEdition(true);
