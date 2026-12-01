"""Low-resource training-name checks using temporary data and mocked jobs."""
import ast
import csv
from contextlib import nullcontext
import importlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader
import model_registry

ROOT = Path(__file__).resolve().parents[1]


class TrainingNameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        app = types.SimpleNamespace(config={'LAB_ROOT': str(self.root)}, instance_path=str(self.root))
        self.context = patch.object(model_registry, 'current_app', app)
        self.context.start()
        self.addCleanup(self.context.stop)
        self.env = Environment(loader=ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}),
                                                     FileSystemLoader(ROOT / 'templates')]))

    def test_templates_field_order(self):
        for mode, following in [('training', 'id="architecture"'), ('fine-tuning', 'id="model"')]:
            html = self.env.get_template('lab.html').render(mode=mode, title='', values={'model_name': '', 'length': 200, 'text': '', 'epochs': 1, 'learning_rate': .001, 'target': 0}, choices={'local': {'demo': 'Demo'}, 'lengths': {'demo': 200}, 'length_errors': {}, 'zoo': []}, selected='demo', csrf_token='x', config={})
            self.assertLess(html.index('id="model-name"'), html.index(following))
            self.assertIn('Choose a name for your trained model.', html)

    def test_history_keeps_missing_model_selected(self):
        env = Environment(loader=ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}',
                                                          'report_content.html': 'Saved results'}),
                                               FileSystemLoader(ROOT / 'templates')]))
        html = env.get_template('experiment.html').render(
            saved={'title': 'Past run', 'id': 'old', 'metadata': {}, 'path': '/training',
                   'form': {'model': 'deleted-model'}},
            choices={'local': {'demo': 'Demo'}}, can_repeat=True, csrf_token='token')
        self.assertIn('Saved results', html)
        self.assertIn('<option value="deleted-model" selected>deleted-model · no longer installed</option>', html)

    def test_submission_validation_and_name_passed_to_job(self):
        request = types.SimpleNamespace(method='POST', path='/training', files={}, form={})
        queued = []
        studio = types.ModuleType('studio_web')
        studio.MODELS = {'demo': {'source': 'demo'}}
        studio.PROVENANCE = {'demo': {'model_id': 'demo'}}
        studio.ZOO_MODELS = ()
        studio.model_choices = lambda: {'local': {'demo': 'Compact CNN · 200 bp'}}
        studio.parse_sequence = lambda *args: None
        studio.resolve_model = lambda selection: selection if selection == 'demo' else None
        workbench = types.ModuleType('workbench')
        workbench.parse_batch = lambda *args: None
        tree = ast.parse((ROOT / 'lab_views.py').read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'page')
        function.decorator_list = []
        def submit_job(kind, task, **kwargs):
            queued.append((task, kwargs))
            return 'job-id'
        namespace = {'request': request, 'sync_models': lambda: None, 'check_csrf': lambda: None,
                     'validate_display_name': model_registry.validate_display_name, 'integer': lambda value, *args: int(value),
                     'training_rows': lambda *args: [('ACGT', 1)], 'submit_job': submit_job,
                     'render_template': lambda name, **context: context, 'registrations': model_registry.registrations, 'disabled_models': model_registry.disabled_models,
                     'redirect': lambda url: url, 'url_for': lambda *args, **kwargs: '/jobs/job-id',
                     'csv': csv, 'math': __import__('math'), 'required_length': lambda spec: 200,
                     'train': lambda *args, **kwargs: kwargs['model_name']}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(ROOT / 'lab_views.py'), 'exec'), namespace)
        with patch.dict(sys.modules, {'studio_web': studio, 'workbench': workbench}):
            for mode in ('training', 'fine-tuning'):
                request.path = '/' + mode
                for name in ('', '   ', 'bad\nname', 'Compact CNN · 200 bp'):
                    request.form = {'model_name': name, 'text': 'x'}
                    context, status = namespace['page'](mode)
                    self.assertEqual(status, 400)
                    self.assertTrue(context['model_name_error'])
                    self.assertEqual(context['values']['model_name'], name)
                self.assertFalse(queued)
                request.form = {'model_name': '  New model  ', 'text': 'x'}
                self.assertEqual(namespace['page'](mode), '/jobs/job-id')
                task, metadata = queued.pop()
                self.assertEqual(metadata['model_name'], 'New model')
                self.assertEqual(metadata['replay']['form']['model_name'], 'New model')
                self.assertEqual(task('abc'), 'New model')

    def test_registration_persistence_and_duplicate_race(self):
        checkpoint = self.root / 'fake.pt'
        checkpoint.write_text('fixture, not a model')
        spec = {'source': 'studio_trained', 'path': str(checkpoint), 'seq_len': 200}
        with patch('importlib.metadata.version', return_value='fixture'):
            model_registry.save_registration('local-first', spec, 'Original identity', 'training', display_name='Chosen')
            with self.assertRaisesRegex(ValueError, 'already exists'):
                model_registry.save_registration('local-second', spec, 'Second identity', 'training', display_name='chosen')
        entries = model_registry.registrations()
        self.assertEqual(entries['local-first']['display_name'], 'Chosen')
        self.assertEqual(entries['local-first']['spec'], spec)
        self.assertEqual(entries['local-first']['provenance']['model_id'], 'Original identity')
        self.assertNotIn('local-second', entries)
        persisted = json.loads((self.root / 'models.json').read_text())
        self.assertEqual(persisted.pop('__disabled_models__'), [])
        self.assertEqual(persisted, entries)
        model_registry.rename_registration('local-first', 'Renamed')
        self.assertEqual(model_registry.registrations()['local-first']['display_name'], 'Renamed')
        model_registry.remove_registration('local-first')
        self.assertNotIn('local-first', model_registry.registrations())
        self.assertTrue(checkpoint.exists())

    def test_mocked_jobs_keep_name_and_clean_failed_registration(self):
        export = types.ModuleType('core.export_values')
        export.json_value = lambda value: value
        experiments = types.ModuleType('experiment_store')
        experiments.current_owner = lambda: 'owner'
        experiments.save_experiment = lambda *args, **kwargs: 'snapshot'
        experiments.set_experiment_status = lambda *args: None
        experiments.delete_experiment = lambda *args, **kwargs: None
        class Thread:
            def __init__(self, target, **kwargs): self.target = target
            def start(self): self.target()
        app = types.SimpleNamespace(app_context=lambda: nullcontext(), logger=types.SimpleNamespace(exception=lambda *args: None))
        with patch.dict(sys.modules, {'core.export_values': export, 'experiment_store': experiments}):
            sys.modules.pop('lab_jobs', None)
            jobs = importlib.import_module('lab_jobs')
            self.addCleanup(sys.modules.pop, 'lab_jobs', None)
            with patch.object(jobs, 'current_app', types.SimpleNamespace(_get_current_object=lambda: app)), \
                 patch.object(jobs, 'owner', return_value='owner'), patch.object(jobs.threading, 'Thread', Thread), \
                 patch('importlib.metadata.version', return_value='fixture'):
                def task(job_id, fail=False):
                    path = jobs.job_path(job_id) / 'model.pt'
                    path.write_text('fixture')
                    key = 'local-' + job_id[:12]
                    model_registry.save_registration(key, {'source': 'studio_trained', 'path': str(path)},
                                                     'identity', 'training', display_name='Success' if not fail else 'Failure')
                    if fail: raise ValueError('mock failure')
                    return {'model_key': key, 'checkpoint': 'model.pt'}
                success = jobs.submit_job('Training', task, model_name='Success')
                state = jobs.read_job(success)
                self.assertEqual((state['state'], state['model_name']), ('complete', 'Success'))
                self.assertEqual(model_registry.registrations()[state['result']['model_key']]['display_name'], 'Success')
                failed = jobs.submit_job('Training', lambda job_id: task(job_id, True), model_name='Failure')
                state = jobs.read_job(failed)
                self.assertEqual((state['state'], state['model_name']), ('failed', 'Failure'))
                self.assertNotIn('local-' + failed[:12], model_registry.registrations())


if __name__ == '__main__':
    unittest.main()
