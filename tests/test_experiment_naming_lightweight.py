"""Temporary SQLite checks without launching the app or loading scientific models."""
import importlib
import ast
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader


class ExperimentNamingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        export = types.ModuleType('core.export_values')
        export.json_value = lambda value: value
        self.module_patch = patch.dict(sys.modules, {'core.export_values': export})
        self.module_patch.start()
        self.addCleanup(self.module_patch.stop)
        sys.modules.pop('experiment_store', None)
        self.store = importlib.import_module('experiment_store')
        self.addCleanup(sys.modules.pop, 'experiment_store', None)
        app = types.SimpleNamespace(config={'HISTORY_DATABASE': str(Path(self.temp.name) / 'history.sqlite')}, instance_path=self.temp.name)
        self.app_patch = patch.object(self.store, 'current_app', app)
        self.app_patch.start()
        flag_app_patch = patch('feature_flags.current_app', app)
        flag_app_patch.start()
        self.addCleanup(flag_app_patch.stop)
        self.addCleanup(self.app_patch.stop)
        self.owner_patch = patch.object(self.store, 'current_owner', return_value='user:1')
        self.owner_patch.start()
        self.addCleanup(self.owner_patch.stop)
        self.metadata_patch = patch.object(self.store, '_metadata', return_value={'status': 'complete'})
        self.metadata_patch.start()
        self.addCleanup(self.metadata_patch.stop)

    def create(self, title='Generated title'):
        return self.store.save_experiment(title, 'qc', {'results': {'score': 2}, 'inputs': ['ACGT']}, '/qc', {'model': 'demo'}, {'tables': []})

    def test_claim_once_skip_and_existing_records(self):
        run = self.create()
        self.assertEqual(self.store.claim_name_prompt(run), 'Generated title')
        self.assertIsNone(self.store.claim_name_prompt(run))
        self.assertEqual(self.store.experiment(run)['title'], 'Generated title')
        other = self.create()
        self.assertIsNone(self.store.claim_name_prompt(other, owner_id='user:2'))
        self.assertEqual(self.store.claim_name_prompt(other), 'Generated title')
        with self.assertRaises(ValueError):
            self.store.save_experiment('Failed', 'qc', {'ok': False}, '/qc', {})

    def test_rename_only_title_search_report_and_duplicates(self):
        run = self.create()
        original = self.store.experiment(run)
        self.assertEqual(self.store.rename_experiment(run, '  Project A  '), 'Project A')
        updated = self.store.experiment(run)
        self.assertEqual({k: v for k, v in updated.items() if k != 'title'}, {k: v for k, v in original.items() if k != 'title'})
        second = self.create()
        self.assertEqual(self.store.rename_experiment(second, 'Project A'), 'Project A')
        results, total, _ = self.store.list_experiments('Project A')
        self.assertEqual(total, 2)
        self.assertEqual({row['id'] for row in results}, {run, second})
        env = Environment(loader=ChoiceLoader([DictLoader({'report_content.html': ''}), FileSystemLoader(Path(__file__).resolve().parents[1] / 'templates')]))
        self.assertIn('<h1>Project A</h1>', env.get_template('report.html').render(saved=updated))
        self.assertEqual(self.store.experiment(run)['title'], 'Project A')

    def test_invalid_names_and_owner_are_rejected(self):
        run = self.create()
        for name in ['', '   ', 'x' * 101, 'bad\nname', 'bad\x7fname']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.store.rename_experiment(run, name)
        self.assertIsNone(self.store.rename_experiment(run, 'Other user', owner_id='user:2'))
        self.assertIsNone(self.store.rename_experiment('0' * 32, 'Missing'))
        self.assertEqual(self.store.experiment(run)['title'], 'Generated title')

    def test_delete_also_removes_prompt_without_changing_other_runs(self):
        run, other = self.create(), self.create('Other')
        self.assertTrue(self.store.delete_experiment(run))
        self.assertIsNone(self.store.claim_name_prompt(run))
        self.assertEqual(self.store.experiment(other)['title'], 'Other')

    def test_handlers_check_csrf_ownership_and_validation(self):
        run = self.create()
        source = Path(__file__).resolve().parents[1] / 'experiment_views.py'
        functions = [node for node in ast.parse(source.read_text()).body
                     if isinstance(node, ast.FunctionDef) and node.name in ('rename', 'name_prompt')]
        for function in functions:
            function.decorator_list = []
        request = types.SimpleNamespace(form={'csrf_token': 'valid', 'title': 'Changed'})
        lab = types.ModuleType('lab_views')
        def csrf():
            if request.form.get('csrf_token') != 'valid': raise PermissionError('csrf')
        lab.check_csrf = csrf
        class Response(dict):
            def __init__(self, **kwargs): super().__init__(**kwargs); self.headers = {}
        def owned(identifier):
            result = self.store.experiment(identifier)
            if result is None: raise LookupError('not found')
            return result
        namespace = {'request': request, 'owned': owned, 'jsonify': lambda **kwargs: Response(**kwargs),
                     'rename_experiment': self.store.rename_experiment, 'claim_name_prompt': self.store.claim_name_prompt,
                     'abort': lambda status: (_ for _ in ()).throw(LookupError(status))}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'), namespace)
        with patch.dict(sys.modules, {'lab_views': lab}):
            self.assertEqual(namespace['name_prompt'](run)['title'], 'Generated title')
            self.assertIsNone(namespace['name_prompt'](run)['title'])
            self.assertEqual(namespace['rename'](run)['title'], 'Changed')
            request.form['title'] = ' '
            self.assertEqual(namespace['rename'](run)[1], 400)
            request.form['csrf_token'] = 'invalid'
            with self.assertRaises(PermissionError): namespace['rename'](run)
            request.form['csrf_token'] = 'valid'
            with self.assertRaises(LookupError): namespace['rename']('0' * 32)


if __name__ == '__main__':
    unittest.main()
