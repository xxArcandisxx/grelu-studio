// Production workspace logic with small DOM doubles. This is not browser verification.
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
class Element {
  constructor(props = {}) { Object.assign(this, {events:{}, dataset:{}, value:'', hidden:false, disabled:false, children:[]}, props); }
  addEventListener(name, fn) { (this.events[name] ||= []).push(fn); }
  dispatchEvent(event) { for (const fn of this.events[event.type] || []) fn(event); }
  fire(type, props = {}) { this.dispatchEvent({type, preventDefault(){}, ...props}); }
  setAttribute(key, value) { this[key] = value; }
  getAttribute(key) { return this[key]; }
  replaceChildren(...children) { this.children = children; if (this.id === 'workspace-contig' && children.length) this.value = children[0].value; }
  querySelectorAll() { return this.children; }
  focus() { this.focused = true; }
}
const ids = {};
const element = (id, props = {}) => ids[id] = new Element({id, ...props});
const tabs = ['genomes','extract','preview'].map(section => {
  element('workspace-'+section);
  return new Element({dataset:{workspaceTab:section}, 'aria-controls':'workspace-'+section});
});
const reference = element('reference-genome', {value:'synthetic'}), mode = element('input-mode', {value:'manual'});
const text = element('genomic-text', {value:'chrTest\t4\t16'}), file = element('genomic-file');
const start = element('workspace-start', {value:'4'}), end = element('workspace-end', {value:'16'});
const contig = element('workspace-contig');
element('workspace-manual', {children:[contig,start,end,element('workspace-strand',{value:'-'})]});
element('workspace-coordinate-text', {children:[text,file]});
element('workspace-contig-status');element('genomic-length');element('workspace-input-help');
const form = element('genomic-form');
const labels = {};
const workspace = new Element({dataset:{initialSection:'genomes'}, querySelectorAll(selector){return selector==='[data-workspace-tab]' ? tabs : [];}});
const context = {document:{querySelector(selector){if (selector==='.genome-workspace') return workspace; return labels[selector] ||= new Element();},getElementById(id){return ids[id];}},
 window:{addEventListener(){}}, history:{replaceState(){}},location:{pathname:'/genome-workspace',search:'',hash:'',href:'http://test/genome-workspace'},
 URL, Event:class{constructor(type){this.type=type;}},Option:class{constructor(text,value){this.text=text;this.value=value;}},
 fetch:async()=>({ok:true,json:async()=>({contigs:[{name:'chrTest',length:100}]})})};
vm.runInNewContext(fs.readFileSync('static/genome-workspace.js','utf8'),context);
(async()=>{
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(ids['workspace-genomes'].hidden,false); assert.equal(ids['workspace-extract'].hidden,true);
 tabs[1].fire('click'); assert.equal(ids['workspace-extract'].hidden,false);
 assert.equal(contig.value,'chrTest');assert.equal(contig.disabled,false);
 mode.value='bed';mode.fire('change');assert.equal(start.disabled,true);assert.equal(file.disabled,false);assert.equal(file.accept,'.bed,.txt');
 text.value='chrTest\t4\t16\tnamed\t0\t-';reference.value='synthetic';
 tabs[2].fire('click');tabs[0].fire('click');tabs[1].fire('click');
 assert.equal(text.value,'chrTest\t4\t16\tnamed\t0\t-');assert.equal(reference.value,'synthetic');assert.equal(start.value,'4');
 mode.value='vcf';mode.fire('change');assert.equal(file.accept,'.vcf,.txt');assert.equal(ids['genomic-length'].required,true);
 mode.value='bed';mode.fire('change');assert.equal(ids['genomic-length'].required,false);assert.equal(ids['genomic-length'].value,'');
 tabs[1].fire('keydown',{key:'ArrowRight'});assert.equal(tabs[2].focused,true);assert.equal(tabs[2]['aria-selected'],'true');
 tabs[2].fire('keydown',{key:'Home'});assert.equal(tabs[0]['aria-selected'],'true');
 console.log('PASS: production tabs preserve inputs, keyboard navigation, manual/BED/VCF field state, contig loading; DOM doubles only');
})().catch(error=>{console.error(error);process.exitCode=1;});
