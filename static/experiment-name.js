(() => {
  const dialog = document.getElementById('experiment-name-dialog');
  const form = document.getElementById('experiment-name-form');
  const input = document.getElementById('experiment-name-input');
  const error = document.getElementById('experiment-name-error');
  const cancel = document.getElementById('experiment-name-cancel');
  const save = document.getElementById('experiment-name-save');
  const pending = [];
  let experimentId, previousFocus, busy = false;

  function open(id, title, manual) {
    experimentId = id;
    previousFocus = document.activeElement;
    input.value = title;
    error.textContent = '';
    error.hidden = true;
    cancel.textContent = manual ? 'Cancel' : 'Skip';
    save.textContent = manual ? 'Save' : 'Save Name';
    dialog.showModal();
    input.focus();
    input.select();
  }

  async function next() {
    if (busy || dialog.open || !pending.length) return;
    busy = true;
    const id = pending.shift();
    try {
      const data = new FormData();
      data.set('csrf_token', form.elements.csrf_token.value);
      const response = await fetch(`/experiments/${encodeURIComponent(id)}/name-prompt`, {method: 'POST', body: data});
      if (response.ok) {
        const result = await response.json();
        if (result.title !== null) open(id, result.title, false);
      }
    } catch (_) {
      // The saved result remains available even if the optional prompt cannot load.
    } finally {
      busy = false;
      if (!dialog.open) next();
    }
  }

  window.greluPromptExperiment = id => {
    if (id && !pending.includes(id)) { pending.push(id); next(); }
  };
  document.querySelectorAll('[data-new-experiment]').forEach(item => window.greluPromptExperiment(item.dataset.newExperiment));
  document.querySelectorAll('[data-rename-experiment]').forEach(button => button.addEventListener('click', () => {
    if (!dialog.open) open(button.dataset.renameExperiment, document.getElementById('saved-experiment-title').textContent, true);
  }));
  cancel.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { previousFocus?.focus(); next(); });
  input.addEventListener('input', () => { error.hidden = true; });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const title = input.value.trim();
    if (!title || [...title].length > 100 || /[\u0000-\u001f\u007f-\u009f]/.test(input.value)) {
      error.textContent = 'Enter a name of 1–100 characters without control characters.';
      error.hidden = false;
      input.focus();
      return;
    }
    save.disabled = true;
    try {
      const data = new FormData(form);
      data.set('title', title);
      const response = await fetch(`/experiments/${encodeURIComponent(experimentId)}/rename`, {method: 'POST', body: data});
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.error || 'Could not save the name. Please try again.');
      const heading = document.getElementById('saved-experiment-title');
      if (heading) { heading.textContent = result.title; document.title = `${result.title} · gReLU Studio`; }
      dialog.close();
    } catch (failure) {
      error.textContent = failure.message || 'Could not save the name. Please try again.';
      error.hidden = false;
      input.focus();
    } finally { save.disabled = false; }
  });
})();
