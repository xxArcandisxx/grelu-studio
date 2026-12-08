(() => {
  const type = document.getElementById('input-type');
  const update = () => {
    const bed = type.value === 'bed';
    document.getElementById('reference-choice').hidden = !bed;
    document.getElementById('file').accept = bed ? '.bed,.txt' : '.fa,.fasta,.fna,.txt';
    document.querySelector('label[for="text"]').textContent = bed ? 'BED intervals' : 'DNA or FASTA';
    document.querySelector('label[for="file"]').textContent = bed ? 'Upload BED' : 'Upload FASTA';
  };
  type.addEventListener('change', update);
  type.form.addEventListener('grelu-example-loaded', () => { type.value = 'sequence'; update(); });
  update();
})();
