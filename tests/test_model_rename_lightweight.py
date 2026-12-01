"""Registry rename checks without starting the application or loading checkpoints."""
import copy
import ast
import json
import csv
from pathlib import Path
import secrets
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import model_registry
from jinja2 import DictLoader, Environment, FileSystemLoader, ChoiceLoader, select_autoescape
from werkzeug.exceptions import BadRequest


class ModelRenameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        app = types.SimpleNamespace(config={'LAB_ROOT': str(self.root)}, instance_path=str(self.root))
        self.context = patch.object(model_registry, 'current_app', app)
        self.context.start()
        self.addCleanup(self.context.stop)
        self.entries = {
            'local-old': {'spec': {'source': 'studio_trained', 'path': '/original/model.pt', 'seq_len': 200},
                          'provenance': {'model_id': 'Original model', 'checkpoint_sha256': 'abc', 'origin': 'training'}},
            'local-other': {'spec': {'source': 'studio_trained', 'path': '/other/model.pt'},
                            'provenance': {'model_id': 'Other model'}},
            'local-pretrained': {'spec': {'source': 'checkpoint', 'path': '/cache/model.ckpt'},
                                 'provenance': {'model_id': 'Pretrained'}},
        }
        (self.root / 'models.json').write_text(json.dumps(self.entries))
        self.history = self.root / 'experiments.sqlite3'
        self.history.write_bytes(b'unchanged historical snapshot')

    def test_legacy_rename_persists_without_changing_identity_or_history(self):
        before = copy.deepcopy(self.entries['local-old'])
        self.assertEqual(model_registry.rename_registration('local-old', '  My model  '), 'My model')
        reloaded = model_registry.registrations()
        self.assertEqual(reloaded['local-old']['display_name'], 'My model')
        self.assertEqual(reloaded['local-old']['spec'], before['spec'])
        self.assertEqual(reloaded['local-old']['provenance'], before['provenance'])
        self.assertEqual(set(reloaded), set(self.entries))
        self.assertEqual(self.history.read_bytes(), b'unchanged historical snapshot')

    def test_rejects_ineligible_and_invalid_names(self):
        for key in ('demo', 'human', 'missing', 'local-pretrained'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                model_registry.rename_registration(key, 'Name')
        for name in ('', '   ', 'x' * 81, 'bad\nname', 'bad\x7fname', 'OTHER MODEL', 'compact cnn · 200 bp'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                model_registry.rename_registration('local-old', name, ['Compact CNN · 200 bp'])
        self.assertEqual(model_registry.registrations(), self.entries)

    def test_rename_again_and_reject_existing_display_name(self):
        model_registry.rename_registration('local-old', 'New name')
        model_registry.rename_registration('local-old', 'NEW NAME')
        with self.assertRaises(ValueError):
            model_registry.rename_registration('local-other', 'new name')
        self.assertEqual(model_registry.registrations()['local-old']['display_name'], 'NEW NAME')

    def test_builtin_and_external_disable_restore_persist_without_touching_files(self):
        checkpoint = self.root / 'external.ckpt'
        checkpoint.write_bytes(b'checkpoint fixture')
        configured = {'demo': {}, 'human': {'path': str(checkpoint)}}
        for key in configured:
            model_registry.set_builtin_available(key, False, configured)
        self.assertEqual(model_registry.disabled_models(), {'demo', 'human'})
        self.assertEqual(json.loads((self.root / 'models.json').read_text())['__disabled_models__'], ['demo', 'human'])
        self.assertEqual(checkpoint.read_bytes(), b'checkpoint fixture')
        for key in configured:
            model_registry.set_builtin_available(key, True, configured)
        self.assertEqual(model_registry.disabled_models(), set())
        with self.assertRaises(ValueError):
            model_registry.set_builtin_available('unknown', True, configured)

    def test_pretrained_removal_retains_checkpoint_and_can_register_again(self):
        checkpoint = self.root / 'pretrained.ckpt'
        checkpoint.write_bytes(b'fixture')
        spec = {'source': 'checkpoint', 'path': str(checkpoint)}
        with patch('importlib.metadata.version', return_value='fixture'):
            model_registry.save_registration('local-pretrained', spec, 'Catalog model', 'catalog')
            model_registry.remove_registration('local-pretrained')
            self.assertTrue(checkpoint.exists())
            model_registry.save_registration('local-reinstalled', spec, 'Catalog model', 'catalog')
        self.assertEqual(model_registry.registrations()['local-reinstalled']['spec'], spec)

    def test_bulk_atomic_failure_and_later_registration(self):
        checkpoint = self.root / 'fixture.ckpt'
        checkpoint.write_bytes(b'checkpoint')
        (self.root / 'disabled-models.json').write_text('["human"]')
        before = (self.root / 'models.json').read_bytes()
        with patch.object(model_registry, '_write_json', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                model_registry.remove_all_models({'demo': {}, 'human': {}})
        self.assertEqual((self.root / 'models.json').read_bytes(), before)
        self.assertEqual(model_registry.disabled_models(), {'human'})
        self.assertEqual(model_registry.remove_all_models({'demo': {}, 'human': {}}), 4)
        self.assertEqual(model_registry.registrations(), {})
        self.assertEqual(model_registry.disabled_models(), {'demo', 'human'})
        self.assertEqual(checkpoint.read_bytes(), b'checkpoint')
        self.assertEqual(self.history.read_bytes(), b'unchanged historical snapshot')
        with patch('importlib.metadata.version', return_value='fixture'):
            model_registry.save_registration('local-later', {'source': 'checkpoint', 'path': str(checkpoint)}, 'Later job', 'catalog')
        self.assertIn('local-later', model_registry.registrations())
        self.assertEqual(model_registry.disabled_models(), {'demo', 'human'})

    def test_shared_model_choices_uses_display_name_without_changing_provenance(self):
        model_registry.rename_registration('local-old', 'Renamed')
        source = Path(__file__).resolve().parents[1] / 'studio_web.py'
        function = next(node for node in ast.parse(source.read_text()).body
                        if isinstance(node, ast.FunctionDef) and node.name == 'model_choices')
        function.body = [node for node in function.body if not isinstance(node, ast.ImportFrom)]
        namespace = {'sync_models': lambda: None, 'registrations': model_registry.registrations, 'disabled_models': model_registry.disabled_models,
                     'MODELS': {'demo': {}, 'local-old': {}},
                     'PROVENANCE': {'demo': {'model_id': 'demo'}, 'local-old': {'model_id': 'Original model'}},
                     'ZOO_MODELS': (), 'contract_for_spec': lambda spec: {'seq_len': 200},
                     'ModelLengthError': ValueError}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), namespace)
        choices = namespace['model_choices']()
        self.assertEqual(choices['local']['local-old'], 'Renamed')
        self.assertEqual(namespace['PROVENANCE']['local-old']['model_id'], 'Original model')

    def test_model_zoo_post_and_render_flow(self):
        root = Path(__file__).resolve().parents[1]
        models = {'demo': {'source': 'demo'}, 'human': {'source': 'checkpoint', 'path': '/external/model.ckpt'}}
        provenance = {'demo': {'model_id': 'demo'}, 'human': {'model_id': 'External'}}
        studio = types.ModuleType('studio_web')
        studio.MODELS, studio.PROVENANCE, studio.ZOO_MODELS = models, provenance, ('Genentech/example-model',)
        studio.parse_sequence = studio.resolve_model = lambda *args: None
        choices_source = root / 'studio_web.py'
        choice_function = next(node for node in ast.parse(choices_source.read_text()).body
                               if isinstance(node, ast.FunctionDef) and node.name == 'model_choices')
        choices_namespace = {'MODELS': models, 'PROVENANCE': provenance, 'ZOO_MODELS': studio.ZOO_MODELS,
                             'contract_for_spec': lambda spec: {'seq_len': 200}, 'ModelLengthError': ValueError}
        exec(compile(ast.Module(body=[choice_function], type_ignores=[]), str(choices_source), 'exec'), choices_namespace)
        choices = studio.model_choices = choices_namespace['model_choices']
        workbench = types.ModuleType('workbench')
        workbench.parse_batch = lambda *args: None
        env = Environment(loader=ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}),
                                               FileSystemLoader(root / 'templates')]),
                          autoescape=select_autoescape(['html']))
        request = types.SimpleNamespace(method='POST', form={}, files={})
        def render(template, **context):
            return env.get_template(template).render(**context, csrf_token='valid')
        def abort(status, **kwargs):
            raise BadRequest()
        source = root / 'lab_views.py'
        module = ast.parse(source.read_text())
        functions = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name in ('page', 'check_csrf')]
        for function in functions:
            function.decorator_list = []
        namespace = {'request': request, 'session': {'csrf_token': 'valid'}, 'secrets': secrets, 'abort': abort,
                     'sync_models': model_registry.sync_models, 'registrations': model_registry.registrations,
                     'rename_registration': model_registry.rename_registration, 'render_template': render, 'csv': csv,
                     'disabled_models': model_registry.disabled_models, 'remove_registration': model_registry.remove_registration,
                     'set_builtin_available': model_registry.set_builtin_available,
                     'remove_all_models': model_registry.remove_all_models}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'), namespace)
        with patch.dict(sys.modules, {'studio_web': studio, 'workbench': workbench}):
            def submit(key, name, token='valid'):
                request.form = {'action': 'rename', 'key': key, 'display_name': name, 'csrf_token': token}
                return namespace['page']('model-zoo')
            html, status = submit('local-old', 'Updated')
            self.assertEqual(status, 200)
            self.assertIn('<h3>Updated</h3>', html)
            self.assertIn('Model renamed to Updated.', html)
            self.assertEqual(model_registry.registrations()['local-old']['display_name'], 'Updated')
            self.assertEqual(choices()['local']['local-old'], 'Updated')
            selector = env.get_template('model_select.html').render(choices=choices(), selected='local-old')
            self.assertIn('value="local-old"', selector)
            self.assertIn('>Updated</option>', selector)
            self.assertIn('name="csrf_token" value="valid"', html)
            self.assertIn('name="action" value="rename"', html)
            request.method, request.form = 'GET', {}
            self.assertIn('<h3>Updated</h3>', namespace['page']('model-zoo')[0])
            request.method = 'POST'
            for key, name in [('local-pretrained', 'X'), ('demo', 'X'), ('local-old', ''), ('local-old', 'Other model')]:
                body, status = submit(key, name)
                self.assertEqual(status, 400)
                self.assertIn('role="alert"', body)
            with self.assertRaises(BadRequest):
                submit('local-old', 'Not saved', token='invalid')
            self.assertEqual(model_registry.registrations()['local-old']['display_name'], 'Updated')
            def remove(key, confirm='yes'):
                request.form = {'action': 'remove', 'key': key, 'confirm': confirm, 'csrf_token': 'valid'}
                return namespace['page']('model-zoo')
            self.assertEqual(remove('local-old', '')[1], 400)
            self.assertIn('local-old', model_registry.registrations())
            for key in ('local-old', 'local-other', 'local-pretrained', 'human', 'demo'):
                body, status = remove(key)
                self.assertEqual(status, 200)
                self.assertNotIn(key, choices()['local'])
            self.assertEqual(choices()['local'], {})
            self.assertIn('Genentech/example-model', choices()['zoo'])
            self.assertEqual(model_registry.disabled_models(), {'demo', 'human'})
            empty_selector = env.get_template('model_select.html').render(choices=choices(), selected='demo')
            self.assertIn('Choose an available model', empty_selector)
            self.assertIn('Restore', body)
            self.assertEqual(remove('missing')[1], 400)
            request.form = {'action': 'restore', 'key': 'demo', 'csrf_token': 'valid'}
            self.assertEqual(namespace['page']('model-zoo')[1], 200)
            self.assertIn('demo', choices()['local'])
            self.assertEqual(self.history.read_bytes(), b'unchanged historical snapshot')
            model_registry._write_registrations(self.entries)
            request.form = {'action': 'remove-all', 'confirm': 'wrong', 'csrf_token': 'valid'}
            self.assertEqual(namespace['page']('model-zoo')[1], 400)
            self.assertEqual(len(model_registry.registrations()), 3)
            request.form = {'action': 'remove-all', 'confirm': 'REMOVE ALL', 'csrf_token': 'invalid'}
            with self.assertRaises(BadRequest):
                namespace['page']('model-zoo')
            request.form['csrf_token'] = 'valid'
            body, status = namespace['page']('model-zoo')
            self.assertEqual(status, 200)
            self.assertIn('4 model(s) removed', body)
            self.assertEqual(model_registry.registrations(), {})
            self.assertEqual(model_registry.disabled_models(), {'demo', 'human'})
            self.assertEqual(choices()['local'], {})
            self.assertIn('disabled>Remove All Models', body)
            self.assertIn('Genentech/example-model', choices()['zoo'])
            self.assertEqual(self.history.read_bytes(), b'unchanged historical snapshot')


if __name__ == '__main__':
    unittest.main()
