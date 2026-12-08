// Production region-preparation UI with DOM doubles, no browser.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const el=(props={})=>({value:'',hidden:false,events:{},dataset:{},addEventListener(n,fn){(this.events[n] ||= []).push(fn);},
 async fire(n){for(const fn of this.events[n] || [])await fn();},replaceChildren(...children){this.children=children;this.value=children[0]?.value || '';},...props});
const source=el({value:'custom-test',selectedOptions:[{dataset:{uploaded:'true'}}]}),type=el({value:'bed'}),status=el(),contig=el(),button=el();
const nodes={'#uploaded-contig':contig,'[data-uploaded-status]':status,'[data-use-uploaded-region]':button,
 '#uploaded-start':el({value:'0'}),'#uploaded-end':el({value:'200'}),'#uploaded-strand':el({value:'-'})};
const panel=el({querySelector(key){return nodes[key];}}),editor=el({value:'existing data',dispatchEvent(){this.dispatched=true;}});
const controls={dataset:{editor:'text'},closest(){return form;}};
const form={querySelector(selector){return selector.startsWith('[name="reference')?source:selector.startsWith('[name="input')?type:selector==='[data-uploaded-region]'?panel:controls;}};
const context={document:{querySelector(){return controls;},getElementById(){return editor;}},fetch:async()=>({ok:true,json:async()=>({contigs:[{name:'chrOne',length:600}]})}),
 Option:class{constructor(label,value){this.label=label;this.value=value;}},Event:class{constructor(type){this.type=type;}}};
(async()=>{
 vm.runInNewContext(fs.readFileSync('static/uploaded-region.js','utf8'),context);
 await new Promise(resolve=>setImmediate(resolve));assert.equal(panel.hidden,false);assert.equal(contig.value,'chrOne');
 await button.fire('click');assert.equal(editor.value,'chrOne\t0\t200\tregion\t0\t-');assert.equal(editor.dispatched,true);
 nodes['#uploaded-end'].value='0';await button.fire('click');assert.match(status.textContent,/greater than/);assert.equal(editor.value,'chrOne\t0\t200\tregion\t0\t-');
 type.value='vcf';await type.fire('change');assert.equal(panel.hidden,true);
 type.value='bed';source.value='hg38-chr11';source.selectedOptions[0].dataset.uploaded='false';await source.fire('change');assert.equal(panel.hidden,true);
 console.log('PASS: uploaded-genome contigs, explicit BED preparation, strand, invalid region and VCF/installed reference separation');
})().catch(error=>{console.error(error);process.exitCode=1;});
