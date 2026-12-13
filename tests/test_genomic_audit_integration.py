"""Real demo-model inference on tiny coordinate inputs, isolated history and reference."""
import io
import tempfile
import unittest
from pathlib import Path

from studio_web import app
from test_advanced import record
from core.genomic_inputs import IndexedFasta, extract_vcf
from core.sequences import one_hot
import numpy as np

HEADER = '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'
VCF = HEADER + 'c\t201\trs\tA\tC,G\t.\tPASS\t.\nc\t250\trs\tC\tT\t.\tPASS\t.\n'


class GenomicIntegration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = Path(self.temp.name) / 'ref.fa'
        path.write_text('>c\n' + 'ACGT' * 150 + '\n')
        Path(str(path) + '.fai').write_text('c\t600\t3\t600\t601\n')
        config = {'TESTING': True, 'ACCOUNT_DATABASE': str(Path(self.temp.name) / 'account.db'),
                  'HISTORY_DATABASE': str(Path(self.temp.name) / 'history.db'),
                  'GENOMIC_REFERENCES': {'fixture': {'path': str(path), 'assembly': 'test'}}}
        previous = {k: app.config.get(k) for k in config}
        app.config.update(config)
        self.addCleanup(app.config.update, previous)
        self.client = app.test_client()
        self.rows = extract_vcf(IndexedFasta(path), VCF, 200)

    def run_vcf(self, route, upload=False, text=VCF):
        data = {'model': 'demo', 'input_type': 'vcf', 'reference_genome': 'fixture'}
        if upload:
            data['file'] = (io.BytesIO(text.encode()), 'test.vcf')
        else:
            data['text' if route == 'batch-variants' else 'fasta'] = text
        response = self.client.post('/' + route, data=data)
        self.assertEqual(response.status_code, 200, response.text[:1000])
        return record(response)

    def test_batch_priority_association_scores_and_history_exports(self):
        batch = self.run_vcf('batch-variants', upload=True)
        priority = self.run_vcf('prioritize')
        self.assertEqual(len(batch['inputs']), 3)
        for row, variant in zip(self.rows, batch['results']['variants'], strict=True):
            pair = self.client.post('/api/compare', json={'model': 'demo', 'reference': row['reference'], 'alternate': row['alternate']}).json
            ref, alt = pair['results']['predictions']
            self.assertEqual(variant['variant_id'], row['analysis_id'])
            for track, effect in variant['effects'].items():
                self.assertAlmostEqual(effect, alt['scores'][track] - ref['scores'][track], places=6)
                candidate = next(e for e in priority['results']['comparisons'] if e['alternate'] == row['analysis_id'] and e['track'] == track)
                self.assertAlmostEqual(candidate['delta'], effect, places=6)
                self.assertEqual(candidate['pos'], row['pos'])
        for run in [batch, priority]:
            sid = run['saved_run_id']
            exported = self.client.get(f'/experiments/{sid}/record.json')
            self.assertEqual(exported.status_code, 200)
            self.assertEqual(exported.json['payload']['genomic_provenance'], run['genomic_provenance'])
            self.assertEqual(exported.json['form']['input_type'], 'vcf')
            report = self.client.get(f'/experiments/{sid}/report.html')
            self.assertEqual(report.status_code, 200)
            self.assertIn('Analysis ID', report.text)
            self.assertEqual(self.client.get(f'/experiments/{sid}').status_code, 200)
        ranked = batch['results']['ranked_variants']
        self.assertEqual([abs(r['top_effect']) for r in ranked], sorted([abs(r['top_effect']) for r in ranked], reverse=True))

    def test_multiallelic_independent_predictions_and_tensor(self):
        text = HEADER + 'c\t201\trs\tA\tC,G,T\t.\tPASS\t.\n'
        run = self.run_vcf('multi-allelic', upload=True, text=text)
        self.assertEqual(len(run['inputs']), 4)
        encoded = one_hot([r['sequence'] for r in run['inputs']], 200)
        self.assertEqual(encoded.shape, (4, 4, 200))
        np.testing.assert_array_equal(encoded.sum(axis=1), np.ones((4, 200)))
        for index, alt in enumerate('ACGT'):
            self.assertEqual(encoded[index, 'ACGT'.index(alt), 100], 1)
        self.assertNotIn('interactions', run['results'])

    def test_three_same_position_records_match_comma_alt_and_reject_other_positions(self):
        separate = HEADER + ''.join(f'c\t200\trs\tT\t{alt}\t.\tPASS\t.\n' for alt in 'ACG')
        comma = HEADER + 'c\t200\trs\tT\tA,C,G\t.\tPASS\t.\n'
        first = self.run_vcf('multi-allelic', text=separate)
        second = self.run_vcf('multi-allelic', text=comma)
        for result in (first,second):
            for track in result['model']['tasks']:
                comparisons = [row for row in result['results']['comparisons'] if row['track'] == track]
                self.assertEqual(len(comparisons),3)
            self.assertEqual(len({r['id'] for r in result['inputs']}),4)
        self.assertEqual(first['results']['comparisons'],second['results']['comparisons'])
        response = self.client.post('/multi-allelic',data={'model':'demo','input_type':'vcf',
            'reference_genome':'fixture','fasta':VCF})
        self.assertEqual(response.status_code,400)
        self.assertIn('one genomic position',response.text)

    def test_single_pair_workflows_reject_multiple_alternatives(self):
        response = self.client.post('/api/compare',json={'model':'demo','input_type':'vcf',
            'reference_genome':'fixture','vcf':VCF})
        self.assertEqual(response.status_code,400)
        self.assertIn('one VCF record with one ALT allele',response.json['error'])
        for text in [HEADER+'c\t201\trs\tA\tC,G,T\t.\tPASS\t.\n',VCF]:
            response = self.client.post('/allele-specific',data={'model':'demo','input_type':'vcf',
                'reference_genome':'fixture','fasta':text})
            self.assertEqual(response.status_code,400)
            self.assertIn('pair comparison',response.text)

    def test_bed_cardinality_and_rendered_coordinate_forms(self):
        for route in ('multi-allelic','prioritize','allele-specific','variants','qc','batch-variants',
                      'design','attribution','mutagenesis','motifs','pwm-scan','research/dataset','genomic-input'):
            response = self.client.get('/'+route)
            self.assertEqual(response.status_code,200,(route,response.text[:1000]))
            self.assertIn('name="input_mode"' if route == 'genomic-input' else 'name="input_type"' if route != 'research/dataset' else 'name="kind"',response.text)
            self.assertIn('coordinate-input.js',response.text)
        bed = 'c\t100\t300\tfirst\n'
        multiple = bed + 'c\t200\t360\tsecond\n'
        response = self.client.post('/qc',data={'model':'demo','input_type':'bed',
            'reference_genome':'fixture','fasta':multiple})
        self.assertEqual(response.status_code,200)
        self.assertEqual([r['length'] for r in record(response)['records']],[200,160])
        for route in ('attribution','design','mutagenesis'):
            for invalid in [multiple,'c\t100\t299\tshort\n']:
                response = self.client.post('/'+route,data={'model':'demo','input_type':'bed',
                    'reference_genome':'fixture','text':invalid})
                self.assertEqual(response.status_code,400,(route,response.text[:1000]))

    def test_batch_invalid_allele_fails_before_inference(self):
        from unittest.mock import patch
        with patch('engine.execute_platform_workflow', side_effect=AssertionError('invalid input reached inference')):
            response = self.client.post('/batch-variants', data={'model': 'demo', 'input_type': 'vcf',
                'reference_genome': 'fixture', 'text': VCF + 'c\t300\tbad\tA\t<DEL>\t.\t.\t.\n'})
            self.assertEqual(response.status_code, 400)


if __name__ == '__main__':
    unittest.main()
