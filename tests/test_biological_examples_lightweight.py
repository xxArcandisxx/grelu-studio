"""Real example API -> production JS DOM doubles -> real evaluation/export handlers."""
import csv
import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_biological_evaluation_web_lightweight as web_tests


class BiologicalExampleTests(unittest.TestCase):
    setUp=web_tests.BiologicalWebTests.setUp
    payload=web_tests.BiologicalWebTests.payload

    def example(self,kind):
        response=self.client.get('/api/examples/benchmark',query_string={'benchmark_mode':'biological','evaluation_type':kind})
        self.assertEqual(response.status_code,200,response.text)
        return response.json

    def submit(self,fields):
        return self.payload(self.client.post('/research/benchmark',data={**fields,'csrf_token':'bio-csrf'}))

    def check_exports(self,result):
        identifier=result['saved_run_id']
        self.assertEqual(self.client.get('/experiments/'+identifier).status_code,200)
        snapshot=self.client.get('/experiments/'+identifier+'/record.json').json
        self.assertEqual(snapshot['payload']['metrics'],result['metrics'])
        records=list(csv.DictReader(io.StringIO(self.client.get('/research/benchmark/biological/'+identifier+'/matched').text)))
        self.assertEqual([r['id'] for r in records],[r['id'] for r in result['matched_records']])
        self.assertEqual([r['observed'] for r in records],[r['observed_text'] for r in result['matched_records']])
        metrics=list(csv.DictReader(io.StringIO(self.client.get('/research/benchmark/biological/'+identifier+'/metrics').text)))
        for row in metrics:
            if row['metric'] in result['metrics']:
                self.assertAlmostEqual(float(row['point']),result['metrics'][row['metric']]['point'])
        report=self.client.get('/experiments/'+identifier+'/report.html')
        self.assertEqual(report.status_code,200)
        for chart in result['charts']:
            if chart['kind']=='line':self.assertIn(chart['polyline'],report.text)
            else:self.assertIn('cx="'+str(chart['points'][0]['px'])+'"',report.text)

    def test_both_example_contracts_and_rendered_controls(self):
        page=self.client.get('/research/benchmark?benchmark_mode=biological').text
        self.assertEqual(page.count('data-load-example="benchmark"'),2)
        self.assertIn('Evaluation type / example',page)
        for kind in ('regression','binary'):
            data=self.example(kind);fields=data['fields']
            self.assertIn('Synthetic example — for software demonstration only.',data['message'])
            for name in fields:self.assertIn('name="'+name+'"',page)
            self.assertEqual(fields['model_id'],'unknown');self.assertEqual(fields['data_nature'],'synthetic')
            self.assertEqual(fields['evaluation_split'],'unknown')
            self.assertEqual(fields['scale_relation'],'compatible' if kind=='regression' else 'unverified')
            for name in ('prediction_scale','measurement_scale'):
                self.assertEqual(fields[name],'synthetic_demo_units' if kind=='regression' else '')
            for name in ('independent_confirm','assembly','checkpoint_sha256','training_run_id','saved_prediction_id','source_sha256','group_column','pool_subsets','pool_chromosomes'):
                self.assertFalse(fields[name],name)
            rows=list(csv.DictReader(io.StringIO(fields['bio_text'])))
            self.assertEqual(len({r['id'] for r in rows}),len(rows))
            for name in ('id_column','prediction_column','observed_column'):self.assertIn(fields[name],rows[0])
            self.assertEqual(fields['bio_text'],data['files'][0]['content'])
        self.assertEqual(self.client.get('/api/examples/benchmark?benchmark_mode=biological&evaluation_type=wrong').status_code,400)
        from experiment_store import database
        with self.app.app_context():
            db=database();count=db.execute('SELECT COUNT(*) FROM experiments').fetchone()[0];db.close()
        self.assertEqual(count,0)  # Loading prepares inputs; evaluation is a separate POST.

    def test_regression_real_metrics_intervals_history_exports_and_replay(self):
        fields=self.example('regression')['fields'];result=self.submit(fields)
        pairs=list(csv.DictReader(io.StringIO(fields['bio_text'])))
        p=[float(r['predicted']) for r in pairs];y=[float(r['observed']) for r in pairs];n=len(y)
        def correlation(a,b):
            am=sum(a)/len(a);bm=sum(b)/len(b)
            return sum((x-am)*(z-bm) for x,z in zip(a,b))/math.sqrt(sum((x-am)**2 for x in a)*sum((z-bm)**2 for z in b))
        ranks=lambda values:[sorted(values).index(value)+1 for value in values]
        mse=sum((a-b)**2 for a,b in zip(p,y))/n
        expected={'mse':mse,'rmse':math.sqrt(mse),'mae':sum(abs(a-b) for a,b in zip(p,y))/n,
                  'r_squared':1-n*mse/sum((v-sum(y)/n)**2 for v in y),'pearson':correlation(p,y),'spearman':correlation(ranks(p),ranks(y))}
        for name,value in expected.items():
            self.assertAlmostEqual(result['metrics'][name]['point'],value)
            self.assertIsNotNone(result['metrics'][name]['ci95']);self.assertGreaterEqual(result['metrics'][name]['valid_resamples'],160)
        self.assertLess(result['metrics']['pearson']['point'],1)
        self.assertEqual(result['charts'][0]['reference'],'identity')
        self.assertEqual([(r['x'],r['y']) for r in result['charts'][0]['points']],list(zip(p,y)))
        self.assertEqual(result['uncertainty']['seed'],0);self.assertEqual(result['uncertainty']['iterations'],200)
        repeated=self.submit(fields);self.assertEqual(result['metrics'],repeated['metrics'])
        self.assertEqual(result['split_provenance']['verified_status'],'unknown')
        self.check_exports(result)

    def test_binary_real_pairwise_auroc_ap_baseline_curves_and_exports(self):
        fields=self.example('binary')['fields'];result=self.submit(fields)
        rows=list(csv.DictReader(io.StringIO(fields['bio_text'])))
        pairs=[(float(r['predicted']),int(r['observed'])) for r in rows]
        positives=[p for p,y in pairs if y];negatives=[p for p,y in pairs if not y]
        auc=sum((p>n)+.5*(p==n) for p in positives for n in negatives)/(len(positives)*len(negatives))
        hits=0;ap=0
        for rank,(_,label) in enumerate(sorted(pairs,reverse=True),1):
            hits+=label
            if label:ap+=hits/rank/len(positives)
        self.assertAlmostEqual(result['metrics']['auroc']['point'],auc)
        self.assertAlmostEqual(result['metrics']['average_precision']['point'],ap)
        self.assertTrue(.5<auc<1);self.assertTrue(0<ap<1)
        self.assertEqual(result['class_counts']['prevalence'],.5);self.assertEqual(result['class_counts']['ap_baseline'],.5)
        self.assertEqual(len(result['charts']),2)
        for metric in result['metrics'].values():self.assertIsNotNone(metric['ci95']);self.assertEqual(metric['valid_resamples'],200)
        self.assertIn('not calibrated probabilities',fields['experimental_origin'])
        self.check_exports(result)

    def test_actual_js_loaded_fields_submit_and_standard_example_stays_unchanged(self):
        node=shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).is_file():self.skipTest('Node unavailable; production JS controller unverified')
        # Standard's existing builder imports these names but must not resolve/load models.
        with patch.dict(sys.modules['studio_web'].__dict__,{'MODELS':{},'ZOO_MODELS':{},'resolve_model':lambda *_:self.fail('No model resolution for benchmark examples')}):
            standard=self.client.get('/api/examples/benchmark?kind=binary').json
        from example_views import ROOT
        self.assertEqual(standard['fields']['text'],(ROOT/'test-inputs/09b_Benchmark_Evaluation_binary_classification.csv').read_text())
        fixtures={'standard':standard,**{kind:self.example(kind) for kind in ('regression','binary')}}
        checked=subprocess.run([node,'tests/check_biological_examples.js'],input=json.dumps(fixtures),capture_output=True,text=True)
        self.assertEqual(checked.returncode,0,checked.stdout+checked.stderr)
        submissions=json.loads(checked.stdout)
        for kind,fields in submissions.items():
            self.assertEqual(fields['evaluation_type'],kind)
            self.assertEqual(self.submit(fields)['matching']['matched'],8 if kind=='regression' else 12)
