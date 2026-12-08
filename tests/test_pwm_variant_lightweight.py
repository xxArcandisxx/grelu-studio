"""Small independent PWM comparisons without launching the application."""
import math
import ast
import json
import sys
import time
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader
from core.pwm import compare_pwm_variants, parse_motifs, scan_pwm

MATRIX = '>A-rich\nA [ 8 8 8 ]\nC [ 2 2 2 ]\nG [ 1 1 1 ]\nT [ 1 1 1 ]\n'


class PWMVariantTests(unittest.TestCase):
    def setUp(self):
        self.motifs = parse_motifs(MATRIX)

    def row(self, ref, alt, threshold=.9, strand='+'):
        result = compare_pwm_variants(ref, alt, self.motifs, threshold)
        return next(row for row in result['comparisons'] if row['start'] == 1 and row['strand'] == strand)

    def test_threshold_crossings_and_independent_log_odds(self):
        gained = self.row('CAA', 'AAA')
        lost = self.row('AAA', 'CAA')
        expected_ref = 2 * math.log2(8.3 / 3.3) + math.log2(2.3 / 3.3)
        expected_alt = 3 * math.log2(8.3 / 3.3)
        self.assertEqual(gained['classification'], 'gained')
        self.assertAlmostEqual(gained['reference_score'], expected_ref)
        self.assertAlmostEqual(gained['alternate_score'], expected_alt)
        self.assertAlmostEqual(gained['score_difference'], math.log2(8.3 / 2.3))
        self.assertEqual(lost['classification'], 'lost')
        self.assertAlmostEqual(lost['score_difference'], -math.log2(8.3 / 2.3))

    def test_within_threshold_changes_and_unchanged(self):
        self.assertEqual(self.row('GAA', 'CAA', .6)['classification'], 'strengthened')
        self.assertEqual(self.row('CAA', 'GAA', .6)['classification'], 'weakened')
        self.assertEqual(self.row('AAA', 'AAA')['classification'], 'unchanged')
        self.assertEqual(self.row('AAA', 'AAA')['score_difference'], 0)

    def test_reverse_strand_and_unknown_bases(self):
        row = self.row('CTT', 'TTT', .9, '-')
        self.assertEqual(row['classification'], 'gained')
        self.assertEqual((row['start'], row['end'], row['strand']), (1, 3, '-'))
        self.assertAlmostEqual(row['alternate_score'], 3 * math.log2(8.3 / 3.3))
        self.assertEqual(compare_pwm_variants('NAA', 'AAA', self.motifs)['comparisons'], [])

    def test_multiple_substitutions_and_both_below_threshold(self):
        result = compare_pwm_variants('CCC', 'AAA', self.motifs, .9)
        row = next(row for row in result['comparisons'] if row['strand'] == '+')
        self.assertEqual(row['classification'], 'gained')
        self.assertAlmostEqual(row['score_difference'], 3 * math.log2(8.3 / 2.3))
        self.assertFalse(compare_pwm_variants('CCC', 'GCC', self.motifs, .9)['comparisons'])

    def test_mode_controls_render_without_changing_standard_form(self):
        root = Path(__file__).resolve().parents[1]
        env = Environment(loader=ChoiceLoader([DictLoader({'base.html':'{% block content %}{% endblock %}'}), FileSystemLoader(root / 'templates')]))
        template = env.get_template('exploration.html')
        values = {'analysis_mode':'standard', 'text':'', 'alternate_text':'', 'matrices':'', 'threshold':'.8', 'smoothing':'.1', 'background':'.25,.25,.25,.25'}
        common = {'mode':'pwm-scan', 'title':'PWM', 'csrf_token':'token', 'result':None, 'error':None, 'values':values}
        html = template.render(**common)
        self.assertIn('<option value="standard" selected>', html)
        self.assertIn('id="variant-inputs" hidden', html)
        self.assertIn('data-sequence-input="dna" disabled', html)
        values['analysis_mode'] = 'variant'
        html = template.render(**common)
        self.assertIn('<option value="variant" selected>', html)
        self.assertIn('name="alternate_text"', html)
        self.assertIn('Reference sequence (DNA or FASTA)', html)

    def test_invalid_inputs_and_scanner_compatibility(self):
        for ref, alt in [('AAA', 'AAAA'), ('A-A', 'AAA'), ('AAA', 'AXA'), ('>one\nAAA\n>two\nAAA', 'AAA')]:
            with self.subTest(ref=ref, alt=alt), self.assertRaises(ValueError):
                compare_pwm_variants(ref, alt, self.motifs)
        result = scan_pwm([{'id': 'test', 'sequence': 'AAA'}], self.motifs, .9)
        self.assertEqual([(x['start'], x['strand']) for x in result['hits']], [(1, '+')])
        self.assertAlmostEqual(result['hits'][0]['score'], 3 * math.log2(8.3 / 3.3))

    def test_saved_result_and_report_keep_comparison(self):
        import experiment_store
        from report_builder import build_report
        result = compare_pwm_variants('CAA', 'AAA', self.motifs)
        result['workflow'] = 'pwm-scan'
        row = result['comparisons'][0]
        presentation = {'tables': [{'title': 'Motif match changes', 'headings': ['Motif', 'Classification'],
                                    'rows': [[row['motif'], row['classification']]]}]}
        with tempfile.TemporaryDirectory() as folder:
            app = types.SimpleNamespace(config={'HISTORY_DATABASE': str(Path(folder) / 'history.sqlite')}, instance_path=folder)
            with patch.object(experiment_store, 'current_app', app), patch.object(experiment_store, 'current_owner', return_value='test-owner'):
                run = experiment_store.save_experiment('Variant motif comparison', 'pwm-scan', result, '/pwm-scan',
                    {'analysis_mode':'variant','text':'CAA','alternate_text':'AAA','matrices':MATRIX}, presentation)
                saved = experiment_store.experiment(run)
                self.assertEqual(saved['payload']['comparisons'], result['comparisons'])
                self.assertEqual(json.loads(json.dumps(saved))['payload']['comparisons'], result['comparisons'])
                self.assertEqual(saved['payload']['inputs'], {'reference':'CAA', 'alternate':'AAA'})
                self.assertEqual(saved['form']['analysis_mode'], 'variant')
                report = build_report(saved)
                self.assertEqual(report['tables'][0]['rows'], [['A-rich', 'gained']])
                self.assertIn('computational predictions', ' '.join(report['warnings']))

    def test_pwm_handler_modes_and_saved_replay_without_model_loading(self):
        from core.dna_inputs import parse_records
        source = Path(__file__).resolve().parents[1] / 'exploration_views.py'
        functions = [node for node in ast.parse(source.read_text()).body
                     if isinstance(node, ast.FunctionDef) and node.name in ('run', 'input_text')]
        for function in functions: function.decorator_list = []
        request = types.SimpleNamespace(method='POST', files={}, path='/pwm-scan', form={})
        studio = types.ModuleType('studio_web')
        studio.MODELS, studio.PROVENANCE, studio.inference_lock = {}, {}, None
        studio.model_choices = lambda: (_ for _ in ()).throw(AssertionError('PWM must not inspect model choices'))
        studio.parse_sequence = studio.resolve_model = lambda *args: None
        workbench = types.ModuleType('workbench')
        workbench.parse_batch = lambda text, parser: parse_records(text)
        saved = []
        def save(title, workflow, result, path, form, presentation):
            saved.append((workflow, dict(form), dict(result), presentation))
            return 'a' * 32
        class Response:
            def __init__(self, data, status): self.data, self.headers = (data, status), {}
        namespace = {'request':request, 'check_csrf':lambda:None, 'time':time, 'EXAMPLE_MATRIX':MATRIX, 'TITLES':{'pwm-scan':'PWM motif scanning'},
                     'parse_motifs':parse_motifs, 'scan_pwm':scan_pwm, 'compare_pwm_variants':compare_pwm_variants,
                     'save_experiment':save, 'experiment':lambda identifier: {'id':identifier},
                     'render_template':lambda template, **context:context, 'make_response':Response,
                     'current_app':types.SimpleNamespace(logger=types.SimpleNamespace(exception=lambda *args:None))}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'), namespace)
        with patch.dict(sys.modules, {'studio_web':studio, 'workbench':workbench}), patch('core.genomic_forms.reference_context', return_value={'reference_choices': {}, 'reference_id': 'synthetic'}):
            request.form = {'analysis_mode':'variant','text':'CAA','alternate_text':'AAA','matrices':MATRIX,'threshold':'0.9'}
            context, status = namespace['run']('pwm-scan').data
            self.assertEqual(status, 200)
            self.assertEqual(context['result']['comparisons'][0]['classification'], 'gained')
            self.assertEqual(saved[-1][1]['alternate_text'], 'AAA')
            self.assertEqual(saved[-1][1]['analysis_mode'], 'variant')
            self.assertEqual(saved[-1][3]['tables'][0]['rows'][0][-1], '▲ Gained')
            request.form = {'text':'AAA','matrices':MATRIX,'threshold':'0.9'}
            context, status = namespace['run']('pwm-scan').data
            self.assertEqual(status, 200)
            self.assertIn('hits', context['result'])
            self.assertEqual(saved[-1][1]['analysis_mode'], 'standard')
            count = len(saved)
            request.form = {'analysis_mode':'variant','text':'AAA','alternate_text':'AAAA','matrices':MATRIX}
            context, status = namespace['run']('pwm-scan').data
            self.assertEqual(status, 400)
            self.assertEqual(len(saved), count)


if __name__ == '__main__':
    unittest.main()
