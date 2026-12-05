document.addEventListener("click", (event) => {
  if (!event.target.closest("#download-record")) return;
  const json = document.getElementById("run-record").textContent;
  const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "grelu-analysis.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

(() => {
  const interactionResults = document.getElementById('interaction-results');
  if (interactionResults?.dataset.runId) {
    try {
      const key = `grelu-interaction-scroll:${interactionResults.dataset.runId}`;
      if (!sessionStorage.getItem(key)) {
        sessionStorage.setItem(key, '1');
        const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        interactionResults.scrollIntoView({ behavior: reducedMotion ? 'instant' : 'smooth', block: 'start' });
      }
    } catch (_) {
      // If session storage is unavailable, avoid repeated scrolling on reload.
    }
  }
  const mode = document.getElementById('analysis-mode');
  if (mode) {
    const fields = document.getElementById('mutation-fields');
    const preview = document.getElementById('preview-combinations');
    const fasta = document.getElementById('fasta');
    const layout = mode.closest('.layout');
    const resultsHeading = document.querySelector('.results h2');
    const resultsContent = document.getElementById('analysis-results-content');
    let previewGeneration = 0;
    function clearResults() {
      previewGeneration++;
      const livePreview = document.getElementById('live-preview');
      livePreview?.replaceChildren();
      if (livePreview) livePreview.hidden = true;
      resultsHeading?.removeAttribute('id');
      resultsHeading?.removeAttribute('data-run-id');
      if (!resultsContent) return;
      resultsContent.replaceChildren();
      const empty = document.createElement('div');
      empty.className = 'empty';
      empty.innerHTML = '<strong>Ready when you are</strong><p>Choose a model and run an analysis to explore your results.</p>';
      resultsContent.append(empty);
    }
    mode.form.addEventListener('grelu-example-loaded', () => {
      previewGeneration++;
      const container = document.getElementById('live-preview');
      container.replaceChildren();
      container.hidden = true;
      document.getElementById('saved-preview')?.remove();
    });
    function update() {
      const builder = mode.value === 'builder';
      layout.classList.toggle('result-stack-layout', builder || layout.dataset.manualResults === 'true');
      fields.hidden = !builder;
      fields.querySelectorAll('input').forEach(input => { input.disabled = !builder; input.required = builder; });
      preview.hidden = !builder;
      document.getElementById('analysis-submit').textContent = builder ? 'Run Interaction Analysis' : 'Run analysis';
      document.querySelector('label[for="fasta"]').textContent = builder ? 'Reference DNA or FASTA' : 'DNA or FASTA';
      document.querySelector('label[for="file"]').textContent = builder ? 'Or upload reference FASTA' : 'Or upload FASTA';
      fasta.placeholder = builder ? 'Paste reference DNA or a single FASTA record' : 'Paste DNA or up to 12 FASTA records';
      document.getElementById('combination-banner').textContent = builder
        ? 'Automatically combine DNA mutations and measure their predicted interaction effects.'
        : 'Compare a reference DNA sequence with individually supplied alternate sequences.';
    }
    mode.addEventListener('change', () => {
      clearResults();
      if (resultsHeading) resultsHeading.textContent = 'Results';
      layout.dataset.manualResults = 'false';
      update();
    });
    update();
    preview.addEventListener('click', async () => {
      const form = mode.form;
      if (!form.reportValidity()) return;
      const container = document.getElementById('live-preview');
      const generation = ++previewGeneration;
      container.hidden = false;
      container.replaceChildren();
      try {
        const response = await fetch('/multi-allelic/preview', { method: 'POST', body: new FormData(form) });
        const data = await response.json();
        if (generation !== previewGeneration) return;
        if (!response.ok) throw new Error(data.error || 'Preview could not be generated.');
        const title = document.createElement('h3'); title.textContent = 'Generated combinations'; container.append(title);
        for (const record of data.records) {
          const label = document.createElement('strong'); label.textContent = record.id;
          const sequence = document.createElement('pre'); sequence.style.whiteSpace = 'pre-wrap'; sequence.style.overflowWrap = 'anywhere'; sequence.textContent = record.sequence;
          container.append(label, sequence);
        }
        const button = document.createElement('button'); button.type = 'button'; button.textContent = 'Download FASTA';
        button.addEventListener('click', () => download(data.records.map(record => `>${record.id}\n${record.sequence}\n`).join(''), 'text/plain', 'combinations.fasta'));
        container.append(button);
      } catch (error) { if (generation === previewGeneration) container.textContent = error.message || 'Preview could not be generated.'; }
    });
  }
  function download(content, type, filename) {
    const url = URL.createObjectURL(new Blob([content], {type}));
    const link = document.createElement('a');
    link.href = url; link.download = filename; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  document.getElementById('download-fasta')?.addEventListener('click', () => {
    const records = JSON.parse(document.getElementById('generated-sequences').textContent);
    download(records.map(record => `>${record.id}\n${record.sequence}\n`).join(''), 'text/plain', 'combinations.fasta');
  });
  document.getElementById('download-csv')?.addEventListener('click', () => {
    const records = JSON.parse(document.getElementById('run-record').textContent).results.interactions;
    const keys = ['track', 'reference_score', 'a_score', 'b_score', 'ab_score', 'delta_a', 'delta_b', 'delta_ab', 'expected_ab', 'interaction_ab'];
    const cell = value => { let text = String(value); if (typeof value === 'string' && /^[\s]*[=+@\-\t\r]/.test(text)) text = "'" + text; return '"' + text.replace(/"/g, '""') + '"'; };
    download([keys.map(cell).join(','), ...records.map(row => keys.map(key => cell(row[key])).join(','))].join('\r\n') + '\r\n', 'text/csv', 'interaction.csv');
  });
})();
