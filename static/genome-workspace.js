// Tabs keep one set of form controls and previews mounted; no genomic data is persisted in browser storage.
(() => {
  const workspace = document.querySelector('.genome-workspace');
  if (!workspace) return;
  const tabs = [...workspace.querySelectorAll('[data-workspace-tab]')];
  function show(section, focus = false) {
    if (!tabs.some(tab => tab.dataset.workspaceTab === section)) return;
    for (const tab of tabs) {
      const active = tab.dataset.workspaceTab === section;
      tab.setAttribute('aria-selected', String(active)); tab.tabIndex = active ? 0 : -1;
      document.getElementById(tab.getAttribute('aria-controls')).hidden = !active;
      if (active && focus) tab.focus();
    }
    history.replaceState(null, '', location.pathname + location.search + '#' + section);
  }
  window.genomeWorkspaceShow = show;
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => show(tab.dataset.workspaceTab));
    tab.addEventListener('keydown', event => {
      let next;
      if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
      if (event.key === 'ArrowLeft') next = (index + tabs.length - 1) % tabs.length;
      if (event.key === 'Home') next = 0;
      if (event.key === 'End') next = tabs.length - 1;
      if (next !== undefined) { event.preventDefault(); show(tabs[next].dataset.workspaceTab, true); }
    });
  });
  workspace.querySelectorAll('[data-show-workspace]').forEach(button => button.addEventListener('click', () => show(button.dataset.showWorkspace, true)));
  show(['genomes','extract','preview'].includes(location.hash.slice(1)) ? location.hash.slice(1) : workspace.dataset.initialSection);
  window.addEventListener('hashchange', () => show(location.hash.slice(1)));

  const form = document.getElementById('genomic-form'), mode = document.getElementById('input-mode');
  const reference = document.getElementById('reference-genome'), contig = document.getElementById('workspace-contig');
  const status = document.getElementById('workspace-contig-status');
  const inspect = document.getElementById('workspace-inspect-selected');
  function updateInspector() {
    if (inspect) inspect.hidden = reference.selectedOptions[0]?.dataset.uploaded !== 'true';
  }
  inspect?.addEventListener('click', () => location.assign('/my-genomes/' + encodeURIComponent(reference.value) + '#genomes'));
  let generation = 0;
  async function loadContigs() {
    const current = ++generation, previous = contig.value;
    contig.disabled = true; contig.replaceChildren(); status.textContent = 'Reading contigs…';
    try {
      const response = await fetch('/genome-workspace/references/' + encodeURIComponent(reference.value) + '/contigs');
      const data = await response.json();
      if (current !== generation) return;
      if (!response.ok) throw new Error(data.error || 'Reference is unavailable. Choose another explicitly.');
      contig.replaceChildren(...data.contigs.map(row => new Option(`${row.name} (${row.length} bp)`, row.name)));
      if (data.contigs.some(row => row.name === previous)) contig.value = previous;
      status.textContent = ''; contig.disabled = mode.value !== 'manual';
    } catch (error) { if (current === generation) status.textContent = error.message; }
  }
  function update() {
    const manual = mode.value === 'manual', vcf = mode.value === 'vcf';
    document.getElementById('workspace-manual').hidden = !manual;
    for (const field of document.getElementById('workspace-manual').querySelectorAll('input,select')) {
      field.disabled = !manual; field.required = manual;
    }
    document.getElementById('workspace-coordinate-text').hidden = manual;
    for (const field of document.getElementById('workspace-coordinate-text').querySelectorAll('input,textarea')) field.disabled = manual;
    document.querySelector('label[for="genomic-text"]').textContent = vcf ? 'VCF variants' : 'BED intervals';
    document.querySelector('label[for="genomic-file"]').textContent = vcf ? 'Or upload VCF' : 'Or upload BED';
    document.getElementById('genomic-file').accept = vcf ? '.vcf,.txt' : '.bed,.txt';
    const length = document.getElementById('genomic-length');
    length.required = vcf;
    document.querySelector('label[for="genomic-length"]').textContent = vcf ? 'VCF window length' : 'Required interval length (optional)';
    if (vcf && !length.value) length.value = '12';
    // Returning to BED/manual does not silently impose a previous VCF window size.
    if (!vcf && length.dataset.previousMode === 'vcf') length.value = '';
    length.dataset.previousMode = mode.value;
    document.getElementById('workspace-input-help').textContent = vcf
      ? 'Up to 10 independent SNV alleles. REF must match this genome. VCF positions are 1-based; windows are centered without padding.'
      : 'Zero-based, half-open coordinates. Up to 10 intervals, 20,000 bases each. Leave length empty to retain exact interval lengths; choose a matching model in the analysis.';
  }
  reference.addEventListener('change', () => {
    const url = new URL(location.href); url.searchParams.set('genome', reference.value);
    history.replaceState(null, '', url.pathname + url.search + url.hash);
    updateInspector(); loadContigs();
  });
  mode.addEventListener('change', update);
  workspace.querySelectorAll('[data-select-reference]').forEach(button => button.addEventListener('click', () => {
    reference.value = button.dataset.selectReference; reference.dispatchEvent(new Event('change', {bubbles:true})); show('extract', true);
  }));
  // Exposed as an event so the synthetic region example uses the same selector logic.
  form.addEventListener('workspace-example', () => { update(); loadContigs(); });
  updateInspector(); update(); loadContigs();
})();
