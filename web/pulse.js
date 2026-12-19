'use strict';
const $=id=>document.getElementById(id),d=window.PULSE,colors=['#13be92','#538bf5','#efae4b','#a488e8'];
function el(tag,cls='',s=''){const n=document.createElement(tag);n.className=cls;n.textContent=s;return n}
function icon(target,k,filled=false){
 const paths={search:'M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',moon:'M20.5 14A9 9 0 0 1 10 3a9 9 0 1 0 10.5 11Z',sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5M18.5 18.5L20 20M4 20l1.5-1.5m13-13L20 4',save:'M6 3h12v18l-6-4-6 4Z',share:'M12 15V2m-5 5 5-5 5 5M5 11H3v10h18V11h-2',arrow:'M5 19 19 5H6m13 0v13'};
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(svg.namespaceURI,'path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width',['share','arrow'].includes(k)?15:20);svg.setAttribute('aria-hidden','true');path.setAttribute('d',paths[k]);path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1.75');path.setAttribute('fill',filled?'currentColor':'none');path.setAttribute('stroke-linejoin','round');path.setAttribute('stroke-linecap','round');svg.append(path);target.prepend(svg)
}
let view='picks',cat=-1,src='',mGroup='all',limit=12,expanded=false,saved=[],timer;
const sources=new Map(d.sources.map(s=>[s.id,s.name])),date=d.generated.slice(0,10);
try{saved=JSON.parse(localStorage.pulseStories||'[]');document.documentElement.classList.toggle('dark',localStorage.pulseTheme==='dark')}catch{}
function toast(t){$('toast').hidden=false;$('toast').textContent=t;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,2400)}
function theme(){$('theme').replaceChildren();icon($('theme'),document.documentElement.classList.contains('dark')?'sun':'moon')}
$('theme').onclick=()=>{document.documentElement.classList.toggle('dark');theme();try{localStorage.pulseTheme=document.documentElement.classList.contains('dark')?'dark':'light'}catch{}};
theme();icon($('searchOpen'),'search');icon($('share'),'share');
$('date').textContent=date.replaceAll('-',' / ')+'   ·   星期'+'日一二三四五六'[new Date(date).getUTCDay()];
$('stamp').textContent='北京时间 '+d.generated.slice(11,16)+' 更新';
const ok=d.sources.filter(s=>s.status==='ok').length;
const aiCount=d.stories.filter(s=>s.analysis).length;
$('counts').textContent=ok+' 个信源 · '+d.stories.length+' 篇报道 · '+aiCount+' 篇含 AI 分析';
$('health').textContent=ok+' / '+d.sources.length+' 采集成功';
$('number').textContent=d.stories.length;
function renderMarket(){
 const m=d.market;if(!m||!((m.items&&m.items.length)||m.fear_greed))return;
 $('marketPanel').hidden=false;
 const tabs=[['all','全部'],['us','美股与芯片'],['crypto','加密'],['cn_hk','A/港股']];
 $('marketTabs').replaceChildren();
 tabs.forEach(([k,label])=>{const b=el('button',mGroup===k?'on':'',label);b.onclick=()=>{mGroup=k;renderMarket()};$('marketTabs').append(b)});
 $('marketStrip').replaceChildren();
 const filtered=(m.items||[]).filter(it=>mGroup==='all'||it.group===mGroup);
 filtered.forEach(it=>{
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
  const cls=f.value<=25?'dn':f.value>=75?'up':'flat';
  card.append(el('span','tl','加密恐慌贪婪'),el('span','tp',f.value+' / 100'),el('span','tc '+cls,f.label));
  card.title='Alternative.me · '+(f.time||'');
  $('marketStrip').append(card);
 }
 $('marketNote').textContent=(m.updated?'快照时间：'+m.updated+' 北京时间 · ':'')+(m.note||'');
}
renderMarket();
let pct=0;const parts=d.categories.map((name,i)=>{
 const n=d.stories.filter(s=>s.category===i).length,start=pct;pct+=100*n/d.stories.length;
 const b=el('button'),dot=el('i');dot.style.background=colors[i];b.append(dot,name,el('b','',n));b.onclick=()=>choose(i);$('legend').append(b);
 return colors[i]+' '+start+'% '+pct+'%'});
$('ring').style.background='conic-gradient('+parts.join(',')+')';
function sourcePanel(){
 $('sources').replaceChildren();
 const sorted=[...d.sources].sort((a,b)=>Number(a.status==='ok')-Number(b.status==='ok')||b.count-a.count);
 for(const s of expanded?sorted:sorted.slice(0,6)){
  const b=el('button','source'+(src===s.id?' active':''));const good=s.status==='ok';
  b.append(el('span','',s.name.slice(0,1)),s.name,el('small','',good?s.count+' 篇':'未获取'),el('i',good?'ok':'ok fail'));
  b.onclick=()=>choose(-1,s.id);$('sources').append(b)
 }
 $('showAll').textContent=expanded?'收起信源 ↑':'查看全部 '+d.sources.length+' 个信源 ↓'
}
$('showAll').onclick=()=>{expanded=!expanded;sourcePanel()};
function choose(i,id=''){view='latest';cat=i;src=id;$('search').value='';limit=12;render();$('heading').scrollIntoView({block:'start'})}
function meta(s,includeAi=false){
 const n=el('div','meta'),time=s.time.startsWith(date)?s.time.slice(11,16):s.time.slice(5,16).replace('T',' ');
 n.append(el('span','badge c'+s.category,d.categories[s.category]),sources.get(s.source)||s.source,el('span','dot'),el('time','',time));
 if(includeAi){
  if(s.analysis){n.append(el('span','badge ai','AI 深度分析'))}
  else if(!s.translated){n.append(el('span','badge warn','待中文翻译'))}
  if(s.also_reported_by&&s.also_reported_by.length){n.append(el('span','badge multi','多源印证（'+(s.also_reported_by.length+1)+' 家）'))}
 }
 return n
}
function original(s,cls=''){
 const a=el('a',cls,s.kind==='聚合'?'查看聚合来源':'查看原文');a.href=s.url;a.target='_blank';a.rel='noreferrer noopener';icon(a,'arrow');return a
}
function formatAnalysisText(s){
 const a=s.analysis;
 if(!a)return `${s.title}\n${s.summary||''}\n原文地址：${s.url}`;
 return [
  `【${s.title}】`,
  `来源：${sources.get(s.source)||s.source}（${a.credibility} · ${a.evidence_scope}）`,
  `时间：${s.time.slice(0,16).replace('T',' ')} 北京时间`,
  `\n核心总结：\n${s.summary}`,
  `\n核心看点：\n${a.importance}`,
  `\n影响与传导：\n${a.impact}`,
  `\n反方视角与风险：\n${a.risk}`,
  `\n后续观察指标：\n${a.watch}`,
  `\n核验说明：${a.note}`,
  `\n原文地址：${s.url}`
 ].join('\n');
}
function analysisBlock(title,text,extraCls=''){
 const box=el('div','analysis-item'+(extraCls?' '+extraCls:''));
 box.append(el('h5','',title),el('p','',text));
 return box;
}
function show(s){
 const container=$('inside');
 container.replaceChildren();
 container.append(meta(s,false),el('h2','',s.title));

 const badges=el('div','ai-badges');
 badges.append(el('span','badge',s.kind+'来源'));
 if(s.analysis){
  badges.append(el('span','badge ai',s.analysis.credibility),el('span','badge c1','证据范围：'+s.analysis.evidence_scope));
 }else if(!s.translated){
  badges.append(el('span','badge warn','待接入翻译/分析'));
 }
 if(s.also_reported_by&&s.also_reported_by.length){
  badges.append(el('span','badge multi','同事件印证：'+s.also_reported_by.join(' / ')));
 }
 container.append(badges);

 const sumBox=el('div','box');
 sumBox.append(el('h4','','核心总结（忠实来源事实）'),el('p','',s.summary||'暂无摘要，请点击下方查看原文。'));
 container.append(sumBox);

 if(s.analysis){
  const grid=el('div','analysis-grid');
  grid.append(
   analysisBlock('核心看点',s.analysis.importance),
   analysisBlock('直接影响与潜在传导',s.analysis.impact),
   analysisBlock('反方视角与风险局限',s.analysis.risk,'risk'),
   analysisBlock('后续可验证观察指标',s.analysis.watch,'watch')
  );
  container.append(grid);
  container.append(el('div','verify-note','核验说明：'+s.analysis.note+(s.analysis.analyzer?' ｜ 分析方式：'+s.analysis.analyzer:'')+(s.analysis.verified_at?' ｜ 核验时间：'+s.analysis.verified_at:'')));
 }else{
  container.append(el('div','empty-ai','本条暂未生成 AI 深度分析。为保证准确性，未分析内容绝不编造结论；请直接打开原文核实。若需后续自动生成全中文总结与分析，可在 GitHub 仓库 Secrets 中配置免费 GEMINI_API_KEY。'));
 }

 if(s.orig_title&&s.orig_title!==s.title){
  const det=el('details','orig');
  det.append(el('summary','','查看原始外文标题（便于溯源核对）'),el('p','',s.orig_title));
  container.append(det);
 }

 const foot=el('div','rowfoot');
 const actions=el('div','modal-actions');
 const copyLink=el('button','sec-btn','复制链接');
 copyLink.onclick=()=>share(s.url,'已复制原文链接');
 const copyAll=el('button','sec-btn',s.analysis?'复制 AI 分析':'复制摘要');
 copyAll.onclick=()=>share(formatAnalysisText(s),s.analysis?'已复制中文总结与 AI 分析':'已复制摘要与链接');
 actions.append(copyLink,copyAll);
 foot.append(actions,original(s,'primary-btn'));
 container.append(el('div','hint',s.time.slice(0,16).replace('T',' ')+' 北京时间 · 以上分析仅供公开研究参考，不构成投资建议。'),foot);
 $('detail').showModal();
}
$('close').onclick=()=>$('detail').close();
$('detail').onclick=e=>{if(e.target===$('detail')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close()}};
function render(){
 document.querySelectorAll('#nav button').forEach(b=>b.classList.toggle('active',b.dataset.view===view));
 const q=$('search').value.trim().toLowerCase();
 $('heading').textContent=q?'搜索结果':src?sources.get(src):{picks:'焦点动态',latest:'新闻时间线',saved:'我的收藏'}[view];
 $('filters').replaceChildren();
 ['全部',...d.categories].forEach((name,i)=>{const b=el('button',cat===i-1?'on':'',name);b.onclick=()=>{cat=i-1;src='';limit=12;render()};$('filters').append(b)});
 const rows=(view==='saved'?saved:d.stories).filter(s=>{
  if(cat>=0&&s.category!==cat)return false;
  if(src&&src!==s.source)return false;
  if(!q)return true;
  const hay=[s.title,s.orig_title||'',s.summary,sources.get(s.source),d.categories[s.category],s.analysis?Object.values(s.analysis).join(' '):''].join(' ').toLowerCase();
  return hay.includes(q);
 });
 if(view==='picks'){const score=s=>d.picks.includes(s.id)?d.picks.indexOf(s.id):99;rows.sort((a,b)=>score(a)-score(b))}
 $('list').replaceChildren();
 rows.slice(0,limit).forEach((s,i)=>{
  const a=el('article'),body=el('div'),ttl=el('button','title',s.title),foot=el('div','rowfoot'),yes=saved.some(v=>v.id===s.id),save=el('button',yes?'save saved':'save');
  ttl.onclick=()=>show(s);save.title=yes?'取消收藏':'收藏到本机';save.setAttribute('aria-label',save.title);save.setAttribute('aria-pressed',String(yes));icon(save,'save',yes);
  save.onclick=()=>{saved=yes?saved.filter(t=>t.id!==s.id):[s,...saved];try{localStorage.pulseStories=JSON.stringify(saved);toast(yes?'已取消收藏':'已收藏到本机')}catch{toast('仅本次浏览可用')}render()};
  const openBtn=el('button','openDetail',s.analysis?'查看 AI 深度分析':'查看详情');
  openBtn.onclick=()=>show(s);
  foot.append(el('span','',s.kind==='聚合'?'聚合线索 · 请核对首发':s.kind+'来源'),openBtn,original(s));
  body.append(meta(s,true),ttl);if(s.summary)body.append(el('p','summary',s.summary));body.append(foot);a.append(el('div','idx',String(i+1).padStart(2,'0')),body,save);$('list').append(a)
 });
 if(!rows.length)$('list').append(el('div','empty',view==='saved'&&!q&&cat===-1?'点击报道右侧的书签即可收藏到本地浏览器':'没有匹配的报道，试试其他筛选条件。'));
 $('more').hidden=limit>=rows.length;sourcePanel()
}
$('more').onclick=()=>{limit+=12;render()};
$('nav').onclick=e=>{if(e.target.dataset.view){view=e.target.dataset.view;cat=-1;src='';limit=12;$('search').value='';$('searchBox').hidden=true;render()}};
$('searchOpen').onclick=()=>{$('searchBox').hidden=false;$('search').focus();$('searchBox').scrollIntoView({block:'nearest'})};
$('search').oninput=()=>{limit=12;render()};$('cancel').onclick=()=>{$('searchBox').hidden=true;$('search').value='';render()};
document.addEventListener('keydown',e=>{if($('detail').open)return;if(e.key==='/'&&e.target!==$('search')){e.preventDefault();$('searchOpen').click()}if(e.key==='Escape')$('cancel').click()});
async function share(text,okMsg='已复制链接'){try{await navigator.clipboard.writeText(text);toast(okMsg)}catch{window.prompt('复制内容',text)}}
$('share').onclick=()=>share(location.protocol==='file:'?'https://haloerkay.github.io/personal_analysis/':location.href,'已复制页面链接');
render();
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
