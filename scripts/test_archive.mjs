import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

// Run the production selection and loading functions without a browser or network.
const js=readFileSync(new URL('../web/pulse.js',import.meta.url),'utf8');
const days=['2026-12-21','2026-12-20','2026-12-19'];
const rows=(day,n)=>Array.from({length:n},(_,i)=>({id:day+'-'+i,time:day+'T10:00:00+08:00',translated:true}));
const ctx=vm.createContext({
 d:{},indexVersion:'v1',todayCST:days[0],dateMode:'day',selectedDate:days[0],view:'feed',isRemote:true,RAW_BASE:'',render(){},
 archiveIndex:days.map((date,i)=>({date,count:[10,38,72][i],version:'v1'})),
 localDayBuckets:new Map(days.map((day,i)=>[day,rows(day,[5,11,9][i])])),
 pendingDays:new Map(),archiveCache:new Map(),failedDays:new Set(),
 loadingArchive:false,
});
vm.runInContext(js.slice(js.indexOf('function shiftDate'),js.indexOf('function weekdayLabel'))+
                js.slice(js.indexOf('function visibleDays'),js.indexOf('function issueLabel')),ctx);
let fail=true;
ctx.fetch=async url=>{
 const day=url.match(/\d{4}-\d\d-\d\d/)[0];
 const count=ctx.archiveIndex.find(e=>e.date===day).count;
 const payload={date:day,count,stories:rows(day,count)};
 return {ok:!fail,json:async()=>payload};
};
await ctx.loadDay(days[0],'v1');
assert(ctx.failedDays.has(days[0]));
assert.equal(ctx.feedRows().length,5);
fail=false;ctx.failedDays.clear();
for(const [i,day] of days.entries()){
 ctx.selectedDate=day;
 ctx.loadVisibleDays();
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(ctx.feedRows().length,[10,38,72][i]);
}
ctx.dateMode='week';
assert.equal(ctx.feedRows().length,120);
ctx.archiveCache.get(days[0]).stories.push(rows(days[1],1)[0]);
assert.equal(ctx.feedRows().length,120);
ctx.dateMode='rolling';
vm.runInContext("Date.now=()=>Date.parse('2026-12-21T09:30:00+08:00')",ctx);
assert.equal(ctx.feedRows().length,38);
assert.equal(ctx.visibleDays().length,2);
console.log('Archive day loads, retry, rolling window and weekly dedup passed.');

ctx.d.archive_months={'2026-12':'2026-12.fixture.json'};
ctx.location={hostname:'example.org'};
ctx.archiveIndex.forEach(e=>{e.readable=e.count});
ctx.archiveCache.clear();
vm.runInContext(js.slice(js.indexOf('const monthLoads='),js.indexOf('async function searchArchive')),ctx);
let requests=0;
ctx.fetch=async url=>{
 requests++;
 assert.equal(url,'months/2026-12.fixture.json');
 return {ok:true,json:async()=>ctx.archiveIndex.flatMap(e=>rows(e.date,e.readable))}
};
ctx.dateMode='week';
await Promise.all(days.map(day=>ctx.loadDay(day,'v1')));
assert.equal(ctx.feedRows().length,120);
assert.equal(requests,1);
console.log('Daily views share a single release-specific month file.');
