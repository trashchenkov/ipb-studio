/* Local cloud launch receipt. It is a tracking hint, not server-side proof. */
(function(root,factory){
 const api=factory(root.IPBStudyArchive||(typeof require==='function'?require('./study_archive_ui.js'):null));if(typeof module==='object'&&module.exports)module.exports=api;root.IPBCloudLaunch=api;
})(globalThis,function(Archive){
'use strict';
const REPO='trashchenkov/ipb-studio',WORKFLOW='unified-calculation.yml';
const URL='https://github.com/'+REPO+'/actions/runs/';
const KINDS=['femm_harmonic','femm_harmonic_fault','femm_lumped_thermal','femm_distributed_thermal','femm_shell_network','femm_return_network','femm_shell_network_thermal','femm_return_network_thermal'];
function parseReceipt(r){
 const keys=['schema','repository','workflow','ref','api_version','run_id','run_url','kind','publish_result','request_sha256','request_bytes','submitted_at','status'];
 if(!r||typeof r!=='object'||Array.isArray(r)||Object.keys(r).sort().join('|')!==keys.sort().join('|')||
    r.schema!=='ipb-cloud-dispatch-receipt-v1'||r.repository!==REPO||r.workflow!==WORKFLOW||r.ref!=='main'||
    r.api_version!=='2026-03-10'||r.status!=='dispatch_accepted'||
    !Number.isSafeInteger(r.run_id)||r.run_id<=0||r.run_url!==URL+r.run_id||!KINDS.includes(r.kind)||
    typeof r.publish_result!=='boolean'||typeof r.request_sha256!=='string'||!/^[a-f0-9]{64}$/.test(r.request_sha256)||
    !Number.isSafeInteger(r.request_bytes)||r.request_bytes<=0||r.request_bytes>60000||
    typeof r.submitted_at!=='string')
  throw Error('Некорректная квитанция запуска. Неподтверждённый или чужой запуск не принят.');
 Archive.sourceTime(r.submitted_at);
 return {...r};
}
const TRACKED_KEY='ipb_studio_tracked_run',RECEIPT_KEY='ipb_studio_local_launch_receipt_v1';
function loadTracking(storage){
 let run=null,receipt=null;
 try{
  const raw=storage.getItem(TRACKED_KEY);
  const n=Number(raw);
  if(raw!==null&&/^[1-9]\d*$/.test(raw)&&Number.isSafeInteger(n)&&n>0)run=n;
  const saved=storage.getItem(RECEIPT_KEY);
  if(saved!==null){
   try{const r=parseReceipt(JSON.parse(saved));if(r.run_id!==run)throw Error('Different tracked run');receipt=r;}
   catch(e){storage.removeItem(RECEIPT_KEY);}
  }
 }catch(e){}
 return {run,receipt};
}
function saveTracking(storage,run,receipt=null){
 if(run!==null&&(!Number.isSafeInteger(run)||run<=0))throw Error('Неверный номер отслеживаемого запуска');
 if(receipt!==null){receipt=parseReceipt(receipt);if(receipt.run_id!==run)throw Error('Квитанция другого запуска');}
 try{
  // Remove stale receipt first; interruption leaves at most a run number.
  storage.removeItem(RECEIPT_KEY);
  if(run===null)storage.removeItem(TRACKED_KEY);
  else storage.setItem(TRACKED_KEY,String(run));
  if(receipt!==null)storage.setItem(RECEIPT_KEY,JSON.stringify(receipt));
  return true;
 }catch(e){return false;}
}
function exactRun(r,id){
 if(!r||r.id!==id||r.path!=='.github/workflows/'+WORKFLOW||r.event!=='workflow_dispatch'||
    r.head_branch!=='main'||r.head_repository?.full_name!==REPO||!Number.isSafeInteger(r.run_attempt)||r.run_attempt<=0)
  throw Error('GitHub не подтвердил тип и идентификатор запуска');
 Archive.sourceTime(r.created_at);
 return {id:r.id,run_number:r.run_number,run_attempt:r.run_attempt,status:r.status,conclusion:r.conclusion,
         created_at:r.created_at,workflow:'unified'};
}
function requestText(obj){
 const s=JSON.stringify(obj,null,2);
 if(typeof s!=='string'||new TextEncoder().encode(s).length>60000)throw Error('Размер задания превышает 60 000 байт.');
 return s;
}
return {parseReceipt,exactRun,requestText,loadTracking,saveTracking,TRACKED_KEY,RECEIPT_KEY,REPO,WORKFLOW,KINDS};
});
