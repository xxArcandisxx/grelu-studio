(() => {
  document.querySelectorAll('[data-analysis-url]').forEach(button=>{
    button.addEventListener('click',()=>window.location.assign(button.dataset.analysisUrl));
  });
  const mode=document.getElementById('region-mode');
  if(mode){const update=()=>{const manual=mode.value==='manual';const manualRegion=document.getElementById('manual-region'),bedRegion=document.getElementById('bed-region');manualRegion.hidden=!manual;bedRegion.hidden=manual;manualRegion.querySelectorAll('input,select').forEach(field=>{field.disabled=!manual;field.required=manual;});bedRegion.querySelectorAll('input,textarea').forEach(field=>{field.disabled=manual;if(manual)field.required=false;});};mode.addEventListener('change',update);update();}
  document.getElementById('download-regions-fasta')?.addEventListener('click',()=>{
    const data=JSON.parse(document.getElementById('genome-regions').textContent);
    const url=URL.createObjectURL(new Blob([data.records.map(row=>`>${row.id}\n${row.sequence}\n`).join('')],{type:'text/plain'}));
    const link=document.createElement('a');link.href=url;link.download='genome-regions.fasta';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  document.getElementById('download-regions')?.addEventListener('click',()=>{
    const url=URL.createObjectURL(new Blob([document.getElementById('genome-regions').textContent],{type:'application/json'}));
    const link=document.createElement('a');link.href=url;link.download='genome-regions.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
})();

// Populate the ordinary upload control; never submit or simulate an upload.
(() => {
  const button=document.querySelector('[data-load-genome-example]');
  if(!button)return;
  const form=button.form,name=document.getElementById('genome-name'),input=document.getElementById('genome-file');
  const status=document.getElementById('genome-example-status');
  const open=document.getElementById('genome-example-open'),download=document.getElementById('genome-example-download');
  let generation=0;
  for(const event of ['input','change'])form.addEventListener(event,()=>generation++);
  button.addEventListener('click',async()=>{
    const current=++generation;button.disabled=true;status.textContent='Loading example…';open.hidden=true;download.hidden=true;
    try{
      if(typeof File!=='function' || typeof DataTransfer!=='function')throw new Error('This browser cannot populate a file input. Download the example and select it manually.');
      const response=await fetch(button.dataset.loadGenomeExample,{cache:'no-store'});
      if(!response.ok)throw new Error('Could not load example information. Try again.');
      const info=await response.json();
      const fasta=await fetch(info.url,{cache:'no-store'});
      if(!fasta.ok)throw new Error('Could not load the example FASTA. Try again.');
      const text=await fasta.text();
      if(current!==generation){status.textContent='Inputs changed. Select Load example again to replace them.';return;}
      const transfer=new DataTransfer();
      transfer.items.add(new File([text],info.filename,{type:'text/plain'}));
      input.files=transfer.files;
      if(input.files.length!==1 || input.files[0].name!==info.filename)throw new Error('This browser did not accept the example file. Download it and select it manually.');
      name.value=info.name;
      name.dispatchEvent(new Event('input',{bubbles:true}));
      input.dispatchEvent(new Event('change',{bubbles:true}));
      if(info.existing_url){
        open.href=info.existing_url;open.hidden=false;
        status.textContent='Example file loaded. This genome is already uploaded in your library; open it below instead of uploading a duplicate.';
      }else{
        status.textContent=`Loaded ${info.filename} (2 contigs, 2,540 bp). Select Upload Genome to upload it.`;
      }
    }catch(error){
      if(current===generation){status.textContent=error.message || 'Could not load the example.';download.hidden=false;}
    }finally{button.disabled=false;}
  });
})();
