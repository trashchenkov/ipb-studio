const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync('index.html','utf8');
const start=html.indexOf('const WORKFLOW_APIS='),end=html.indexOf('async function loadPublished(){',start);
assert(start>=0&&end>start,'Missing public GitHub status code');

function browserStatus(remoteRun,remoteEntries=[]){
 const nodes={};
 function node(id=''){
  return {id,textContent:'',value:'',style:{},children:[],
   replaceChildren(...children){this.children=children;},
   append(...children){this.children.push(...children);},
   add(option){this.children.push(option);}};
 }
 const element=id=>nodes[id]??=node(id);
 const context=vm.createContext({
  $:element,console,localStorage:{getItem:()=>String(remoteRun.id)},
  document:{createElement:()=>node(),createTextNode:text=>({textContent:text})},
  Option:function(text,value){this.text=text;this.value=value;},loadPublished:async()=>{},
  fetch:async url=>({ok:true,json:async()=>{
   if(url.includes('/unified-calculation.yml/'))return {workflow_runs:[remoteRun]};
   if(url.includes('/femm.yml/'))return {workflow_runs:[]};
   if(url.includes('/shell-network-thermal/'))return {schema:'ipb-shell-network-thermal-index-v1',entries:remoteEntries};
   if(url.includes('/networks/'))return {schema:'ipb-network-index-v1',entries:[]};
   if(url.includes('/distributed-thermal/'))return {schema:'ipb-distributed-thermal-index-v1',entries:[]};
   throw Error('Unexpected request '+url);
  }})
 });
 vm.runInContext(html.slice(start,end),context);
 return {nodes,context,show:(runs,entries)=>context.renderTrackedRun(runs,entries),
  status:()=>element('githubRunState').textContent,
  links:()=>element('githubRunLink').children.filter(child=>child.href)};
}
function run(overrides={}){return {id:123,run_number:7,run_attempt:2,workflow:'unified',created_at:'2026-12-09T08:00:00Z',status:'completed',conclusion:'success',...overrides};}
function entry(overrides={}){return {run_id:123,run_attempt:2,id:'run-123/user',case:'user',path:'run-123/user/result.json',archive:'network-thermal',...overrides};}

test('matching attempts identify the current publication and keep all four archive routes',()=>{
 for(const [archive,expected,pdf] of [
  [undefined,'./index.html?run=123#results','./reports/femm/run-123.pdf'],
  ['network','./network-results.html?id=run-123%2Fuser','./reports/network/run-123/user.pdf'],
  ['thermal','./distributed-thermal.html?id=run-123%2Fuser','./reports/thermal/run-123/user.pdf'],
  ['network-thermal','./shell-network-thermal.html?id=run-123%2Fuser','./studies/shell-network-thermal/run-123/user/report.pdf']]){
  const r=run(),b=browserStatus(r);b.show([r],[entry({archive})]);
  assert.match(b.status(),/попытка 2: успешно завершён; результат этой попытки найден/);
  assert.equal(b.links().find(a=>a.textContent==='Открыть расчёт').href,expected);
  assert.equal(b.links().find(a=>a.textContent==='PDF').href,pdf);
  assert.match(b.nodes.githubRunSelect.children[1].text,/попытка 2/);
 }
});

test('public API refresh retains the new attempt and does not call the old archive its publication',async()=>{
 const r=run(),saved=entry({run_attempt:1}),b=browserStatus(r,[saved]);
 await b.context.checkRunAndResults();
 assert.match(b.status(),/В архиве есть результат попытки 1; публикация текущей попытки 2 не подтверждена/);
 assert.match(b.nodes.githubRunSelect.children[1].text,/попытка 2/);
 assert(!b.links().some(a=>a.textContent==='Открыть расчёт'||a.textContent==='PDF'));
 assert(b.links().some(a=>a.textContent==='PDF архива (попытка 1)'));
 assert(b.links().some(a=>a.textContent==='Восстановить архивное задание'));
 saved.run_attempt=2;
 await b.context.checkRunAndResults();
 assert.match(b.status(),/результат этой попытки найден/);
 assert(b.links().some(a=>a.textContent==='PDF'));
});

test('historical archives without a valid attempt stay explicitly unknown, including on attempt one',()=>{
 for(const attempt of [1,2])for(const archived of [undefined,null,0,'2',true]){
  const r=run({run_attempt:attempt}),b=browserStatus(r);
  b.show([r],[entry({run_attempt:archived})]);
  assert.match(b.status(),/неизвестным номером попытки; публикация текущей попытки не подтверждена/);
  assert(!b.status().includes('результат этой попытки найден'));
  assert(b.links().some(a=>a.textContent==='PDF архива (попытка неизвестна)'));
 }
});

test('unknown API attempt cannot confirm even a numbered archive',()=>{
 const r=run({run_attempt:undefined}),b=browserStatus(r);b.show([r],[entry()]);
 assert.match(b.status(),/номер текущей попытки GitHub не получен; соответствие не подтверждено/);
 assert(!b.links().some(a=>a.textContent==='PDF'));
});

test('network duplicate sources retain their own run and attempt for status links',()=>{
 const r=run(),b=browserStatus(r);
 b.show([r],[entry({archive:'network',duplicate_of:'run-100/original'})]);
 assert.match(b.status(),/результат этой попытки найден/);
 assert.equal(b.links().find(a=>a.textContent==='Открыть расчёт').href,'./network-results.html?id=run-123%2Fuser');
 assert(!b.links().some(a=>a.href.includes('run-100')));
});

test('pending or failed attempts do not inherit a successful archive status',()=>{
 for(const values of [{status:'in_progress',conclusion:null},{status:'completed',conclusion:'failure'}]){
  const r=run(values),b=browserStatus(r);b.show([r],[entry({run_attempt:1})]);
  assert(!b.status().includes('результат этой попытки найден'));
  assert(!b.links().some(a=>a.textContent.startsWith('PDF')));
 }
});

test('a matching source entry takes precedence over another attempt from the same run',()=>{
 const r=run(),b=browserStatus(r);
 b.show([r],[entry({run_attempt:1,id:'run-123/old'}),entry()]);
 assert.match(b.status(),/результат этой попытки найден/);
 assert.equal(b.links().find(a=>a.textContent==='Открыть расчёт').href,'./shell-network-thermal.html?id=run-123%2Fuser');
});

test('API archive refresh accepts distinct attempt paths and links the current attempt',async()=>{
 const r=run(),older=entry({run_attempt:1,workflow_run_attempt:1,id:'run-123/attempt-1/user',path:'run-123/attempt-1/user/result.json'}),
  current=entry({workflow_run_attempt:2,id:'run-123/attempt-2/user',path:'run-123/attempt-2/user/result.json'}),b=browserStatus(r,[older,current]);
 await b.context.checkRunAndResults();
 assert.match(b.status(),/результат этой попытки найден/);
 assert.equal(b.links().find(a=>a.textContent==='Открыть расчёт').href,'./shell-network-thermal.html?id=run-123%2Fattempt-2%2Fuser');
 assert.equal(b.links().find(a=>a.textContent==='PDF').href,'./studies/shell-network-thermal/run-123/attempt-2/user/report.pdf');
 current.workflow_run_attempt=1;
 await b.context.checkRunAndResults();
 assert.match(b.status(),/результат попытки 1; публикация текущей попытки 2 не подтверждена/);
});

test('distributed attempt publication survives API refresh with exact archive and PDF links',async()=>{
 const r=run(),older=entry({archive:'thermal',run_attempt:1,workflow_run_attempt:1,id:'run-123/attempt-1/user',path:'run-123/attempt-1/user/result.json'}),
  current=entry({archive:'thermal',workflow_run_attempt:2,id:'run-123/attempt-2/user',path:'run-123/attempt-2/user/result.json'}),b=browserStatus(r);
 const otherArchives=b.context.fetch;
 b.context.fetch=async url=>url.includes('/distributed-thermal/')?
  {ok:true,json:async()=>({schema:'ipb-distributed-thermal-index-v1',entries:[older,current]})}:otherArchives(url);
 await b.context.checkRunAndResults();
 assert.match(b.status(),/попытка 2: успешно завершён; результат этой попытки найден/);
 assert.equal(b.links().find(a=>a.textContent==='Открыть расчёт').href,'./distributed-thermal.html?id=run-123%2Fattempt-2%2Fuser');
 assert.equal(b.links().find(a=>a.textContent==='PDF').href,'./reports/thermal/run-123/attempt-2/user.pdf');
 current.workflow_run_attempt=1;
 await b.context.checkRunAndResults();
 assert.match(b.status(),/результат попытки 1; публикация текущей попытки 2 не подтверждена/);
 assert(!b.links().some(a=>a.textContent==='Открыть расчёт'||a.textContent==='PDF'));
 assert.equal(b.links().find(a=>a.textContent==='PDF архива (попытка 1)').href,'./reports/thermal/run-123/attempt-1/user.pdf');
});
