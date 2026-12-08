"""Rendered form contracts and JavaScript unit checks; no browser automation."""
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from jinja2 import Environment, ChoiceLoader, DictLoader, FileSystemLoader, select_autoescape


class GenomicInterface(unittest.TestCase):
    def setUp(self):
        self.env = Environment(loader=ChoiceLoader([
            DictLoader({'base.html':'{% block content %}{% endblock %}{% block scripts %}{% endblock %}'}),
            FileSystemLoader('templates')]), autoescape=select_autoescape(['html']))
        self.env.globals['url_for'] = lambda *args, **kw: '/static/' + kw.get('filename','')
        self.common = dict(choices={'local':{'demo':'Compact CNN'},'lengths':{'demo':200},'length_errors':{},'zoo':[]},
            selected='demo', reference_choices={'hg38-chr11':{'name':'Local chr11','assembly':'hg38'}}, reference_id='hg38-chr11',
            result=None, error=None, csrf_token='test', values={}, preview=None, columns=[], rows=[], fasta='', mutations={},
            analysis_mode='manual', input_type='sequence', kind='fasta', references={},
            request=SimpleNamespace(form={}), config={})

    def render(self, template, **kw):
        return self.env.get_template(template).render(**{**self.common, **kw})

    def test_variant_form_requirements_and_server_labels(self):
        for mode, expected in [('multi-allelic','one locus, multiple alleles'),('prioritize','independent variants'),('allele-specific','one ALT allele')]:
            html = self.render('analysis.html',mode=mode,input_type='vcf')
            self.assertIn(expected, html)
            self.assertIn('Paste tab-delimited VCF', html)
            self.assertIn('accept=".vcf,.txt"', html)
            self.assertNotIn('VCF (one variant)', html)
        self.assertIn('one ALT allele', self.render('studio.html',mode='variants'))

    def test_bed_workflow_cardinalities_and_lengths(self):
        for mode in ('attribution','design','mutagenesis'):
            html = self.render('advanced.html',mode=mode,input_type='bed',values={})
            self.assertIn('One interval, exactly the selected model input length',html)
            self.assertIn('accept=".bed,.txt"',html)
        for mode in ('qc','motifs','dataset','pwm-scan'):
            html = self.render('genomic_controls.html',mode=mode,input_type='bed')
            self.assertIn('Up to 10 intervals', html)
            self.assertIn('different lengths', html)
        html = self.render('genomic_requirements.html',mode='genomic-input',input_type='bed')
        self.assertIn('each exactly the target sequence length',html)

    def test_batch_format_instructions_and_limits(self):
        html = self.render('advanced.html',mode='batch-variants',input_type='vcf',values={})
        self.assertIn('Up to 10 independent SNV alleles', html)
        self.assertIn('id="batch-csv-help" hidden',html)
        self.assertIn('accept=".vcf,.txt"',html)
        self.assertIn('Variants (VCF)',html)
        csv = self.render('advanced.html',mode='batch-variants',input_type='csv',values={})
        self.assertNotIn('id="batch-csv-help" hidden',csv)
        self.assertIn('placeholder="variant_id,sequence,pos,ref,alt"',csv)

    def test_genomic_identity_mapping_rendered(self):
        html = self.render('genomic_variant_ids.html',result={'genomic_provenance':{'input_type':'VCF','records':[
            {'id':'vcf_1','analysis_id':'vcf_1','variant_id':'rs1','chrom':'chr11','pos':5227002,'ref':'T','alt':'A'},
            {'id':'vcf_2','analysis_id':'vcf_2','variant_id':'rs1','chrom':'chr11','pos':5227002,'ref':'T','alt':'C'}]}})
        for value in ('Analysis ID','VCF ID','vcf_1','vcf_2','rs1','5227002'):
            self.assertIn(value,html)
        self.assertEqual(self.render('genomic_variant_ids.html',result={}).strip(),'')

    def test_javascript_unit_execution_and_syntax(self):
        node = shutil.which('node') or str(Path('.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'))
        if not Path(node).is_file(): self.skipTest('No JavaScript runtime installed')
        for path in ['static/coordinate-input.js','static/analysis.js','static/advanced.js','static/model-inputs.js','static/field-validation.js','static/studio.js','static/exploration.js']:
            result = subprocess.run([node,'--check',path],text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
        result = subprocess.run([node,'tests/check_coordinate_input.js'],text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('PASS:',result.stdout)


if __name__ == '__main__':
    unittest.main()
