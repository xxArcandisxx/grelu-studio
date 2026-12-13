// Coordinate-only presentation. DNA/FASTA parsers and calculations stay authoritative.
(() => {
  const requirements = document.getElementById('genomic-requirements');
  if (!requirements) return;
  const form = requirements.closest('form');
  const type = form.querySelector('[name="input_type"], #kind, #input-mode');
  const editor = form.querySelector('#fasta, #text, #vcf, #genomic-text');
  const file = form.querySelector('#file, #sequence-file, #vcf-file, #genomic-file');
  const mode = document.body.dataset.workflow;
  const analysisMode = form.querySelector('#analysis-mode');
  const originalPlaceholder = ['design', 'attribution', 'mutagenesis'].includes(mode)
    ? 'Paste one full-length sequence or FASTA record' : mode === 'batch-variants' ? 'variant_id,sequence,pos,ref,alt'
    : mode === 'qc' ? 'Paste DNA or up to 12 FASTA records' : editor.getAttribute('placeholder');
  const originalExampleLabels = new Map([...form.querySelectorAll('[data-load-example], [data-download-example]')].map(button => [button, button.textContent]));
  const isGenomic = () => ['bed', 'vcf'].includes(type.value);
  function update() {
    const genomic = isGenomic(), bed = type.value === 'bed';
    requirements.hidden = !bed;
    if (genomic) {
      document.getElementById('genomic-input-help').textContent = bed ? requirements.dataset.bedHelp : requirements.dataset.vcfHelp;
      editor.placeholder = bed
        ? `Paste ${['design', 'attribution', 'mutagenesis'].includes(mode) ? 'one BED interval' : 'BED intervals'}: chromosome, start (0-based), end (exclusive); optional name, score, strand`
        : ['variants', 'allele-specific', 'pwm-scan'].includes(mode)
          ? 'Paste tab-delimited VCF with a #CHROM header: exactly one record and one ALT allele'
          : mode === 'multi-allelic'
            ? 'Paste tab-delimited VCF with a #CHROM header: one locus, comma-separated ALT or separate same-position records'
            : 'Paste tab-delimited VCF with a #CHROM header: multiple records and comma-separated ALT are supported';
      const label = form.querySelector(`label[for="${editor.id}"]`);
      if (label) label.textContent = bed
        ? (['design', 'attribution', 'mutagenesis'].includes(mode) ? 'BED interval (one model-length region)' : 'BED intervals')
        : (['variants', 'allele-specific', 'pwm-scan'].includes(mode) ? 'VCF (one record, one ALT allele)' : mode === 'multi-allelic' ? 'VCF (one locus, multiple alternative alleles)' : 'VCF (independent variants)');
    } else if (mode === 'multi-allelic') {
      editor.placeholder = analysisMode?.value === 'builder' ? 'Paste reference DNA or a single FASTA record' : 'Paste DNA or up to 12 FASTA records';
    } else {
      if (originalPlaceholder === null) editor.removeAttribute('placeholder');
      else editor.placeholder = originalPlaceholder;
    }
    if (mode === 'dataset' && !genomic) {
      const label = form.querySelector(`label[for="${editor.id}"]`);
      if (label) label.textContent = 'Dataset';
    }
    const csvHelp = document.getElementById('csv-input-help');
    if (csvHelp) csvHelp.hidden = type.value !== 'csv';
    const builder = mode === 'multi-allelic' && analysisMode?.value === 'builder';
    if (mode === 'multi-allelic' && !builder && !genomic) document.getElementById('combination-banner').textContent = 'Compare a reference DNA sequence with individually supplied alternate sequences.';
    if (mode === 'multi-allelic' && !builder && genomic) {
      document.getElementById('combination-banner').textContent = 'Provide one genomic locus with one or more alternate alleles. Multiple alternatives at the same position are supported and evaluated independently.';
    }
    const vcfWindow = document.getElementById('window-length');
    if (vcfWindow) vcfWindow.disabled = type.value !== 'vcf';
    const exampleFormat = mode === 'batch-variants' ? 'CSV' : 'DNA / FASTA';
    for (const [button, text] of originalExampleLabels) button.textContent = genomic ? `${button.hasAttribute('data-download-example') ? 'Download' : 'Load'} ${exampleFormat} example` : text;
    document.getElementById('genomic-format-help').textContent = bed
      ? 'BED uses zero-based, half-open intervals: length = end − start. Negative strands are reverse complemented; missing strand means forward and . means unspecified. Genomic files: at most 100,000 bytes, 20,000 bases per interval and 200,000 total extracted bases. Out-of-range intervals are rejected.'
      : 'VCF uses one-based positions and requires a tab-delimited #CHROM header. Only A/C/G/T SNVs are supported; REF must match the selected reference. Indels and symbolic alleles are rejected. Windows use the model length (or the explicitly chosen motif/preview length) and reject chromosome-boundary crossings. At most 100,000 input bytes, 20,000 bases per window and 200,000 extracted bases, counting both reference and alternate.';
    if (mode === 'genomic-input') document.getElementById('genomic-example-help').hidden = true;
  }
  type.addEventListener('change', update);
  analysisMode?.addEventListener('change', update);
  // Existing page handlers run first and retain their FASTA behavior.
  form.addEventListener('grelu-example-loaded', () => queueMicrotask(update));
  if (file) file.addEventListener('change', () => {
    if (!isGenomic()) return;
    const selected = file.files?.[0];
    if (selected && selected.size > 100000) {
      file.value = '';
      if (mode !== 'genomic-input') editor.required = true;
      window.greluSetFieldMessages?.(file, ['Genomic input files must contain at most 100,000 bytes.'], 'error');
    }
  });
  update();
})();
