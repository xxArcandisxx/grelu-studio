import unittest
from flask import Flask
from genomic_views import normalize_genomic_input


class DirectGenomicInputTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.context = self.app.app_context()
        self.context.push()

    def tearDown(self):
        self.context.pop()

    def test_bed_provenance_and_sequence(self):
        rows, provenance = normalize_genomic_input('bed', 'synthetic', 'chrTest\t4\t16\texample', 12)
        self.assertEqual(len(rows[0]['sequence']), 12)
        self.assertEqual(provenance['records'][0]['start'], 4)
        self.assertEqual(provenance['reference']['assembly'], 'synthetic')

    def test_vcf_identity_and_ref_validation(self):
        header = '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'
        rows, provenance = normalize_genomic_input('vcf', 'synthetic', header + 'chrTest\t8\trs1\tT\tA\t.\t.\t.\n', 12)
        self.assertEqual(rows[0]['local_position'], 7)
        self.assertEqual(provenance['records'][0]['variant_id'], 'rs1')
        with self.assertRaisesRegex(ValueError, 'REF'):
            normalize_genomic_input('vcf', 'synthetic', header + 'chrTest\t8\trs1\tA\tC\t.\t.\t.\n', 12)
        with self.assertRaises(ValueError):
            normalize_genomic_input('vcf', '/tmp/reference.fa', header, 12)


if __name__ == '__main__':
    unittest.main()
