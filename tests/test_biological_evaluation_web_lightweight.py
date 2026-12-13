"""Actual biological benchmark routes, private snapshots and mocked held-out inference."""
import contextlib
import copy
import io
import json
import hashlib
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

# Import numeric extensions before per-test sys.modules isolation; native NumPy
# modules cannot be unloaded/reimported by patch.dict cleanup in Python 3.14.
import sklearn.metrics

from flask import Flask,session
from experiment_views import experiments
from lab_views import lab
from research_views import research,benchmark
from core.training_inputs import manual_prepared
from test_prepared_training_lightweight import datasets,sequence
from test_biological_evaluation_lightweight import settings,prediction_payload


class BiologicalWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        folder=Path(self.tmp.name)
        self.app=Flask(__name__,root_path=str(Path.cwd()),instance_path=str(folder/'instance'));self.app.secret_key='test-only'
        self.app.config.update(ENABLE_BIOLOGICAL_EVALUATION=True,TESTING=True,HISTORY_DATABASE=str(folder/'history.db'),ACCOUNT_DATABASE=str(folder/'accounts.db'),LAB_ROOT=str(folder/'lab'),GENOME_STORAGE_ROOT=str(folder/'genomes'),GENOMIC_REFERENCES={})
        self.app.register_blueprint(research);self.app.register_blueprint(experiments);self.app.register_blueprint(lab)
        from example_views import examples
        self.app.register_blueprint(examples)
        @self.app.context_processor
        def context():session.setdefault('csrf_token','bio-csrf');return {'csrf_token':session['csrf_token'],'current_user':None}
        studio=types.ModuleType('studio_web');studio.inference_lock=contextlib.nullcontext()
        studio.model_choices=lambda:(_ for _ in ()).throw(AssertionError('Biological evaluation must not inspect/load models'))
        p=patch.dict(sys.modules,{'studio_web':studio});p.start();self.addCleanup(p.stop)
        p=patch('lab_jobs.submit_job',side_effect=AssertionError('No automatic inference or training'));p.start();self.addCleanup(p.stop)
        self.client=self.app.test_client();self.client.get('/research/benchmark?benchmark_mode=biological')
        with self.client.session_transaction() as s:s.setdefault('lab_owner','phase5-fixture-owner')

    def save(self,payload,workflow='predict',form=None):
        from experiment_store import save_experiment
        with self.client.session_transaction() as s:owner='guest:'+s['lab_owner']
        with self.app.app_context():return save_experiment('Synthetic fixture run',workflow,payload,'/training' if workflow=='training' else '/variants',form or {},owner_id=owner)

    def post(self,**fields):
        return self.client.post('/research/benchmark',data={**settings(ci_iterations='20'),'benchmark_mode':'biological','prediction_path':'combined','csrf_token':'bio-csrf',
            'bio_text':'id,predicted,observed\na,1,1\nb,2,2\nc,2,3\nd,5,4',**fields})

    def payload(self,response):
        self.assertEqual(response.status_code,200,response.text[:500])
        match=re.search(r'id="run-record"[^>]*>(.*?)</script>',response.text,re.S)
        self.assertIsNotNone(match,response.text[:500]);return json.loads(match[1])

    def training(self,include_test=True):
        texts,_=datasets()
        if not include_test:texts['test']=''
        package=manual_prepared(texts,'csv','',50)
        self.checkpoint=Path(self.tmp.name)/'mock-checkpoint.pt';self.checkpoint.write_bytes(b'not a neural checkpoint; test fixture only')
        sha=hashlib.sha256(self.checkpoint.read_bytes()).hexdigest()
        model={'model_id':'synthetic trained fixture','checkpoint_sha256':sha}
        payload={'input_mode':'prepared','input_length':50,'model_key':'local-fixture','target_track':'T','model_provenance':model,
                 'training_inputs':package['metadata'],'held_out_test_records':2 if include_test else 0,'training_records':6,'validation_records':2,'test_evaluated':False}
        form={'training_mode':'prepared','prepared_format':'csv',**{'training_'+s:t for s,t in texts.items()}}
        identifier=self.save(payload,'training',form)
        return identifier,payload,package,model

    def test_production_javascript_mode_file_and_source_controls(self):
        import shutil,subprocess
        node=shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).is_file():self.skipTest('JavaScript runtime unavailable')
        for args in ([node,'--check','static/biological-evaluation.js'],[node,'tests/check_biological_evaluation.js']):
            result=subprocess.run(args,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_real_rendered_modes_and_standard_benchmark_unchanged(self):
        page=self.client.get('/research/benchmark')
        self.assertEqual(page.status_code,200)
        self.assertIn('value="standard" selected',page.text)
        self.assertIn('Biological Evaluation',page.text)
        self.assertIn('name="selected_score"',page.text)
        self.assertIn('name="observed_column"',page.text)
        text='observed,predicted\n1,1\n2,2\n3,2\n4,5'
        expected,_=benchmark(text,'regression')
        actual=self.payload(self.client.post('/research/benchmark',data={'text':text,'kind':'regression'}))
        self.assertEqual(actual['metrics'],expected['metrics'])
        self.assertNotIn('benchmark_mode',actual)
        # Standard binary's original probability restriction remains unchanged.
        self.assertEqual(self.client.post('/research/benchmark',data={'kind':'binary','text':'observed,predicted\n0,-1\n1,2\n0,3'}).status_code,400)

    def test_combined_upload_save_history_replay_and_all_exports(self):
        response=self.post(bio_text='',bio_file=(io.BytesIO(b'id,predicted,observed\na,1,1\nb,2,2\nc,2,3\nd,5,4'),'combined.csv'))
        result=self.payload(response);sid=result['saved_run_id']
        self.assertEqual(result['matching']['matched'],4)
        self.assertAlmostEqual(result['metrics']['mse']['point'],.5)
        self.assertIn('result-stack-layout',response.text)
        snapshot=self.client.get('/experiments/'+sid+'/record.json').json
        detail=self.client.get('/experiments/'+sid);self.assertEqual(detail.status_code,200)
        self.assertIn('Matched-record CSV',detail.text)
        report=self.client.get('/experiments/'+sid+'/report.html')
        self.assertEqual(report.status_code,200);self.assertIn('Prediction vs measurement',report.text)
        point=result['charts'][0]['points'][0]
        self.assertIn('cx="'+str(point['px'])+'"',report.text)
        for artifact in ('matched','metrics'):
            export=self.client.get('/research/benchmark/biological/'+sid+'/'+artifact)
            self.assertEqual(export.status_code,200);self.assertIn('attachment;',export.headers['Content-Disposition'])
        rerun=self.payload(self.client.post('/research/benchmark',data={**snapshot['form'],'csrf_token':'bio-csrf'}))
        self.assertEqual(rerun['metrics'],result['metrics'])
        self.assertEqual(rerun['matched_records'],result['matched_records'])

    def test_saved_source_options_task_selection_and_shuffled_matching(self):
        sid=self.save(prediction_payload())
        listing=self.client.get('/research/benchmark/prediction-sources').json
        self.assertIn(sid,[r['id'] for r in listing['sources']])
        public=self.client.get('/research/benchmark/predictions/'+sid).json
        self.assertEqual({f['key'] for f in public['fields']},{'activity:T','activity:Other'})
        self.assertNotIn('input_sequences',public['source'])
        result=self.payload(self.post(prediction_path='saved',saved_prediction_id=sid,selected_score='activity:T',bio_text='id,observed\nc,3\na,1\nb,2'))
        self.assertEqual([r['id'] for r in result['matched_records']],['a','b','c'])
        self.assertEqual(result['prediction_source']['model']['checkpoint_sha256'],'a'*64)
        self.assertEqual(result['declarations']['task'],'T')
        self.assertNotIn('input_sequences',result['prediction_source'])
        for fields in ({'selected_score':'bad'},{'measurement_task':'wrong'},{'bio_text':'id,observed\na,1\nx,2'}):
            base={'prediction_path':'saved','saved_prediction_id':sid,'selected_score':'activity:T','bio_text':'id,observed\na,1\nb,2\nc,3'};base.update(fields)
            self.assertEqual(self.post(**base).status_code,400)

    def test_unsupported_incomplete_foreign_sources_and_exports_are_rejected(self):
        unsupported=self.save({'history':[{'validation_loss':1}], 'held_out_test_records':3},'training')
        self.assertEqual(self.client.get('/research/benchmark/predictions/'+unsupported).status_code,400)
        self.assertEqual(self.post(prediction_path='saved',saved_prediction_id=unsupported,selected_score='activity:T').status_code,400)
        prediction=self.save(prediction_payload())
        other=self.app.test_client();other.get('/research/benchmark')
        self.assertEqual(other.get('/research/benchmark/predictions/'+prediction).status_code,404)
        self.assertNotIn(prediction,str(other.get('/research/benchmark/prediction-sources').json))
        result=self.payload(self.post());sid=result['saved_run_id']
        self.assertEqual(other.get('/research/benchmark/biological/'+sid+'/matched').status_code,404)
        self.assertEqual(self.client.get('/research/benchmark/biological/'+sid+'/unknown').status_code,400)

    def test_invalid_requests_csrf_and_no_successful_save(self):
        for fields in ({'csrf_token':'wrong'},{'bio_text':'id,predicted,observed\na,nan,2\nb,2,3'},
                       {'ci_iterations':'0'},{'measurement_task':'wrong'},{'bio_text':''},{'data_nature':'measured'},
                       {'scale_relation':'compatible','measurement_scale':'wrong'}):
            self.assertEqual(self.post(**fields).status_code,400,fields)
        from experiment_store import database
        with self.app.app_context():
            db=database();count=db.execute('SELECT COUNT(*) FROM experiments').fetchone()[0];db.close()
        self.assertEqual(count,0)

    def test_verified_test_provenance_requires_checkpoint_ids_and_exact_DNA(self):
        trained,payload,package,model=self.training()
        rows=[r for r in package['records'] if r['subset']=='test']
        pred={'ok':True,'model_provenance':model,'inputs':[{'id':r['id'],'sequence':r['sequence']} for r in rows],
              'results':{'predictions':[{'id':r['id'],'scores':{'T':i+1}} for i,r in enumerate(rows)]}}
        sid=self.save(pred)
        text='id,observed\n'+''.join(f"{r['id']},{i+1}\n" for i,r in enumerate(rows))
        result=self.payload(self.post(prediction_path='saved',saved_prediction_id=sid,selected_score='activity:T',bio_text=text,training_run_id=trained,evaluation_split='held_out_test'))
        self.assertEqual(result['split_provenance']['verified_status'],'held_out_test')
        self.assertIsNotNone(result['split_provenance']['recorded_checks']);self.assertIsNotNone(result['split_provenance']['fresh_checks'])
        wrong=copy.deepcopy(pred);wrong['inputs'][0]['sequence']=sequence(0)
        wrong_id=self.save(wrong)
        self.assertEqual(self.post(prediction_path='saved',saved_prediction_id=wrong_id,selected_score='activity:T',bio_text=text,training_run_id=trained).status_code,400)
        wrong=copy.deepcopy(pred);wrong['model_provenance']['checkpoint_sha256']='b'*64
        wrong_id=self.save(wrong)
        self.assertEqual(self.post(prediction_path='saved',saved_prediction_id=wrong_id,selected_score='activity:T',bio_text=text,training_run_id=trained).status_code,400)
        self.assertEqual(self.post(evaluation_split='held_out_test').status_code,400)

    def test_declared_or_mixed_subset_is_not_silently_called_held_out(self):
        trained,payload,package,model=self.training()
        rows=[package['records'][0],package['records'][-1]]
        sid=self.save({'ok':True,'model_provenance':model,'inputs':[{'id':r['id'],'sequence':r['sequence']} for r in rows],
            'results':{'predictions':[{'id':r['id'],'scores':{'T':1}} for r in rows]}})
        text='id,observed\n'+''.join(f"{r['id']},1\n" for r in rows)
        base={'prediction_path':'saved','saved_prediction_id':sid,'selected_score':'activity:T','bio_text':text,'training_run_id':trained}
        self.assertEqual(self.post(**base).status_code,400)
        result=self.payload(self.post(**base,pool_subsets='yes'))
        self.assertEqual(result['split_provenance']['verified_status'],'mixed')
        self.assertEqual(self.post(**base,pool_subsets='yes',evaluation_split='external').status_code,400)

    def test_held_out_prediction_only_runs_after_explicit_post_and_uses_test_records(self):
        trained,payload,package,model=self.training()
        calls=[];saved=[]
        def execute(workflow,params):
            calls.append(params)
            self.assertEqual(workflow,'predict');self.assertEqual(params['n_shuffles'],0);self.assertFalse(params['return_tracks'])
            self.assertEqual([r['id'] for r in params['sequences']],['r8','r9'])
            self.assertNotIn(sequence(0),[r['sequence'] for r in params['sequences']])
            return {'ok':True,'model':{},'results':{'predictions':[{'id':r['id'],'scores':{'T':1}} for r in params['sequences']]}}
        engine=types.ModuleType('engine');engine.execute_platform_workflow=execute
        def submit(kind,task,**kwargs):
            outcome=task('a'*32);saved.append(self.save(outcome,'held-out-prediction'));return 'a'*32
        registry={payload['model_key']:{'spec':{'source':'studio_trained','path':str(self.checkpoint),'seq_len':50},'provenance':model}}
        with patch('model_registry.registrations',return_value=registry),patch.dict(sys.modules,{'engine':engine}),patch('lab_jobs.submit_job',side_effect=submit):
            self.assertEqual(self.client.get('/research/benchmark/held-out/'+trained+'/predict').status_code,405)
            self.assertEqual(calls,[])
            response=self.client.post('/research/benchmark/held-out/'+trained+'/predict',data={'csrf_token':'bio-csrf'})
            self.assertEqual(response.status_code,303,response.text)
        self.assertEqual(len(calls),1)
        public=self.client.get('/research/benchmark/predictions/'+saved[0]).json
        self.assertEqual(public['source']['lineage']['training_run_id'],trained)
        self.assertEqual(self.client.post('/research/benchmark/held-out/'+trained+'/predict',data={'csrf_token':'bad'}).status_code,400)

    def test_held_out_prediction_rejects_missing_test_or_checkpoint_and_foreign_training(self):
        trained,payload,package,model=self.training(include_test=False)
        self.assertEqual(self.client.post('/research/benchmark/held-out/'+trained+'/predict',data={'csrf_token':'bio-csrf'}).status_code,400)
        trained,payload,package,model=self.training()
        with patch('model_registry.registrations',return_value={}):self.assertEqual(self.client.post('/research/benchmark/held-out/'+trained+'/predict',data={'csrf_token':'bio-csrf'}).status_code,400)
        missing={'local-fixture':{'spec':{'path':str(Path(self.tmp.name)/'missing.pt')},'provenance':model}}
        with patch('model_registry.registrations',return_value=missing):self.assertEqual(self.client.post('/research/benchmark/held-out/'+trained+'/predict',data={'csrf_token':'bio-csrf'}).status_code,400)
        other=self.app.test_client();other.get('/research/benchmark')
        self.assertEqual(other.post('/research/benchmark/held-out/'+trained+'/predict',data={'csrf_token':'bio-csrf'}).status_code,404)

    def test_chart_report_json_consistency_one_class_and_explicit_scale_rules(self):
        result=self.payload(self.post(evaluation_type='binary',bio_text='id,predicted,observed\na,-3,0\nb,-1,0\nc,2,1\nd,8,1'))
        self.assertEqual(result['metrics']['auroc']['point'],1)
        html=self.client.get('/experiments/'+result['saved_run_id']+'/report.html').text
        self.assertIn(result['charts'][0]['polyline'],html)
        self.assertIn('positive-prevalence',html)
        one=self.payload(self.post(evaluation_type='binary',bio_text='id,predicted,observed\na,1,1\nb,2,1\nc,3,1'))
        self.assertIsNone(one['metrics']['auroc']['point'])
        self.assertEqual(one['charts'],[])


if __name__=='__main__':unittest.main()
