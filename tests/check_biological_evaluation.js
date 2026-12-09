// Runs the production controller with DOM doubles; no browser or numerical model.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const node=(props={})=>Object.assign({value:'',dataset:{},events:{},children:[],files:[],disabled:false,hidden:false,
 addEventListener(name,fn){this.events[name]=fn;},fire(name){return this.events[name]?.();},
 replaceChildren(...items){this.children=items;},append(item){this.children.push(item);},
 get selectedOptions(){return this.children.filter(item=>item.value===this.value);}},props);
const form=node({querySelector(){return null;}}),ids={};
for(const id of ['benchmark-mode','prediction-path','biological-inputs','standard-benchmark-inputs','standard-benchmark-actions',
 'saved-prediction-id','selected-score','biological-source-status','bio-prediction_task','bio-prediction_semantics','bio-source-sha',
 'bio-model_id','biological-prediction-sources','saved-prediction-inputs','bio-prediction_column','bio-file','bio-text'])ids[id]=node();
const mode=ids['benchmark-mode'],path=ids['prediction-path'],source=ids['saved-prediction-id'],score=ids['selected-score'];
mode.form=form;mode.value='standard';path.value='combined';
const original=node({value:'observed,predicted\n1,2'}),standardButton=node();
ids['standard-benchmark-inputs'].querySelectorAll=()=>[original];
ids['standard-benchmark-actions'].querySelector=()=>standardButton;
const bioFields=['prediction-path','saved-prediction-id','selected-score','bio-source-sha','bio-prediction_column','bio-prediction_task','bio-model_id','bio-file','bio-text'].map(id=>ids[id]);
ids['biological-inputs'].querySelectorAll=()=>bioFields;
const requests=[];
vm.runInNewContext(fs.readFileSync('static/biological-evaluation.js','utf8'),{
 document:{getElementById:id=>ids[id],querySelectorAll:()=>[]},Option:function(text,value){return node({text,value});},
 fetch:async url=>{requests.push(url);return {ok:!url.endsWith('bad'),json:async()=>url.endsWith('prediction-sources')?{sources:[{id:'owned',title:'Fixture',workflow:'predict'}]}:
  url.endsWith('bad')?{error:'Source not available'}:{fields:[{key:'activity:T',task:'T',semantics:'sequence_activity',definition:'Stored pooled score'}],
  source:{payload_sha256:'hash',title:'Fixture',model:{model_id:'fixture model'},aggregation:'Stored scores'}}};}
});
(async()=>{
 assert.equal(ids['biological-inputs'].hidden,true);assert.equal(original.disabled,false);assert.equal(ids['bio-text'].disabled,true);assert.equal(requests.length,0);
 mode.value='biological';mode.fire('change');assert.equal(original.disabled,true);assert.equal(standardButton.disabled,true);
 assert.equal(ids['bio-text'].required,true);assert.equal(source.disabled,true);assert.equal(ids['bio-prediction_column'].disabled,false);
 ids['bio-file'].files=[{name:'measurements.csv'}];ids['bio-file'].fire('change');assert.equal(ids['bio-text'].required,false);
 path.value='saved';path.fire('change');await new Promise(resolve=>setImmediate(resolve));
 assert.equal(source.disabled,false);assert.equal(ids['bio-prediction_column'].disabled,true);assert.equal(ids['bio-model_id'].readOnly,true);
 assert.equal(ids['biological-prediction-sources'].children[0].value,'owned');
 source.value='owned';await source.fire('change');assert.equal(score.value,''); // Explicit task choice required.
 assert.equal(ids['bio-model_id'].value,'fixture model');assert.equal(ids['bio-source-sha'].value,'hash');
 score.value='activity:T';score.fire('change');assert.equal(ids['bio-prediction_task'].value,'T');assert.equal(ids['bio-prediction_semantics'].value,'sequence_activity');
 source.value='bad';await source.fire('change');assert.equal(ids['biological-source-status'].textContent,'Source not available');
 mode.value='standard';mode.fire('change');assert.equal(original.disabled,false);assert.equal(original.value,'observed,predicted\n1,2');assert.equal(ids['bio-text'].disabled,true);
 console.log('PASS: production mode switching, CSV file validation, source discovery, explicit task selection, failure feedback and Standard input retention (DOM doubles only)');
})().catch(error=>{console.error(error);process.exitCode=1;});
