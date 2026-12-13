"""Feature gate coverage using temporary storage and Flask clients only."""
import unittest
from unittest.mock import patch

import test_biological_evaluation_web_lightweight as web
from experiment_store import database, list_experiments
from research_views import benchmark


class BiologicalFeatureFlagTests(unittest.TestCase):
    setUp = web.BiologicalWebTests.setUp
    payload = web.BiologicalWebTests.payload
    post = web.BiologicalWebTests.post
    save = web.BiologicalWebTests.save

    def disable(self):
        self.app.config.pop('ENABLE_BIOLOGICAL_EVALUATION', None)

    def rows(self):
        with self.app.app_context():
            db = database()
            try:
                return [tuple(row) for row in db.execute('SELECT * FROM experiments ORDER BY id')], [tuple(row) for row in db.execute('SELECT * FROM experiment_name_prompts ORDER BY experiment_id')]
            finally:
                db.close()

    def test_default_page_omits_biological_controls_and_assets(self):
        self.disable()
        page = self.client.get('/research/benchmark')
        self.assertEqual(page.status_code, 200)
        self.assertIn('Standard Benchmark Evaluation', page.text)
        self.assertEqual(page.text.count('data-load-example="benchmark"'), 1)
        for value in ('benchmark-mode', 'Biological Evaluation', 'biological-inputs',
                      'bio_text', 'selected_score', 'biological-evaluation.js', 'biological-evaluation.css'):
            self.assertNotIn(value, page.text)

    def test_submissions_urls_and_duplicate_modes_return_404(self):
        from werkzeug.datastructures import MultiDict
        self.disable()
        self.assertEqual(self.post().status_code, 404)
        self.assertEqual(self.client.get('/research/benchmark?benchmark_mode=biological').status_code, 404)
        self.assertEqual(self.client.post('/research/benchmark?benchmark_mode=biological', data={'benchmark_mode':'standard'}).status_code, 404)
        self.assertEqual(self.client.post('/research/benchmark', data=MultiDict([('benchmark_mode','standard'),('benchmark_mode','biological')])).status_code, 404)
        for path in ('prediction-sources', 'predictions/'+'a'*32, 'biological/'+'a'*32+'/matched'):
            self.assertEqual(self.client.get('/research/benchmark/'+path).status_code, 404)
        self.assertEqual(self.client.post('/research/benchmark/held-out/'+'a'*32+'/predict').status_code, 404)
        for suffix in ('', '/download'):
            self.assertEqual(self.client.get('/api/examples/benchmark'+suffix+'?benchmark_mode=biological').status_code, 404)

    def test_saved_record_access_replay_and_mutations_blocked_without_data_changes(self):
        result = self.payload(self.post())
        identifier = result['saved_run_id']
        form = self.client.get('/experiments/'+identifier+'/record.json').json['form']
        before = self.rows()
        self.disable()
        for suffix in ('', '/record.json', '/report.html'):
            self.assertEqual(self.client.get('/experiments/'+identifier+suffix).status_code, 404)
        for suffix in ('delete', 'rename', 'name-prompt'):
            self.assertEqual(self.client.post('/experiments/'+identifier+'/'+suffix, data={'title':'changed'}).status_code, 404)
        for artifact in ('matched', 'metrics'):
            self.assertEqual(self.client.get('/research/benchmark/biological/'+identifier+'/'+artifact).status_code, 404)
        self.assertEqual(self.client.post('/research/benchmark', data={**form,'csrf_token':'bio-csrf'}).status_code, 404)
        self.assertNotIn(identifier, self.client.get('/experiments').text)
        self.assertEqual(self.rows(), before)
        self.app.config['ENABLE_BIOLOGICAL_EVALUATION'] = True
        self.assertEqual(self.client.get('/experiments/'+identifier).status_code, 200)
        self.assertIn(identifier, self.client.get('/experiments').text)
        self.assertEqual(self.rows(), before)

    def test_history_filters_before_pagination_counts_search_and_workflow_choices(self):
        for i in range(32):
            self.save({'benchmark_mode':'biological'}, workflow='bio-fixture')
        standard = self.save({'metrics':{}}, workflow='benchmark')
        other = self.save({'metrics':{}}, workflow='tracks')
        self.disable()
        with self.client:
            self.client.get('/experiments')
            rows, total, workflows = list_experiments()
            self.assertEqual(total, 2)
            self.assertEqual({r['id'] for r in rows}, {standard, other})
            self.assertEqual(workflows, ['benchmark', 'tracks'])
            self.assertEqual(list_experiments(workflow='bio-fixture')[:2], ([], 0))
            self.assertEqual(list_experiments(query='bio-fixture')[:2], ([], 0))
            self.assertEqual(list_experiments(page=2)[:2], ([], 2))

    def test_standard_examples_metrics_exports_and_other_history_remain_available(self):
        self.disable()
        with patch.multiple('studio_web', create=True, MODELS={}, ZOO_MODELS=(),
                            resolve_model=lambda value: value, model_choices=lambda: {'local':{}, 'zoo':[]}):
            for kind in ('regression', 'binary'):
                example = self.client.get('/api/examples/benchmark?kind='+kind)
                self.assertEqual(example.status_code, 200)
                self.assertEqual(self.client.get('/api/examples/benchmark/download?kind='+kind).status_code, 200)
                fields = example.json['fields']
                result = self.payload(self.client.post('/research/benchmark', data=fields))
                expected, _ = benchmark(fields['text'], kind)
                self.assertEqual(result['metrics'], expected['metrics'])
                identifier = result['saved_run_id']
                for suffix in ('', '/record.json', '/report.html'):
                    self.assertEqual(self.client.get('/experiments/'+identifier+suffix).status_code, 200)
                self.assertIn(identifier, self.client.get('/experiments').text)
            self.assertEqual(self.client.post('/research/benchmark', data={'example':'1'}).status_code, 200)
            self.assertEqual(self.client.get('/research/tracks').status_code, 200)

    def test_flag_reenables_existing_workflow_and_example_exports(self):
        self.disable()
        self.assertEqual(self.post().status_code, 404)
        # The central default itself can be changed, with no app override.
        from feature_flags import biological_evaluation_enabled
        with patch('feature_flags.ENABLE_BIOLOGICAL_EVALUATION', True), self.app.app_context():
            self.assertTrue(biological_evaluation_enabled())
        self.app.config['ENABLE_BIOLOGICAL_EVALUATION'] = True
        page = self.client.get('/research/benchmark')
        self.assertIn('id="benchmark-mode"', page.text)
        self.assertIn('biological-evaluation.js', page.text)
        result = self.payload(self.post())
        identifier = result['saved_run_id']
        for artifact in ('matched', 'metrics'):
            self.assertEqual(self.client.get('/research/benchmark/biological/'+identifier+'/'+artifact).status_code, 200)
        self.assertEqual(self.client.get('/api/examples/benchmark?benchmark_mode=biological').status_code, 200)
        self.assertEqual(self.client.get('/research/benchmark/prediction-sources').status_code, 200)
