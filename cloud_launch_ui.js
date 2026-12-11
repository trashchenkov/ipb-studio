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
function exactRun(r,id){
 if(!r||r.id!==id||r.path!=='.github/workflows/'+WORKFLOW||r.event!=='workflow_dispatch'||
    r.head_branch!=='main'||r.head_repository?.full_name!==REPO)
  throw Error('GitHub не подтвердил тип и идентификатор запуска');
 return {id:r.id,run_number:r.run_number,run_attempt:r.run_attempt,status:r.status,conclusion:r.conclusion,
         created_at:r.created_at,workflow:'unified'};
}
function requestText(obj){
 const s=JSON.stringify(obj,null,2);
 if(typeof s!=='string'||new TextEncoder().encode(s).length>60000)throw Error('Размер задания превышает 60 000 байт.');
 return s;
}
return {parseReceipt,exactRun,requestText,REPO,WORKFLOW,KINDS};
});
