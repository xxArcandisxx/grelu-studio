(() => {
  const analysisMode = document.getElementById('analysis-mode');
  if (analysisMode) {
    const alternate = document.getElementById('alternate-text');
    const upload = document.getElementById('alternate-file');
    const updateMode = () => {
      const variant = analysisMode.value === 'variant';
      document.querySelector('.intro[data-pwm-mode]').dataset.pwmMode = variant ? 'variant' : 'standard';
      document.getElementById('pwm-banner-description').textContent = variant
        ? 'Compare reference and alternate DNA sequences to identify gained, lost, strengthened, or weakened motif matches.'
        : 'Find DNA regions that match known sequence motifs using position weight matrices.';
      document.getElementById('variant-inputs').hidden = !variant;
      alternate.disabled = !variant;
      alternate.required = variant;
      upload.disabled = !variant;
      document.getElementById('sequence-label').textContent = variant ? 'Reference sequence (DNA or FASTA)' : 'DNA or FASTA records';
    };
    analysisMode.addEventListener('change', updateMode);
    updateMode();
  }
  const matrixEditor = document.querySelector('[data-matrix-input="pwm"]');
  if (matrixEditor) {
    const matrixError = text => {
      const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/).map(line => line.trim())
        .filter(line => line && !line.startsWith('#'));
      if (!lines.length) return 'Paste or upload a JASPAR matrix or MEME motif file.';
      const names = [];
      const number = token => /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(token) ? Number(token) : NaN;
      if (lines[0].startsWith('>')) {
        let rows = {};
        const finish = () => {
          if (Object.keys(rows).length !== 4) return false;
          const values = ['A', 'C', 'G', 'T'].map(base => rows[base]);
          const width = values[0].length;
          return width >= 3 && width <= 50 && values.every(row => row.length === width && row.every(value => Number.isFinite(value) && value >= 0 && value <= 1e12)) &&
            values[0].every((_, index) => values.some(row => row[index] > 0));
        };
        for (const line of lines) {
          if (line.startsWith('>')) {
            if (names.length && !finish()) return 'Each JASPAR motif needs four valid A/C/G/T rows of equal length (3–50 positions), with a nonzero value in every column.';
            const name = line.slice(1).trim();
            if (!name) return 'Give each motif a nonempty header.';
            names.push(name); rows = {};
          } else {
            const match = line.match(/^([ACGT])\s*\[?\s*([\d.eE+\-\s]+?)\s*\]?$/);
            if (!match || rows[match[1]]) return 'Use JASPAR rows such as A [ 1 2 3 ], with no duplicate nucleotide rows.';
            rows[match[1]] = match[2].trim().split(/\s+/).map(number);
          }
        }
        if (!finish()) return 'Each JASPAR motif needs four valid A/C/G/T rows of equal length (3–50 positions), with a nonzero value in every column.';
      } else {
        if (!lines[0].startsWith('MEME version')) return 'Use a labeled JASPAR PFM or a MEME minimal motif file.';
        const alphabet = lines.find(line => line.startsWith('ALPHABET') && line.includes('='));
        if (alphabet && alphabet.split('=')[1].replace(/ /g, '') !== 'ACGT') return 'MEME matrices must use the DNA alphabet ACGT in that order.';
        let name = null;
        for (let i = 0; i < lines.length; i++) {
          if (lines[i].startsWith('MOTIF ')) name = lines[i].slice(6).trim();
          else if (lines[i].startsWith('letter-probability matrix:')) {
            const width = lines[i].match(/\bw\s*=\s*(\d+)/);
            const length = lines[i].match(/\balength\s*=\s*(\d+)/);
            const size = Number(width?.[1]);
            if (!name || !width || !length || Number(length[1]) !== 4 || size < 3 || size > 50 || i + size >= lines.length) return 'Each MEME motif needs a name, alength=4, and 3–50 matrix rows.';
            for (let j = 1; j <= size; j++) {
              const values = lines[i + j].split(/\s+/).map(number);
              if (values.length !== 4 || values.some(value => !Number.isFinite(value) || value < 0) || Math.abs(values.reduce((a, b) => a + b, 0) - 1) > .002) return 'MEME probability rows need four nonnegative A/C/G/T values summing to one.';
            }
            names.push(name); name = null; i += size;
          }
        }
        if (name !== null || !names.length) return 'The MEME file contains a missing or incomplete probability matrix.';
      }
      if (names.length > 32) return 'Use at most 32 matrices per CPU run.';
      if (new Set(names).size !== names.length) return 'Give every motif a unique name.';
      return '';
    };
    const validateMatrix = () => {
      const error = matrixError(matrixEditor.value);
      matrixEditor.setCustomValidity(error);
      window.greluSetFieldMessages?.(matrixEditor, error ? [error] : []);
    };
    matrixEditor.addEventListener('input', validateMatrix);
    matrixEditor.form.addEventListener('submit', event => {
      validateMatrix();
      if (!matrixEditor.checkValidity()) event.preventDefault();
    });
    if (matrixEditor.value.trim()) validateMatrix();
  }
  for (const input of document.querySelectorAll('[data-load-target]')) {
    input.addEventListener('change', async () => {
      const file = input.files[0];
      if (!file) return;
      try {
        const limit = input.dataset.loadTarget === 'matrices' ? 100000 : 450000;
        if (file.size > limit) throw new Error(`Choose a file under ${(limit/1000).toFixed(0)} KB.`);
        const text = await file.text();
        if (input.files[0] !== file) return;
        const editor = document.getElementById(input.dataset.loadTarget);
        editor.value = text.replace(/^\uFEFF/, '');
        input.value = '';
        editor.dispatchEvent(new Event('input', { bubbles: true }));
        window.greluSetFieldMessages?.(input, [`Loaded ${file.name} into the editor.`], 'info');
      } catch (error) {
        input.value = '';
        window.greluSetFieldMessages?.(input, [error.message], 'error');
      }
    });
  }
  for (const select of document.querySelectorAll('[data-track-source]')) {
    const source = document.getElementById(select.dataset.trackSource);
    let generation = 0;
    const load = async reset => {
      const current = ++generation;
      const status = document.getElementById('track-status');
      status.textContent = 'Loading output tracks. The first checkpoint load can take a minute…';
      try {
        const response = await fetch('/api/model-info?model=' + encodeURIComponent(source.value));
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Could not inspect model tracks.');
        if (generation !== current) return;
        const previous = reset ? '0' : select.value;
        select.replaceChildren(...data.tasks.map((name,index) => new Option(`${index}: ${name}`,String(index))));
        select.value = [...select.options].some(option => option.value === previous) ? previous : '0';
        status.textContent = 'Track names loaded. Choose tracks with comparable biological meaning.';
      } catch (error) { if (generation === current) status.textContent = error.message; }
    };
    source.addEventListener('change', () => load(true));
    load(false);
  }
  document.getElementById('exploration-form').addEventListener('submit', () => {
    document.getElementById('exploration-progress').hidden = false;
  });
  const element = document.getElementById('run-record');
  if (!element) return;
  const result = JSON.parse(element.textContent);
  document.getElementById('exploration-csv').addEventListener('click', () => {
    let keys,rows;
    if (result.workflow === 'pwm-scan' && result.analysis_mode === 'variant') { keys = ['motif','start','end','strand','reference_score','alternate_score','score_difference','reference_relative_score','alternate_relative_score','classification']; rows=result.comparisons; }
    else if (result.workflow === 'pwm-scan') { keys = ['record','motif','start','end','strand','matched_sequence','score','relative_score']; rows=result.hits; }
    else if (result.workflow === 'motif-simulation') { keys=['position','strand','partner_gap','score','delta','control_score','motif_minus_control']; rows=result.results.conditions; }
    else { keys=['id','score_a','score_b','raw_difference','transformation_a','transformation_b']; rows=result.results.comparisons; }
    const cell = value => {
      let text = value == null ? '' : String(value);
      if (typeof value === 'string' && text !== '+' && text !== '-' && /^[\t\r\n]|^\s*[=+\-@＝＋－＠]/.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"','""') + '"';
    };
    const csv = [keys,...rows.map(row => keys.map(key => row[key]))].map(row => row.map(cell).join(',')).join('\r\n')+'\r\n';
    const url = URL.createObjectURL(new Blob([csv],{type:'text/csv'}));
    const link = document.createElement('a'); link.href=url;link.download=`grelu-${result.workflow}.csv`;link.click();
    setTimeout(() => URL.revokeObjectURL(url),1000);
  });
})();
