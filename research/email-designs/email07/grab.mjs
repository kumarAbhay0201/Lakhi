import { writeFileSync, mkdirSync } from "node:fs";
import { pathToFileURL } from "node:url";
const sleep=(ms)=>new Promise(r=>setTimeout(r,ms)); let t;
for(let i=0;i<50&&!t;i++){await sleep(300);try{t=(await(await fetch("http://127.0.0.1:9339/json")).json()).find(x=>x.type==="page")}catch{}}
const ws=new WebSocket(t.webSocketDebuggerUrl);await new Promise(r=>ws.onopen=r);let id=0;const w=new Map();ws.onmessage=e=>{const m=JSON.parse(e.data);w.get(m.id)?.(m.result)};
const send=(method,params={})=>new Promise(r=>{w.set(++id,r);ws.send(JSON.stringify({id,method,params}))});
const js=async x=>(await send("Runtime.evaluate",{expression:x,returnByValue:true,awaitPromise:true})).result.value;
await send("Emulation.setDeviceMetricsOverride",{width:520,height:520,deviceScaleFactor:1.25,mobile:false});
await send("Page.navigate",{url:pathToFileURL("banner.html").href});await sleep(2500);await js("Promise.all([document.fonts.load('16px J'),document.fonts.load('11px J')]).then(()=>1)");
const T=await js("T");mkdirSync("f",{recursive:true});const n=Math.ceil(T*1000/50);
for(let i=0;i<=n;i++){await js(`go(${Math.min(i*0.05,T)})`);writeFileSync(`f/${String(i).padStart(3,"0")}.png`,Buffer.from((await send("Page.captureScreenshot")).data,"base64"))}
console.log("frames",n+1,"ms",T);await send("Browser.close");process.exit(0);
