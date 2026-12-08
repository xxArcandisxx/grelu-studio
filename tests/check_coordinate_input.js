// Execute the production controller using DOM doubles; this is not a browser test.
const assert=require('node:assert/strict'), vm=require('node:vm'),fs=require('node:fs');
function fixture(mode,format='sequence') {
 const nodes=new Map();
 const make=(id,props={})=>{const e={id,value:'',hidden:false,dataset:{},events:{},accept:'.fa,.fasta,.fna,.txt',
  addEventListener(n,fn){(this.events[n] ||= []).push(fn);},async fire(n,event={}){for(const fn of this.events[n]||[])await fn(event);},
  dispatchEvent(event){this.fire(event.type);},setCustomValidity(text){this.validity=text;},getAttribute(n){return this[n]??null;},removeAttribute(n){delete this[n];},...props};nodes.set(id,e);return e;};
 const bed=make('bed-option'),vcf=make('vcf-option');
 const type=make('input-type',{value:format,querySelector(q){return q.includes('vcf')?vcf:bed;}});
 const analysis=make('analysis-mode',{value:mode==='pwm-scan'?'standard':'manual'});
 const editor=make('text',{value:'original input',placeholder:'Original placeholder'}),file=make('file',{files:[]});
 const label={textContent:'Original label'},uploadLabel={textContent:'Upload FASTA'},note={hidden:false};
 const form=make('form',{querySelector(q){return q.startsWith('[name=')?type:q.includes('label[for="text"')?label:uploadLabel;}});
 const controls=make('controls',{dataset:{editor:'text',upload:'file'},closest(){return form;},querySelectorAll(){return [note];}});
 for(const id of ['reference-choice','vcf-fields','sequence-fields','reference','alternate','reference-file','alternate-file','alternate-text','variant-inputs','vcf-window','window-length'])make(id);
 const messages=[];
 vm.runInNewContext(fs.readFileSync('static/coordinate-input.js','utf8'),{document:{querySelector(){return controls;},getElementById(id){return nodes.get(id)||null;},body:{dataset:{workflow:mode}}},
  window:{greluClearFieldMessages(){},greluSetFieldMessages(...args){messages.push(args);}},Event:class {constructor(type){this.type=type;}}});
 return{nodes,type,bed,vcf,analysis,editor,file,label,form,messages,note};
}
(async()=>{
 for(const mode of ['qc','motifs','dataset','design','attribution','mutagenesis']){
  const f=fixture(mode);f.type.value='bed';await f.type.fire('change');assert.equal(f.nodes.get('reference-choice').hidden,false);assert.equal(f.editor.validity,'');assert.equal(f.file.accept,'.bed,.txt');
  f.file.files=[{size:10,name:'a.bed',async text(){return '\uFEFFc\t0\t200';}}];await f.file.fire('change',{stopImmediatePropagation(){}});assert.equal(f.editor.value,'c\t0\t200');
  f.file.files=[{size:100001}];await f.file.fire('change',{stopImmediatePropagation(){}});assert.match(f.messages.at(-1)[1][0],/100,000/);
  f.type.value=mode==='dataset'?'fasta':'sequence';await f.type.fire('change');assert.equal(f.nodes.get('reference-choice').hidden,true);assert.equal(f.editor.value,'c\t0\t200');assert.equal(f.file.accept,'.fa,.fasta,.fna,.txt');
 }
 for(const mode of ['allele-specific','prioritize','multi-allelic','variants']){
  const f=fixture(mode);f.type.value='vcf';await f.type.fire('change');assert.equal(f.file.accept,'.vcf,.txt');assert.equal(f.nodes.get('reference-choice').hidden,false);
  f.file.files=[{size:20,name:'a.vcf',async text(){return '\uFEFF#CHROM\tPOS';}}];await f.file.fire('change',{stopImmediatePropagation(){}});assert.equal(f.editor.value,'#CHROM\tPOS');
  if(mode==='variants'){assert.equal(f.nodes.get('reference').disabled,true);assert.equal(f.editor.required,true);}
  if(mode==='multi-allelic'){f.analysis.value='builder';await f.analysis.fire('change');assert.equal(f.vcf.disabled,true);assert.equal(f.type.value,'sequence');}
 }
 const p=fixture('pwm-scan');p.analysis.value='variant';await p.analysis.fire('change');p.type.value='vcf';await p.type.fire('change');assert.equal(p.nodes.get('alternate-text').disabled,true);assert.equal(p.nodes.get('window-length').disabled,false);
 p.analysis.value='standard';await p.analysis.fire('change');assert.equal(p.type.value,'sequence');assert.equal(p.nodes.get('window-length').disabled,true);assert.equal(p.label.textContent,'DNA or FASTA records');
 console.log('PASS: all coordinate format controllers, upload guards, original input preservation, builder and PWM controls (DOM doubles)');
})().catch(error=>{console.error(error);process.exitCode=1;});

{
  // Real model-input validation script: genomic text must never be parsed as FASTA.
  const callbacks=new Map();
  const on=(obj,name,fn)=>{let e=callbacks.get(obj);if(!e)callbacks.set(obj,e={});(e[name] ||= []).push(fn);};
  const area={value:'#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nc\t201\t.\tA\tC,G,T\t.\t.\t.',dataset:{},id:'fasta',custom:'stale DNA error',
    setCustomValidity(message){this.custom=message;},addEventListener(name,fn){on(this,name,fn);}};
  const type={value:'vcf',addEventListener(name,fn){on(this,name,fn);}};
  const model={value:'demo',selectedOptions:[{dataset:{length:'200',label:'Compact CNN'}}],addEventListener(name,fn){on(this,name,fn);}};
  const help={};
  const form={id:'compare',querySelector(selector){return selector==='[name="input_type"]'?type:null;},querySelectorAll(selector){return selector==='textarea'?[area]:[];}};
  vm.runInNewContext(fs.readFileSync('static/model-inputs.js','utf8'),{document:{body:{dataset:{workflow:'variants'}},getElementById(id){return {'compare':form,'model':model,'model-help':help}[id]||null;}},window:{greluClearFieldMessages(){},greluSetFieldMessages(){}}});
  assert.equal(area.custom,''); assert.match(help.textContent,/requires 200 bases/);
  assert.doesNotMatch(help.textContent,/N-padded/);
  type.value='bed'; for(const fn of callbacks.get(type).change)fn(); assert.equal(area.custom,'');
  type.value='sequence'; area.value='ACGT'.repeat(50); for(const fn of callbacks.get(type).change)fn(); assert.equal(area.custom,'');
  area.value='ACGX'; for(const fn of callbacks.get(area).input)fn(); assert.match(area.custom,/DNA must contain/);
  type.value='vcf'; for(const fn of callbacks.get(type).change)fn(); assert.equal(area.custom,'');
  console.log('PASS: actual model-input validator permits genomic records, clears stale validity, preserves FASTA validation and shows exact VCF model length (DOM doubles; no browser)');
}
