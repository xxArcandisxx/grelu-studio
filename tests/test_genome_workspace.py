"""Unified rendered interface, secure services and existing analysis integration."""
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch

from studio_web import app
import test_custom_genomes as fixtures
from core.genomic_inputs import IndexedFasta, extract_bed
from core.sequences import revcomp
from test_advanced import record


class GenomeWorkspaceTests(unittest.TestCase):
    setUp = fixtures.CustomGenomeTests.setUp
    upload = fixtures.CustomGenomeTests.upload
    create = fixtures.CustomGenomeTests.create
    metadata = fixtures.CustomGenomeTests.metadata

    def preview(self, **values):
        return self.client.post('/genomic-input/preview', data={
            'csrf_token': self.csrf, 'input_mode': 'bed', 'reference': 'synthetic', **values})

    def test_rendered_sections_navigation_and_compatibility(self):
        for url in ('/genome-workspace', '/genomic-input', '/my-genomes'):
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200, page.text)
            self.assertIn('<h1>Genome Workspace</h1>', page.text)
            self.assertEqual(page.text.count('role="tab"'), 3)
            self.assertEqual(page.text.count('id="genomic-form"'), 1)
            for value in ('manual', 'bed', 'vcf'):
                self.assertIn('value="'+value+'"', page.text)
            self.assertIn('Installed references', page.text)
            self.assertIn('Synthetic reference', page.text)
            self.assertIn('data-load-genome-example=', page.text)
            self.assertIn('action="/my-genomes"', page.text)
            self.assertIn('>Upload Genome</button>', page.text)
            self.assertNotIn('Loads a synthetic 2-contig', page.text)
            nav = re.search(r'<nav class="primary".*?</nav>', page.text, re.S).group(0)
            self.assertEqual(nav.count('href="/genome-workspace"'), 1)
            self.assertNotIn('href="/my-genomes"', nav)
            self.assertNotIn('href="/genomic-input"', nav)
        self.assertEqual(self.client.get('/genome-workspace/references/synthetic/contigs').json['contigs'][0]['name'], 'chrTest')

    def test_private_reference_details_metadata_and_legacy_endpoints(self):
        identifier = self.create()
        page = self.client.get('/my-genomes/'+identifier)
        self.assertEqual(page.status_code, 200)
        for text in ('Indexed FASTA SHA-256', 'Original upload SHA-256', 'chrOne', 'chrTwo', 'Type DELETE'):
            self.assertIn(text, page.text)
        self.assertIn('value="'+identifier+'" selected', page.text)
        self.assertEqual(self.client.get('/my-genomes/'+identifier+'/contigs').status_code, 200)
        self.assertEqual(self.client.get('/genome-workspace/references/'+identifier+'/contigs').status_code, 200)
        self.assertNotIn(self.tmp.name, page.text)
        other = app.test_client()
        self.assertNotIn(identifier, other.get('/genome-workspace').text)
        for url in ('/my-genomes/'+identifier, '/genome-workspace?genome='+identifier,
                    '/genome-workspace/references/'+identifier+'/contigs'):
            self.assertEqual(other.get(url).status_code, 404)
        self.assertNotIn('Delete genome', self.client.get('/genome-workspace').text)

    def test_manual_both_strands_and_multicontig_bed_upload_exact_sequences(self):
        identifier = self.create()
        for strand in ('+', '-'):
            response = self.preview(input_mode='manual', reference=identifier, chrom='chrTwo', start='0', end='9', strand=strand)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json['records'][0]['sequence'], 'TTGCAACCN' if strand == '+' else revcomp('TTGCAACCN'))
            self.assertEqual(response.json['reference']['upload_sha256'], self.metadata(identifier)['upload_sha256'])
        bed = 'chrOne\t100\t300\tfirst\t0\t+\nchrTwo\t0\t9\tsecond\t0\t-'
        response = self.preview(reference=identifier, file=(io.BytesIO(bed.encode()), 'regions.bed'))
        self.assertEqual(response.status_code, 200, response.json)
        rows = response.json['records']
        self.assertEqual([len(row['sequence']) for row in rows], [200, 9])
        self.assertEqual([row['name'] for row in rows], ['first', 'second'])
        self.assertEqual(rows[1]['sequence'], revcomp('TTGCAACCN'))
        self.assertNotIn('mutagenesis', response.json['analysis_links'])
        self.assertIn('motifs', response.json['analysis_links'])
        self.assertIn('genomic_provenance', response.json)

    def test_installed_extraction_and_all_bed_destination_prefills(self):
        with patch('core.models.load_model', side_effect=AssertionError('Preparation must not run inference')):
            response = self.preview(input_mode='manual', chrom='chrTest', start='4', end='16', strand='-')
            self.assertEqual(response.status_code, 200, response.json)
            expected = extract_bed(IndexedFasta('tests/fixtures/genomic_synthetic.txt'), 'chrTest\t4\t16\tregion\t0\t-', None)
            self.assertEqual(response.json['records'], expected)
            self.assertEqual(set(response.json['analysis_links']), {'motifs', 'pwm-scan', 'research/dataset', 'design', 'attribution', 'mutagenesis'})
            for destination in response.json['analysis_links'].values():
                page = self.client.get(destination['url'])
                self.assertEqual(page.status_code, 200, destination)
                self.assertIn('value="synthetic" selected', page.text)
                self.assertIn('chrTest\t4\t16\tregion\t0\t-', page.text)

    def test_vcf_upload_reference_validation_transfer_and_original_api(self):
        vcf = fixtures.HEADER+'chrTest\t8\trsTest\tT\tA,C\t.\tPASS\t.\n'
        response = self.preview(input_mode='vcf', length='12', file=(io.BytesIO(vcf.encode()), 'test.vcf'))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual([row['alt'] for row in response.json['records']], ['A','C'])
        self.assertEqual(response.json['analysis_links'], {})
        wrong = vcf.replace('\tT\tA,C', '\tA\tC')
        self.assertEqual(self.preview(input_mode='vcf', length='12', text=wrong).status_code, 400)
        for destination in ('variants', 'batch-variants'):
            transfer = self.client.post('/genomic-input/transfer', data={'csrf_token':self.csrf, 'input_mode':'vcf',
                'reference':'synthetic', 'length':'12', 'text':vcf, 'destination':destination, 'variant_index':'1'})
            self.assertEqual(transfer.status_code, 200, transfer.json)
            page = self.client.get(transfer.json['url'])
            self.assertEqual(page.status_code, 200)
            self.assertIn('value="synthetic" selected', page.text)
            self.assertIn('rsTest', page.text)
        self.assertEqual(self.preview(input_mode='vcf', text=vcf).status_code, 400)

    def test_invalid_inputs_csrf_and_model_length_remain_enforced(self):
        for fields in ({'input_mode':'manual','chrom':'missing','start':'0','end':'2'},
                       {'input_mode':'manual','chrom':'chrTest','start':'5','end':'2'},
                       {'input_mode':'manual','chrom':'chrTest','start':'0','end':'2','strand':'bad'},
                       {'text':'chrTest\t4\t16','length':'10'}, {'text':'chrTest\t0\t999999'},
                       {'reference':'custom-unavailable','text':'chrTest\t4\t16'}):
            self.assertEqual(self.preview(**fields).status_code, 400, fields)
        self.assertEqual(self.preview(csrf_token='wrong', text='chrTest\t4\t16').status_code, 400)
        identifier = self.create()
        response = self.client.post('/mutagenesis',data={'model':'demo', 'input_type':'bed', 'reference_genome':identifier,
            'text':'chrOne\t0\t199', 'start':'101','end':'102','target':'0'})
        self.assertEqual(response.status_code, 400)

    def test_example_workspace_to_analysis_save_delete_and_missing_reference(self):
        example = self.client.get('/my-genomes/example').json
        fasta = self.client.get(example['url']); self.addCleanup(fasta.close)
        identifier = self.create(fasta.data)
        response = self.preview(input_mode='manual', reference=identifier, chrom='chrDemoSmall', start='0', end='200', strand='+')
        self.assertEqual(response.status_code, 200, response.json)
        large = self.preview(input_mode='manual', reference=identifier, chrom='chrDemoLarge', start='100', end='2214', strand='-')
        self.assertEqual(large.status_code, 200, large.json)
        self.assertEqual(len(large.json['records'][0]['sequence']), 2114)
        page = self.client.get(response.json['analysis_links']['mutagenesis']['url'])
        self.assertEqual(page.status_code, 200)
        self.assertIn(identifier, page.text)
        settings = {'model':'demo','start':'101','end':'102','target':'0'}
        genomic = record(self.client.post('/mutagenesis', data={**settings,'input_type':'bed','reference_genome':identifier,'text':'chrDemoSmall\t0\t200\tregion\t0\t+'}))
        direct = record(self.client.post('/mutagenesis', data={**settings,'text':response.json['records'][0]['sequence']}))
        self.assertEqual(genomic['results'], direct['results'])
        sid = genomic['saved_run_id']
        snapshot = self.client.get('/experiments/'+sid+'/record.json').json
        self.assertEqual(self.client.post('/my-genomes/'+identifier+'/delete',data={'csrf_token':self.csrf,'confirm':'DELETE'}).status_code, 303)
        self.assertEqual(self.client.get('/experiments/'+sid+'/record.json').status_code, 200)
        missing = self.client.post('/mutagenesis', data=snapshot['form'])
        self.assertEqual(missing.status_code, 400)
        self.assertIn('unavailable or deleted', missing.text)

    def test_workspace_javascript_tabs_state_and_syntax(self):
        node = shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).is_file(): self.skipTest('JavaScript runtime unavailable')
        for path in ('static/genome-workspace.js','static/genomic_input.js','static/my-genomes.js'):
            result = subprocess.run([node,'--check',path],capture_output=True,text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        for script in ('tests/check_genome_workspace.js', 'tests/check_genome_preview.js'):
            result = subprocess.run([node,script],capture_output=True,text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__': unittest.main()
