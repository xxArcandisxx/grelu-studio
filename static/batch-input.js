// Batch-only format switching; CSV keeps its existing editor and upload loader.
(() => {
  const type = document.getElementById('batch-input-type');
  if (!type) return;
  const form = type.form;
  const editor = document.getElementById('text');
  const upload = document.getElementById('file');
  function update() {
    const vcf = type.value === 'vcf';
    document.getElementById('batch-reference-choice').hidden = !vcf;
    document.getElementById('batch-vcf-help').hidden = !vcf;
    document.getElementById('batch-csv-help').hidden = vcf;
    form.querySelector('label[for="text"]').textContent = vcf ? 'Variants (VCF)' : 'Variant table (CSV)';
    form.querySelector('label[for="file"]').textContent = vcf ? 'Or upload VCF' : 'Or upload CSV';
    editor.placeholder = vcf ? 'Paste VCF with a tab-delimited #CHROM header' : 'variant_id,sequence,pos,ref,alt';
    upload.accept = vcf ? '.vcf,.txt' : '.csv,.txt';
  }
  type.addEventListener('change', update);
  form.addEventListener('grelu-example-loaded', () => { type.value = 'csv'; update(); });
  upload.addEventListener('change', event => {
    if (type.value !== 'vcf' || !upload.files[0] || upload.files[0].size <= 100000) return;
    event.stopImmediatePropagation();
    upload.value = '';
    window.greluSetFieldMessages?.(upload, ['VCF input files must contain at most 100,000 bytes.'], 'error');
  }, true);
  update();
})();
