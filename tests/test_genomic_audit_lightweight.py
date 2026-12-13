"""Small indexed fixtures; no models, browser, network or production state."""
import tempfile
import unittest
from pathlib import Path

from core.genomic_inputs import IndexedFasta, extract_bed, extract_vcf
from core.genomic_variants import comparison_records, independent_comparisons
from core.genomic_transfer import prepare_transfer

HEADER = '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'


class GenomicAudit(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = Path(self.temp.name) / 'ref.fa'
        path.write_text('>chrTest\nACGTTGCAGATTACAGCGTA\n')
        Path(str(path) + '.fai').write_text('chrTest\t20\t9\t20\t21\n')
        self.ref = IndexedFasta(path)

    def vcf(self, *records, length=6):
        return extract_vcf(self.ref, HEADER + '\n'.join(records), length)

    def test_multiple_alts_and_separate_positions(self):
        rows = self.vcf('chrTest\t8\trs1\tA\tC,G,T\t.\tPASS\t.',
                        'chrTest\t12\trs2\tT\tA\t.\tPASS\t.')
        self.assertEqual([r['alt'] for r in rows], list('CGTA'))
        self.assertEqual([r['allele_index'] for r in rows], [1, 2, 3, 1])
        self.assertNotEqual(rows[0]['reference'], rows[3]['reference'])
        for row in rows:
            self.assertEqual(len(row['alternate']), 6)
            self.assertEqual(row['alternate'][row['local_position'] - 1], row['alt'])
            self.assertEqual(sum(a != b for a, b in zip(row['reference'], row['alternate'])), 1)

    def test_duplicate_and_colliding_identifiers(self):
        rows = self.vcf('chrTest\t8\tvcf_2\tA\tC\t.\t.\t.',
                        'chrTest\t8\t.\tA\tG,T\t.\t.\t.',
                        'chrTest\t8\tvcf_1_reference\tA\tC\t.\t.\t.')
        records = comparison_records('prioritize', rows)
        self.assertEqual(len({r['id'] for r in records}), len(records))
        self.assertEqual(rows[0]['analysis_id'], 'vcf_2')
        # Exact repeated records are retained as independent candidates with unique IDs.
        duplicate = self.vcf(*(['chrTest\t8\trs\tA\tC\t.\t.\t.'] * 2))
        self.assertEqual([r['variant_id'] for r in duplicate], ['rs', 'rs'])
        self.assertNotEqual(duplicate[0]['analysis_id'], duplicate[1]['analysis_id'])

    def test_no_conflicting_combination(self):
        rows = self.vcf('chrTest\t8\t.\tA\tC,G\t.\t.\t.')
        records = comparison_records('multi-allelic', rows)
        self.assertEqual(len(records), 3)
        self.assertEqual([r['sequence'][3] for r in records], list('ACG'))
        with self.assertRaisesRegex(ValueError, 'one VCF allele'):
            comparison_records('allele-specific', rows)
        rows += self.vcf('chrTest\t12\t.\tT\tA\t.\t.\t.')
        with self.assertRaisesRegex(ValueError, 'one genomic position'):
            comparison_records('multi-allelic', rows)

    def test_ref_coordinates_and_unsupported_alleles(self):
        for pos, ref, alt in [(8,'C','A'), (0,'A','C'), (-1,'A','C'),
                              (1,'A','C'), (20,'A','C'), (8,'AA','C'),
                              (8,'A','<DEL>'), (8,'A','*'), (8,'A','.'),
                              (8,'A','AC'), (8,'A','N'), (8,'A','A'),
                              (8,'A','C,C'), (8,'A','C,')]:
            with self.subTest(pos=pos, ref=ref, alt=alt), self.assertRaises(ValueError):
                self.vcf(f'chrTest\t{pos}\t.\t{ref}\t{alt}\t.\t.\t.')
        for text in ['chrTest\t8\t.\tA\tC\t.\t.\t.', HEADER + 'chrTest 8 . A C . . .', HEADER + 'chrTest\t8']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                extract_vcf(self.ref, text, 6)

    def test_expansion_budget(self):
        ten = ['chrTest\t8\t.\tA\tC\t.\t.\t.'] * 10
        self.assertEqual(len(self.vcf(*ten)), 10)
        with self.assertRaisesRegex(ValueError, 'limit'):
            self.vcf(*ten, 'chrTest\t8\t.\tA\tG,T\t.\t.\t.')

    def test_bed_strands_and_variable_lengths(self):
        rows = extract_bed(self.ref, 'chrTest\t0\t4\tplus\t0\t+\nchrTest\t0\t4\tminus\t0\t-\nchrTest\t4\t10\tunknown\t0\t.\nchrTest\t0\t3', None)
        self.assertEqual([r['sequence'] for r in rows], ['ACGT', 'ACGT', 'TGCAGA', 'ACG'])
        minus = extract_bed(self.ref, 'chrTest\t4\t10\tx\t0\t-', None)[0]
        self.assertEqual(minus['sequence'], 'TCTGCA')
        for row in rows:
            self.assertEqual(len(row['sequence']), row['end'] - row['start'])
        for text in ['chrTest\t0\t0', 'chrTest\t2\t1', 'chrTest\t-1\t3',
                     'chrTest\t17\t21', 'chrOther\t0\t4', 'chrTest\t0\t4\tx\t0\tx']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                extract_bed(self.ref, text, None)
        with self.assertRaises(ValueError):
            extract_bed(self.ref, 'chrTest\t0\t4', 6)

    def test_bed_total_uses_actual_lengths(self):
        # A long final interval must not count all prior intervals at that length.
        path = Path(self.temp.name) / 'long.fa'
        path.write_text('>c\n' + 'A' * 20000 + '\n')
        Path(str(path) + '.fai').write_text('c\t20000\t3\t20000\t20001\n')
        text = '\n'.join(['c\t0\t1'] * 9 + ['c\t0\t20000'])
        self.assertEqual(sum(len(r['sequence']) for r in extract_bed(IndexedFasta(path), text, None)), 20009)

    def test_independent_signed_ranking_and_order_guard(self):
        rows = self.vcf('chrTest\t8\t.\tA\tC,G\t.\t.\t.')
        records = comparison_records('prioritize', rows)
        predictions = [{'id': r['id'], 'scores': {'t': value}, 'reverse_complement_scores': {'t': value}}
                       for r, value in zip(records, [10, 9, 20, 23])]
        effects = independent_comparisons(rows, predictions, records)
        self.assertEqual([e['delta'] for e in effects], [3, -1])
        self.assertEqual([e['alt'] for e in effects], ['G', 'C'])
        with self.assertRaisesRegex(ValueError, 'order'):
            independent_comparisons(rows, predictions[::-1], records)

    def test_transfer_retains_allele_identity(self):
        rows = self.vcf('chrTest\t8\trs1\tA\tC,G\t.\t.\t.')
        transfer = prepare_transfer({'mode': 'vcf', 'records': rows, 'reference': {'id': 'fixture', 'assembly': 'test'}}, 'batch-variants')
        self.assertIn('vcf_1,', transfer['fields']['text'])
        self.assertEqual(transfer['provenance']['records'][1]['allele_index'], 2)
        self.assertEqual(transfer['provenance']['records'][1]['variant_id'], 'rs1')


if __name__ == '__main__':
    unittest.main()
