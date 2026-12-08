"""Local chr11 regression; human checkpoint inference is explicitly opt-in."""
import os
import unittest
from flask import Flask
from genomic_views import LOCAL_CHR11, normalize_genomic_input

HEADER = '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'
VCF = HEADER + 'chr11\t5227002\trs334\tT\tA,C,G\t.\tPASS\t.\n'


@unittest.skipUnless(LOCAL_CHR11.is_file(), 'Local chr11 reference unavailable')
class HumanReferenceRegression(unittest.TestCase):
    def rows(self):
        with Flask(__name__).app_context():
            rows, _ = normalize_genomic_input('vcf', 'hg38-chr11', VCF, 2114)
            bed, _ = normalize_genomic_input('bed', 'hg38-chr11', 'chr11\t5225944\t5228058\trs334_region\t0\t+', 2114)
        return rows, bed

    def test_local_chr11_extraction(self):
        rows, bed = self.rows()
        self.assertEqual(len(bed[0]['sequence']), 2114)
        self.assertEqual(rows[0]['reference'], bed[0]['sequence'])
        self.assertEqual([r['local_position'] for r in rows], [1058] * 3)
        self.assertEqual([r['alternate'][1057] for r in rows], list('ACG'))
        self.assertEqual(rows[0]['reference'][1057], 'T')

    @unittest.skipUnless(os.environ.get('GRELU_AUDIT_REAL_MODEL') == '1',
                         'Opt-in human checkpoint inference skipped to conserve WSL memory; set GRELU_AUDIT_REAL_MODEL=1')
    def test_genentech_checkpoint_predictions(self):
        from huggingface_hub import hf_hub_download
        from core.models import load_model
        from core.output_processing import predict_checked
        from core.sequences import aggregate
        checkpoint = hf_hub_download('Genentech/GM12878_dnase-model', 'model.ckpt',
            revision='9f2aaba3e04c5b7324a239c7af53fc4732cb2c3e', local_files_only=True)
        adapter, _ = load_model({'source': 'checkpoint', 'path': checkpoint, 'seq_len': 2114}, 'cpu', batch_size=1)
        rows, _ = self.rows()
        scores = aggregate(predict_checked(adapter, [rows[0]['reference']] + [r['alternate'] for r in rows]), 0)
        self.assertAlmostEqual(float(scores[0, 0]), 4.281106948852539, delta=1e-5)
        self.assertAlmostEqual(float(scores[1, 0]), 4.30686092376709, delta=1e-5)
        self.assertAlmostEqual(float(scores[1, 0] - scores[0, 0]), .02575397491455078, delta=1e-5)


if __name__ == '__main__':
    unittest.main()
