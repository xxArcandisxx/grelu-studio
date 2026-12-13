// Dataset mode presentation only. Server validation and splitting remain authoritative.
(() => {
  const mode = document.getElementById('dataset-mode');
  if (!mode) return;
  const form = mode.form, kind = document.getElementById('kind');
  const controls = document.getElementById('dataset-split-controls');
  const method = document.getElementById('split-method');
  const overview = document.getElementById('dataset-overview-actions');
  const editor = document.getElementById('text'), file = document.getElementById('file');
  function uploadRequirement() { editor.required = mode.value !== 'split' || !file.files?.length; }
  function update() {
    const split = mode.value === 'split', chromosome = method.value === 'chromosome';
    controls.hidden = !split; overview.hidden = split;
    overview.querySelector('button').disabled = split;
    controls.querySelectorAll('input,select,button').forEach(field => field.disabled = !split);
    document.getElementById('dataset-chromosomes').hidden = !chromosome;
    // A FASTA header alone never supplies trustworthy genomic coordinates.
    const chromosomeOption = method.querySelector('[value="chromosome"]');
    // Retain a stale selection so the server rejects it, rather than receiving an absent method and defaulting to random.
    chromosomeOption.disabled = kind.value === 'fasta' && method.value !== 'chromosome';
    chromosomeOption.textContent = kind.value === 'fasta' ? 'Chromosome-based splitting (unavailable for FASTA)' : 'Chromosome-based splitting (explicit metadata required)';
    document.getElementById('dataset-description').textContent = split
      ? 'Split DNA datasets and check for overlapping or repeated sequences.'
      : 'Explore the contents, quality, and characteristics of your DNA dataset.';
    document.getElementById('dataset-split-format-help').textContent = kind.value === 'fasta'
      ? 'FASTA IDs must be unique. Headers are not interpreted as coordinates: genomic overlap and chromosome splitting are unavailable.'
      : kind.value === 'csv'
        ? 'CSV requires sequence,label and preserves optional id and metadata columns. Genomic checks require assembly,chrom,start,end; coordinates are zero-based, half-open and must span the DNA length. Use one compatible identity for chromosome splitting.'
        : 'BED uses the selected reference identity and exact extracted regions. Existing BED limits apply. Names, strand and coordinates are retained; labels are not invented.';
    uploadRequirement();
  }
  mode.addEventListener('change',update); kind.addEventListener('change',update); method.addEventListener('change',update);
  file.addEventListener('change',uploadRequirement); editor.addEventListener('input',uploadRequirement);
  form.addEventListener('grelu-example-loaded',update);
  update();
})();
