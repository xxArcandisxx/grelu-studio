// Execute the production preview/transfer/download controller without a native browser.
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
class Element {
  constructor(props={}) { Object.assign(this,{events:{},children:[],style:{},value:'',hidden:false,textContent:''},props); }
  addEventListener(type,fn) { (this.events[type] ||= []).push(fn); }
  async fire(type) { for (const fn of this.events[type] || []) await fn({preventDefault(){}}); }
  dispatchEvent(event) { for (const fn of this.events[event.type] || []) fn(event); }
  replaceChildren(...nodes) { this.children=nodes; }
  append(...nodes) { this.children.push(...nodes); }
  setAttribute(name,value) { this[name]=value; }
  removeAttribute(name) { delete this[name]; }
  click() { this.clicked=true; }
}
const ids={},node=id=>ids[id] ||= new Element({id});
for (const id of ['genomic-form','input-mode','genomic-status','genomic-results','genomic-downloads','genomic-transfer',
 'genomic-description','genomic-example','reference-genome','genomic-length','genomic-file','genomic-text',
 'to-qc','to-variants','to-batch','variant-choice-label','variant-choice','genomic-bed-destinations','genomic-preview-status',
 'genomic-fasta','genomic-json','genomic-csv']) node(id);
node('input-mode').value='bed';node('reference-genome').value='synthetic';node('genomic-length').value='12';node('genomic-text').value='chrTest\t4\t16';
const reference={id:'synthetic',name:'Synthetic',assembly:'synthetic',source:'fixture'};
const bed={mode:'bed',reference,records:[{id:'bed_1',name:'named',chrom:'chrTest',start:4,end:16,strand:'-',sequence:'ACGTACGTACGT'}],
 analysis_links:{mutagenesis:{label:'Sequence Mutagenesis',url:'/mutagenesis?genome=synthetic&region=chrTest%094%0916'}}};
const vcf={mode:'vcf',reference,records:[{id:'rs1',chrom:'chrTest',pos:8,start:2,end:14,local_position:7,ref:'T',alt:'A',reference:'ACGTACTTACGT',alternate:'ACGTACTAACGT'}],analysis_links:{}};
let payload=bed,fail=false,navigated,section;const requests=[],blobs=[],anchors=[];
class FormData {
 constructor() { this.fields=new Map([['input_mode',node('input-mode').value],['reference',node('reference-genome').value],['text',node('genomic-text').value]]); }
 set(key,value){this.fields.set(key,value);} get(key){return this.fields.get(key);}
}
const context={document:{getElementById:node,createElement(tag){const el=new Element();if(tag==='a')anchors.push(el);return el;},createTextNode(text){return {textContent:text};}},
 window:{genomeWorkspaceShow(value){section=value;}},location:{assign(url){navigated=url;}},
 FormData,Blob,URL:{createObjectURL(blob){blobs.push(blob);return 'blob:test';},revokeObjectURL(){}},setTimeout(){},
 Event:class{constructor(type){this.type=type;}},Option:class{constructor(text,value){this.text=text;this.value=value;}},
 fetch:async(url,options)=>{requests.push({url,body:options.body});return {ok:!fail,json:async()=>fail?{error:'Invalid interval'}:url.endsWith('/transfer')?{url:'/qc?transfer=token'}:payload};}};
vm.runInNewContext(fs.readFileSync('static/genomic_input.js','utf8'),context);
(async()=>{
 await node('genomic-form').fire('submit');assert.equal(requests[0].url,'/genomic-input/preview');assert.equal(section,'preview');
 assert.equal(node('genomic-downloads').hidden,false);assert.equal(node('to-qc').hidden,false);assert.equal(node('to-variants').hidden,true);
 assert.equal(node('genomic-bed-destinations').children.length,1);await node('genomic-bed-destinations').children[0].fire('click');assert.equal(navigated,bed.analysis_links.mutagenesis.url);
 await node('genomic-fasta').fire('click');assert.equal(await blobs.at(-1).text(),'>bed_1\nACGTACGTACGT\n');assert.equal(anchors.at(-1).download,'genomic-sequences.fasta');
 await node('genomic-json').fire('click');assert.deepEqual(JSON.parse(await blobs.at(-1).text()),bed);
 await node('genomic-csv').fire('click');assert.match(await blobs.at(-1).text(),/reference_id/);
 await node('to-qc').fire('click');assert.equal(requests.at(-1).body.get('destination'),'qc');assert.equal(navigated,'/qc?transfer=token');
 payload=vcf;node('input-mode').value='vcf';await node('genomic-form').fire('change');await node('genomic-form').fire('submit');
 assert.equal(node('to-qc').hidden,true);assert.equal(node('to-variants').hidden,false);assert.equal(node('genomic-bed-destinations').children.length,0);
 await node('genomic-fasta').fire('click');assert.match(await blobs.at(-1).text(),/>rs1_reference\nACGTACTTACGT\n>rs1_alternate\nACGTACTAACGT/);
 await node('to-batch').fire('click');assert.equal(requests.at(-1).body.get('destination'),'batch-variants');
 fail=true;await node('genomic-form').fire('submit');assert.equal(node('genomic-status').textContent,'Invalid interval');assert.equal(node('genomic-downloads').hidden,true);
 console.log('PASS: production preview submission, BED/VCF destination visibility, analysis navigation, FASTA/JSON/CSV generation, transfer payloads and failure feedback; DOM doubles only');
})().catch(error=>{console.error(error);process.exitCode=1;});
