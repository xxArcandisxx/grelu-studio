"""Example preparation using fake registry entries, with no checkpoint access."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from core.dna_inputs import parse_records, parse_single
from example_views import build_example
from variant_views import build_two_mutations, validate_pairs


class MultiAllelicExamples(unittest.TestCase):
    def setUp(self):
        studio = types.ModuleType('studio_web')
        studio.MODELS = {'demo': {'source': 'demo', 'seq_len': 200},
                         'gm': {'source': 'checkpoint', 'seq_len': 2114},
                         'other': {'source': 'demo', 'seq_len': 2114}}
        studio.PROVENANCE = {'gm': {'model_id': 'Genentech/GM12878_dnase-model'},
                             'other': {'model_id': 'unrelated'}}
        studio.ZOO_MODELS = []
        studio.resolve_model = lambda key: key if key in studio.MODELS else None
        studio.model_choices = lambda: (_ for _ in ()).throw(AssertionError('unexpected model loading'))
        self.studio = studio
        self.modules = patch.dict(sys.modules, {'studio_web': studio})
        self.modules.start()
        self.length = patch('core.model_lengths.required_length', side_effect=AssertionError('checkpoint must not be read'))
        self.length.start()

    def tearDown(self):
        self.length.stop()
        self.modules.stop()

    def test_manual_and_builder_use_identical_sequences(self):
        for selected in ('demo', 'gm', 'other'):
            with self.subTest(selected=selected):
                manual = build_example('multi-allelic', {'model': selected, 'analysis_mode': 'manual'})
                builder = build_example('multi-allelic', {'model': selected, 'analysis_mode': 'builder'})
                self.assertEqual(manual['fields']['model'], 'gm')
                self.assertEqual(builder['fields']['model'], 'gm')
                self.assertIn('2,114-bp pretrained model', builder['message'])
                rows = parse_records(manual['fields']['fasta'])
                self.assertEqual([r['id'] for r in rows], ['reference', 'mutation_A', 'mutation_B', 'mutation_AB'])
                self.assertTrue(all(len(r['sequence']) == 2114 for r in rows))
                reference = parse_single(builder['fields']['fasta'])
                self.assertEqual((reference[1057], reference[1060]), ('A', 'C'))
                mutations = [{key: builder['fields'][f'{letter}_{key}'] for key in ('position', 'ref', 'alt')} for letter in ('a', 'b')]
                self.assertEqual(mutations, [{'position': '1058', 'ref': 'A', 'alt': 'C'}, {'position': '1061', 'ref': 'C', 'alt': 'T'}])
                generated = build_two_mutations(reference, *mutations)
                self.assertEqual(rows, generated)
                self.assertEqual([sum(a != b for a, b in zip(reference, r['sequence'])) for r in rows], [0, 1, 1, 2])
                validate_pairs('multi-allelic', rows)
                self.assertEqual(build_example('multi-allelic', {'model': selected})['fields'], manual['fields'])

    def test_unavailable_wrong_identity_and_invalid_mode(self):
        self.studio.MODELS.pop('gm')
        with self.assertRaisesRegex(ValueError, 'No verified Genentech'):
            build_example('multi-allelic', {'model': 'demo'})
        with self.assertRaisesRegex(ValueError, 'valid multi-allelic'):
            build_example('multi-allelic', {'analysis_mode': 'invalid'})

    def test_changed_fixture_is_rejected(self):
        with patch('core.dna_inputs.parse_single', return_value='A' * 2114):
            with self.assertRaisesRegex(ValueError, 'expected length and mutation bases'):
                build_example('multi-allelic', {'model': 'demo'})

    def test_verified_startup_checkpoint_and_api_response(self):
        from example_views import example_inputs
        self.studio.MODELS.pop('gm')
        self.studio.MODELS['human'] = {'source': 'checkpoint', 'seq_len': 2114}
        self.studio.PROVENANCE['human'] = {'model_id': 'Lab human regulatory model',
            'checkpoint_sha256': 'f266b296f49b4e97e3ac52e94594da0aaae1d467778ea58b421e1ee7c4482bea'}
        class Response:
            def __init__(self, payload): self.payload, self.headers = payload, {}
        outputs = {}
        for mode in ('builder', 'manual'):
            for selected in ('human', 'demo'):
                with self.subTest(mode=mode, selected=selected), \
                     patch('example_views.request', types.SimpleNamespace(args={'model': selected, 'analysis_mode': mode})), \
                     patch('example_views.jsonify', side_effect=lambda *args, **kw: Response(args[0] if args else kw)):
                    response = example_inputs('multi-allelic')
                    self.assertIsInstance(response, Response)
                    self.assertEqual(response.payload['fields']['model'], 'human')
                    self.assertEqual(response.payload['compatible_model_keys'], ['human'])
                    outputs[mode] = response.payload['fields']
        builder = outputs['builder']
        mutations = [{key: builder[f'{letter}_{key}'] for key in ('position', 'ref', 'alt')} for letter in ('a', 'b')]
        generated = build_two_mutations(parse_single(builder['fasta']), *mutations)
        self.assertEqual(parse_records(outputs['manual']['fasta']), generated)
        self.studio.PROVENANCE['human']['checkpoint_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'No verified'):
            build_example('multi-allelic', {'model': 'human'})
        with patch('example_views.request', types.SimpleNamespace(args={'model': 'human', 'analysis_mode': 'builder'})), \
             patch('example_views.jsonify', side_effect=lambda *args, **kw: Response(args[0] if args else kw)):
            response, status = example_inputs('multi-allelic')
            self.assertEqual(status, 400)
            self.assertIn('No verified Genentech', response.payload['error'])

    def test_compatible_keys_include_all_active_installations(self):
        self.studio.MODELS['local-other'] = {'source': 'checkpoint', 'seq_len': 2114}
        self.studio.PROVENANCE['local-other'] = {'model_id': 'Genentech/GM12878_dnase-model'}
        for mode in ('manual', 'builder'):
            for selected in ('demo', 'gm', 'local-other'):
                data = build_example('multi-allelic', {'model': selected, 'analysis_mode': mode})
                self.assertEqual(set(data['compatible_model_keys']), {'gm', 'local-other'})
                self.assertEqual(data['fields']['model'], selected if selected != 'demo' else 'gm')
        self.studio.resolve_model = lambda key: key if key in self.studio.MODELS and key != 'gm' else None
        data = build_example('multi-allelic', {'model': 'demo'})
        self.assertEqual(data['compatible_model_keys'], ['local-other'])
        self.assertEqual(data['fields']['model'], 'local-other')

    def test_shared_loader_guards_and_model_selection(self):
        loader = Path('static/examples.js').read_text()
        analysis = Path('static/analysis.js').read_text()
        self.assertIn("'analysis_mode'", loader)
        self.assertIn('if (!stillCurrent()) return;', loader)
        self.assertIn("workflow === 'multi-allelic'", loader)
        self.assertIn('data.fields.model', loader)
        self.assertIn('data.compatible_model_keys', loader)
        self.assertLess(loader.index('if (!response.ok)'), loader.index("if (workflow === 'multi-allelic')"))
        self.assertIn("throw new Error(error.error ||", loader)
        self.assertIn("field.dispatchEvent(new Event('change'", loader)
        self.assertIn('generation !== previewGeneration', analysis)


if __name__ == '__main__':
    unittest.main()
