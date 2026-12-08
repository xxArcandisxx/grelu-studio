// Execute the actual presentation controller using DOM doubles, not a browser.
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
function fixture(source){
 const node=(p={})=>Object.assign({value:'',dataset:{},events:{},disabled:false,files:[],hidden:false,addEventListener(n,f){(this.events[n]||=[]).push(f);},fire(n){for(const f of this.events[n]||[])f();}},p);
 const form=node(),mode=node({value:'single',form}),single=node({value:'csv'}),prepared=node({value:source||'csv',dataset:{sourceFormat:source}});
 const labelsText=node(),labelsFile=node(),text=node({value:'sequence,label\nAAAA,0'}),file=node();
 const sourceId=node(),sourceToken=node(),train=node({value:'train DNA'}),validation=node({value:'validation DNA'}),test=node({value:'test DNA'});
 const ids={'training-mode':mode,'training-format':single,'prepared-format':prepared,'training-labels':labelsText,'training-labels-file':labelsFile,'text':text,'file':file,'single-training-help':node(),'start-training':node()};
 ids['single-training-inputs']=node();
 ids['prepared-training-inputs']=node({querySelectorAll(){return [prepared,sourceId,sourceToken,train,validation,test];}});
 ids['single-training-editor']=node({querySelectorAll(){return [text,file];}});
 ids['training-labels-inputs']=node({querySelectorAll(){return [labelsText,labelsFile];}});
 const label=node();form.querySelector=()=>label;
 vm.runInNewContext(fs.readFileSync('static/training-inputs.js','utf8'),{document:{getElementById(id){return ids[id]||null;}}});
 return {mode,single,prepared,labelsText,labelsFile,text,file,sourceId,sourceToken,train,validation,test,ids,form};
}
const manual=fixture();assert.equal(manual.text.disabled,false);assert.equal(manual.train.disabled,true);
manual.mode.value='prepared';manual.mode.fire('change');assert.equal(manual.text.disabled,true);assert.equal(manual.train.disabled,false);
manual.prepared.value='fasta';manual.prepared.fire('change');assert.equal(manual.ids['training-labels-inputs'].hidden,false);assert.equal(manual.ids['start-training'].disabled,true);
manual.labelsText.value='id,label\na,1';manual.labelsText.fire('input');assert.equal(manual.ids['start-training'].disabled,false);
manual.mode.value='single';manual.single.value='fasta';manual.mode.fire('change');assert.equal(manual.file.accept,'.fa,.fasta,.fna,.txt');assert.equal(manual.train.disabled,true);
manual.file.files=[{name:'data.fa'}];manual.file.fire('change');assert.equal(manual.text.required,false);
manual.form.fire('grelu-example-loaded');assert.equal(manual.single.value,'csv');assert.equal(manual.mode.value,'single');assert.equal(manual.labelsText.disabled,true);
const source=fixture('fasta');source.mode.value='prepared';source.mode.fire('change');assert.equal(source.prepared.disabled,true);assert.equal(source.sourceId.disabled,false);
source.prepared.value='csv';source.prepared.fire('change');assert.equal(source.prepared.value,'fasta');assert.equal(source.train.value,'train DNA');assert.equal(source.test.value,'test DNA');
console.log('PASS: single/prepared visibility and validation, FASTA labels gate, uploaded file submission, source locking, input retention and example reset (DOM doubles only)');
