import {readFileSync} from 'node:fs';
import {Script, runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
const html=readFileSync(new URL(process.argv[2] || 'player.html', import.meta.url),'utf8');
for(const part of html.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)) new Script(part[1]);
const slice=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)));
const job={id:'j',title:'job',bulletinHash:'h',jobSheet:{day:'2026-12-25',jobs:[{deadline:'2026-12-27'}]}};
const now=Date.parse('2026-12-25T23:58Z')/1000;
const tracks=[{id:'x',title:'news',kind:'headlines'},job,{id:'j2',bulletinHash:'h',title:'second'},
 {id:'r',briefingHash:'a',title:'report'},{kind:'music',following:'report',id:'s'}].map(t=>({...t,date:'2026-12-25',duration:60}));
const src={updated:now,epoch:now,expires:now+10800,tracks,clock:[{id:'c'}]};
const box={Date:class extends Date{static now(){return box.now*1000}},now,Intl,AbortSignal,performance,activeListener:null,canHearNotice(){return true;},legacyPreference(){return null;},applyDiscussionDurations(){},localStorage:{getItem(){return ''}},fetch:async()=>({ok:true,json:async()=>structuredClone(src)})};
const methods=runInNewContext('let cursor;'+slice('const manxCalendar =','// Keep the actors')+slice('async function listenerStatus()', 'const editionKey =')+';({readStatus,listenerStatus,arm:d=>cursor={edition:d},broadcastWindow})',box);
const get=async()=> (await methods.readStatus()).data;
const ids=d=>Array.from(d.lineup,t=>t.id).join(',');
const fresh=await get();
assert.equal(ids(fresh),'x,j,j2,r,s');
assert.equal(fresh.replay,false);
methods.arm(fresh);
box.now=now+120;
const late=(await methods.listenerStatus()).data;
assert.equal(ids(late),'x');
assert.equal(late.replay,true);
assert.equal(late.clock.length,0);
box.now=now;src.expires=now;
assert.equal(ids(await get()),'x');
src.expires=now+10800;
job.jobSheet.jobs[0].deadline='2026-12-25';
assert.equal(ids(await get()),'x,r,s');
job.jobSheet.jobs[0].deadline='2026-12-27';
tracks.at(-1).following='unrelated';
assert.equal(ids(await get()),'x,j,j2,r');
src.tracks=[job];box.now=now+121;
assert.equal((await get()).state,'off-air');
const summer=Date.parse('2026-06-12T22:59Z')/1000;
assert.equal(methods.broadcastWindow(summer,summer+7200,summer+60).live,false);
console.log('Passed syntax, jobs, expiry, midnight handover, missing cue, off-air and Manx summer time.');

async function check(probe){
const job={id:'j',title:'job',bulletinHash:'h',jobSheet:{day:'2026-12-25',jobs:[{deadline:'2026-12-27'}]}};
const now=Date.parse('2026-12-25T23:58Z')/1000;
const tracks=[{id:'x',title:'news',kind:'headlines'},job,{id:'j2',bulletinHash:'h',title:'second'},
 {id:'r',briefingHash:'a',title:'report'},{kind:'music',following:'report',id:'s'}].map(t=>({...t,date:'2026-12-25',duration:60}));
const src={updated:now,epoch:now,expires:now+10800,tracks,clock:[{id:'c'}]};
const box={Date:class extends Date{static now(){return box.now*1000}},now,Intl,AbortSignal,performance,activeListener:null,canHearNotice(){return true;},legacyPreference(){return null;},applyDiscussionDurations(){},localStorage:{getItem(){return ''}},fetch:async()=>({ok:true,json:async()=>structuredClone(src)})};

let gets=0;
const api=runInNewContext(`let cursor,session=42,listening=true,lastFullEdition,status;
function connect(){status='retry'}
function dueClock(){throw Error('continued with previous edition')}
`+slice('const manxCalendar =','// Keep the actors')+slice('async function listenerStatus()', 'const editionKey =')+slice('async function nextCycle(token)', 'function direct(position')+`;({
 readStatus, listenerStatus, needsNewWindow, broadcastWindow, getCursor:()=>cursor,
 arm(d){cursor={edition:d,started:performance.now(),position:12};status=lastFullEdition=d},
 async cycle(){await nextCycle(42);return status}
})`,box);
const get=async()=> (await api.readStatus()).data;
const ids=d=>Array.from(d.lineup,t=>t.id).join(',');
const fresh=await get();
await probe({src,box,api,get,ids,job,tracks,now,fresh});
}
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  box.now+=130;const old=await get();api.arm(old);box.now+=61;box.fetch=async()=>{throw Error('offline')};let d;try{d=(await api.listenerStatus()).data}catch{}assert.ok(d&&d.offset>=12&&api.getCursor());
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  job.jobSheet.jobs[0].deadline='tomorrow';assert.equal(ids(await get()),'x,r,s');
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  tracks.splice(4,0,{kind:'ad',duration:10});assert.equal(ids(await get()),'x,j,j2,r,s');
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  let times=0;box.Date=class extends Date{static now(){times++;return box.now*1000}};api.needsNewWindow({...fresh,replay:true,now:box.now,validUntil:box.now});assert.equal(times,1);
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  const summer=Date.parse('2026-06-12T23:20Z')/1000;box.now=summer;src.updated=summer;src.epoch=summer;src.expires=summer+7200;src.tracks=[{id:'n',kind:'headlines',duration:10}];assert.equal((await get()).editionDate,'2026-06-13');
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  api.arm(fresh);src.tracks=[];let result;try{result=await api.cycle()}catch{}assert.equal(result,'retry');
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  box.now+=122;let old=await get();api.arm(old);box.now+=61;let d=(await api.listenerStatus()).data;assert.ok(d.offset>=12&&d.offset<14&&api.getCursor());
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  src.clock=[{kind:'ad',id:'ad'},{id:'old',date:'2026-12-24',briefingHash:'a'},{id:'ok'}];assert.deepEqual(Array.from((await get()).clock,t=>t.id),['ok']);
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  src.cues=[tracks[2]];assert.equal((await get()).cues.length,1);tracks[1].date='2026-12-24';assert.equal(ids(await get()),'x,r,s');
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  tracks.at(-1).following='missing';tracks.at(-1).title='bad cue';tracks.push({kind:'music',following:'bad cue',id:'orphan',duration:10});assert.equal(ids(await get()),'x,j,j2,r');
});
await check(async ({src,box,api,get,ids,job,tracks,now,fresh})=>{
  let check;try{check=api.broadcastWindow(1e16,1e17,now)}catch{}assert.equal(check?.live,false);
});
console.log('11 review regressions passed');
