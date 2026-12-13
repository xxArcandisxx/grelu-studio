// Unit execution with small DOM doubles. This does not launch a browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/genomic-fields.js', 'utf8');
function fixture(mode, typeValue, editorId = 'fasta') {
  const events = new Map();
  const element = props => Object.assign({hidden:false, dataset:{}, value:'', textContent:'', required:false,
    addEventListener(name, fn) { const key = [this, name]; let callbacks = events.get(this); if (!callbacks) events.set(this, callbacks = {}); (callbacks[name] ||= []).push(fn); },
    fire(name) { for (const fn of events.get(this)?.[name] || []) fn(); },
    getAttribute(name) { return this[name] ?? null; }, removeAttribute(name) { delete this[name]; },
    hasAttribute(name) { return name === 'data-download-example' && this.download; }
  }, props);
  const type = element({value:typeValue});
  const editor = element({id:editorId, placeholder:'Original sequence placeholder'});
  const file = element({files:[], value:''});
  const load = element({textContent:'Load example'});
  const download = element({textContent:'Download example', download:true});
  const label = element({textContent:'Original label'});
  const analysis = element({value:'manual'});
  const nodes = Object.fromEntries(['genomic-input-help','genomic-format-help','genomic-example-help','csv-input-help','window-length','combination-banner'].map(id => [id,element({})]));
  const form = element({querySelector(query) {
    if (query.startsWith('[name=')) return type;
    if (query.startsWith('#fasta')) return editor;
    if (query.startsWith('#file')) return file;
    if (query === '#analysis-mode') return analysis;
    if (query.startsWith('label')) return label;
    throw Error('Unexpected selector: ' + query);
  }, querySelectorAll() { return [load,download]; }});
  nodes['genomic-requirements'] = element({dataset:{bedHelp:'BED rules for '+mode,vcfHelp:'VCF rules for '+mode}, closest() {return form;}});
  const messages = [];
  vm.runInNewContext(source, {document:{body:{dataset:{workflow:mode}},getElementById(id){return nodes[id] || null;}},window:{greluSetFieldMessages(...args){messages.push(args);}},queueMicrotask:fn=>fn(),Map});
  return {type,editor,file,load,download,label,nodes,form,analysis,messages};
}
const multi = fixture('multi-allelic','vcf');
assert.match(multi.label.textContent,/one locus, multiple alternative alleles/);
assert.match(multi.nodes['combination-banner'].textContent,/same position/);
assert.match(multi.editor.placeholder,/#CHROM/);
assert.equal(multi.nodes['genomic-input-help'].textContent,'VCF rules for multi-allelic');
multi.type.value = 'sequence'; multi.type.fire('change');
assert.equal(multi.nodes['genomic-requirements'].hidden,true);
assert.equal(multi.editor.placeholder,'Paste DNA or up to 12 FASTA records');
assert.equal(multi.load.textContent,'Load example');
assert.match(multi.nodes['combination-banner'].textContent,/individually supplied/);
const batch = fixture('batch-variants','vcf','text');
assert.equal(batch.nodes['csv-input-help'].hidden,true);
assert.equal(batch.load.textContent,'Load CSV example');
assert.match(batch.editor.placeholder,/VCF/);
batch.type.value = 'csv'; batch.type.fire('change');
assert.equal(batch.nodes['csv-input-help'].hidden,false);
assert.equal(batch.editor.placeholder,'variant_id,sequence,pos,ref,alt');
for (const mode of ['design','attribution','mutagenesis']) {
  const bed = fixture(mode,'bed','text');
  assert.match(bed.label.textContent,/one model-length region/);
  assert.match(bed.editor.placeholder,/one BED interval/);
  bed.file.files = [{size:100001}]; bed.file.value='large.bed'; bed.file.fire('change');
  assert.equal(bed.file.value,''); assert.equal(bed.editor.required,true);
  assert.match(bed.messages[0][1][0],/100,000 bytes/);
  bed.type.value = 'sequence'; bed.type.fire('change');
  assert.equal(bed.editor.placeholder,'Paste one full-length sequence or FASTA record');
}
for (const mode of ['qc','motifs','dataset']) {
  const bed = fixture(mode,'bed','text');
  assert.equal(bed.label.textContent,'BED intervals');
  assert.match(bed.editor.placeholder,/BED intervals/);
}
const dataset = fixture('dataset','bed','text');
dataset.type.value='fasta'; dataset.type.fire('change'); assert.equal(dataset.label.textContent,'Dataset');
for (const mode of ['variants','allele-specific','pwm-scan']) {
  const pair = fixture(mode,'vcf',mode === 'variants' ? 'vcf' : 'text');
  assert.equal(pair.label.textContent,'VCF (one record, one ALT allele)');
  assert.equal(pair.nodes['window-length'].disabled,false);
  pair.type.value='sequence'; pair.type.fire('change');
  assert.equal(pair.nodes['window-length'].disabled,true);
}
console.log('PASS: genomic labels, placeholders, limits, mode switches and FASTA/CSV restoration (DOM doubles; no browser)');
async function checkStudioUploads() {
  const elements = new Map();
  const messages = [];
  const get = id => {
    if (!elements.has(id)) elements.set(id,{id,value:id === 'input-type' ? 'vcf' : '',files:[],events:{},
      addEventListener(name,fn){(this.events[name] ||= []).push(fn);},
      dispatchEvent(event){for(const fn of this.events[event.type] || []) fn(event);},
      async fire(name){for(const fn of this.events[name] || []) await fn({target:this});}});
    return elements.get(id);
  };
  const context = {document:{getElementById:get},window:{greluSetFieldMessages(...args){messages.push(args);}},Event:class {constructor(type){this.type=type;}}};
  vm.runInNewContext(fs.readFileSync('static/studio.js','utf8'),context);
  const vcf = '\uFEFF#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nc\t201\t.\tA\tC\t.\t.\t.\n';
  get('vcf-file').files = [{size:vcf.length,async text(){return vcf;}}];
  await get('vcf-file').fire('change');
  assert.equal(get('vcf').value,vcf.slice(1));
  get('vcf-file').files = [{size:100001,async text(){throw Error('oversize file read');}}];
  await get('vcf-file').fire('change');
  assert.match(messages[0][1][0],/100,000 bytes/);
  const fasta = '\uFEFF>ref\nACGT\n';
  get('reference-file').files = [{size:fasta.length,async text(){return fasta;}}];
  await get('reference-file').fire('change');
  assert.equal(get('reference').value,fasta); // Existing FASTA upload text is unchanged.
  console.log('PASS: VCF upload byte limit and BOM handling; FASTA upload text unchanged (no browser)');
}
checkStudioUploads().catch(error => {console.error(error);process.exitCode=1;});
// Execute the existing combination-mode controller with DOM doubles too.
{
  const nodes = new Map();
  const labels = new Map();
  function el(id, props={}) {
    const result = {id,value:'',hidden:false,dataset:{},events:{},
      addEventListener(name,fn){(this.events[name] ||= []).push(fn);},
      dispatchEvent(event){for (const fn of this.events[event.type] || []) fn(event);},
      fire(name){this.dispatchEvent({type:name});},querySelectorAll(){return [];},...props};
    nodes.set(id,result); return result;
  }
  const form=el('form');
  const option=el('vcf-option');
  const type=el('input-type',{value:'vcf',form,querySelector(){return option;}});
  const fasta=el('fasta',{value:'VCF text stays available for correction'});
  const layout={dataset:{},classList:{toggle(){}}};
  const mode=el('analysis-mode',{value:'manual',form,closest(){return layout;}});
  const inputs=[el('mutation-a'),el('mutation-b')];
  const fields=el('mutation-fields',{querySelectorAll(){return inputs;}});
  for(const id of ['reference-choice','file','preview-combinations','analysis-submit','combination-banner','combination-input-help']) el(id);
  vm.runInNewContext(fs.readFileSync('static/analysis.js','utf8'),{
    document:{addEventListener(){},getElementById(id){return nodes.get(id)||null;},querySelector(selector){
      if(selector==='.results h2') return null;
      if(!labels.has(selector)) labels.set(selector,{textContent:''});
      return labels.get(selector);
    }},Event:class {constructor(type){this.type=type;}}});
  assert.equal(option.disabled,false);
  mode.value='builder'; mode.fire('change');
  assert.equal(type.value,'sequence'); assert.equal(option.disabled,true);
  assert.equal(fields.hidden,false); assert.equal(nodes.get('combination-input-help').hidden,false);
  assert.equal(nodes.get('preview-combinations').hidden,false);
  assert.ok(inputs.every(input=>input.required && !input.disabled));
  assert.equal(labels.get('label[for="fasta"]').textContent,'Reference DNA or FASTA');
  assert.equal(fasta.value,'VCF text stays available for correction');
  mode.value='manual'; mode.fire('change');
  assert.equal(option.disabled,false); assert.equal(fields.hidden,true);
  assert.ok(inputs.every(input=>!input.required && input.disabled));
  assert.equal(fasta.placeholder,'Paste DNA or up to 12 FASTA records');
  console.log('PASS: actual combination controller disables VCF and restores manual FASTA mode (DOM doubles; no browser)');
}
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
