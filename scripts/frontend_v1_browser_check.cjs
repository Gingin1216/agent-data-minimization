// Headless local Edge smoke check. No packages, network model calls or Git.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'progent-ui-'));
const out = path.resolve('reports/frontend_v1_browser'); fs.mkdirSync(out, {recursive:true});
const browser = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  ['--headless=new','--disable-gpu','--no-first-run','--remote-debugging-port=9337',
   '--user-data-dir='+profile,'about:blank'], {windowsHide:true, stdio:'ignore'});
let socket;
(async () => {
  let version;
  for(let i=0;i<30;i++) { try {version = await (await fetch('http://127.0.0.1:9337/json/version')).json();break;} catch {await wait(300);} }
  if(!version) throw Error('Edge debugging endpoint unavailable');
  socket = new WebSocket(version.webSocketDebuggerUrl);
  await new Promise((resolve,reject) => {socket.onopen=resolve;socket.onerror=reject;});
  let seq=0; const pending=new Map(); const errors=[];
  socket.onmessage=event=>{const msg=JSON.parse(event.data);if(msg.id){const p=pending.get(msg.id);pending.delete(msg.id);msg.error?p.reject(Error(msg.error.message)):p.resolve(msg.result);}if(msg.method==='Runtime.exceptionThrown')errors.push(msg.params.exceptionDetails.text);};
  function rpc(method,params={},sessionId) {return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})}));});}
  const target=await rpc('Target.createTarget',{url:'about:blank'});
  const {sessionId}=await rpc('Target.attachToTarget',{targetId:target.targetId,flatten:true});
  const call=(method,params)=>rpc(method,params,sessionId);
  const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.text);return r.result.value;};
  await call('Runtime.enable'); await call('Page.enable');
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await call('Page.navigate',{url:'http://127.0.0.1:8770/#trace'});await wait(1600);
  const checked=[];
  async function until(expression) {for(let i=0;i<50;i++){if(await evaluate(expression))return;await wait(150);}throw Error('UI condition timeout: '+expression);}
  for(const task of ['DB-001','FS-002','FS-017']) {
    await evaluate(`document.getElementById('story-select').value=${JSON.stringify(task)};document.getElementById('story-run').click()`);
    await until(`!document.getElementById('story-run').disabled && !!document.querySelector('#story-output .story-layout')`);
    const text=await evaluate("document.getElementById('story-output').textContent");
    if(!text.includes(task)||!text.includes('VIOLATED'))throw Error('Missing task or refusal');
    await evaluate("document.querySelectorAll('.story-layout button')[1].click()");
    checked.push(task+' story and refusal selection');
  }
  await call('Page.captureScreenshot',{format:'png'}).then(r=>fs.writeFileSync(path.join(out,'task.png'),Buffer.from(r.data,'base64')));
  await evaluate("location.hash='results';document.getElementById('ablation-load').click()");
  await until("document.querySelector('#ablation-output .source-badge') !== null");
  const text=await evaluate("document.getElementById('ablation-output').textContent");
  if(!text.includes('N/A')||!text.includes('离线固定响应'))throw Error('Missing source/N/A label');
  await evaluate("document.querySelector('#ablation-output .scope-grid button').click()");
  await until("!document.getElementById('policy').hidden");
  if(!(await evaluate("document.getElementById('policy-output').textContent")).includes('策略生命周期'))throw Error('Missing policy trace');
  checked.push('ablation source label, paired selection and policy navigation');
  await call('Page.captureScreenshot',{format:'png'}).then(r=>fs.writeFileSync(path.join(out,'policy.png'),Buffer.from(r.data,'base64')));
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await evaluate("location.hash='trace'");await wait(350);
  const overflow=await evaluate('document.documentElement.scrollWidth > innerWidth + 2');
  if(overflow)throw Error('Mobile horizontal overflow');
  checked.push('390px responsive layout');
  if(errors.length)throw Error(errors.join(';'));
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({checked,runtimeErrors:errors},null,2));
  console.log(JSON.stringify({checked,runtimeErrors:errors}));
  await rpc('Browser.close');
})().catch(error=>{console.error(error.message);process.exitCode=1;}).finally(()=>{if(socket)socket.close();browser.kill();});
