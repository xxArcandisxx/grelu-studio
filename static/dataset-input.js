(() => {
  const type = document.getElementById('kind');
  const update = () => {
    document.getElementById('reference-choice').hidden = type.value !== 'bed';
    document.getElementById('file').accept = type.value === 'bed' ? '.bed,.txt' : type.value === 'csv' ? '.csv,.txt' : '.fa,.fasta,.fna,.txt';
  };
  type.addEventListener('change', update);
  type.form.addEventListener('grelu-example-loaded', () => { type.value = 'fasta'; update(); });
  update();
})();
