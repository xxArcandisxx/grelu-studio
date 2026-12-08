import contextlib
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from variant_views import build_two_mutations, interaction_scores


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.a = {'position': '3', 'ref': 'G', 'alt': 'T'}
        self.b = {'position': '8', 'ref': 'T', 'alt': 'A'}

    def test_sequences_and_conflicts(self):
        records = build_two_mutations('ACGTACGTACGT', self.a, self.b)
        self.assertEqual([r['sequence'] for r in records],
                         ['ACGTACGTACGT', 'ACTTACGTACGT', 'ACGTACGAACGT', 'ACTTACGAACGT'])
        for b in ({'position': '3', 'ref': 'G', 'alt': 'A'},
                  {'position': '8', 'ref': 'G', 'alt': 'A'},
                  {'position': '8', 'ref': 'T', 'alt': 'N'},
                  {'position': '13', 'ref': 'T', 'alt': 'A'},
                  {'position': '8', 'ref': 'T', 'alt': 'AA'},
                  {'position': '0', 'ref': 'T', 'alt': 'A'}):
            with self.subTest(b=b), self.assertRaises(ValueError):
                build_two_mutations('ACGTACGTACGT', self.a, b)

    def test_interactions(self):
        predictions = [{'scores': {'zero': x, 'positive': y, 'negative': z}}
                       for x, y, z in [(1, 2, 3), (3, 3, 5), (4, 5, 7), (6, 8, 7)]]
        result = interaction_scores(predictions)
        self.assertEqual([r['interaction_ab'] for r in result], [0, 2, -2])
        self.assertEqual([result[0][k] for k in ('delta_a', 'delta_b', 'expected_ab', 'delta_ab')], [2, 3, 5, 5])

    def test_page_export_hooks(self):
        template = Path('templates/analysis.html').read_text()
        script = Path('static/analysis.js').read_text()
        for name in ('download-record', 'download-csv', 'download-fasta', 'generated-sequences'):
            self.assertIn(name, template)
            self.assertIn(name, script)
        self.assertIn('analysis_mode', template)

    def test_mocked_route_preview_run_and_error(self):
        class Blueprint:
            def __init__(self, *args): pass
            def route(self, *args, **kwargs): return lambda fn: fn
        class Response:
            def __init__(self, data, status): self.data, self.status, self.headers = data, status, {}
        request = types.SimpleNamespace(method='POST', form={}, files={}, path='/multi-allelic')
        flask = types.ModuleType('flask')
        flask.Blueprint, flask.request = Blueprint, request
        flask.abort = lambda code: (_ for _ in ()).throw(ValueError(str(code)))
        flask.jsonify = lambda **kw: kw
        flask.render_template = lambda name, **kw: kw
        flask.make_response = lambda data, status: Response(data, status)
        studio = types.ModuleType('studio_web')
        studio.MODELS = {'demo': {}}
        studio.PROVENANCE = {'demo': {'model_id': 'demo'}}
        studio.inference_lock = contextlib.nullcontext()
        studio.model_choices = lambda: {'local': {'demo': 'Demo'}}
        studio.resolve_model = lambda key: key if key == 'demo' else None
        studio.parse_sequence = lambda *args: None
        services = types.ModuleType('studio_services')
        services.length_error = lambda length, records: 'Incorrect length'
        saved = []
        store = types.ModuleType('experiment_store')
        store.save_experiment = lambda *args: saved.append(args) or 'saved-id'
        engine = types.ModuleType('engine')
        calls = []
        def predict(name, params):
            calls.append(params['sequences'])
            return {'ok': True, 'model': {}, 'results': {'predictions': [
                {'id': r['id'], 'scores': {'track': value}, 'reverse_complement_scores': {'track': value}}
                for r, value in zip(params['sequences'], (1, 3, 4, 6))]}}
        engine.execute_platform_workflow = predict
        lab = types.ModuleType('lab_views')
        lab.check_csrf = lambda: None
        modules = {'flask': flask, 'studio_web': studio, 'studio_services': services, 'experiment_store': store, 'engine': engine, 'lab_views': lab}
        form = {'model': 'demo', 'analysis_mode': 'builder', 'fasta': 'ACGTACGTACGT',
                'a_position': '3', 'a_ref': 'G', 'a_alt': 'T', 'b_position': '8', 'b_ref': 'T', 'b_alt': 'A'}
        with patch.dict(sys.modules, modules), patch('core.genomic_forms.reference_context', return_value={'reference_choices': {}, 'reference_id': 'synthetic'}):
            sys.modules.pop('workbench', None)
            workbench = importlib.import_module('workbench')
            with patch.object(workbench, 'required_length', return_value=12):
                request.form = {**form, 'action': 'preview'}
                self.assertEqual(len(workbench.preview_combinations()['records']), 4)
                self.assertEqual((calls, saved), ([], []))
                response = workbench.analyze('multi-allelic')
                self.assertEqual(len(response.data['preview']), 4)
                self.assertEqual((calls, saved), ([], []))
                request.form = form
                response = workbench.analyze('multi-allelic')
                self.assertEqual(response.data['result']['results']['interactions'][0]['interaction_ab'], 0)
                self.assertEqual(len(calls), 1)
                self.assertEqual(saved[0][4]['analysis_mode'], 'builder')
                self.assertEqual(saved[0][2]['mutations']['a_position'], '3')
                request.form = {**form, 'b_position': '3'}
                response = workbench.analyze('multi-allelic')
                self.assertEqual(response.status, 400)
                self.assertEqual(response.data['analysis_mode'], 'builder')
                self.assertEqual(len(saved), 1)
                request.form = {'model': 'demo', 'fasta': '>ref\nACGTACGTACGT\n>alt\nACTTACGTACGT'}
                response = workbench.analyze('multi-allelic')
                self.assertEqual(response.status, 200)
                self.assertEqual(response.data['analysis_mode'], 'manual')
                self.assertIn('comparisons', response.data['result']['results'])
                self.assertNotIn('interactions', response.data['result']['results'])
        sys.modules.pop('workbench', None)


if __name__ == '__main__':
    unittest.main()
