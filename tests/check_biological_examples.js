// Execute both production scripts with actual API fixture responses and DOM doubles.
// This is not a browser test. Emit the resulting enabled form fields for Flask tests.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const fixtures=JSON.parse(fs.readFileSync(0,'utf8'));
function node(props={}){
 const result=Object.assign({value:'',type:'text',tagName:'INPUT',dataset:{},events:{},options:[],disabled:false,hidden:false,
  addEventListener(name,fn){(this.events[name]||=[]).push(fn);},
  dispatchEvent(event){const pending=(this.events[event.type]||[]).map(fn=>fn(event));if(event.bubbles&&this.form)this.form.dispatchEvent(event);return Promise.all(pending);},
  fire(type){return this.dispatchEvent({type});},setCustomValidity(value){this.validity=value;},
  replaceChildren(...items){this.options=items;this.value='';},append(item){this.options.push(item);},add(item){this.options.push(item);},
  get selectedOptions(){return this.options.filter(item=>item.value===this.value);}},props);
 return result;
}
(async()=>{
 const form=node(),fields={},ids={},statuses={standard:node(),biological:node()};
 const names={benchmark_mode:'benchmark-mode',prediction_path:'prediction-path',saved_prediction_id:'saved-prediction-id',selected_score:'selected-score',
  source_sha256:'bio-source-sha',bio_text:'bio-text',bio_file:'bio-file',evaluation_type:'evaluation-type'};
 for(const name of new Set([...Object.keys(fixtures.regression.fields),'bio_file','selected_score','text','file','kind'])){
  const id=names[name]||(['text','file','kind'].includes(name)?name:'bio-'+name);
  const check=['independent_confirm','pool_chromosomes','pool_subsets'].includes(name);
  const field=node({name,id,form,value:'stale',type:check?'checkbox':'text',checked:check});
  fields[name]=field;ids[id]=field;
 }
 for(const name of ['benchmark_mode','prediction_path','selected_score','evaluation_type','kind','prediction_semantics','measurement_semantics','score_transform','scale_relation','data_nature','evaluation_split']){
  fields[name].tagName='SELECT';fields[name].options=['regression','binary','combined','saved','sequence_activity','signed_variant_effect','variant_association','identity','absolute','negate','compatible','unverified','synthetic','measured','unknown','biological','standard'].map(value=>node({value}));
 }
 for(const name of ['file','bio_file']){
  let value='stale.csv';fields[name].type='file';fields[name].files=[{name:value}];
  Object.defineProperty(fields[name],'value',{get(){return value;},set(next){value=next;if(!next)this.files=[];}});
 }
 const standardFields=['text','file','kind'].map(name=>fields[name]),bioFields=Object.entries(fields).filter(([name])=>!['text','file','kind','benchmark_mode'].includes(name)).map(([,field])=>field);
 const standard=node(),bio=node(),standardActions=node(),submit=node();
 ids['standard-benchmark-inputs']=standard;ids['biological-inputs']=bio;ids['standard-benchmark-actions']=standardActions;
 for(const id of ['saved-prediction-inputs','biological-source-status','biological-prediction-sources'])ids[id]=node();
 form.querySelector=selector=>fields[/name="([^"]+)"/.exec(selector)?.[1]]||null;
 form.querySelectorAll=()=>[];
 for(const [scope,controls,status] of [[standard,standardFields,statuses.standard],[bio,bioFields,statuses.biological]]){
  scope.querySelector=()=>status;
  scope.querySelectorAll=selector=>selector==='input[type="file"]'?controls.filter(field=>field.type==='file'):selector==='.upload-summary'?[]:controls;
 }
 standardActions.querySelector=()=>submit;
 const buttons=[standard,bio].map(scope=>node({form,dataset:{loadExample:'benchmark'},closest:()=>scope,hasAttribute:()=>false}));
 let pendingSource;
 const requests=[];
 const context={document:{forms:[form],getElementById:id=>ids[id],querySelectorAll:selector=>selector.includes('data-load-example')?buttons:[]},
  Event:function(type,props={}){return {type,...props};},Option:function(text,value){return node({text,value,dataset:{}});},queueMicrotask,
  URLSearchParams,fetch:async url=>{
   requests.push(url);
   if(url.includes('/api/examples/')){
    const query=new URLSearchParams(url.split('?')[1]);
    return {ok:true,json:async()=>query.get('benchmark_mode')==='biological'?fixtures[query.get('evaluation_type')]:fixtures.standard};
   }
   if(url.endsWith('/prediction-sources'))return {ok:true,json:async()=>({sources:[]})};
   return new Promise(resolve=>{pendingSource=()=>resolve({ok:true,json:async()=>({fields:[],source:{title:'STALE',model:{model_id:'STALE'},payload_sha256:'STALE'}})});});
  }};
 fields.benchmark_mode.value='biological';fields.prediction_path.value='saved';fields.saved_prediction_id.value='';fields.evaluation_type.value='regression';
 vm.createContext(context);
 for(const file of ['static/biological-evaluation.js','static/examples.js'])vm.runInContext(fs.readFileSync(file,'utf8'),context);
 fields.saved_prediction_id.value='old-source';const sourceRequest=fields.saved_prediction_id.fire('change');
 fields.text.value='unchanged Standard CSV';fields.kind.value='binary';
 const submissions={};
 for(const kind of ['regression','binary']){
  fields.evaluation_type.value=kind;await buttons[1].fire('click');
  assert.equal(fields.benchmark_mode.value,'biological');assert.equal(fields.prediction_path.value,'combined');
  assert.equal(fields.bio_file.files.length,0);assert.equal(fields.file.files.length,1);
  assert.equal(fields.text.value,'unchanged Standard CSV');assert.equal(fields.kind.value,'binary');
  assert.equal(fields.independent_confirm.checked,false);assert.equal(fields.pool_chromosomes.checked,false);assert.equal(fields.pool_subsets.checked,false);
  for(const name of ['saved_prediction_id','selected_score','source_sha256','checkpoint_sha256','assembly','training_run_id','group_column'])assert.equal(fields[name].value,'');
  assert.equal(fields.bio_text.required,true);assert.equal(fields.model_id.readOnly,false);assert.equal(fields.prediction_column.disabled,false);
  assert.match(statuses.biological.textContent,/Synthetic example — for software demonstration only/);
  submissions[kind]=Object.fromEntries(Object.entries(fields).filter(([,field])=>!field.disabled&&field.type!=='file'&&(field.type!=='checkbox'||field.checked)).map(([name,field])=>[name,field.value]));
 }
 pendingSource();await sourceRequest;assert.equal(fields.model_id.value,'unknown');assert.equal(fields.source_sha256.value,'');
 fields.bio_text.value+='demo_edit,9,0\n';assert.match(fields.bio_text.value,/demo_edit/); // Editable, never auto-submitted.
 fields.benchmark_mode.value='standard';await fields.benchmark_mode.fire('change');
 const biologicalBefore=fields.bio_text.value;await buttons[0].fire('click');
 assert.equal(fields.text.value,fixtures.standard.fields.text);assert.equal(fields.bio_text.value,biologicalBefore);assert.equal(fields.file.files.length,0);
 fields.benchmark_mode.value='biological';fields.prediction_path.value='combined';await form.fire('reset');await Promise.resolve();
 assert.equal(bio.hidden,false);assert.equal(fields.bio_text.disabled,false);assert.equal(fields.text.disabled,true);
 assert.ok(requests.some(url=>url.includes('evaluation_type=binary')));
 console.log(JSON.stringify(submissions));
})().catch(error=>{console.error(error);process.exitCode=1;});
