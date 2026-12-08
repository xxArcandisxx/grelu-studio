import csv
import io
import tempfile
import types
import unittest
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from unittest.mock import patch

from flask import Flask, abort, request

from core.genomic_transfer import prepare_transfer
from genomic_transfer_store import get_transfer, save_transfer


class GenomicTransferTests(unittest.TestCase):
    def setUp(self):
        self.ref = {'id': 'synthetic', 'name': 'Synthetic', 'assembly': 'synthetic', 'source': 'fixture'}
        self.bed = {'mode': 'bed', 'reference': self.ref, 'coordinate_policy': 'BED zero-based half-open',
                    'records': [{'id': 'bed_1', 'name': 'test', 'chrom': 'chrTest', 'start': 4, 'end': 8, 'strand': '+', 'sequence': 'ACGT'}]}
        self.vcf = {'mode': 'vcf', 'reference': self.ref, 'coordinate_policy': 'VCF POS 1-based',
                    'records': [{'id': 'vcf_1', 'variant_id': 'rs1', 'chrom': 'chrTest', 'pos': 8, 'start': 4, 'end': 10,
                                 'local_position': 4, 'ref': 'T', 'alt': 'A', 'reference': 'ACGTTT', 'alternate': 'ACGATT'},
                                {'id': 'vcf_2', 'variant_id': 'rs2', 'chrom': 'chrTest', 'pos': 9, 'start': 5, 'end': 11,
                                 'local_position': 4, 'ref': 'T', 'alt': 'C', 'reference': 'CGTTTG', 'alternate': 'CGTCTG'}]}

    def test_bed_qc(self):
        result = prepare_transfer(self.bed, 'qc')
        self.assertEqual(result['fields']['fasta'], '>bed_1\nACGT\n')
        self.assertEqual(result['provenance']['records'][0]['start'], 4)

    def test_vcf_pair_and_batch(self):
        pair = prepare_transfer(self.vcf, 'variants', 1)
        self.assertEqual(pair['fields'], {'reference': 'CGTTTG', 'alternate': 'CGTCTG'})
        self.assertEqual(pair['provenance']['records'][0]['pos'], 9)
        batch = prepare_transfer(self.vcf, 'batch-variants')
        rows = list(csv.DictReader(io.StringIO(batch['fields']['text'])))
        self.assertEqual([(row['variant_id'], row['pos'], row['ref'], row['alt']) for row in rows],
                         [('vcf_1', '4', 'T', 'A'), ('vcf_2', '4', 'T', 'C')])
        self.assertEqual([row['pos'] for row in batch['provenance']['records']], [8, 9])

    def test_wrong_destination_and_index(self):
        for preview, destination, index in [(self.bed, 'variants', 0), (self.vcf, 'qc', 0), (self.vcf, 'variants', 2)]:
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                prepare_transfer(preview, destination, index)

    def test_storage_owner_expiry_and_size(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'transfers.sqlite'
            payload = prepare_transfer(self.vcf, 'variants')
            key = save_transfer(path, 'session-a', payload, now=100)
            self.assertEqual(get_transfer(path, 'session-a', key, now=101), payload)
            self.assertIsNone(get_transfer(path, 'session-b', key, now=101))
            self.assertIsNone(get_transfer(path, 'session-a', key, now=1000))
            with self.assertRaises(ValueError): save_transfer(path, 'session-a', {'text': 'A' * 500001})

    def test_real_transfer_route_session_and_tampering(self):
        from genomic_views import genomic, read_transfer, matching_provenance
        with tempfile.TemporaryDirectory() as directory:
            app = Flask(__name__, instance_path=directory)
            app.secret_key = 'test-only-key'
            app.register_blueprint(genomic)
            app.config['TESTING'] = True
            lab = types.ModuleType('lab_views')
            lab.check_csrf = lambda: None if request.form.get('csrf_token') == 'ok' else abort(403)
            bed = {'csrf_token': 'ok', 'input_mode': 'bed', 'reference': 'synthetic', 'length': '12',
                   'text': 'chrTest\t4\t16\tdemo', 'destination': 'qc'}
            vcf = {**bed, 'input_mode': 'vcf', 'destination': 'variants',
                   'text': '##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nchrTest\t8\t.\tT\tA\t.\t.\t.\n'}
            with patch.dict('sys.modules', {'lab_views': lab}):
                client = app.test_client()
                self.assertEqual(client.post('/genomic-input/transfer', data={**bed, 'csrf_token': 'bad'}).status_code, 403)
                for data, expected in [(bed, 'qc'), (vcf, 'variants'), ({**vcf, 'destination': 'batch-variants'}, 'batch-variants')]:
                    response = client.post('/genomic-input/transfer', data=data)
                    self.assertEqual(response.status_code, 200)
                    url = urlsplit(response.json['url'])
                    self.assertEqual(url.path, '/' + expected)
                    token = parse_qs(url.query)['transfer'][0]
                    with client.session_transaction() as session:
                        owner = session['genomic_owner']
                    with app.test_request_context('/'):
                        from flask import session
                        session['genomic_owner'] = owner
                        transfer = read_transfer(token, expected)
                        self.assertIsNotNone(transfer)
                        self.assertIsNotNone(matching_provenance(token, expected, transfer['fields']))
                        changed = dict(transfer['fields'])
                        changed[next(iter(changed))] += 'A'
                        self.assertIsNone(matching_provenance(token, expected, changed))
                        session['genomic_owner'] = 'other'
                        self.assertIsNone(read_transfer(token, expected))
                    self.assertNotIn('ACGT', response.json['url'])


if __name__ == '__main__':
    unittest.main()
