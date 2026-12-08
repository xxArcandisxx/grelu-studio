// Only prepares BED text. The existing route validates bounds and model length.
(() => {
  const form=document.querySelector('[data-genomic-controls]')?.closest('form') || document.getElementById('genomic-form');
  if(!form)return;
  const source=form.querySelector('[name="reference_genome"], [name="reference"]');
  const type=form.querySelector('[name="input_type"], #kind, #input-mode');
  const panel=form.querySelector('[data-uploaded-region]');
  if(!source || !type || !panel)return;
  const contig=panel.querySelector('#uploaded-contig'),status=panel.querySelector('[data-uploaded-status]');
  const controls=form.querySelector('[data-genomic-controls]');
  const editor=document.getElementById(controls?.dataset.editor || 'genomic-text');
  let generation=0;
  async function update(){
    const current=++generation;
    panel.hidden=source.selectedOptions[0]?.dataset.uploaded!=='true' || type.value!=='bed';
    if(panel.hidden)return;
    status.textContent='Reading contigs…';contig.replaceChildren();
    try{
      const response=await fetch('/my-genomes/'+encodeURIComponent(source.value)+'/contigs');
      const data=await response.json();if(current!==generation)return;
      if(!response.ok)throw new Error(data.error || 'Uploaded genome is unavailable.');
      contig.replaceChildren(...data.contigs.map(row=>new Option(`${row.name} (${row.length} bp)`,row.name)));
      status.textContent='Coordinates are zero-based and half-open; regions are never resized.';
    }catch(error){if(current===generation)status.textContent=error.message;}
  }
  panel.querySelector('[data-use-uploaded-region]').addEventListener('click',()=>{
    const start=panel.querySelector('#uploaded-start').value,end=panel.querySelector('#uploaded-end').value;
    if(!contig.value || !/^\d+$/.test(start) || !/^\d+$/.test(end) || Number(end)<=Number(start)){
      status.textContent='Choose a contig and an end coordinate greater than the nonnegative start.';return;
    }
    editor.value=`${contig.value}\t${start}\t${end}\tregion\t0\t${panel.querySelector('#uploaded-strand').value}`;
    editor.dispatchEvent(new Event('input',{bubbles:true}));status.textContent='BED region prepared. Run the analysis to validate and extract it.';
  });
  source.addEventListener('change',update);type.addEventListener('change',update);update();
})();
