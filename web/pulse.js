'use strict';
const $=id=>document.getElementById(id),d=window.PULSE,colors=['#13be92','#538bf5','#efae4b','#a488e8'];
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

async function refreshEdition(){
 if(!isRemote||document.hidden||view==='models'||$('detail').open)return;
 try{
  const res=await fetch('feed.json?check='+Math.floor(Date.now()/300000),{cache:'no-store'});
  if(!res.ok)return;
  const latest=await res.json();
  if(Date.parse(latest.generated)>Date.parse(d.generated)){
   const url=new URL(location.href);
   if(url.searchParams.get('issue')!==latest.generated){
    url.searchParams.set('issue',latest.generated);
    location.replace(url);
   }
  }
 }catch{}
}
setInterval(refreshEdition,300000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshEdition()});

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

const todayCST=getTodayCST();
// 5 mutually exclusive main views: brief | hot | feed | future | market (+ right-bar saved library)
const deepTabs=['github','models','future','market'];
let view=deepTabs.includes(location.hash.slice(1))?location.hash.slice(1):'brief',cat=-1,src='',topicQuery='',mGroup='all',limit=12,expanded=false,saved=[],readIds=new Set(),timer;
let dateMode='day',selectedDate=todayCST,feedSort='time',onlyUnread=false;
let loadingArchive=false,archiveIndex=d.archive_dates||[],archiveCache=new Map();
let calOpen=false,calYear=Number(todayCST.slice(0,4)),calMonth=Number(todayCST.slice(5,7));
let hotWindow='24h',hotSort='combo',showUnheated=false;
let liveMarket=d.market||null,lastMarketFetchAt=0;
const sources=new Map(d.sources.map(s=>[s.id,s.name]));

try{
 saved=JSON.parse(localStorage.pulseStories||'[]').map(s=>d.stories.find(r=>r.id===s.id)||s);
 readIds=new Set(JSON.parse(localStorage.pulseRead||'[]'));
 document.documentElement.classList.toggle('dark',localStorage.pulseTheme==='dark');
}catch{}
function persistRead(){try{localStorage.pulseRead=JSON.stringify([...readIds].slice(-500))}catch{}}
function markRead(id){if(!readIds.has(id)){readIds.add(id);persistRead()}}

function updateSavedBadge(){
 const b=$('savedBadge');b.textContent=String(saved.length);b.hidden=saved.length===0;
 $('savedBtn').classList.toggle('active',view==='saved');
}
function toast(t){$('toast').hidden=false;$('toast').textContent=t;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,2400)}
function theme(){$('theme').replaceChildren();icon($('theme'),document.documentElement.classList.contains('dark')?'sun':'moon')}
$('theme').onclick=()=>{document.documentElement.classList.toggle('dark');theme();try{localStorage.pulseTheme=document.documentElement.classList.contains('dark')?'dark':'light'}catch{}};
theme();icon($('searchOpen'),'search');icon($('share'),'share');icon($('calIcon'),'cal');icon($('savedBtn'),'save');updateSavedBadge();

$('date').textContent=todayCST.replaceAll('-',' / ')+'   ·   星期'+'日一二三四五六'[new Date(todayCST+'T00:00:00Z').getUTCDay()];
$('stamp').textContent='北京时间 '+d.generated.slice(5,16).replace('T',' ')+' 更新';
const ok=d.sources.filter(s=>s.status==='ok').length;
const aiCount=d.stories.filter(s=>s.analysis).length;
$('counts').textContent=ok+' 个信源 · 近7日 '+d.stories.length+' 篇 · '+aiCount+' 篇含 AI 分析';
$('health').textContent=ok+' / '+d.sources.length+' 正常'+(d.pending?' · '+d.pending+' 篇待译':'');

// Seed day buckets from bundled 7-day feed.js
const localDayBuckets=new Map();
for(const s of d.stories){
 const day=s.time.slice(0,10);
 if(!localDayBuckets.has(day))localDayBuckets.set(day,[]);
 localDayBuckets.get(day).push(s);
}
for(const [day,list] of localDayBuckets.entries()){archiveCache.set(day,list)}

function getArchiveCountMap(){
 const map=new Map();
 for(const [day,list] of localDayBuckets.entries())map.set(day,list.length);
 for(const item of archiveIndex){
  if(item&&item.date)map.set(item.date,Math.max(map.get(item.date)||0,item.count||0));
 }
 return map;
}

function marketBySymbol(){
 const map=new Map();
 for(const it of ((liveMarket&&liveMarket.items)||[]))map.set(it.symbol,it);
 return map;
}
function tickerDisplayName(sym){
 return {'BTC-USD':'BTC','ETH-USD':'ETH','SOL-USD':'SOL','^NDX':'纳指','^GSPC':'标普','000300':'沪深300','399006':'创业板','000688':'科创50','HSTECH':'恒科'}[sym]||sym;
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
 note.append((m.updated?'快照时间：'+m.updated+' 北京时间 · ':'')+(m.note||'')+' 页面可见时每 10 分钟自动检测更新。');
 if(ageMin!==null&&ageMin>=95){
  note.append(' ',el('span','stale-warn',`快照已滞后约 ${(ageMin/60).toFixed(1)} 小时（可能因定时调度延迟），可点右上「刷新行情」或检查 Actions`));
 }
}
function renderMarket(){
 const panel=$('marketPanel'),m=liveMarket;
 const hasData=Boolean(m&&((m.items&&m.items.length)||m.fear_greed||m.liquidity));
 panel.hidden=(view!=='market');
 if(view!=='market')return;
 const tabs=[['all','全部'],['us','美股与芯片'],['crypto','加密'],['cn_hk','A/港股']];
 $('marketTabs').replaceChildren();
 tabs.forEach(([k,label])=>{const b=el('button',mGroup===k?'on':'',label);b.type='button';b.onclick=()=>{mGroup=k;renderMarket()};$('marketTabs').append(b)});
 $('marketStrip').replaceChildren();
 const ls=$('liqStrip');ls.replaceChildren();
 if(!hasData){
  ls.hidden=true;
  $('marketStrip').append(el('div','market-empty','暂未获取到行情快照，可稍后点击右上「刷新行情」。'));
  $('marketNote').textContent='行情与链上资金每小时更新；页面可见时每 10 分钟自动检测。';
  return;
 }
 (m.items||[]).filter(it=>mGroup==='all'||it.group===mGroup).forEach(it=>{
  const card=el('div','tick');
  const priceStr=Number(it.price).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
  const pctVal=it.pct;
  const cls=pctVal==null?'flat':pctVal>0?'up':pctVal<0?'dn':'flat';
  const pctStr=pctVal==null?'—':(pctVal>0?'+'+pctVal.toFixed(2)+'% ▲':pctVal<0?pctVal.toFixed(2)+'% ▼':'0.00%');
  card.append(el('span','tl',it.label),el('span','tp',priceStr),el('span','tc '+cls,pctStr));
  card.title=(it.source||'')+(it.time?' · '+it.time+' 北京时间':'');
  $('marketStrip').append(card);
 });
 if(m.fear_greed&&(mGroup==='all'||mGroup==='crypto')){
  const f=m.fear_greed,card=el('div','tick');
  card.append(el('span','tl','加密恐慌贪婪'),el('span','tp',f.value+' / 100'),el('span','tc '+(f.value<=25?'dn':f.value>=75?'up':'flat'),f.label));
  card.title='Alternative.me · '+(f.time||'');
  $('marketStrip').append(card);
 }
 const liq=m.liquidity;
 if(liq&&(mGroup==='all'||mGroup==='crypto')){
  const pills=[];
  for(const f of liq.flows||[]){
   const a=el('a','liq-pill',f.coin+' 现货 ETF 净流量 · '+f.day.slice(5)+' ');
   a.href=f.url;a.target='_blank';a.rel='noopener noreferrer';
   a.append(el('b',f.usd_m>0?'up':'dn',(f.usd_m>0?'+':'')+f.usd_m+' 百万美元 ↗'));pills.push(a)
  }
  if(liq.stablecoin_total_b){
   const p=el('span','liq-pill');p.append('稳定币总市值 ',el('b','',`$${liq.stablecoin_total_b}B`));
   if(liq.usdt_b&&liq.usdc_b)p.title=`USDT $${liq.usdt_b}B · USDC $${liq.usdc_b}B (DefiLlama)`;
   pills.push(p);
  }
  if(liq.eth_tvl_b){const p=el('span','liq-pill');p.append('ETH TVL ',el('b','',`$${liq.eth_tvl_b}B`));pills.push(p)}
  if(liq.sol_tvl_b){const p=el('span','liq-pill');p.append('SOL TVL ',el('b','',`$${liq.sol_tvl_b}B`));pills.push(p)}
  for(const fr of (liq.okx_funding||[])){
   const p=el('span','liq-pill');
   const val=Number(fr.funding_pct);
   const cls=val>0.02?'dn':val<-0.01?'up':'';
   p.append(`${fr.symbol} 费率 `,el('b',cls,`${val>=0?'+':''}${val.toFixed(4)}%`));
   if(fr.oi_usd_b)p.title=`OKX 永续持仓量 OI: $${fr.oi_usd_b}B`;
   pills.push(p);
  }
  if(pills.length){ls.hidden=false;ls.append(el('span','liq-label','链上与资金面'),...pills)}else ls.hidden=true;
 }else ls.hidden=true;
 updateMarketNote();
}

async function refreshHourlyMarket(manual=false){
 if(!isRemote){if(manual)toast('本地预览模式使用内置快照');return}
 lastMarketFetchAt=Date.now();
 try{
  const bust=manual?Date.now():Math.floor(Date.now()/60000);
  const resp=await fetch(`${RAW_BASE}/market.json?t=${bust}`,{cache:'no-store'});
  if(!resp.ok)throw new Error('HTTP '+resp.status);
  const remote=await resp.json();
  if(remote&&((remote.items&&remote.items.length)||remote.fear_greed||remote.liquidity)){
   if(!liveMarket||!liveMarket.updated||remote.updated>liveMarket.updated){
    liveMarket=remote;renderMarket();render();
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
  if(document.visibilityState==='visible'&&Date.now()-lastMarketFetchAt>5*60*1000)refreshHourlyMarket(false);
 });
}

async function loadArchiveIndex(){
 if(!isRemote)return;
 try{
  const resp=await fetch(`${RAW_BASE}/archive/index.json?t=${Math.floor(Date.now()/300000)}`,{cache:'no-store'});
  if(!resp.ok)return;
  const idx=await resp.json();
  if(idx&&Array.isArray(idx.dates)){archiveIndex=idx.dates;syncDateBar();if(calOpen)renderCalendar()}
 }catch{}
}

async function selectSpecificDay(dayStr){
 if(!/^\d{4}-\d{2}-\d{2}$/.test(dayStr))return;
 if(dayStr>todayCST)dayStr=todayCST;
 dateMode='day';selectedDate=dayStr;limit=12;
 calYear=Number(dayStr.slice(0,4));calMonth=Number(dayStr.slice(5,7));
 closeCalendar();syncDateBar();
 if(archiveCache.has(dayStr)||!isRemote){render();return}
 loadingArchive=true;$('dateStatus').textContent='加载 '+dayStr+'…';render();
 try{
  const resp=await fetch(`${RAW_BASE}/archive/${dayStr}.json?t=${Math.floor(Date.now()/300000)}`,{cache:'no-store'});
  if(resp.ok){const payload=await resp.json();archiveCache.set(dayStr,Array.isArray(payload.stories)?payload.stories.filter(s=>s.translated):[])}
  else archiveCache.set(dayStr,[]);
 }catch{toast('加载历史归档失败，请稍后重试')}
 finally{loadingArchive=false;render()}
}

function syncDateBar(){
 $('btnToday').classList.toggle('on',dateMode==='day'&&selectedDate===todayCST);
 $('btnWeek').classList.toggle('on',dateMode==='week');
 $('feedSortTime').classList.toggle('on',feedSort==='time');
 $('feedSortHot').classList.toggle('on',feedSort==='hot');
 $('unreadToggle').classList.toggle('on',onlyUnread);
 $('prevDay').disabled=(dateMode==='week');
 $('nextDay').disabled=(dateMode==='week'||selectedDate>=todayCST);
 if(dateMode==='week')$('dateTriggerText').textContent='近 7 日汇总';
 else{
  const tag=selectedDate===todayCST?' · 今天':selectedDate===shiftDate(todayCST,-1)?' · 昨天':' · '+weekdayLabel(selectedDate);
  $('dateTriggerText').textContent=selectedDate+tag;
 }
}
function openCalendar(){calYear=Number(selectedDate.slice(0,4));calMonth=Number(selectedDate.slice(5,7));calOpen=true;$('calPopover').hidden=false;$('dateTrigger').setAttribute('aria-expanded','true');renderCalendar()}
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
 const fbtns=el('div','cal-foot-btns');
 const bT=el('button','cal-link','今天');bT.type='button';bT.onclick=()=>selectSpecificDay(todayCST);
 const bW=el('button','cal-link alt','近 7 日');bW.type='button';bW.onclick=()=>{dateMode='week';limit=12;closeCalendar();syncDateBar();render()};
 fbtns.append(bT,bW);foot.append(fbtns);pop.append(foot);
}

$('dateTrigger').onclick=e=>{e.stopPropagation();calOpen?closeCalendar():openCalendar()};
$('prevDay').onclick=()=>{if(dateMode==='day')selectSpecificDay(shiftDate(selectedDate,-1))};
$('nextDay').onclick=()=>{if(dateMode==='day'&&selectedDate<todayCST)selectSpecificDay(shiftDate(selectedDate,1))};
$('btnToday').onclick=()=>selectSpecificDay(todayCST);
$('btnWeek').onclick=()=>{dateMode='week';limit=12;closeCalendar();syncDateBar();render()};
$('feedSortTime').onclick=()=>{feedSort='time';limit=12;syncDateBar();render()};
$('feedSortHot').onclick=()=>{feedSort='hot';limit=12;syncDateBar();render()};
$('unreadToggle').onclick=()=>{onlyUnread=!onlyUnread;limit=12;syncDateBar();render()};
document.addEventListener('click',e=>{if(calOpen&&!$('dateBar').contains(e.target))closeCalendar()});

$('hot24h').onclick=()=>{hotWindow='24h';limit=12;render()};
$('hot7d').onclick=()=>{hotWindow='7d';limit=12;render()};
$('sortCombo').onclick=()=>{hotSort='combo';limit=12;render()};
$('sortDiscuss').onclick=()=>{hotSort='discuss';limit=12;render()};
$('sortMulti').onclick=()=>{hotSort='multi';limit=12;render()};

function hotScoreFor(s){const h=s.hot;if(!h)return 0;return hotWindow==='7d'?(h.score_7d??h.score??0):(h.score_24h??h.score??0)}
function discussWeight(s){const h=s.hot;if(!h)return 0;return (h.hn_points||0)+(h.hn_comments||0)*2+(h.lb_points||0)*3+(h.lb_comments||0)*4}
function hasRealSignal(s){const h=s.hot;if(!h)return false;return typeof h.has_signal==='boolean'?h.has_signal:Boolean(h.hn_points||h.lb_points||(h.sources_count||1)>=2)}
function storyTags(s){return Array.isArray(s.tags)&&s.tags.length?s.tags:[s.category]}

function activeBaseStories(){
 if(view==='saved')return saved;
 if(view==='brief'){
  const pickSet=new Set(d.picks||[]);
  return d.stories.filter(s=>pickSet.has(s.id)).sort((a,b)=>d.picks.indexOf(a.id)-d.picks.indexOf(b.id));
 }
 if(view==='hot'){
  const hoursLimit=hotWindow==='24h'?30:170;
  const nowMs=Date.parse(d.generated)||Date.now();
  return d.stories.filter(s=>(nowMs-Date.parse(s.time))/3600000<=hoursLimit);
 }
 if(dateMode==='week')return d.stories;
 return archiveCache.get(selectedDate)||[];
}

function updateDistribution(baseRows){
 $('legend').replaceChildren();
 const total=baseRows.length;
 $('number').textContent=total;
 $('distLabel').textContent=view==='saved'?'收藏':view==='brief'?'今日必看':view==='hot'?(hotWindow==='24h'?'近 24 小时':'近 7 天'):(dateMode==='week'?'近 7 日':selectedDate);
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

function renderOverview(){
 const panel=$('overviewPanel'),agenda=$('agenda');
 panel.hidden=view!=='brief'||!d.overview;
 if(!panel.hidden){
  const ov=d.overview,k=el('div','ov-kicker');
  k.append(el('span','','今日一页纸总览'),el('span','mini',d.picks.length+' 篇精选 · 北京时间 '+d.generated.slice(11,16)));
  const list=el('ul','ov-list');
  ov.bullets.forEach((line,i)=>{
   const item=d.stories.find(s=>s.id===ov.ids?.[i]);
   const li=el('li'),label=line.match(/^【([^】]+)】/);
   if(label)li.append(el('strong','',label[1]));
   li.append(document.createTextNode(line.replace(/^【[^】]+】/,'')));
   if(item){
    const btn=el('button','read-source','展开 ↗');btn.type='button';
    btn.setAttribute('aria-label','查看'+(label?.[1]||'对应')+'核心报道');
    btn.onclick=()=>show(item);li.append(btn);
   }
   list.append(li);
  });
  panel.replaceChildren(k,el('div','ov-headline',ov.headline),list);
 }
 agenda.hidden=view!=='future';
 document.body.classList.toggle('future-view',!agenda.hidden);
 document.body.classList.toggle('market-view',view==='market');
 $('marketPanel').hidden=view!=='market';
 if(!agenda.hidden)renderAgenda();
}

function renderAgenda(){
 const agenda=$('agenda'),cal=d.calendar||{events:[],missing:[]};
 const start=Date.now(),end=start+7*86400000;
 const events=cal.events.filter(ev=>Date.parse(ev.time)>start&&Date.parse(ev.time)<=end);
 const title=el('h2','','未来七天重要事件'),head=el('div','agenda-head');
 icon(title,'cal');
 head.append(title,el('span','mini',events.length+' 项 · 北京时间'));
 agenda.replaceChildren(head);
 let day='',group;
 for(const ev of events){
  const date=ev.time.slice(0,10);
  if(day!==date){
   day=date;group=el('section','event-day');
   const label=day===getTodayCST()?'今天':'星期'+'日一二三四五六'[new Date(day+'T00:00:00Z').getUTCDay()];
   group.append(el('h3','',day.slice(5,10).replace('-',' 月 ')+' 日 · '+label));
   agenda.append(group);
  }
  const row=el('a','event-row');
  row.href=ev.url;row.target='_blank';row.rel='noreferrer noopener';
  const time=el('time','',ev.time.slice(11,16));time.dateTime=ev.time;
  row.append(time,el('span','',ev.title),el('small','',ev.source+' ↗'));
  group.append(row);
 }
 if(!events.length)agenda.append(el('p','empty','未来七天暂无已确认的事件。'));
 const note=el('div','agenda-note');
 note.append(el('span','','日程更新于 '+(cal.asof||d.generated).slice(0,16).replace('T',' ')+' · 点击事件查看官方公告'));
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
   render();
  };
  container.append(btn);
 });
 return true;
}

function sourcePanel(){
 $('sources').replaceChildren();
 const sorted=[...d.sources].sort((a,b)=>Number(a.status==='ok')-Number(b.status==='ok')||b.count-a.count);
 for(const s of expanded?sorted:sorted.slice(0,6)){
  const b=el('button','source'+(src===s.id?' active':''));b.type='button';const good=s.status==='ok';
  b.append(el('span','',s.name.slice(0,1)),s.name,el('small','',good?s.count+' 篇':'未获取'),el('i',good?'ok':'ok fail'));
  b.onclick=()=>choose(-1,s.id);$('sources').append(b)
 }
 $('showAll').textContent=expanded?'收起信源 ↑':'查看全部 '+d.sources.length+' 个信源 ↓'
}
$('showAll').onclick=()=>{expanded=!expanded;sourcePanel()};
function choose(i,id=''){view='feed';dateMode='week';cat=i;src=id;topicQuery='';$('search').value='';limit=12;syncDateBar();render();$('heading').scrollIntoView({block:'start'})}

function meta(s,includeBadges=false){
 const n=el('div','meta'),time=s.time.startsWith(todayCST)?s.time.slice(11,16):s.time.slice(5,16).replace('T',' ');
 const tags=storyTags(s);
 tags.slice(0,2).forEach(tg=>n.append(el('span','badge'+(tg?` c${tg}`:''),d.categories[tg])));
 n.append(sources.get(s.source)||s.source,el('span','dot'),el('time','',time));
 if(includeBadges){
  const mMap=marketBySymbol();
  (s.tickers||[]).slice(0,2).forEach(sym=>{
   const qt=mMap.get(sym);
   if(qt&&qt.pct!=null){
    const sgn=qt.pct>0?'+':'';
    n.append(el('span','badge tkr '+(qt.pct>0?'up':qt.pct<0?'dn':''),`${tickerDisplayName(sym)} ${sgn}${qt.pct.toFixed(2)}%`));
   }
  });
  if(s.hot&&s.hot.hn_points)n.append(el('span','badge comm','HN '+s.hot.hn_points+'赞·'+s.hot.hn_comments+'评'));
  if(s.hot&&s.hot.lb_points)n.append(el('span','badge comm','Lobsters '+s.hot.lb_points+'赞'));
  if(s.analysis)n.append(el('span','badge ai','AI 分析'));
  else if(!s.translated)n.append(el('span','badge warn','待中文翻译'));
  if(s.also_reported_by&&s.also_reported_by.length)n.append(el('span','badge multi','同题 '+(s.also_reported_by.length+1)+' 条'));
 }
 return n
}
function original(s,cls=''){
 const lbl=s.kind==='聚合'?'查看聚合来源':s.kind==='镜像'?'核验官网原文':'查看原文';
 const a=el('a',cls,lbl);a.href=s.url;a.target='_blank';a.rel='noreferrer noopener';icon(a,'arrow');return a
}
function formatAnalysisText(s){
 return [s.title,s.summary,s.analysis?'AI 简析 · '+s.analysis.impact:'',s.url].filter(Boolean).join('\n\n');
}
function analysisBlock(title,text,extraCls=''){
 const box=el('div','analysis-item'+(extraCls?' '+extraCls:''));
 box.append(el('h5','',title),el('p','',text));return box;
}
function show(s){
 markRead(s.id);
 const container=$('inside');container.replaceChildren();
 container.append(meta(s,false),el('h2','',s.title));
 const badges=el('div','ai-badges');
 badges.append(el('span','badge',s.kind==='镜像'?'社区镜像 · 请核验官网':s.kind+'来源'));
 if(!s.analysis)badges.append(el('span','badge warn',s.kind==='监管'?'申报记录 · 未分析':'来源线索 · 待分析'));
 if(s.analysis)badges.append(el('span','badge ai',s.analysis.evidence_scope));
 container.append(badges);
 const sumBox=el('div','box');
 sumBox.append(el('h4','',s.analysis?'核心事实':'来源摘要'),el('p','',s.summary||'详见来源原文。'));
 container.append(sumBox);
 if(s.analysis){
  container.append(analysisBlock('AI 简析',s.analysis.impact));
  const info=el('div','verify-note',s.analysis.analyzer||'');
  if(s.facts_url){
   const facts=el('a','hn-link','查看财务数据 ↗');facts.href=s.facts_url;facts.target='_blank';facts.rel='noreferrer noopener';
   info.append(' · ',facts);
  }
  container.append(info);
 }
 const foot=el('div','rowfoot'),actions=el('div','modal-actions');
 const copyAll=el('button','sec-btn',s.analysis?'复制分析':'复制摘要');copyAll.type='button';
 copyAll.onclick=()=>share(formatAnalysisText(s),s.analysis?'已复制中文总结与 AI 分析':'已复制摘要与链接');
 const copyLink=el('button','sec-btn','复制链接');copyLink.type='button';
 copyLink.onclick=()=>share(s.url,'已复制原文链接');
 actions.append(copyAll,copyLink);
 foot.append(actions,original(s,'primary-btn'));
 container.append(el('div','hint',s.time.slice(0,16).replace('T',' ')+' 北京时间 · 以上分析仅供公开研究参考，不构成投资建议。'),foot);
 $('detail').showModal();
 render();
}
$('close').onclick=()=>$('detail').close();
$('detail').onclick=e=>{if(e.target===$('detail')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close()}};

function buildArticleCard(s,indexNum,isRankedHot=false){
 const isRead=readIds.has(s.id);
 const a=el('article',isRead?'read':''),body=el('div'),ttl=el('button','title',s.title),foot=el('div','rowfoot'),yes=saved.some(v=>v.id===s.id),save=el('button',yes?'save saved':'save');
 ttl.type='button';ttl.onclick=()=>show(s);
 save.type='button';save.title=yes?'取消收藏':'收藏到本机';save.setAttribute('aria-label',save.title);save.setAttribute('aria-pressed',String(yes));icon(save,'save',yes);
 save.onclick=()=>{saved=yes?saved.filter(t=>t.id!==s.id):[s,...saved];try{localStorage.pulseStories=JSON.stringify(saved);toast(yes?'已取消收藏':'已收藏到本机')}catch{toast('仅本次浏览可用')}updateSavedBadge();render()};

 body.append(meta(s,true),ttl);
 if(isRankedHot&&s.hot){
  const sc=hotScoreFor(s);
  const hrow=el('div','heat-row');
  const bar=el('span','heat-bar'),fill=el('i');fill.style.width=Math.max(8,Math.min(100,sc))+'%';bar.append(fill);
  hrow.append(bar,el('span','heat-score','热度 '+sc.toFixed(1)),el('span','heat-reasons',(s.hot.reasons||[]).join(' · ')));
  body.append(hrow);
 }
 if(s.summary)body.append(el('p','summary',s.summary));
 const openBtn=el('button','openDetail',s.analysis?'查看 AI 分析':'待分析 · 详情');openBtn.type='button';openBtn.onclick=()=>show(s);
 const kindTxt=s.kind==='聚合'?'聚合线索 · 核对首发':s.kind==='镜像'?'社区镜像 · 核验官网':s.kind+'来源';
 foot.append(el('span','',kindTxt),openBtn);
 if(s.hot&&s.hot.hn_url){const dl=el('a','discuss-link',`HN ${s.hot.hn_comments}评 ↗`);dl.href=s.hot.hn_url;dl.target='_blank';dl.rel='noreferrer noopener';foot.append(dl)}
 else if(s.hot&&s.hot.lb_url){const dl=el('a','discuss-link',`Lobsters ${s.hot.lb_comments}评 ↗`);dl.href=s.hot.lb_url;dl.target='_blank';dl.rel='noreferrer noopener';foot.append(dl)}
 foot.append(original(s));
 body.append(foot);

 const lead=el('div','idx');
 if(isRankedHot)lead.append(el('span','rank-badge'+(indexNum<=3?` r${indexNum}`:''),String(indexNum).padStart(2,'0')));
 else lead.textContent=String(indexNum).padStart(2,'0');
 a.append(lead,body,save);return a;
}

function renderExternalHotPanel(){
 const panel=$('externalHotPanel');
 const ext=d.external_hot||[],coins=d.coin_trending||[];
 if(view!=='hot'||(!ext.length&&!coins.length)){panel.hidden=true;return}
 panel.hidden=false;panel.replaceChildren();
 const head=el('div','ext-head');
 const h3=el('h3','','全球社区实时热议（AI / 芯片 / 加密）');h3.append(el('span','badge comm','外站直连'));
 head.append(h3,el('span','mini','来自 Hacker News / Lobsters 真实赞评'));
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
  if(item.matched)m.append(el('span','ext-in','本站已收录'));
  mid.append(m);
  const go=el('a','ext-go','看讨论 ↗');go.href=item.discuss_url||item.url;go.target='_blank';go.rel='noreferrer noopener';
  row.append(mid,go);list.append(row);
 });
 panel.append(list);

 if(coins.length){
  const cg=el('div','cg-strip');cg.append(el('span','cg-label','CoinGecko 热搜趋势'));
  coins.forEach(c=>{
   const a=el('a','cg-pill');a.href=c.url;a.target='_blank';a.rel='noreferrer noopener';
   a.append(el('strong','',c.symbol));
   if(c.rank)a.append(el('span','mini','#'+c.rank));
   if(c.chg24h!=null)a.append(el('span',c.chg24h>=0?'up':'dn',`${c.chg24h>0?'+':''}${c.chg24h.toFixed(1)}%`));
   cg.append(a);
  });
  panel.append(cg);
 }
}

let period='daily',order='gain',aaRows=[],analyzedOnly=false;
function renderProjects(){
 const projects=d.projects||{},entries=[...(projects[period]||[])].sort((a,b)=>b[order]-a[order]);
 $('ghStamp').textContent=(period==='daily'?'今日':'本周')+' · '+entries.length+' 个项目 · '+(projects.updated||d.generated).slice(0,16).replace('T',' ')+' 北京时间';
 for(const id of ['ghPeriod','ghOrder'])for(const btn of $(id).children){
  const selected=btn.dataset.choice===(id==='ghPeriod'?period:order);
  btn.classList.toggle('on',selected);btn.setAttribute('aria-pressed',String(selected));
  btn.onclick=()=>{if(id==='ghPeriod')period=btn.dataset.choice;else order=btn.dataset.choice;renderProjects()};
 }
 const list=$('repos');list.replaceChildren();
 if(!entries.length)list.append(el('p','empty','本期榜单暂未获取。'));
 entries.forEach((entry,i)=>{
  const a=el('a','repo'),body=el('div'),meta=el('div','repo-meta');
  a.href='https://github.com/'+entry.repo;a.target='_blank';a.rel='noreferrer noopener';
  body.append(el('h3','',entry.repo+' ↗'),el('p','',entry.note||'项目简介待补充，点击查看仓库。'));
  meta.append(el('span','',entry.lang||'未标注语言'),el('span','','★ '+entry.stars.toLocaleString('zh-CN')),el('strong','', (period==='daily'?'今日':'本周')+' +'+entry.gain.toLocaleString('zh-CN')));
  if(entry.note)meta.append(el('small','','AI 简介'));
  body.append(meta);a.append(el('b','rank',String(i+1).padStart(2,'0')),body);list.append(a);
 });
}
function renderBench(){
 const k=$('aaSort').value,table=el('table'),tr=el('tr');
 $('aaTable').replaceChildren();$('aaClear').hidden=!aaRows.length;
 if(!aaRows.length)return;
 for(const t of ['模型','智能指数','词元/秒','输入美元','输出美元'])tr.append(el('th','',t));
 table.append(tr);
 const sorted=[...aaRows].sort((a,b)=>a[k]==null?(b[k]==null?0:1):b[k]==null?-1:(a[k]-b[k])*(k==='index'||k==='speed'?-1:1));
 for(const row of sorted){
  const r=el('tr');
  for(const v of [row.name,row.index,row.speed,row.input,row.output])r.append(el('td','',v==null?'—':String(v)));
  table.append(r);
 }
 $('aaTable').append(table);
}
$('aaFile').onchange=async e=>{
 const file=e.target.files[0];if(!file)return;
 aaRows=[];
 try{
  if(file.size>25000000)throw Error();
  const payload=JSON.parse(await file.text()),num=x=>Number.isFinite(x)?x:null;
  aaRows=payload.data.filter(x=>x&&typeof x.name==='string').slice(0,5000).map(x=>({
   name:x.name.slice(0,160),index:num(x.evaluations?.artificial_analysis_intelligence_index),
   speed:num(x.performance_v3?.mean_output_tokens_per_second??x.median_output_tokens_per_second),
   input:num(x.pricing?.price_1m_input_tokens),output:num(x.pricing?.price_1m_output_tokens)
  })).filter(x=>[x.index,x.speed,x.input,x.output].some(v=>v!==null));
  if(!aaRows.length)throw Error();
  $('aaStatus').textContent=aaRows.length+' 个模型 · 智能指数版本 '+(payload.intelligence_index_version||'未标注')+' · 价格按每百万词元计，缺失值用横线表示';
 }catch{aaRows=[];$('aaStatus').textContent='无法读取，请使用官方模型接口导出的 JSON 文件。'}
 e.target.value='';renderBench();
};
$('aaSort').onchange=renderBench;
$('aaClear').onclick=()=>{aaRows=[];$('aaStatus').textContent='已清除本地数据';renderBench()};

function render(){
 document.querySelectorAll('#nav button').forEach(b=>{
  b.classList.toggle('active',b.dataset.view===view);
  b.setAttribute('aria-selected',String(b.dataset.view===view));
 });
 const targetHash=deepTabs.includes(view)?'#'+view:'';
 document.body.classList.toggle('explore-view',view==='github'||view==='models');
 $('githubPanel').hidden=view!=='github';
 $('modelsPanel').hidden=view!=='models';
 if(isRemote&&location.hash!==targetHash){
  history.replaceState(null,'',location.pathname+location.search+targetHash);
 }
 updateSavedBadge();
 $('dateBar').hidden=(view!=='feed');
 $('hotBar').hidden=(view!=='hot');
 if(view!=='feed')closeCalendar();
 syncDateBar();
 renderOverview();
 if(view==='github'){renderProjects();return}
 if(view==='models'||view==='future')return;
 if(view==='market'){renderMarket();return;}

 $('hot24h').classList.toggle('on',hotWindow==='24h');
 $('hot7d').classList.toggle('on',hotWindow==='7d');
 $('sortCombo').classList.toggle('on',hotSort==='combo');
 $('sortDiscuss').classList.toggle('on',hotSort==='discuss');
 $('sortMulti').classList.toggle('on',hotSort==='multi');

 const hasTopics=renderTopicChips($('hotTopicsBar'),true);
 $('hotTopicsBar').hidden=!(view==='hot'&&hasTopics);
 const hasSide=renderTopicChips($('sideTopics'),false);
 $('sideTopicsPanel').hidden=(view==='hot'||!hasSide);

 const baseRows=activeBaseStories();
 updateDistribution(baseRows);
 const q=$('search').value.trim().toLowerCase();
 const activeQ=(q||topicQuery.toLowerCase());
 $('heading').textContent=q?'搜索结果':topicQuery?'话题：'+topicQuery:src?sources.get(src):{brief:`3 分钟速读`,hot:'全球与跨源热议榜',feed:'全部动态归档',saved:'我的收藏'}[view];
 $('dateStatus').textContent=loadingArchive?'加载中…':(dateMode==='week'?`共 ${baseRows.length} 篇`:`当日 ${baseRows.length} 篇`);

 $('filters').hidden=(view==='brief');
 $('filters').replaceChildren();
 ['全部',...d.categories].forEach((name,i)=>{
  const b=el('button',cat===i-1?'on':'',name);b.type='button';
  b.onclick=()=>{cat=i-1;src='';limit=12;render()};
  $('filters').append(b);
 });

 if(view==='hot'||view==='feed'){
  const filter=el('button',analyzedOnly?'on':'','仅看 AI 简析');
  filter.type='button';filter.setAttribute('aria-pressed',String(analyzedOnly));
  filter.onclick=()=>{analyzedOnly=!analyzedOnly;limit=12;render()};
  $('filters').append(filter);
 }
 const rows=baseRows.filter(s=>{
  if(analyzedOnly&&(view==='hot'||view==='feed')&&!s.analysis)return false;
  if(view!=='brief'&&cat>=0&&!storyTags(s).includes(cat))return false;
  if(src&&src!==s.source)return false;
  if(view==='feed'&&onlyUnread&&readIds.has(s.id))return false;
  if(!activeQ)return true;
  const hay=[s.title,s.orig_title||'',s.summary,sources.get(s.source),(s.tickers||[]).join(' '),storyTags(s).map(t=>d.categories[t]).join(' '),s.analysis?Object.values(s.analysis).join(' '):''].join(' ').toLowerCase();
  return hay.includes(activeQ);
 });

 $('list').replaceChildren();
 // Remove old brief jump button if present
 const oldJump=$('briefJump');if(oldJump)oldJump.remove();

 if(view==='brief'){
  rows.forEach((s,i)=>$('list').append(buildArticleCard(s,i+1,false)));
  if(!rows.length)$('list').append(el('div','empty','暂无精选报道，可切到「动态」查看全部。'));
  const jump=el('button','brief-jump',`查看全部 ${d.stories.length} 篇近 7 日动态与历史日历 →`);jump.id='briefJump';jump.type='button';
  jump.onclick=()=>{view='feed';dateMode='day';selectedDate=todayCST;cat=-1;src='';topicQuery='';render();$('heading').scrollIntoView({block:'start'})};
  $('list').after(jump);
  $('more').hidden=true;
 }else if(view==='hot'){
  const comparator=(a,b)=>{
   if(hotSort==='discuss')return discussWeight(b)-discussWeight(a)||hotScoreFor(b)-hotScoreFor(a)||b.time.localeCompare(a.time);
   if(hotSort==='multi')return (b.hot?.sources_count||1)-(a.hot?.sources_count||1)||hotScoreFor(b)-hotScoreFor(a)||b.time.localeCompare(a.time);
   return hotScoreFor(b)-hotScoreFor(a)||b.time.localeCompare(a.time);
  };
  const heated=rows.filter(hasRealSignal).sort(comparator);
  const rest=rows.filter(s=>!hasRealSignal(s)).sort((a,b)=>hotScoreFor(b)-hotScoreFor(a)||b.time.localeCompare(a.time));
  $('hotHint').textContent=`${heated.length} 篇含外部热议/同题报道`;
  if(!heated.length&&!rest.length){$('list').append(el('div','empty','当前时间窗口没有匹配报道，可切换为「近 7 天」。'));$('more').hidden=true}
  else{
   heated.forEach((s,i)=>$('list').append(buildArticleCard(s,i+1,true)));
   if(!heated.length)$('list').append(el('div','empty','当前筛选下暂无命中外部社区或多源同步的报道，以下按综合得分补充。'));
   if(rest.length){
    const div=el('div','list-divider');div.append(el('span','',`更多报道（暂无外部热议或同题报道 · ${rest.length} 篇）`));
    const tog=el('button','',showUnheated||!heated.length?'收起':'展开查看');tog.type='button';tog.onclick=()=>{showUnheated=!showUnheated;render()};
    if(heated.length)div.append(tog);
    $('list').append(div);
    if(showUnheated||!heated.length){rest.slice(0,limit).forEach((s,i)=>$('list').append(buildArticleCard(s,i+1,false)));$('more').hidden=limit>=rest.length}
    else $('more').hidden=true;
   }else $('more').hidden=true;
  }
 }else{
  rows.sort((a,b)=>feedSort==='hot'?(hotScoreFor(b)-hotScoreFor(a)||b.time.localeCompare(a.time)):b.time.localeCompare(a.time));
  rows.slice(0,limit).forEach((s,i)=>$('list').append(buildArticleCard(s,i+1,false)));
  if(!rows.length){
   const msg=loadingArchive?'正在加载该日期的历史归档…':analyzedOnly&&view==='feed'?'此范围暂无已分析的结果，可切换至近 7 日或关闭「仅看 AI 简析」。':(
    view==='saved'&&!activeQ&&cat===-1?'点击报道右侧书签即可收藏到本地浏览器':
    onlyUnread?'当前范围内没有未读报道 🎉':
    dateMode==='day'?(selectedDate===todayCST?'今日暂无符合条件的报道，可切到「近 7 日」或点击日期胶囊查看前一天。':`该日期（${selectedDate}）暂无归档报道，可打开日历选择带绿点的日期。`):
    '没有匹配的报道，试试其他筛选条件。'
   );
   $('list').append(el('div','empty',msg));
  }
  $('more').hidden=limit>=rows.length;
 }
 renderExternalHotPanel();
 sourcePanel();
}

$('more').onclick=()=>{limit+=12;render()};
$('nav').onclick=e=>{if(e.target.dataset.view){window.scrollTo(0,0);view=e.target.dataset.view;cat=-1;src='';topicQuery='';limit=12;showUnheated=false;onlyUnread=false;$('search').value='';$('searchBox').hidden=true;render()}};
$('savedBtn').onclick=()=>{view=(view==='saved'?'brief':'saved');cat=-1;src='';topicQuery='';limit=12;$('search').value='';$('searchBox').hidden=true;render()};
$('searchOpen').onclick=()=>{if(deepTabs.includes(view)){view='feed';dateMode='week';render()}$('searchBox').hidden=false;$('search').focus();$('searchBox').scrollIntoView({block:'nearest'})};
$('search').oninput=()=>{topicQuery='';if(view==='brief'&&$('search').value.trim()){view='feed';dateMode='week'}limit=12;render()};
$('cancel').onclick=()=>{$('searchBox').hidden=true;$('search').value='';topicQuery='';render()};
document.addEventListener('keydown',e=>{
 if($('detail').open)return;
 if(e.key==='Escape'&&calOpen){closeCalendar();return}
 if(e.key==='/'&&e.target!==$('search')){e.preventDefault();$('searchOpen').click()}
 if(e.key==='Escape')$('cancel').click();
});
async function share(text,okMsg='已复制链接'){try{await navigator.clipboard.writeText(text);toast(okMsg)}catch{window.prompt('复制内容',text)}}
$('share').onclick=()=>share(location.protocol==='file:'?'https://haloerkay.github.io/personal_analysis/':location.href,'已复制页面链接');

window.addEventListener('hashchange',()=>{
 const dest=location.hash.slice(1);
 if(deepTabs.includes(dest))$('nav').querySelector('[data-view="'+dest+'"]').click();
 else if(deepTabs.includes(view))$('nav').querySelector('[data-view="brief"]').click();
});
syncDateBar();
render();
refreshHourlyMarket(false);
loadArchiveIndex();

function wave(){
 const c=$('mesh'),w=c.offsetWidth,h=c.offsetHeight,p=Math.min(devicePixelRatio,2.5);c.width=w*p;c.height=h*p;
 const g=c.getContext('2d');g.scale(p,p);const small=w<580;
 const fade=g.createLinearGradient(w*(small?.17:.31),0,w,0);fade.addColorStop(0,'#46ddba00');fade.addColorStop(.48,'#36efc8');fade.addColorStop(1,'#6eacff');
 g.strokeStyle=fade;g.lineWidth=.8;
 const point=(u,t)=>{const y=.54+.16*Math.cos(11*u+1.6*t)+.12*Math.sin(18*u-2*t)+.23*(t-.5)-.27*Math.exp(-Math.pow((u-.78+.11*t)*10,2))+.12*Math.sin(6*u+3*t);
 return [w*u,h*(small ? .70+.28*y : y)]};
 for(let j=0;j<=52;j++){
  g.globalAlpha=.16+.58*Math.pow(Math.cos(j*.086),4);g.beginPath();
  for(let i=0;i<=230;i++){const [x,y]=point(.12+.88*i/230,j/52);if(i===0)g.moveTo(x,y);else g.lineTo(x,y)}
  g.stroke()
 }
 for(let i=0;i<128;i++){g.globalAlpha=.13;g.beginPath();for(let j=0;j<=52;j++){let [x,y]=point(.15+.85*i/127,j/52);if(j===0)g.moveTo(x,y);else g.lineTo(x,y)}g.stroke()}
 g.fillStyle='#a6f7e7';for(let i=0;i<250;i++){const x=((i*733)%251)/251,y=((i*151)%257)/257;g.globalAlpha=(i%5)*.09;g.fillRect((.44+.56*x)*w,y*h,1.4,1.4)}
}
wave();window.addEventListener('resize',wave);
