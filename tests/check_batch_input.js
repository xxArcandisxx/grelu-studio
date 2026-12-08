// Execute the batch controller with DOM doubles; no browser.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const nodes = new Map();
function el(id, props={}) {
  const node = {events:{},hidden:false,value:'',addEventListener(name,fn){(this.events[name] ||= []).push(fn);},
    fire(name,event={}){for(const fn of this.events[name] || []) fn(event);},...props};
  nodes.set(id,node);return node;
}
const label={},fileLabel={};
const form=el('form',{querySelector(s){return s==='label[for="text"]'?label:fileLabel;}});
const type=el('batch-input-type',{value:'csv',form});
const editor=el('text',{value:'existing user data'});
const upload=el('file',{files:[]});
for(const id of ['batch-reference-choice','batch-vcf-help','batch-csv-help'])el(id);
vm.runInNewContext(fs.readFileSync('static/batch-input.js','utf8'),{document:{getElementById(id){return nodes.get(id);}},window:{greluSetFieldMessages(){}}});
assert.equal(upload.accept,'.csv,.txt');
assert.equal(nodes.get('batch-reference-choice').hidden,true);
type.value='vcf';type.fire('change');
assert.equal(upload.accept,'.vcf,.txt');
assert.equal(label.textContent,'Variants (VCF)');
assert.equal(fileLabel.textContent,'Or upload VCF');
assert.equal(nodes.get('batch-reference-choice').hidden,false);
assert.equal(nodes.get('batch-csv-help').hidden,true);
assert.match(editor.placeholder,/#CHROM/);
assert.equal(editor.value,'existing user data');
let blocked=false;
upload.files=[{size:100001}];upload.value='large.vcf';
upload.fire('change',{stopImmediatePropagation(){blocked=true;}});
assert.equal(blocked,true);assert.equal(upload.value,'');
form.fire('grelu-example-loaded');
assert.equal(type.value,'csv');assert.equal(upload.accept,'.csv,.txt');
assert.equal(nodes.get('batch-csv-help').hidden,false);
assert.equal(editor.placeholder,'variant_id,sequence,pos,ref,alt');
assert.equal(editor.value,'existing user data');
console.log('PASS: CSV/VCF mode switching, upload cap and CSV example reset (no browser)');
