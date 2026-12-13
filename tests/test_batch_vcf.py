"""Batch CSV/VCF HTTP and JavaScript unit checks; no browser launch."""
import csv
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from html.parser import HTMLParser
from unittest.mock import patch

from studio_web import app
from advanced_views import variant_example
from core.genomic_inputs import IndexedFasta, extract_vcf
from test_advanced import record

HEADER = '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'
VCF = HEADER + 'c\t201\trs\tA\tC,G\t.\tPASS\t.\nc\t250\trs\tC\tT\t.\tPASS\t.\n'


class BatchVcfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / 'ref.fa'
        path.write_text('>c\n' + 'ACGT' * 150 + '\n')
        Path(str(path) + '.fai').write_text('c\t600\t3\t600\t601\n')
        config = {'TESTING': True, 'ACCOUNT_DATABASE': self.tmp.name+'/accounts.db',
                  'HISTORY_DATABASE': self.tmp.name+'/history.db',
                  'GENOMIC_REFERENCES': {'fixture': {'path': str(path), 'name': 'Test genome', 'assembly': 'test'}}}
        previous = {key: app.config.get(key) for key in config}
        app.config.update(config)
        self.addCleanup(app.config.update, previous)
        self.client = app.test_client()
        self.rows = extract_vcf(IndexedFasta(path), VCF, 200)

    def post(self, text, kind=None, upload=False):
        data = {'model': 'demo', 'shuffles': '0'}
        if kind is not None: data.update(input_type=kind, reference_genome='fixture')
        if upload: data['file'] = (io.BytesIO(('\ufeff'+text).encode()), 'input.vcf' if kind == 'vcf' else 'input.csv')
        else: data['text'] = text
        response = self.client.post('/batch-variants', data=data)
        self.assertEqual(response.status_code, 200, response.text[:1000])
        return response, record(response)

    def test_rendered_form_exposes_csv_vcf_and_reference(self):
        response = self.client.get('/batch-variants')
        self.assertEqual(response.status_code, 200)
        class Fields(HTMLParser):
            def __init__(self): super().__init__(); self.items=[]
            def handle_starttag(self, tag, attrs): self.items.append((tag,dict(attrs)))
        fields=Fields(); fields.feed(response.text)
        self.assertTrue(any(tag=='select' and attrs.get('name')=='input_type' for tag,attrs in fields.items))
        self.assertTrue(any(tag=='option' and attrs.get('value')=='vcf' and 'disabled' not in attrs for tag,attrs in fields.items))
        self.assertTrue(any(tag=='option' and attrs.get('value')=='csv' and 'selected' in attrs for tag,attrs in fields.items))
        self.assertTrue(any(tag=='select' and attrs.get('name')=='reference_genome' for tag,attrs in fields.items))
        self.assertIn('/static/batch-input.js',response.text)
        self.assertIn('Test genome',response.text)

    def test_csv_paste_upload_and_legacy_default_unchanged(self):
        text=variant_example(200)
        outcomes=[]
        for kind,upload in [(None,False),('csv',False),(None,True),('csv',True)]:
            _,result=self.post(text,kind,upload)
            outcomes.append(result)
            self.assertNotIn('genomic_provenance',result)
            saved=self.client.get('/experiments/'+result['saved_run_id']+'/record.json').json
            self.assertEqual(saved['form']['text'],text)
            self.assertNotIn('input_type',saved['form'])
        for result in outcomes[1:]:
            self.assertEqual(result['inputs'],outcomes[0]['inputs'])
            self.assertEqual(result['results']['variants'],outcomes[0]['results']['variants'])

    def test_vcf_paste_upload_matches_explicit_csv_and_saves_replay(self):
        stream=io.StringIO()
        writer=csv.writer(stream,lineterminator='\n')
        writer.writerow(['variant_id','sequence','pos','ref','alt'])
        for row in self.rows:
            writer.writerow([row['analysis_id'],row['reference'],row['local_position'],row['ref'],row['alt']])
        _,expected=self.post(stream.getvalue(),'csv')
        self.assertNotEqual(self.rows[0]['reference'],self.rows[2]['reference'])
        for upload in (False,True):
            response,result=self.post(VCF,'vcf',upload)
            self.assertIn('accept=".vcf,.txt"',response.text)
            self.assertIn('id="batch-csv-help" hidden',response.text)
            self.assertEqual(len(result['inputs']),3)
            self.assertEqual(result['results']['variants'],expected['results']['variants'])
            self.assertEqual([r['alt'] for r in result['genomic_provenance']['records']],list('CGT'))
            saved=self.client.get('/experiments/'+result['saved_run_id']+'/record.json').json
            self.assertEqual(saved['form']['text'],VCF)
            self.assertEqual(saved['form']['input_type'],'vcf')
            self.assertEqual(saved['form']['reference_genome'],'fixture')
            self.assertEqual(saved['payload']['genomic_provenance'],result['genomic_provenance'])
            replay=self.client.post('/batch-variants',data=saved['form'])
            self.assertEqual(replay.status_code,200)
            self.assertEqual(record(replay)['results']['variants'],result['results']['variants'])
            self.assertEqual(self.client.get('/experiments/'+result['saved_run_id']+'/report.html').status_code,200)

    def test_invalid_vcf_and_size_limit_do_not_reach_inference(self):
        with patch('engine.execute_platform_workflow',side_effect=AssertionError('invalid input reached model')):
            for text in (VCF.replace('A\tC,G','T\tC,G'),HEADER+'c\t201\t.\tA\t<DEL>\t.\t.\t.',
                         HEADER+'\n'.join(['c\t201\t.\tA\tC,G,T\t.\t.\t.']*4)):
                response=self.client.post('/batch-variants',data={'model':'demo','input_type':'vcf','reference_genome':'fixture','text':text})
                self.assertEqual(response.status_code,400)
            response=self.client.post('/batch-variants',data={'model':'demo','input_type':'vcf','file':(io.BytesIO(b'x'*100001),'large.vcf')})
            self.assertEqual(response.status_code,400)
            self.assertIn('100,000 bytes',response.text)

    def test_batch_javascript_switches_and_preserves_editor(self):
        node=shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).is_file(): self.skipTest('JavaScript runtime unavailable')
        result=subprocess.run([node,'tests/check_batch_input.js'],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__': unittest.main()
