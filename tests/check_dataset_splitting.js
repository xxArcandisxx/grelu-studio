// Production controller with lightweight DOM doubles; no browser launched.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const el=(props={})=>Object.assign({value:'',hidden:false,disabled:false,events:{},addEventListener(n,fn){(this.events[n] ||= []).push(fn);},fire(n){for(const fn of this.events[n]||[])fn();}},props);
const form=el(),mode=el({value:'overview',form}),kind=el({value:'fasta'}),method=el({value:'group_random'}),editor=el({value:'>a\nAAAA',required:true}),file=el({files:[]});
const generate=el(),analyze=el(),seed=el({value:'7'}),overviewButton=el(),chromosomeOption=el();
method.querySelector=()=>chromosomeOption;
const controls=el({querySelectorAll(){return [method,seed,generate,analyze];}}),overview=el({querySelector(){return overviewButton;}});
const nodes={'dataset-mode':mode,'kind':kind,'dataset-split-controls':controls,'split-method':method,'dataset-overview-actions':overview,'text':editor,'file':file,
 'dataset-chromosomes':el(),'dataset-description':el(),'dataset-split-format-help':el()};
vm.runInNewContext(fs.readFileSync('static/dataset-splitting.js','utf8'),{document:{getElementById(id){return nodes[id];}}});
assert.equal(controls.hidden,true);assert.equal(generate.disabled,true);assert.equal(overviewButton.disabled,false);
assert.equal(chromosomeOption.disabled,true);assert.match(nodes['dataset-description'].textContent,/Explore the contents/);
mode.value='split';mode.fire('change');assert.equal(controls.hidden,false);assert.equal(generate.disabled,false);assert.equal(overviewButton.disabled,true);
assert.match(nodes['dataset-description'].textContent,/Split DNA datasets/);assert.match(nodes['dataset-split-format-help'].textContent,/not interpreted as coordinates/);
kind.value='csv';kind.fire('change');assert.equal(chromosomeOption.disabled,false);
method.value='chromosome';method.fire('change');assert.equal(nodes['dataset-chromosomes'].hidden,false);
kind.value='fasta';kind.fire('change');assert.equal(method.value,'chromosome');assert.equal(chromosomeOption.disabled,false);assert.match(chromosomeOption.textContent,/unavailable/);
file.files=[{name:'dataset.csv'}];file.fire('change');assert.equal(editor.required,false);
mode.value='overview';mode.fire('change');assert.equal(editor.required,true);assert.equal(generate.disabled,true);assert.equal(editor.value,'>a\nAAAA');assert.equal(seed.value,'7');
console.log('PASS: dynamic descriptions, mode/action visibility, field state, metadata-only chromosome option, upload submission validation and input preservation (DOM doubles)');
