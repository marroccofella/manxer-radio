import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const html=readFileSync(new URL('player.html',import.meta.url),'utf8');
const source=html.split('/* listener-profile:start */')[1].split('/* listener-profile:end */')[0];
const now=Date.UTC(2026,11,26,11),min=60000;
const {select,keys}=runInNewContext(source+';({select:selectListenerProgramme,keys:listeningKeys})',{URL});
const plan=(lineup,library=[],history=[],at=now,jukebox=[])=>Array.from(select({lineup,library,jukebox},{area:'',history},at,()=>true,()=>true),t=>t.id);
// test_keyless: idents, clock and orphaned records never refill an exhausted library.
assert.deepEqual(plan([{kind:'ident',id:'i'},{kind:'clock',id:'time'},{kind:'music',id:'song',source:'https://example.test/song'}]),[]);
const old={id:'first',briefingHash:'yesterday',copyDigest:'original',source:'https://example.test/a'};
const archive={...old,id:'dated',title:'Archive',archiveDate:'2026-12-24',originalCopyDigest:'original',briefingHash:'today',copyDigest:'new'};
assert.deepEqual(plan([],[archive],[[keys(old)[0],now-min,1]]),[]);
const report={id:'live',kind:'headlines',storyUrls:['https://example.test/one']};
assert.deepEqual(plan([report],[{...report,onDemand:true}],[[keys(report)[0],now-min,1]]),[]);
const mixed={...report,id:'reordered',storyUrls:['https://example.test/two','https://example.test/one?utm_medium=email']};
assert.deepEqual(plan([report,mixed],[archive]),['live']);
assert.deepEqual(plan([mixed],[archive],[[keys(report)[0],now-min,1]]),['dated']);
const notice={id:'weather',announcement:{key:'weather',startsAt:now/1000-1,endsAt:now/1000+7200,gapMinutes:30,maxPlays:3},
 shortRepeats:true,announcementRecap:{id:'recap',duration:12}};
for(const [count,minutes,expect] of [[0,0,['weather']],[1,29,[]],[1,30,['recap']],[2,30,['recap']],[3,40,[]],[1,120,[]]]){
 const history=count?[[keys(notice)[0],now,count]]:[];
 assert.deepEqual(plan([notice],[],history,now+minutes*min),expect);
}
assert.deepEqual(plan([{...notice,announcementRecap:null}],[],[[keys(notice)[0],now,1]],now+30*min),[]);
const group=[1,2,3].map(n=>({...archive,id:String(n),originalCopyDigest:'archive'+n,title:'Story '+n}));
assert.deepEqual(plan([],group,[],now,[{kind:'music',id:'record',following:'Story 3'}]),['1','2','3','record']);
assert.deepEqual(plan([],group,[],now,[{kind:'music',id:'record',following:'Unrelated'}]),['1','2','3']);
const code=html.slice(html.indexOf('async function listenerStatus()'),html.indexOf('const editionKey ='));
const env={performance:{now:()=>420},needsNewWindow:()=>false,cursor:{position:.3,pinned:true,started:0,edition:{lineup:[{id:'a',duration:.1},{id:'b',duration:.2},{id:'c',duration:5}]}}};
const {data}=await runInNewContext(code+';listenerStatus()',env);
assert.equal(data.current.id,'c');assert.equal(data.offset,0);
console.log('Story rotation, time windows, short recaps, archive joins and precise handoffs passed');

// Exercise the real edition rollover for guests and signed-in listeners, including a direction in progress.
const cycle=html.slice(html.indexOf('async function nextCycle(token)'),html.indexOf('function direct('));
const directStart=html.slice(html.indexOf('function direct('),html.indexOf('timeline.oninput'));
for(const account of [null,{area:'north',history:[[keys(report)[0],now,1]]}]){
 const fixture={state:'on-air',lineup:[report],library:[archive]};
 const state={URL,Date:{now:()=>now},status:fixture,session:4,listening:true,lastFullEdition:fixture,activeListener:account,
   readStatus:async()=>({data:fixture}),needsNewWindow:()=>false,dueClock:()=>null,steering:()=>true,wantedType:()=>true,
   listenerPreferenceVersion:2,guestNoticeHistory:new Map(),direct:()=>{}};
 await runInNewContext(source+cycle+';(async()=>{await nextCycle(4)})()',state);
 assert.equal(state.status.lineup[0].id,account?'dated':'live');
 assert.equal(!!state.status.personal,!!account);
}
let calls=0;
runInNewContext(directStart+';direct(5,true)',{status:{lineup:[report]},session:5,listening:true,
  startOf:()=>5,detour:()=>[],nextCycle:n=>{calls+=1;assert.equal(n,5)}});
assert.equal(calls,1);
