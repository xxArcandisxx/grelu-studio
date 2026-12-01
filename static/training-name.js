(() => {
  const field = document.getElementById('model-name');
  const names = JSON.parse(document.getElementById('existing-model-names').textContent);
  const validate = () => {
    const name = field.value.trim();
    let message = '';
    if (/[\u0000-\u001f\u007f-\u009f]/.test(field.value)) message = 'Model names must not contain control characters.';
    else if (!name || [...name].length > 80) message = 'Enter a model name between 1 and 80 characters.';
    else if (names.some(existing => existing.trim().toLowerCase() === name.toLowerCase())) message = 'A model with this name already exists.';
    field.setCustomValidity(message);
    window.greluSetFieldMessages?.(field, message ? [message] : []);
  };
  field.addEventListener('input', () => {
    const serverError = document.getElementById('model-name-error');
    if (serverError) serverError.hidden = true;
    validate();
  });
  field.form.addEventListener('submit', event => {
    validate();
    if (!field.validity.valid) { event.preventDefault(); field.reportValidity(); }
  });
})();
