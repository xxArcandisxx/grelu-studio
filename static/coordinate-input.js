// Coordinate form connections only. Existing DNA/FASTA and CSV loaders remain intact.
(() => {
  const controls = document.querySelector('[data-genomic-controls]');
  if (!controls) return;
  const form = controls.closest('form');
  const type = form.querySelector('[name="input_type"], #kind');
  const editor = document.getElementById(controls.dataset.editor);
  const upload = document.getElementById(controls.dataset.upload);
  const mode = document.body.dataset.workflow;
  const analysisMode = document.getElementById('analysis-mode');
  const label = form.querySelector(`label[for="${editor.id}"]`);
  const uploadLabel = form.querySelector(`label[for="${upload.id}"]`);
  const defaults = {label: label?.textContent, uploadLabel: uploadLabel?.textContent,
    placeholder: editor.getAttribute('placeholder'), accept: upload.accept};
  if (['qc','prioritize','allele-specific','multi-allelic'].includes(mode)) {
    defaults.label = 'DNA or FASTA'; defaults.uploadLabel = 'Or upload FASTA';
    defaults.placeholder = 'Paste DNA or up to 12 FASTA records'; defaults.accept = '.fa,.fasta,.fna,.txt';
  }
  if (['design','attribution','mutagenesis'].includes(mode)) {
    defaults.label = mode === 'design' ? 'Seed sequence (DNA or FASTA)' : 'Reference sequence (DNA or FASTA)';
    defaults.uploadLabel = 'Or upload FASTA'; defaults.placeholder = 'Paste one full-length sequence or FASTA record'; defaults.accept = '.fa,.fasta,.fna,.txt';
  }
  let generation = 0;
  function update() {
    generation++;
    const builder = mode === 'multi-allelic' && analysisMode?.value === 'builder';
    const vcfOption = type.querySelector('[value="vcf"]');
    const bedOption = type.querySelector('[value="bed"]');
    if (builder && type.value === 'vcf') type.value = 'sequence';
    if (vcfOption) vcfOption.disabled = builder || (mode === 'pwm-scan' && analysisMode.value !== 'variant');
    if (bedOption && mode === 'pwm-scan') bedOption.disabled = analysisMode.value === 'variant';
    if (mode === 'pwm-scan' && ((type.value === 'bed' && bedOption.disabled) || (type.value === 'vcf' && vcfOption.disabled))) type.value = 'sequence';
    const genomic = ['bed', 'vcf'].includes(type.value), bed = type.value === 'bed';
    document.getElementById('reference-choice').hidden = !genomic;
    controls.querySelectorAll('[data-bed-note]').forEach(note => {note.hidden = !bed;});
    if (genomic) {
      editor.setCustomValidity('');
      window.greluClearFieldMessages?.(editor);
      if (label) label.textContent = bed ? 'BED intervals' : mode === 'multi-allelic' ? 'VCF (one locus, multiple alleles)' : ['variants','allele-specific','pwm-scan'].includes(mode) ? 'VCF (one ALT allele)' : 'VCF (independent variants)';
      if (uploadLabel) uploadLabel.textContent = bed ? 'Upload BED' : 'Upload VCF';
      editor.placeholder = bed ? 'Paste BED: chromosome, start (0-based), end (exclusive)' : 'Paste tab-delimited VCF with a #CHROM header';
      upload.accept = bed ? '.bed,.txt' : '.vcf,.txt';
    } else {
      if (label) label.textContent = mode === 'pwm-scan'
        ? (analysisMode.value === 'variant' ? 'Reference sequence (DNA or FASTA)' : 'DNA or FASTA records')
        : builder ? 'Reference DNA or FASTA' : defaults.label;
      if (uploadLabel) uploadLabel.textContent = builder ? 'Or upload reference FASTA' : defaults.uploadLabel;
      if (defaults.placeholder === null) editor.removeAttribute('placeholder');
      else editor.placeholder = builder ? 'Paste reference DNA or a single FASTA record' : defaults.placeholder;
      upload.accept = defaults.accept;
      editor.dispatchEvent(new Event('input', {bubbles:true}));
    }
    if (mode === 'variants') {
      document.getElementById('vcf-fields').hidden = !genomic;
      document.getElementById('sequence-fields').hidden = genomic;
      for (const id of ['reference','alternate','reference-file','alternate-file']) document.getElementById(id).disabled = genomic;
      for (const id of ['reference','alternate']) document.getElementById(id).required = !genomic;
      editor.disabled = !genomic; editor.required = genomic; upload.disabled = !genomic;
    }
    if (mode === 'pwm-scan') {
      const variant = analysisMode.value === 'variant';
      document.getElementById('alternate-text').disabled = !variant || genomic;
      document.getElementById('alternate-text').required = variant && !genomic;
      document.getElementById('alternate-file').disabled = !variant || genomic;
      document.getElementById('variant-inputs').hidden = !variant || genomic;
      document.getElementById('vcf-window').hidden = type.value !== 'vcf';
      document.getElementById('window-length').disabled = type.value !== 'vcf';
    }
  }
  type.addEventListener('change', update);
  analysisMode?.addEventListener('change', update);
  form.addEventListener('input', () => generation++);
  form.addEventListener('grelu-example-loaded', () => {type.value = mode === 'dataset' ? 'fasta' : 'sequence'; update();});
  upload.addEventListener('change', async event => {
    if (!['bed','vcf'].includes(type.value)) return;
    event.stopImmediatePropagation();
    const file = upload.files[0];
    if (!file) return;
    const current = ++generation;
    try {
      if (file.size > 100000) throw new Error('Genomic input files must contain at most 100,000 bytes.');
      const text = await file.text();
      if (generation !== current) return;
      editor.value = text.replace(/^\uFEFF/, '');
      upload.value = '';
      editor.dispatchEvent(new Event('input', {bubbles:true}));
      window.greluSetFieldMessages?.(upload, [`Loaded ${file.name}.`], 'info');
    } catch (error) {
      upload.value = '';
      window.greluSetFieldMessages?.(upload, [error.message], 'error');
    }
  }, true);
  update();
})();
