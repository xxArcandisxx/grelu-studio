"""Phase 2 verification with synthetic scores and a disposable SQLite database."""
import contextlib
import importlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask, abort, request
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader
from core.dna_inputs import parse_single
from report_builder import build_report
from variant_views import build_two_mutations, interaction_scores

FORM = {'model': 'fake', 'analysis_mode': 'builder', 'fasta': '>ref\nacgtacgtacgt',
        'a_position': '3', 'a_ref': 'g', 'a_alt': 't',
        'b_position': '8', 'b_ref': 't', 'b_alt': 'a', 'csrf_token': 'valid'}
EXPECTED = ['ACGTACGTACGT', 'ACTTACGTACGT', 'ACGTACGAACGT', 'ACTTACGAACGT']


class Phase2Extended(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.calls = []
        self.studio = types.ModuleType('studio_web')
        self.studio.MODELS = {'fake': {'unique_spec': 42}}
        self.studio.PROVENANCE = {'fake': {'model_id': 'fake-model', 'checkpoint_sha256': 'fixture'}}
        self.studio.inference_lock = contextlib.nullcontext()
        self.studio.model_choices = lambda: {'local': {'fake': 'Fake model'}}
        self.studio.resolve_model = lambda key: key if key == 'fake' else None
        self.studio.parse_sequence = parse_single
        self.lab = types.ModuleType('lab_views')
        self.lab.check_csrf = lambda: None if request.form.get('csrf_token') == 'valid' else abort(403)
        self.engine = types.ModuleType('engine')
        def execute(name, params):
            self.calls.append((name, params))
            scores = [(-1.25, 0.1), (-0.75, 0.3), (-2.25, -0.2), (-1.5, 0.7)]
            return {'ok': True, 'model': {}, 'results': {'predictions': [
                {'id': row['id'], 'scores': {'x': x, 'y': y},
                 'reverse_complement_scores': {'x': x, 'y': y}}
                for row, (x, y) in zip(params['sequences'], scores)]}}
        self.engine.execute_platform_workflow = execute
        export = types.ModuleType('core.export_values')
        export.json_value = lambda value: value
        self.modules = patch.dict(sys.modules, {'studio_web': self.studio, 'lab_views': self.lab,
                                               'engine': self.engine, 'core.export_values': export})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        sys.modules.pop('experiment_store', None)
        self.store = importlib.import_module('experiment_store')
        self.addCleanup(sys.modules.pop, 'experiment_store', None)
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, HISTORY_DATABASE=str(Path(self.temp.name) / 'history.sqlite'))
        self.owner = patch.object(self.store, 'current_owner', return_value='fixture-owner')
        self.owner.start(); self.addCleanup(self.owner.stop)
        self.metadata = patch.object(self.store, '_metadata', return_value={'status': 'complete'})
        self.metadata.start(); self.addCleanup(self.metadata.stop)
        sys.modules.pop('workbench', None)
        self.workbench = importlib.import_module('workbench')
        self.addCleanup(sys.modules.pop, 'workbench', None)
        self.length = patch.object(self.workbench, 'required_length', return_value=12)
        self.length.start(); self.addCleanup(self.length.stop)
        self.templates = patch.object(self.workbench, 'render_template', side_effect=lambda name, **kw: json.dumps(kw))
        self.templates.start(); self.addCleanup(self.templates.stop)
        self.app.register_blueprint(self.workbench.workbench)
        self.client = self.app.test_client()

    def test_sequence_and_invalid_inputs(self):
        a = {'position': '1', 'ref': 'a', 'alt': 't'}
        b = {'position': '4', 'ref': 't', 'alt': 'c'}
        self.assertEqual([r['sequence'] for r in build_two_mutations(parse_single('acgt'), a, b)],
                         ['ACGT', 'TCGT', 'ACGC', 'TCGC'])
        for text in ('', 'ACGX', '>a\nACGT\n>b\nACGT'):
            with self.subTest(text=text), self.assertRaises(ValueError): parse_single(text)
        for bad in ({'position': '0', 'ref': 'A', 'alt': 'T'}, {'position': '5', 'ref': 'A', 'alt': 'T'},
                    {'position': '1', 'ref': 'C', 'alt': 'T'}, {'position': '1', 'ref': 'A', 'alt': 'AA'},
                    {'position': '1', 'ref': 'A', 'alt': 'N'}, {'position': '4', 'ref': 'T', 'alt': 'A'}):
            with self.subTest(bad=bad), self.assertRaises(ValueError): build_two_mutations('ACGT', bad, b)

    def test_preview_real_route_csrf_and_isolation(self):
        def prohibited(*args, **kwargs): raise AssertionError('preview touched a prohibited operation')
        with patch.object(self.engine, 'execute_platform_workflow', side_effect=prohibited), \
             patch.object(self.store, 'save_experiment', side_effect=prohibited), \
             patch.object(self.studio, 'model_choices', side_effect=prohibited), \
             patch.object(self.studio, 'resolve_model', side_effect=prohibited), \
             patch.object(self.workbench, 'required_length', side_effect=prohibited):
            response = self.client.post('/multi-allelic/preview', data=FORM)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content_type, 'application/json')
            self.assertEqual([r['sequence'] for r in response.json['records']], EXPECTED)
            response = self.client.post('/multi-allelic/preview', data={**FORM, 'b_position': '3', 'b_ref': 'G'})
            self.assertEqual(response.status_code, 400)
            self.assertIn('different positions', response.json['error'])
            self.assertEqual(self.client.post('/multi-allelic/preview', data={**FORM, 'csrf_token': 'bad'}).status_code, 403)
        self.assertFalse(Path(self.app.config['HISTORY_DATABASE']).exists())

    def test_fractional_multitrack_scores_and_bad_tracks(self):
        rows = [{'scores': {'zero': x, 'positive': y, 'negative': z}}
                for x,y,z in [(-1.25, 0.5, -2), (-0.75, 1.25, -1), (-2.25, 1, -1.5), (-1.75, 2, -1.75)]]
        result = interaction_scores(rows)
        self.assertEqual([row['interaction_ab'] for row in result], [0, .25, -1.25])
        self.assertEqual([result[0][k] for k in ('delta_a', 'delta_b', 'delta_ab', 'expected_ab')], [.5, -1, -.5, -.5])
        with self.assertRaises(ValueError): interaction_scores(rows[:3])
        with self.assertRaises(ValueError): interaction_scores(rows[:3] + [{'scores': {'other': 1}}])
        with self.assertRaises(ValueError): interaction_scores(rows[:3] + [{}])
        with self.assertRaises(ValueError): interaction_scores(rows[:3] + [{'scores': {'zero': float('nan'), 'positive': 1, 'negative': 1}}])

    def test_run_save_report_replay_and_rejection(self):
        with self.app.app_context():
            old = self.store.save_experiment('Old', 'multi-allelic', {'results': {'value': 7}}, '/multi-allelic', {'model': 'fake'})
            before = self.store.experiment(old)
        result = self.client.post('/multi-allelic', data=FORM)
        self.assertEqual(result.status_code, 200)
        page = json.loads(result.text)
        self.assertEqual(page['analysis_mode'], 'builder')
        self.assertEqual(len(self.calls), 1)
        workflow, params = self.calls[0]
        self.assertEqual(workflow, 'predict')
        self.assertEqual(params['model'], {'unique_spec': 42})
        self.assertEqual([r['sequence'] for r in params['sequences']], EXPECTED)
        self.assertEqual([r['id'] for r in params['sequences']], ['reference', 'mutation_A', 'mutation_B', 'mutation_AB'])
        self.assertEqual(page['columns'][-2:], ['Expected additive', 'Interaction'])
        self.assertEqual(page['rows'][0][-2:], ['-0.5', '0.25'])
        with self.app.app_context():
            saved = self.store.experiment(page['result']['saved_run_id'])
            self.assertEqual(saved['payload']['selected_model'], 'fake')
            self.assertEqual(saved['payload']['provenance']['checkpoint_sha256'], 'fixture')
            self.assertEqual(saved['payload']['mutations']['a_position'], '3')
            self.assertEqual([r['sequence'] for r in saved['payload']['inputs']], EXPECTED)
            self.assertEqual(saved['payload']['results']['interactions'][0]['interaction_ab'], .25)
            self.assertEqual(saved['payload']['results']['interactions'][1]['interaction_ab'],
                             (0.7 - 0.1) - ((0.3 - 0.1) + (-0.2 - 0.1)))
            self.assertEqual(saved['form']['analysis_mode'], 'builder')
            self.assertEqual(saved['form']['b_position'], '8')
            report = build_report(saved)
            self.assertIn('Interaction', report['tables'][0]['headings'])
            env = Environment(loader=ChoiceLoader([
                DictLoader({'base.html': '{% block content %}{% endblock %}'}), FileSystemLoader('templates')]))
            env.filters['display_time'] = lambda value: value
            rendered_report = env.get_template('report.html').render(saved=saved, report=report)
            self.assertIn('Expected additive', rendered_report)
            self.assertIn('Interaction', rendered_report)
            detail = env.get_template('experiment.html').render(saved=saved, report=report,
                choices={'local': {'fake': 'Fake model'}}, can_repeat=True, csrf_token='test')
            self.assertIn('name="analysis_mode" value="builder"', detail)
            self.assertIn('name="a_position" value="3"', detail)
            from experiment_views import record
            with patch('experiment_views.experiment', side_effect=self.store.experiment):
                response = record(saved['id'])
            self.assertEqual(response.get_json()['payload']['results']['interactions'][0]['interaction_ab'], .25)
            self.assertEqual(response.mimetype, 'application/json')
            self.assertEqual(self.store.rename_experiment(saved['id'], 'Renamed'), 'Renamed')
            self.assertEqual(self.store.experiment(saved['id'])['payload'], saved['payload'])
            self.assertEqual(self.store.experiment(old), before)
            self.assertEqual(self.store.list_experiments()[1], 2)
        for data in ({**FORM, 'model': 'missing'}, {**FORM, 'b_position': '3'}, {**FORM, 'fasta': 'ACGT'}):
            self.assertEqual(self.client.post('/multi-allelic', data=data).status_code, 400)
        self.assertEqual(len(self.calls), 1)
        with self.app.app_context(): self.assertEqual(self.store.list_experiments()[1], 2)

    def test_incomplete_predictions_do_not_crash_or_save(self):
        def broken(name, params):
            predictions = [{'id': row['id'], 'scores': {'x': 1}, 'reverse_complement_scores': {'x': 1}}
                           for row in params['sequences']]
            predictions[1]['scores'] = {'other': 1}
            return {'ok': True, 'model': {}, 'results': {'predictions': predictions}}
        with patch.object(self.engine, 'execute_platform_workflow', side_effect=broken):
            response = self.client.post('/multi-allelic', data=FORM)
        self.assertEqual(response.status_code, 400)
        self.assertIn('tracks do not match', json.loads(response.text)['error'])
        self.assertFalse(Path(self.app.config['HISTORY_DATABASE']).exists())


if __name__ == '__main__': unittest.main()
