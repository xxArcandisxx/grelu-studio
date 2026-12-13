"""Render the analysis template without starting the application or loading models."""
import unittest
from html.parser import HTMLParser
from pathlib import Path

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []

    def handle_starttag(self, tag, attrs):
        self.items.append((tag, dict(attrs)))


class BuilderLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = Environment(loader=ChoiceLoader([
            DictLoader({'base.html': '{% block content %}{% endblock %}{% block scripts %}{% endblock %}'}),
            FileSystemLoader('templates')]), autoescape=select_autoescape(['html']))

    def render(self, analysis_mode='builder', result=None, error=None):
        mutations = {'a_position': '3', 'a_ref': 'G', 'a_alt': 'T',
                     'b_position': '8', 'b_ref': 'T', 'b_alt': 'A'}
        html = self.env.get_template('analysis.html').render(
            mode='multi-allelic', title='Multi-Allelic & Combinatorial', analysis_mode=analysis_mode,
            choices={'local': {'human': 'GM12878'}, 'zoo': [], 'lengths': {'human': 12}, 'length_errors': {}},
            selected='human', fasta='ACGTACGTACGT', mutations=mutations, result=result,
            error=error, preview=None, columns=[], rows=[], csrf_token='test')
        parsed = Elements()
        parsed.feed(html)
        return html, parsed.items

    def test_builder_keeps_values_and_structure_after_success(self):
        result = {'analysis_mode': 'builder', 'saved_run_id': 'abc123', 'actual_model': 'GM12878',
                  'results': {'interactions': []}, 'inputs': [], 'evidence': [], 'warnings': []}
        initial, _ = self.render()
        html, items = self.render(result=result)
        self.assertIn('layout result-stack-layout', html)
        self.assertIn('layout result-stack-layout', initial)
        self.assertNotIn('builder-results-layout', html)
        css = Path('static/workspace-theme.css').read_text()
        self.assertIn('.result-stack-layout #mutation-fields:not([hidden])', css)
        self.assertIn('grid-template-columns: repeat(auto-fit', css)
        self.assertLess(html.index('<aside'), html.index('id="interaction-results"'))
        self.assertIn('value="builder" selected', html)
        self.assertTrue(any(tag == 'option' and attrs.get('value') == 'human' and 'selected' in attrs
                            for tag, attrs in items))
        self.assertIn('>ACGTACGTACGT</textarea>', html)
        for key, value in [('a_position', '3'), ('a_ref', 'G'), ('a_alt', 'T'),
                           ('b_position', '8'), ('b_ref', 'T'), ('b_alt', 'A')]:
            self.assertTrue(any(attrs.get('name') == key and attrs.get('value') == value for _, attrs in items))
        for key in ('preview-combinations', 'analysis-submit', 'download-fasta', 'download-csv', 'download-record'):
            self.assertTrue(any(attrs.get('id') == key for _, attrs in items))
        self.assertIn('data-new-experiment="abc123"', html)

    def test_scroll_marker_only_for_successful_builder(self):
        for mode, error in [('builder', None), ('builder', 'Invalid mutation'), ('manual', None)]:
            html, _ = self.render(analysis_mode=mode, error=error)
            self.assertNotIn('id="interaction-results"', html)
            self.assertEqual('layout result-stack-layout' in html, mode == 'builder')
        manual = {'analysis_mode': 'manual', 'saved_run_id': 'manual', 'actual_model': 'GM12878',
                  'evidence': [], 'warnings': []}
        html, _ = self.render(analysis_mode='manual', result=manual)
        self.assertIn('result-stack-layout', html)
        self.assertNotIn('id="interaction-results"', html)
        script = Path('static/analysis.js').read_text()
        self.assertIn("getElementById('interaction-results')", script)
        self.assertIn('sessionStorage.getItem(key)', script)
        self.assertIn('prefers-reduced-motion: reduce', script)
        self.assertIn('scrollIntoView', script)
        self.assertIn("layout.classList.toggle('result-stack-layout', builder || layout.dataset.manualResults === 'true')", script)


if __name__ == '__main__':
    unittest.main()
