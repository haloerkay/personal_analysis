// Loopback preview only. Keep private responses out of public feeds, storage and telemetry.
(()=>{
 const desk=el('dialog','panel'),close=el('button','mini-btn','关闭'),body=el('div');
 close.onclick=()=>desk.close();desk.append(close,body);document.body.append(desk);
 let request=0;
 desk.onclose=()=>{request++;body.replaceChildren()};
 const clean=s=>String(s||'').replace(/<[^>]*>/g,'').trim();
 const key=s=>clean(s).toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff]/g,'');
 const region=e=>e.country||String(e.title).match(/美国|中国香港|中国|英国|德国|法国|意大利|加拿大|澳大利亚|新西兰|日本|瑞士|欧元区|韩国|印度|俄罗斯|新加坡|巴西|南非|西班牙/)?.[0]||'其他';
 const focus=/央行|美联储|通胀|非农|利率|原油|黄金|芯片|人工智能|半导体|科技|英伟达|苹果公司|微软|台积电|AI|GDP|CPI|PPI|PMI/i;
 function button(label,fn){
  const b=el('button','mini-btn',label);b.onclick=fn;return b
 }
 function select(box,label,choices){
  const menu=el('select','mini-btn');menu.setAttribute('aria-label',label);
  menu.add(new Option(label,''));
  for(const v of new Set(choices))menu.add(new Option(v,v));
  box.append(menu);return menu
 }
 function renderCalendar(items,controls,list){
  const day=select(controls,'全部日期',items.map(e=>e.pub_time.slice(0,10)));
  const area=select(controls,'全部地区',items.map(region).sort());
  const score=select(controls,'最低星级',[1,2,3,4,5]);
  function update(){
   list.replaceChildren();
   for(const e of items){
    if(!e.pub_time.startsWith(day.value)||area.value&&region(e)!==area.value||Number(e.star)<Number(score.value))continue;
    const row=el('section','box');
    row.append(el('small','',e.pub_time+' · '+region(e)+' · '+e.star+' 星'),el('h4','',clean(e.title)));
    const metrics=[['前值',e.previous],['预期',e.consensus],['公布',e.actual],['修正',e.revised]];
    row.append(el('p','',metrics.map(([k,v])=>k+' '+(v==null||v===''?'—':v)).join(' · ')));
    if(e.affect_txt)row.append(el('p','hint',clean(e.affect_txt)));
    list.append(row)
   }
   if(!list.childElementCount)list.append(el('p','hint','当前条件暂无数据'))
  }
  day.onchange=area.onchange=score.onchange=update;update()
 }
 async function open(name,title,args={},brief=false){
  const id=++request,controls=el('div','pills'),list=el('div'),note=el('p','hint','正在读取金十数据…');
  body.replaceChildren(el('h2','',title),controls,note,list);
  if(!desk.open)desk.showModal();
  desk.scrollTop=0;
  try{
   const res=await fetch('/'+name+'?'+new URLSearchParams(args),{headers:{'X-Pulse':'private'},cache:'no-store'});
   const {data,calls,error}=await res.json();
   if(id!==request)return;
   if(!res.ok)throw Error(error);
   note.textContent='仅本机查看 · 金十数据 · 本次服务启动后该工具今日已请求 '+calls+' 次';
   if(name==='list_calendar')return renderCalendar(data,controls,list);
   if(name==='get_quote'||name==='get_kline'){
    for(const code of ['XAUUSD','XAGUSD','USOIL','UKOIL','COPPER','USDJPY','EURUSD','USDCNH']){
     controls.append(button(code,()=>open(name,title,{code})))
    }
    const isLine=name==='get_kline';
    const row=el('section','box');
    row.append(el('h4','',data.name+' · '+data.code),button(isLine?'查看报价':'查看分钟 K 线',()=>open(isLine?'get_quote':'get_kline',title,args)));
    const prices=isLine?data.klines:[data];
    if(!isLine)row.append(el('p','',data.close+' · 涨跌 '+data.ups_price+' · '+data.ups_percent));
    else if(prices.length)row.append(el('small','','最近七个收盘价'),trend(prices.map(q=>Number(q.close))));
    else row.append(el('p','hint','暂无分钟数据'));
    for(const q of prices.slice().reverse()){
     const t=/^\d{10}$/.test(String(q.time))?new Date(q.time*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):q.time;
     row.append(el('p','hint',t+'　开 '+q.open+'　高 '+q.high+'　低 '+q.low+'　收 '+q.close+'　量 '+q.volume))
    }
    list.append(row);return
   }
   const flash=name.endsWith('flash');
   if(name!=='get_news'){
    const input=el('input','mini-btn');input.type='search';input.placeholder='搜索金十'+(flash?'快讯':'资讯');input.value=args.keyword||'';
    const search=()=>input.value.trim()?open(flash?'search_flash':'search_news',title,{keyword:input.value.trim()}):open(flash?'list_flash':'list_news',title);
    input.onkeydown=e=>{if(e.key==='Enter')search()};
    controls.append(input,button('搜索',search));
    if(!args.keyword)controls.append(button(brief?'显示全部':'宏观与科技要点',()=>open(name,title,args,!brief)))
   }
   const seen=new Set();
   const items=name==='get_news'?[data]:data.items;
   for(const item of items){
    const headline=clean(item.title||item.content),label=key(headline);
    if(!label||seen.has(label)||brief&&!focus.test(headline))continue;
    seen.add(label);
    const match=d.stories.find(s=>s.url===item.url||key(s.title)===label);
    const row=el('section','box');
    row.append(el('small','',String(item.time||'').replace('T',' ')+(match?' · 动态已收录':'')),el('h4','',headline));
    const detail=name==='get_news'?item.content:item.introduction;
    if(detail)row.append(el('p','',clean(detail)));
    if(item.id&&name!=='get_news')row.append(button('阅读全文',()=>open('get_news','金十资讯',{id:item.id})));
    if(/^https:\/\/(flash|xnews)\.jin10\.com\//.test(item.url)){
     const link=el('a','outlink','金十原文 ↗');link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';row.append(link)
    }
    list.append(row)
   }
   if(!list.childElementCount)list.append(el('p','hint','本页暂无符合条件的消息'));
   if(data.has_more&&data.next_cursor&&name!=='search_flash'){
    list.append(button('下一页',()=>open(name,title,{...args,cursor:data.next_cursor},brief)))
   }
  }catch(e){if(id===request)note.textContent=e.message||'暂时无法连接金十'}
 }
 const entry=(name,title,args,brief)=>button(title+' · 本机',()=>open(name,title,args,brief));
 const more=el('details');
 more.append(el('summary','mini','金十实时查询 · 本机'),entry('list_flash','金十快讯'),entry('list_news','金十资讯'));
 $('searchHistory').after(more);
 $('marketRefresh').before(entry('get_quote','金十行情',{code:'XAUUSD'}));
 const cal=entry('list_calendar','金十日历');
 $('agenda').before(cal);
 const sync=()=>{cal.hidden=$('agenda').hidden};
 new MutationObserver(sync).observe($('agenda'),{attributes:true,attributeFilter:['hidden']});
 sync();
})();
