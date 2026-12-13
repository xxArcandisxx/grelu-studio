// Model-aware hints and local FASTA checks. The server remains authoritative.
(() => {
  const form = document.getElementById('exploration-form') || document.getElementById('compare') ||
    document.querySelector('select#model')?.form;
  if (!form) return;

  const setMessages = window.greluSetFieldMessages;
  const clearMessages = window.greluClearFieldMessages;
  const isQc = document.body.dataset.workflow === 'qc';
  const isComparison = document.body.dataset.workflow === 'model-comparison';
  const isPwm = document.body.dataset.workflow === 'pwm-scan';
  const model = document.getElementById('model');
  const help = document.getElementById('model-help');
  const allAreas = [...form.querySelectorAll('textarea')];
  const areas = allAreas.filter(area => isPwm ? area.dataset.sequenceInput === 'dna' : area.dataset.sequenceInput !== 'csv' && !area.dataset.matrixInput);
  const upload = form.querySelector('#file');

  function records(text) {
    const lines = text.replace(/\r\n?/g, '\n').split('\n')
      .map(line => line.replace(/^[ \t\v\f]+|[ \t\v\f]+$/g, '')).filter(Boolean);
    if (!lines.length) return [];
    if (!lines[0].startsWith('>')) return [record('sequence', lines.join('').replace(/\s+/g, ''))];
    const result = [];
    for (const line of lines) {
      if (line.startsWith('>')) result.push({ name: line.slice(1).trim().split(/\s/)[0], sequence: '' });
      else if (result.length) result[result.length - 1].sequence += line.replace(/\s+/g, '');
    }
    return result.map(row => record(row.name, row.sequence));
  }

  function record(name, sequence) {
    return {
      name,
      sequence,
      // Count only DNA bases. FASTA headers, whitespace, and line breaks are
      // excluded before this value is used for model-length validation.
      baseCount: (sequence.match(/[ACGTN]/gi) || []).length
    };
  }

  function selectedRequirements() {
    if (isComparison) return ['a', 'b'].map(letter => {
      const option = document.getElementById(`model_${letter}`)?.selectedOptions[0];
      const expected = Number(option?.dataset.length);
      return { label: option?.dataset.label || `Model ${letter.toUpperCase()}`, expected: Number.isFinite(expected) && expected > 0 ? expected : null };
    });
    const option = model?.selectedOptions[0];
    const expected = Number(option?.dataset.length);
    return [{ label: option?.dataset.label || 'Selected model', expected: Number.isFinite(expected) && expected > 0 ? expected : null }];
  }

  function setNativeValidity(area, messages) {
    area.setCustomValidity(messages.find(message => message.kind === 'error')?.text || '');
  }

  function validateArea(area) {
    if (['bed', 'vcf'].includes(form.querySelector('[name="input_type"]')?.value)) {
      area.setCustomValidity('');
      clearMessages?.(area);
      return;
    }
    const parsed = records(area.value);
    if (!parsed.length) {
      setNativeValidity(area, []);
      clearMessages?.(area);
      return;
    }
    const messages = [];
    const invalidIdentifiers = parsed.some(row => !row.name) || new Set(parsed.map(row => row.name)).size !== parsed.length;
    const invalidBases = parsed.some(row => !/^[ACGTN]+$/i.test(row.sequence));
    if (invalidIdentifiers) messages.push({ text: 'Every FASTA record needs a nonempty, distinct identifier.', kind: 'error' });
    if (invalidBases) messages.push({ text: 'DNA must contain only A, C, G, T or N, with optional FASTA headers.', kind: 'error' });

    const policy = form.querySelector('#policy')?.value || 'strict';
    for (const requirement of isPwm ? [] : selectedRequirements()) {
      if (requirement.expected == null) {
        messages.push({ text: `${requirement.label}: required input length is unknown; compatibility cannot be verified.`, kind: 'error' });
        continue;
      }
      const mismatches = parsed.filter(row => {
        if (isComparison && policy === 'center') return false;
        const allowShort = form.id === 'compare' && model?.value === 'demo';
        return allowShort ? row.baseCount > requirement.expected : row.baseCount !== requirement.expected;
      });
      const allowShort = form.id === 'compare' && model?.value === 'demo';
      if (allowShort) {
        parsed.filter(row => row.baseCount < requirement.expected).slice(0, 4).forEach(row => messages.push({
          text: `Input length is ${row.baseCount.toLocaleString()} bp; the demo model requires ${requirement.expected.toLocaleString()} bp and will center N-pad this shorter input.`,
          kind: 'info'
        }));
      }
      if (mismatches.length) {
        const warning = isQc;
        mismatches.slice(0, 4).forEach(row => messages.push({
          text: `${warning ? 'Model compatibility warning: ' : ''}Incorrect sequence length: expected ${allowShort ? 'up to ' : ''}${requirement.expected.toLocaleString()} bp, found ${row.baseCount.toLocaleString()} bp.${warning ? ' QC can still run; length mismatches will be included in the results.' : ''}`,
          kind: warning ? 'warning' : 'error'
        }));
      }
    }
    if (!messages.length) {
      const summary = parsed.slice(0, 4).map(row => `${row.name}: ${row.baseCount.toLocaleString()} bp`).join(' · ');
      const requirements = (isPwm ? [] : selectedRequirements()).filter(requirement => requirement.expected != null);
      const normalized = isComparison && policy === 'center';
      const expected = requirements.map(requirement => requirement.expected.toLocaleString()).join(' / ');
      messages.push({
        text: isPwm ? summary : `${summary} · ${normalized ? `center-crop/N-pad enabled for model lengths ${expected} bp` : `Input length verified${expected ? ` at ${expected} bp` : ''}`}.`,
        kind: 'info'
      });
    }
    setNativeValidity(area, messages);
    const errors = messages.filter(message => message.kind === 'error').map(message => message.text);
    const warnings = messages.filter(message => message.kind === 'warning').map(message => message.text);
    const infos = messages.filter(message => message.kind === 'info').map(message => message.text);
    setMessages?.(area, [...errors, ...warnings, ...infos], errors.length ? 'error' : warnings.length ? 'warning' : 'info');
  }

  function updateModelHint() {
    if (!help) return;
    if (isComparison) {
      const requirements = selectedRequirements().filter(requirement => requirement.expected != null);
      const policy = form.querySelector('#policy')?.value;
      help.textContent = requirements.length
        ? `${requirements.map(requirement => `${requirement.label}: ${requirement.expected.toLocaleString()} bases`).join(' · ')} · ${policy === 'center' ? 'center-crop/N-pad enabled' : 'strict lengths required'}.`
        : 'Input length is unknown or incompatible. Verified compatibility is unavailable.';
      return;
    }
    const option = model?.selectedOptions[0];
    const expected = Number(option?.dataset.length);
    if (!option) return;
    help.textContent = !Number.isFinite(expected) || expected <= 0
      ? option.dataset.lengthError || 'Input length is unknown or incompatible. Verified compatibility is unavailable.'
      : form.id === 'compare' && model.value === 'demo' && form.querySelector('[name="input_type"]')?.value !== 'vcf'
        ? `${option.dataset.label} · up to ${expected.toLocaleString()} bases; shorter inputs are center N-padded under the configured demo policy and effective inputs are recorded.`
        : isQc
          ? `${option.dataset.label} · checks compatibility against ${expected.toLocaleString()} bases per record. QC accepts other lengths.`
          : `${option.dataset.label} · requires ${expected.toLocaleString()} bases per record.`;
  }

  function validateAll() {
    updateModelHint();
    areas.forEach(validateArea);
  }

  model?.addEventListener('change', validateAll);
  form.querySelector('[name="input_type"]')?.addEventListener('change', validateAll);
  form.querySelectorAll('#model_a, #model_b, #policy').forEach(field => field.addEventListener('change', validateAll));
  areas.forEach(area => area.addEventListener('input', () => validateArea(area)));

  if (upload && !['compare', 'exploration-form'].includes(form.id)) upload.addEventListener('change', async () => {
    const file = upload.files[0];
    if (!file) return;
    try {
      if (file.size > 550000) throw new Error('Choose a text file under 550 KB.');
      const text = await file.text();
      if (upload.files[0] !== file) return;
      const target = upload.id === 'reference-file' ? document.getElementById('reference') : upload.id === 'alternate-file' ? document.getElementById('alternate') : (areas[0] || allAreas[0]);
      if (!target) return;
      target.value = text.replace(/^\uFEFF/, '');
      upload.value = '';
      target.dispatchEvent(new Event('input', { bubbles: true }));
      setMessages?.(upload, [`Loaded ${file.name} into the editor.`], 'info');
    } catch (error) {
      upload.value = '';
      setMessages?.(upload, [error.message], 'error');
    }
  });
  validateAll();
})();
