import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import {createHash,webcrypto} from 'node:crypto'
import assert from 'node:assert/strict'
const t=readFileSync(new URL('player.html',import.meta.url),'utf8')
const script=t.slice(t.indexOf('const speechPrimary='),t.indexOf('function releaseBuffer'))
const payload=new TextEncoder().encode('spoken fixture').buffer
const hash=createHash('sha256').update(new Uint8Array(payload)).digest('hex')
let requests=[], broken=false
const vars={crypto:webcrypto, URL, Date, performance, AbortSignal, location:{origin:'https://marroccofella.github.io'},
fetch:async url=>{
 if(url.includes('delivery.json'))return {ok:true,json:async()=>({audio:{first:hash}})}
 requests.push(url)
 return {ok:true,arrayBuffer:async()=>broken||requests.length===1?new ArrayBuffer(3):payload}
}}
const api=runInNewContext(script+';preferRelay=true;({speechFile})',vars)
assert.equal(await api.speechFile('first'),payload)
assert.ok(requests[0].includes('chatgpt.site') && requests[1].includes('github.io'))
broken=true
assert.equal(await api.speechFile('first'),null)
assert.equal(await api.speechFile('other'),null)
console.log('PASS speech checksum rejection, alternate edge and WAV fallback signal')
const stalled=runInNewContext(script+';({speechFile})',{...vars,fetch:()=>new Promise(()=>{})})
const timer=setTimeout(()=>{},3000)
try { assert.equal(await stalled.speechFile('first'),null) } finally { clearTimeout(timer) }
console.log('PASS bounded stalled index fallback')
