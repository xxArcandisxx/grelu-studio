// Small, field-local validation UI. Server-side validation remains authoritative.
(() => {
  let nextId = 0;
  const containers = new WeakMap();

  function hostFor(field) {
    return field.closest('.field') || field;
  }

  function ensure(field) {
    if (!field || !field.form) return null;
    let container = containers.get(field);
    if (container) return container;
    container = document.createElement('div');
    container.className = 'field-validation';
    container.hidden = true;
    container.id = `field-validation-${field.id || nextId++}`;
    container.setAttribute('role', 'alert');
    container.setAttribute('aria-live', 'assertive');
    hostFor(field).after(container);
    const describedBy = (field.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
    if (!describedBy.includes(container.id)) describedBy.push(container.id);
    field.setAttribute('aria-describedby', describedBy.join(' '));
    containers.set(field, container);
    return container;
  }

  function setMessages(field, messages, kind = 'error') {
    const container = ensure(field);
    if (!container) return;
    const unique = [...new Set((Array.isArray(messages) ? messages : [messages]).filter(Boolean))];
    container.replaceChildren(...unique.map(message => {
      const line = document.createElement('div');
      line.className = 'field-validation-message';
      line.textContent = message;
      return line;
    }));
    container.classList.toggle('is-error', kind === 'error');
    container.classList.toggle('is-warning', kind === 'warning');
    container.classList.toggle('is-info', kind === 'info');
    container.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    container.setAttribute('aria-live', kind === 'error' ? 'assertive' : 'polite');
    container.hidden = unique.length === 0;
  }

  function clearMessages(field) {
    setMessages(field, []);
  }

  window.greluSetFieldMessages = setMessages;
  window.greluClearFieldMessages = clearMessages;

  for (const form of document.forms) {
    form.addEventListener('invalid', event => {
      const field = event.target;
      if (field instanceof HTMLInputElement || field instanceof HTMLSelectElement || field instanceof HTMLTextAreaElement) {
        const existing = containers.get(field);
        if (existing && !existing.hidden) return;
        setMessages(field, [field.validationMessage || 'Check this field.']);
      }
    }, true);
    for (const field of form.querySelectorAll('input, select, textarea')) {
      ensure(field);
      const clearIfValid = () => {
        if (field.validity.valid) clearMessages(field);
      };
      field.addEventListener('input', clearIfValid);
      field.addEventListener('change', clearIfValid);

      // Forms that keep the selected file for the server still get local upload
      // feedback here. Dedicated editors (FASTA/matrix loaders) own their file
      // handling and are intentionally left to their existing scripts.
      if (field.type === 'file' && !field.dataset.loadTarget &&
          !['reference-file', 'alternate-file'].includes(field.id) && !form.querySelector('#model')) {
        field.addEventListener('change', async () => {
          const file = field.files?.[0];
          if (!file) return;
          const configuredLimit = Number(field.dataset.maxBytes);
          const limit = Number.isFinite(configuredLimit) && configuredLimit > 0 ? configuredLimit : field.id === 'picture' ? 400000 : 550000;
          try {
            if (file.size > limit) throw new Error(`Choose a file under ${(limit / 1000).toFixed(0)} KB.`);
            await file.slice(0, 1).arrayBuffer();
            setMessages(field, [`Selected ${file.name}. It will be validated when submitted.`], 'info');
          } catch (error) {
            setMessages(field, [error.message || 'The selected file could not be read.'], 'error');
          }
        });
      }
    }

    const upload = form.querySelector('input[type="file"]');
    const textArea = form.querySelector('textarea');
    if (upload && textArea && !form.querySelector('#model') && !upload.dataset.loadTarget) {
      const syncRequiredSource = () => {
        // A selected server-side upload satisfies the same source requirement
        // without changing how the backend receives the file.
        textArea.required = !upload.files?.length;
        textArea.setCustomValidity('');
        if (textArea.value.trim() || upload.files?.length) clearMessages(textArea);
      };
      textArea.addEventListener('input', syncRequiredSource);
      upload.addEventListener('change', syncRequiredSource);
    }
  }
})();
