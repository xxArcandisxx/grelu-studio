// Execute the production handler with File/DataTransfer DOM doubles, no browser.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/my-genomes.js','utf8');
function fixture({existing=false,unsupported=false,fail=false,stale=false}={}){
 const el=(props={})=>({events:{},hidden:false,value:'',addEventListener(n,fn){(this.events[n] ||= []).push(fn);},
  dispatchEvent(event){for(const fn of this.events[event.type] || [])fn(event);},async fire(n){for(const fn of this.events[n]||[])await fn();},...props});
 const form=el({submit(){throw Error('Example must never submit');},requestSubmit(){throw Error('Example must never submit');}});
 const destination=el({dataset:{analysisUrl:'/mutagenesis?genome=custom-example&region=chrDemoSmall%090%09200'}});
 let navigated;
 const button=el({form,dataset:{loadGenomeExample:'/my-genomes/example'}}),name=el({value:'Prior name'}),input=el({files:[]}),status=el(),open=el(),download=el();
 const nodes={'genome-name':name,'genome-file':input,'genome-example-status':status,'genome-example-open':open,'genome-example-download':download};
 let changes=0;input.addEventListener('change',()=>changes++);
 class File{constructor(parts,name,options){this.name=name;this.type=options.type;this.text=parts.join('');this.size=Buffer.byteLength(this.text);}}
 class DataTransfer{constructor(){this.files=[];this.items={add:file=>this.files.push(file)};}}
 const context={window:{location:{assign(url){navigated=url;}}},document:{querySelectorAll(){return [destination];},getElementById(id){return nodes[id]||null;},querySelector(){return button;}},File,DataTransfer:unsupported?undefined:DataTransfer,Event:class{constructor(type){this.type=type;}},
  fetch:async url=>{
   if(fail)return {ok:false};
   if(url==='/my-genomes/example')return {ok:true,json:async()=>({name:'Demo_Genome_01',filename:'grelu_custom_genome_browser_test.fa',url:'/static/example.fa',existing_url:existing?'/my-genomes/custom-existing':null})};
   if(stale)form.dispatchEvent({type:'input'});
   return {ok:true,text:async()=>'>chrDemoSmall\nACGT\n'};
  }};
 vm.runInNewContext(source,context);
 return {button,destination,get navigated(){return navigated;},name,input,status,open,download,get changes(){return changes;}};
}
(async()=>{
 const normal=fixture();await normal.destination.fire('click');assert.equal(normal.navigated,normal.destination.dataset.analysisUrl);await normal.button.fire('click');assert.equal(normal.name.value,'Demo_Genome_01');
 assert.equal(normal.input.files.length,1);assert.equal(normal.input.files[0].name,'grelu_custom_genome_browser_test.fa');assert.match(normal.input.files[0].text,/>chrDemoSmall/);
 assert.equal(normal.changes,1);assert.match(normal.status.textContent,/Select Upload/);assert.equal(normal.button.disabled,false);
 await normal.button.fire('click');assert.equal(normal.input.files.length,1);assert.equal(normal.changes,2);
 const existing=fixture({existing:true});await existing.button.fire('click');assert.match(existing.status.textContent,/already uploaded/);assert.equal(existing.open.hidden,false);assert.equal(existing.open.href,'/my-genomes/custom-existing');assert.equal(existing.input.files.length,1);
 for(const opts of [{unsupported:true},{fail:true}]){const error=fixture(opts);await error.button.fire('click');assert.equal(error.name.value,'Prior name');assert.equal(error.input.files.length,0);assert.equal(error.download.hidden,false);assert.equal(error.button.disabled,false);}
 const stale=fixture({stale:true});await stale.button.fire('click');assert.equal(stale.name.value,'Prior name');assert.equal(stale.input.files.length,0);assert.match(stale.status.textContent,/Inputs changed/);
 console.log('PASS: actual File/DataTransfer handler logic, selected filename, change event, repeated load, duplicate link, unsupported/failing/stale loads, no submission (DOM doubles)');
})().catch(error=>{console.error(error);process.exitCode=1;});
