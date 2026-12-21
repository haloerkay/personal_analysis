// Only served on loopback. Do not add this script to the Pages bundle.
(()=>{
 const desk=el('dialog','panel'),close=el('button','mini-btn','关闭'),body=el('div');
 close.onclick=()=>desk.close();desk.append(close,body);document.body.append(desk);
 let request=0;
 async function open(name,title){
  const id=++request;
  body.replaceChildren(el('h2','',title),el('p','hint','正在读取金十数据…'));
  desk.showModal();
  try{
   const res=await fetch('/'+name,{headers:{'X-Pulse':'private'},cache:'no-store'});
   const data=await res.json();
   if(id!==request)return;
   if(!res.ok)throw Error(data.error);
   const events=Array.isArray(data),items=events?data:data.items;
   body.replaceChildren(el('h2','',title),el('p','hint','仅本机查看 · '+items.length+' 条 · 金十数据'));
   for(const item of items){
    const row=el('section','box');
    row.append(el('small','',String(item.pub_time||item.time||'').replace('T',' ')));
    row.append(el('h4','',item.title||item.content));
    if(events){
     const metrics=[['前值',item.previous],['预期',item.consensus],['公布',item.actual]];
     row.append(el('p','',metrics.map(([k,v])=>k+' '+(v??'—')).join(' · ')));
    }else{
     if(item.introduction||item.title&&item.content)row.append(el('p','',item.introduction||item.content));
     if(/^https:\/\/(flash|xnews)\.jin10\.com\//.test(item.url)){
      const link=el('a','outlink','原文 ↗');link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';row.append(link);
     }
    }
    body.append(row);
   }
  }catch(e){if(id===request)body.replaceChildren(el('p','',e.message||'暂时无法连接金十'))}
 }
 function button(name,title){
  const btn=el('button','mini-btn',title+' · 本机');btn.onclick=()=>open(name,title);return btn;
 }
 $('dateBar').prepend(button('list_flash','金十快讯'),button('list_news','金十资讯'));
 const cal=button('list_calendar','金十日历');
 $('agenda').before(cal);
 const sync=()=>{cal.hidden=$('agenda').hidden};
 new MutationObserver(sync).observe($('agenda'),{attributes:true,attributeFilter:['hidden']});
 sync();
})();
