const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {fields,sections,topics}=require('../help_ui.js');
const root=path.resolve(__dirname,'..'),read=f=>fs.readFileSync(path.join(root,f),'utf8');
test('engineering help catalog covers important concepts and has valid guide anchors',()=>{
 const guide=read('help.html');
 for(const [id,[topic,title,body]] of Object.entries({...fields,...sections})){
  assert(topics[topic],id);assert(guide.includes('id="'+topic+'"'),id);
  assert(title.length>4&&body.length>35,id);
 }
 for(const id of ['mCondD','mProfileT','mLength','currentA','runShellMode','meshMM','distGapK','distRelax','networkMode','scDuration','thermalGapH','ntSection'])assert(fields[id],id);
 for(const id of ['singleMapHolder','resultTable','resultFEMMForces','distCompare','ntHistory','networkContactTable'])assert(sections[id],id);
 assert.match(fields.mLength[2],/Только длина 3D/);
 assert.match(fields.distGapK[2],/Излучение в него включать нельзя/);
 assert.match(fields.runShellMode[2],/вихревые токи остаются/);
});
test('main and study pages load one shared help script and Pages ships it',()=>{
 const pages=fs.readdirSync(root).filter(f=>f.endsWith('.html'));
 for(const file of pages)assert.equal((read(file).match(/src="\.\/help_ui\.js"/g)||[]).length,1,file);
 const workflow=read('.github/workflows/pages.yml');
 assert.match(workflow,/cp help\.html _site\/help\.html/);
 assert.match(workflow,/cp help_ui\.js _site\/help_ui\.js/);
 assert.match(workflow,/extra = site \/ 'help\.html'/);
});
