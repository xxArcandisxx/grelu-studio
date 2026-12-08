// Presentation only; all labels, boundaries, ownership and leakage are rechecked server-side.
(() => {
 const mode=document.getElementById('training-mode');if(!mode)return;
 const form=mode.form,single=document.getElementById('training-format'),prepared=document.getElementById('prepared-format');
 const labels=document.getElementById('training-labels-inputs'),editor=document.getElementById('single-training-editor');
 const source=prepared.dataset.sourceFormat;
 function update(){
  const explicit=mode.value==='prepared';
  if(source)prepared.value=source;
  document.getElementById('single-training-inputs').hidden=explicit;single.disabled=explicit;
  document.getElementById('prepared-training-inputs').hidden=!explicit;
  document.getElementById('prepared-training-inputs').querySelectorAll('input,textarea,select').forEach(field=>field.disabled=!explicit);
  prepared.disabled=!explicit || Boolean(source);
  editor.hidden=explicit;editor.querySelectorAll('textarea,input').forEach(field=>field.disabled=explicit);
  const fasta=(explicit?prepared.value:single.value)==='fasta';
  labels.hidden=!fasta;labels.querySelectorAll('textarea,input').forEach(field=>field.disabled=!fasta);
  const text=document.getElementById('text'),file=document.getElementById('file');
  text.required=!explicit && !file.files?.length;
  if(!explicit){form.querySelector('label[for="text"]').textContent=fasta?'FASTA sequences (numeric labels required)':'Labeled sequences (CSV)';file.accept=fasta?'.fa,.fasta,.fna,.txt':'.csv,.txt';}
  const help=document.getElementById('single-training-help');if(help)help.hidden=explicit;
  document.getElementById('start-training').disabled=fasta && !document.getElementById('training-labels').value.trim() && !document.getElementById('training-labels-file').files?.length;
 }
 [mode,single,prepared,document.getElementById('file'),document.getElementById('training-labels'),document.getElementById('training-labels-file')].forEach(field=>{field.addEventListener('change',update);field.addEventListener('input',update);});
 form.addEventListener('grelu-example-loaded',()=>{mode.value='single';single.value='csv';update();});
 update();
})();
