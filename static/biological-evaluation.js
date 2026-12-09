// Form accessibility and source discovery only; all numerical results are server-computed.
(() => {
 const mode=document.getElementById('benchmark-mode');if(!mode)return;
 const form=mode.form,path=document.getElementById('prediction-path'),bio=document.getElementById('biological-inputs');
 const standard=document.getElementById('standard-benchmark-inputs'),actions=document.getElementById('standard-benchmark-actions');
 const source=document.getElementById('saved-prediction-id'),score=document.getElementById('selected-score');
 const status=document.getElementById('biological-source-status');let generation=0,listed=false;
 function chosen(){
  const option=score.selectedOptions[0];if(!option?.dataset.task)return;
  document.getElementById('bio-prediction_task').value=option.dataset.task;
  document.getElementById('bio-prediction_semantics').value=option.dataset.semantics;
 }
 async function loadSource(){
  const current=++generation;if(!source.value)return;
  const previous=score.value;status.textContent='Reading saved prediction metadata…';
  try{
   const response=await fetch('/research/benchmark/predictions/'+encodeURIComponent(source.value),{cache:'no-store'}),data=await response.json();
   if(current!==generation)return;if(!response.ok)throw new Error(data.error||'Prediction source is unavailable or unsupported.');
   score.replaceChildren(new Option('Select a score/task explicitly',''));
   for(const field of data.fields){const option=new Option(`${field.key} · ${field.definition}`,field.key);option.dataset.task=field.task;option.dataset.semantics=field.semantics;score.append(option);}
   if(data.fields.some(field=>field.key===previous))score.value=previous;
   document.getElementById('bio-source-sha').value=data.source.payload_sha256;
   document.getElementById('bio-model_id').value=data.source.model.model_id||'';
   status.textContent=`${data.source.title} · ${data.source.model.model_id||'unknown model'} · ${data.source.aggregation}`;chosen();
  }catch(error){if(current===generation)status.textContent=error.message;}
 }
 async function listSources(){
  if(listed)return;listed=true;
  try{const response=await fetch('/research/benchmark/prediction-sources',{cache:'no-store'});if(!response.ok)throw Error();const data=await response.json();
   document.getElementById('biological-prediction-sources').replaceChildren(...data.sources.map(row=>new Option(`${row.title} (${row.workflow})`,row.id)));
  }catch(_){listed=false;if(mode.value==='biological'&&path.value==='saved')status.textContent='Could not list sources. You can paste an owned prediction experiment ID.';}
 }
 function update(){
  const active=mode.value==='biological',saved=path.value==='saved';bio.hidden=!active;standard.hidden=active;actions.hidden=active;
  standard.querySelectorAll('input,textarea,select,button').forEach(field=>field.disabled=active);actions.querySelector('button').disabled=active;
  bio.querySelectorAll('input,textarea,select,button').forEach(field=>field.disabled=!active);
  document.getElementById('saved-prediction-inputs').hidden=!saved;
  source.disabled=!active||!saved;score.disabled=!active||!saved;document.getElementById('bio-source-sha').disabled=!active||!saved;
  document.getElementById('bio-prediction_column').disabled=!active||saved;
  document.getElementById('bio-prediction_task').readOnly=saved;document.getElementById('bio-model_id').readOnly=saved;
  const file=document.getElementById('bio-file');document.getElementById('bio-text').required=active&&!file.files?.length;
  if(active&&saved)listSources();
 }
 mode.addEventListener('change',update);path.addEventListener('change',update);source.addEventListener('change',loadSource);score.addEventListener('change',chosen);
 document.getElementById('bio-file').addEventListener('change',update);
 form.addEventListener('grelu-example-loaded',()=>{
  ++generation; // An earlier saved-source request must not overwrite example fields.
  if(mode.value==='biological'){
   status.textContent='';score.replaceChildren(new Option('Select a score/task explicitly',''));
   form.querySelectorAll('[data-bio-error-for]').forEach(error=>error.remove());
  }
 });
 form.addEventListener('grelu-example-applied',update);
 form.addEventListener('reset',()=>{++generation;queueMicrotask(update);});
 document.querySelectorAll('[data-bio-error-for]').forEach(error=>{const field=form.querySelector(`[name="${error.dataset.bioErrorFor}"]`);if(field)(field.type==='checkbox'?field.closest('label'):field).after(error);});
 update();if(mode.value==='biological'&&path.value==='saved'&&source.value)loadSource();
})();
