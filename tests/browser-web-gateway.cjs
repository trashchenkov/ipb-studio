const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),{spawn}=require('node:child_process');
(async()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'ipb-gateway-'));
 const root=path.resolve(__dirname,'..');
 const child=spawn('python',['-u','-c',`
import sys
sys.path.insert(0,'femm')
import web_gateway as w, cloud_launch as c
from http.server import ThreadingHTTPServer
def send(pre,payload):
    return c.receipt_from_response(pre,dict(workflow_run_id=123456789,html_url=c.URL+'123456789',run_url='https://api.github.com/repos/'+c.REPO+'/actions/runs/123456789'))
g=w.Gateway(sys.argv[1],'s'*32,'http://127.0.0.1:0',sender=send)
with ThreadingHTTPServer(('127.0.0.1',0),w.handler(g,sys.argv[2])) as h:
    g.origin='http://127.0.0.1:'+str(h.server_port)
    print(g.origin,flush=True)
    h.serve_forever()
`,path.join(dir,'db.sqlite'),root],{cwd:root,stdio:['ignore','pipe','inherit']});
 let browser;
 try{
  const base=await new Promise((resolve,reject)=>{child.stdout.once('data',b=>resolve(b.toString().trim()));child.once('error',reject);child.once('exit',n=>reject(Error('Gateway exited '+n)));});
  browser=await chromium.launch({headless:true});
  const p=await browser.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.route('https://api.github.com/**',r=>r.fulfill({status:403,body:'test: status unavailable'}));
  await p.goto(base+'/index.html#calculate');
  const panel=p.locator('#directLaunchPanel');await panel.waitFor();await panel.locator('summary').click();
  await p.locator('#directLaunchConsent').check();
  await p.locator('#directLaunchSecret').fill('wrong');
  await p.locator('#directLaunchSubmit').click();
  await p.waitForFunction(()=>document.getElementById('directLaunchStatus').textContent.includes('authentication required'));
  await p.locator('#directLaunchSecret').fill('s'.repeat(32));
  await p.locator('#directLaunchSubmit').click();
  await p.waitForFunction(()=>document.getElementById('directLaunchStatus').textContent.includes('#123456789'));
  await p.waitForFunction(()=>!document.getElementById('directLaunchSubmit').disabled);
  const receipt=await p.evaluate(()=>JSON.parse(localStorage.getItem('ipb_studio_local_launch_receipt_v1')));
  assert.equal(receipt.run_id,123456789);assert.equal(receipt.publish_result,false);
  assert.equal(await p.locator('#directLaunchSecret').inputValue(),'');
  await p.locator('#directLaunchSecret').fill('s'.repeat(32));
  await p.locator('#directLaunchSubmit').click();
  await p.waitForFunction(()=>!document.getElementById('directLaunchSubmit').disabled);
  assert.deepEqual(await p.evaluate(()=>JSON.parse(localStorage.getItem('ipb_studio_local_launch_receipt_v1'))),receipt);
  assert.deepEqual(errors,[]);
  console.log('Real loopback HTTP and preflight, Chromium authorization and receipt; GitHub POST stubbed.');
 }finally{await browser?.close();child.kill();await new Promise(r=>child.once('exit',r));fs.rmSync(dir,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exitCode=1;});
