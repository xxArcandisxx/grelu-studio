(() => {
  const form = document.getElementById('genomic-form');
  if (!form) return;
  const mode = document.getElementById('input-mode');
  const status = document.getElementById('genomic-status');
  const output = document.getElementById('genomic-results');
  const downloads = document.getElementById('genomic-downloads');
  const transfers = document.getElementById('genomic-transfer');
  let result = null, generation = 0;
  const examples = {
    bed: 'chrTest\t4\t16\tdemo_region\n',
    vcf: '##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nchrTest\t8\tdemo_variant\tT\tA\t.\t.\t.\n'
  };
  function invalidate() { document.getElementById('legacy-genome-preview')?.setAttribute('hidden', ''); document.getElementById('workspace-live-preview')?.removeAttribute('hidden'); const previewStatus = document.getElementById('genomic-preview-status'); if (previewStatus) previewStatus.textContent = '';  generation++; result = null; downloads.hidden = true; transfers.hidden = true; output.replaceChildren(); }
  function update() {
    document.getElementById('genomic-description').textContent = mode.value !== 'vcf'
      ? 'Extract DNA sequences from genomic intervals using a selected reference genome.'
      : 'Convert genomic variants into reference and alternate DNA sequences for analysis.';
  }
  form.addEventListener('input', invalidate);
  form.addEventListener('change', invalidate);
  mode.addEventListener('change', update);
  document.getElementById('genomic-example').addEventListener('click', () => {
    invalidate();
    document.getElementById('reference-genome').value = 'synthetic';
    document.getElementById('genomic-length').value = '12';
    document.getElementById('genomic-file').value = '';
    if (mode.value === 'manual') mode.value = 'bed';
    document.getElementById('genomic-text').value = examples[mode.value];
    form.dispatchEvent(new Event('workspace-example'));
    status.textContent = 'Synthetic example loaded. Select Preview Sequences to extract it.';
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    invalidate();
    const current = generation;
    status.textContent = 'Extracting sequences…';
    try {
      const response = await fetch('/genomic-input/preview', {method: 'POST', body: new FormData(form)});
      const data = await response.json();
      if (current !== generation) return;
      if (!response.ok) throw new Error(data.error || 'Unable to extract sequences.');
      result = data;
      const source = document.createElement('p');
      source.textContent = `${data.reference.name} · ${data.reference.assembly} · ${data.reference.source}`;
      output.append(source);
      for (const [label, value] of [['Indexed SHA-256', data.reference.sha256], ['Original upload SHA-256', data.reference.upload_sha256], ['Normalization', data.reference.normalization]]) {
        if (value) { const meta = document.createElement('p'); meta.textContent = `${label}: ${value}`; output.append(meta); }
      }
      for (const row of data.records) {
        const detail = document.createElement('p');
        detail.textContent = data.mode === 'bed'
          ? `${row.id}${row.name ? " · " + row.name : ""} ${row.chrom}:${row.start}-${row.end} · ${row.sequence.length} bp · strand ${row.strand}`
          : `${row.id} ${row.chrom}:${row.pos} ${row.ref}→${row.alt} · window ${row.start}-${row.end} · local position ${row.local_position} · ${row.reference.length} bp`;
        output.append(detail);
        const pre = document.createElement('pre');
        pre.style.whiteSpace = 'pre-wrap'; pre.style.overflowWrap = 'anywhere';
        const compact = seq => seq.length > 160 ? seq.slice(0, 80) + '…' + seq.slice(-80) : seq;
        pre.textContent = data.mode === 'bed' ? compact(row.sequence) : `Reference: ${compact(row.reference)}\nAlternate: ${compact(row.alternate)}`;
        output.append(pre);
        if (data.mode === 'vcf') {
          for (const [label, sequence] of [['Reference', row.reference], ['Alternate', row.alternate]]) {
            const context = document.createElement('p');
            const at = row.local_position - 1;
            context.append(document.createTextNode(`${label}: …${sequence.slice(Math.max(0, at - 12), at)}`));
            const changed = document.createElement('mark'); changed.textContent = sequence[at];
            context.append(changed, document.createTextNode(`${sequence.slice(at + 1, at + 13)}…`));
            output.append(context);
          }
        }
      }
      status.textContent = 'Preview ready. Sequences are reference-derived; no analysis was run.';
      if (document.getElementById('genomic-preview-status')) document.getElementById('genomic-preview-status').textContent = status.textContent;
      downloads.hidden = false;
      transfers.hidden = false;
      document.getElementById('to-qc').hidden = data.mode !== 'bed';
      for (const id of ['to-variants', 'to-batch', 'variant-choice-label']) document.getElementById(id).hidden = data.mode !== 'vcf';
      const destinations = document.getElementById('genomic-bed-destinations');
      if (destinations) {
        destinations.replaceChildren();
        for (const destination of Object.values(data.analysis_links || {})) {
          const button = document.createElement('button'); button.type = 'button'; button.textContent = destination.label;
          button.addEventListener('click', () => location.assign(destination.url)); destinations.append(button);
        }
      }
      window.genomeWorkspaceShow?.('preview', true);
      const choice = document.getElementById('variant-choice');
      choice.replaceChildren(...data.records.map((row, i) => new Option(`${row.id} · ${row.chrom}:${row.pos}`, String(i))));
    } catch (error) { if (current === generation) status.textContent = error.message || 'Unable to extract sequences.'; }
  });
  for (const [id, destination] of [['to-qc', 'qc'], ['to-variants', 'variants'], ['to-batch', 'batch-variants']]) {
    document.getElementById(id).addEventListener('click', async () => {
      if (!result) return;
      const current = generation, body = new FormData(form);
      body.set('destination', destination);
      body.set('variant_index', document.getElementById('variant-choice').value || '0');
      try {
        const response = await fetch('/genomic-input/transfer', {method: 'POST', body});
        const data = await response.json();
        if (current !== generation) return;
        if (!response.ok) throw new Error(data.error || 'Unable to transfer inputs.');
        location.assign(data.url);
      } catch (error) { if (current === generation) { status.textContent = error.message; const message = document.getElementById('genomic-preview-status'); if (message) message.textContent = error.message; } }
    });
  }
  function download(text, type, filename) {
    const url = URL.createObjectURL(new Blob([text], {type}));
    const a = document.createElement('a'); a.href = url; a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  document.getElementById('genomic-fasta').addEventListener('click', () => {
    if (!result) return;
    const text = result.records.map(row => result.mode === 'bed' ? `>${row.id}\n${row.sequence}\n` : `>${row.id}_reference\n${row.reference}\n>${row.id}_alternate\n${row.alternate}\n`).join('');
    download(text, 'text/plain', 'genomic-sequences.fasta');
  });
  document.getElementById('genomic-json').addEventListener('click', () => { if (result) download(JSON.stringify(result, null, 2), 'application/json', 'genomic-metadata.json'); });
  document.getElementById('genomic-csv').addEventListener('click', () => {
    if (!result) return;
    const keys = result.mode === 'bed' ? ['id', 'name', 'chrom', 'start', 'end', 'strand'] : ['id', 'analysis_id', 'variant_id', 'chrom', 'pos', 'start', 'end', 'local_position', 'ref', 'alt'];
    const quote = value => { let s = String(value ?? ''); if (/^[\s]*[=+@\-\t\r]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'; };
    const header = ['reference_id', 'assembly', 'source', ...keys];
    const rows = result.records.map(row => [result.reference.id, result.reference.assembly, result.reference.source, ...keys.map(key => row[key])]);
    download([header, ...rows].map(row => row.map(quote).join(',')).join('\r\n') + '\r\n', 'text/csv', 'genomic-metadata.csv');
  });
})();
