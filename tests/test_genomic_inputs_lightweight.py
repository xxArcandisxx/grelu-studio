import tempfile
import unittest
import types
from pathlib import Path
from unittest.mock import patch

from flask import Flask, abort, request

from core.genomic_inputs import IndexedFasta, extract_bed, extract_vcf


class GenomicInputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / 'ref.fa'
        path.write_bytes(b'>chrTest\nACGTACGT\nTTGCAACC\n')
        Path(str(path) + '.fai').write_text('chrTest\t16\t9\t8\t9\n')
        self.ref = IndexedFasta(path)
        self.header = '##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'

    def test_bed_coordinates_and_edges(self):
        rows = extract_bed(self.ref, 'chrTest\t6\t10\tregion\n', 4)
        self.assertEqual(rows[0]['sequence'], 'GTTT')
        self.assertEqual((rows[0]['start'], rows[0]['end']), (6, 10))
        self.assertEqual(extract_bed(self.ref, 'chrTest\t12\t16', 4)[0]['sequence'], 'AACC')
        for record in ('chrTest\t-1\t3', 'chrTest\t13\t17', 'chrMissing\t0\t4', 'chrTest\t0\t3'):
            with self.subTest(record=record), self.assertRaises(ValueError):
                extract_bed(self.ref, record, 4)

    def test_vcf_window_allele_and_boundaries(self):
        row = extract_vcf(self.ref, self.header + 'chrTest\t8\trs1\tT\tA\t.\t.\t.\n', 6)[0]
        self.assertEqual((row['start'], row['end'], row['local_position']), (4, 10, 4))
        self.assertEqual((row['reference'], row['alternate']), ('ACGTTT', 'ACGATT'))
        for record in ('chrTest\t8\t.\tA\tC\t.\t.\t.', 'chrTest\t8\t.\tT\tAA\t.\t.\t.',
                       'chrTest\t1\t.\tA\tC\t.\t.\t.',
                       'chrTest\t16\t.\tC\tA\t.\t.\t.'):
            with self.subTest(record=record), self.assertRaises(ValueError):
                extract_vcf(self.ref, self.header + record, 6)
        with self.assertRaises(ValueError): extract_vcf(self.ref, 'chrTest\t8\t.\tT\tA', 6)

    def test_odd_window_and_input_limits(self):
        row = extract_vcf(self.ref, self.header + 'chrTest\t8\t.\tT\tC\t.\t.\t.', 5)[0]
        self.assertEqual((row['start'], row['end'], row['local_position']), (5, 10, 3))
        self.assertEqual((row['reference'], row['alternate']), ('CGTTT', 'CGCTT'))
        ten = '\n'.join('chrTest\t0\t4' for _ in range(10))
        self.assertEqual(len(extract_bed(self.ref, ten, 4)), 10)
        with self.assertRaises(ValueError): extract_bed(self.ref, ten + '\nchrTest\t0\t4', 4)
        variants = self.header + '\n'.join('chrTest\t8\t.\tT\tA\t.\t.\t.' for _ in range(10))
        self.assertEqual(len(extract_vcf(self.ref, variants, 6)), 10)
        with self.assertRaises(ValueError): extract_bed(self.ref, 'x' * 100_001, 4)

    def test_index_integrity(self):
        path = Path(self.tmp.name) / 'bad.fa'
        path.write_bytes(b'>chrTest\nACGTACGT\nTTGCAACC\n')
        with self.assertRaises(ValueError): IndexedFasta(path)
        index = Path(str(path) + '.fai')
        for content in ('other\t16\t9\t8\t9\n', 'chrTest\t16\t9\t7\t8\n', 'chrTest\t1000\t9\t8\t9\n'):
            index.write_text(content)
            with self.subTest(content=content), self.assertRaises(ValueError): IndexedFasta(path)

    def test_local_chr11_is_registered_without_environment_configuration(self):
        from genomic_views import normalize_genomic_input, references
        app = Flask(__name__)
        path = Path(self.tmp.name) / 'ref.fa'
        with patch('genomic_views.LOCAL_CHR11', path), patch.dict('os.environ', {}, clear=True), app.app_context():
            self.assertIn('hg38-chr11', references())
            rows, provenance = normalize_genomic_input('bed', 'hg38-chr11', 'chrTest\t4\t8', 4)
            self.assertEqual(rows[0]['sequence'], 'ACGT')
            self.assertIn('not independently verified', provenance['reference']['source'])
            self.assertIn('synthetic', references())
            app.config['GENOMIC_REFERENCES'] = {'hg38-chr11': {'name': 'Override', 'assembly': 'test', 'path': str(path)}}
            self.assertEqual(references()['hg38-chr11']['name'], 'Override')
        with patch('genomic_views.LOCAL_CHR11', Path(self.tmp.name) / 'missing.fa'), app.app_context():
            app.config.pop('GENOMIC_REFERENCES', None)
            self.assertNotIn('hg38-chr11', references())

    def test_synthetic_preview_and_csrf(self):
        from genomic_views import genomic
        app = Flask(__name__)
        app.config['TESTING'] = True
        app.register_blueprint(genomic)
        lab = types.ModuleType('lab_views')
        lab.check_csrf = lambda: None if request.form.get('csrf_token') == 'ok' else abort(403)
        with patch.dict('sys.modules', {'lab_views': lab}):
            client = app.test_client()
            form = {'csrf_token': 'ok', 'reference': 'synthetic', 'length': '12',
                    'input_mode': 'bed', 'text': 'chrTest\t4\t16\tdemo_region'}
            response = client.post('/genomic-input/preview', data=form)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['records'][0]['sequence'], 'ACGTTTGCAACC')
            self.assertEqual(response.json['reference']['assembly'], 'synthetic')
            form.update(input_mode='vcf', text=self.header + 'chrTest\t8\t.\tT\tA\t.\t.\t.')
            row = client.post('/genomic-input/preview', data=form).json['records'][0]
            self.assertEqual((row['reference'], row['alternate'], row['local_position']),
                             ('CGTACGTTTGCA', 'CGTACGATTGCA', 7))
            form['csrf_token'] = 'bad'
            self.assertEqual(client.post('/genomic-input/preview', data=form).status_code, 403)
            form.update(csrf_token='ok', reference='/etc/passwd')
            self.assertEqual(client.post('/genomic-input/preview', data=form).status_code, 400)


if __name__ == '__main__':
    unittest.main()
