"""Actual Flask routes/templates and temporary snapshots; no server or model imports."""
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from flask import Flask, session
from core.dataset import dataset_overview
from core.dataset_splitting import DEFAULTS
from experiment_views import experiments
from research_views import research
from test_dataset_splitting_lightweight import FASTA, CSV


class DatasetSplittingWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.app=Flask(__name__,root_path=str(Path.cwd()),instance_path=str(root/'instance'))
        self.app.secret_key='only-a-test-secret'
        self.app.config.update(TESTING=True,HISTORY_DATABASE=str(root/'history.db'),ACCOUNT_DATABASE=str(root/'accounts.db'),
                               GENOME_STORAGE_ROOT=str(root/'genomes'),GENOMIC_REFERENCES={})
        self.app.register_blueprint(research);self.app.register_blueprint(experiments)
        @self.app.context_processor
        def context():
            session.setdefault('csrf_token','phase4-test-csrf')
            return {'current_user':None,'csrf_token':session['csrf_token']}
        self.client=self.app.test_client();self.client.get('/research/dataset')
        self.csrf='phase4-test-csrf'
        studio=types.ModuleType('studio_web');studio.model_choices=lambda:{'local':{},'zoo':[]}
        engine=types.ModuleType('engine')
        def forbidden_inference(*args,**kwargs):raise AssertionError('Dataset splitting must not call inference')
        engine.execute_platform_workflow=forbidden_inference
        self.stub=patch.dict(sys.modules,{'studio_web':studio,'engine':engine});self.stub.start();self.addCleanup(self.stub.stop)

    def post(self, **values):
        return self.client.post('/research/dataset',data={'csrf_token':self.csrf,'dataset_mode':'split',
            'split_action':'generate','kind':'fasta','text':FASTA,**DEFAULTS,**values})

    def payload(self,response):
        match=re.search(r'<script[^>]*id="run-record"[^>]*>(.*?)</script>',response.text,re.S)
        self.assertIsNotNone(match,response.text[:400])
        return json.loads(match[1])

    def test_rendered_default_and_split_modes_fields_and_dynamic_script(self):
        page=self.client.get('/research/dataset')
        self.assertEqual(page.status_code,200)
        self.assertIn('value="overview" selected',page.text)
        self.assertIn('Explore the contents, quality, and characteristics of your DNA dataset.',page.text)
        self.assertIn('dataset-splitting.js',page.text)
        for text in ('Analyze Leakage','Generate Splits','name="train_percent"','name="seed"','name="split_method"'):
            self.assertIn(text,page.text)
        split=self.client.get('/research/dataset?dataset_mode=split')
        self.assertEqual(split.status_code,200)
        self.assertIn('value="split" selected',split.text)
        self.assertIn('Split DNA datasets and check for overlapping or repeated sequences.',split.text)
        self.assertIn('name="csrf_token"',split.text)

    def test_generate_save_reload_report_exports_and_replay(self):
        response=self.post()
        self.assertEqual(response.status_code,200,response.text[:300])
        result=self.payload(response);sid=result['saved_run_id']
        self.assertEqual(result['summary']['records'],6)
        self.assertIn('result-stack-layout',response.text)
        snapshot=self.client.get('/experiments/'+sid+'/record.json').json
        self.assertEqual(snapshot['payload']['records'],result['records'])
        self.assertEqual(snapshot['form']['dataset_mode'],'split')
        self.assertEqual(snapshot['metadata']['random_seed'],0)
        report=self.client.get('/experiments/'+sid+'/report.html')
        self.assertEqual(report.status_code,200)
        self.assertIn('Split proportions',report.text)
        self.assertIn('not group-aware',report.text)
        with patch('studio_web.model_choices',side_effect=AssertionError('Split history must not inspect models')):
            detail=self.client.get('/experiments/'+sid)
        self.assertEqual(detail.status_code,200)
        self.assertIn('/research/dataset/splits/'+sid+'/train',detail.text)
        for artifact in ('train','validation','test','assignments','leakage-json','leakage-csv'):
            download=self.client.get('/research/dataset/splits/'+sid+'/'+artifact)
            self.assertEqual(download.status_code,200,artifact)
            self.assertIn('attachment;',download.headers['Content-Disposition'])
            self.assertEqual(download.headers['Cache-Control'],'no-store')
        repeated=self.payload(self.client.post('/research/dataset',data={**snapshot['form'],'csrf_token':self.csrf}))
        self.assertEqual(repeated['records'],result['records'])
        self.assertEqual(repeated['groups'],result['groups'])

    def test_csv_upload_metadata_labels_and_training_schema_exports(self):
        response=self.post(kind='csv',text='',file=(io.BytesIO(CSV.encode()),'dataset.csv'))
        self.assertEqual(response.status_code,200,response.text[:300])
        data=self.payload(response);sid=data['saved_run_id']
        self.assertEqual(data['records'][0]['metadata']['note'],'first')
        self.assertNotIn('sequence',data['records'][0]['metadata'])
        report=json.loads(self.client.get('/research/dataset/splits/'+sid+'/leakage-json').data)
        self.assertEqual(report['settings']['seed'],0)
        self.assertEqual(report['dataset_identity']['filename'],'dataset.csv')
        original=self.client.get('/research/dataset/splits/'+sid+'/train').text
        self.assertTrue(original.startswith('id,sequence,label,assembly,chrom,start,end,note'))
        training=self.client.get('/research/dataset/splits/'+sid+'/train-training').text
        self.assertTrue(training.startswith('sequence,label\n'))
        self.assertIn('does not honor',data['training_integration'])

    def test_analyze_without_splits_saves_relationships_but_no_dataset_exports(self):
        response=self.post(split_action='analyze',text='>a\nAAAA\n>b\nTTTT')
        self.assertEqual(response.status_code,200)
        data=self.payload(response)
        self.assertFalse(data['exportable'])
        self.assertNotIn('split_counts',data)
        sid=data['saved_run_id']
        self.assertEqual(self.client.get('/research/dataset/splits/'+sid+'/train').status_code,400)
        self.assertEqual(self.client.get('/research/dataset/splits/'+sid+'/leakage-json').status_code,200)

    def test_invalid_fields_are_local_and_failed_requests_are_not_saved(self):
        cases=[({'seed':'invalid'},'seed'),({'train_percent':'79'},'train_percent'),({'kind':'csv','text':'sequence,label\nAAAA,nan'},'text'),
               ({'text':'>a\nAAAA'},'text'),({'split_action':'unknown'},'split_method')]
        for fields,key in cases:
            response=self.post(**fields)
            self.assertEqual(response.status_code,400,fields)
            self.assertNotIn('id="run-record"',response.text)
            self.assertIn('role="alert"',response.text)
        with self.app.app_context():
            from experiment_store import database
            db=database()
            try:self.assertEqual(db.execute('SELECT COUNT(*) FROM experiments').fetchone()[0],0)
            finally:db.close()
        self.assertEqual(self.post(csrf_token='bad').status_code,400)
        self.assertEqual(self.post(dataset_mode='unsupported').status_code,400)

    def test_chromosome_cross_split_failure_shows_findings_without_save_or_exports(self):
        changed=CSV.replace('d,AAAC','d,TTTT')
        response=self.post(kind='csv',text=changed,split_method='chromosome',train_chromosomes='chr1',validation_chromosomes='chr2',test_chromosomes='chr3')
        self.assertEqual(response.status_code,400)
        data=self.payload(response)
        self.assertEqual(data['status'],'blocked')
        self.assertFalse(data['exportable'])
        self.assertNotIn('saved_run_id',data)
        self.assertIn('Dataset exports blocked',response.text)
        self.assertNotIn('>Training dataset</a>',response.text)
        with self.app.app_context():
            from experiment_store import database
            db=database()
            try:self.assertEqual(db.execute('SELECT COUNT(*) FROM experiments').fetchone()[0],0)
            finally:db.close()

    def test_private_exports_cannot_be_read_from_another_session(self):
        sid=self.payload(self.post())['saved_run_id']
        other=self.app.test_client()
        self.assertEqual(other.get('/research/dataset/splits/'+sid+'/train').status_code,404)
        self.assertEqual(other.get('/experiments/'+sid+'/record.json').status_code,404)
        self.assertEqual(self.client.get('/research/dataset/splits/'+sid+'/unknown').status_code,400)

    def test_standard_overview_matches_existing_calculation_and_strict_schema(self):
        for text,kind in [(FASTA,'fasta'),('sequence,label\nAAAA,0\nCCCC,1','csv')]:
            response=self.client.post('/research/dataset',data={'text':text,'kind':kind})
            self.assertEqual(response.status_code,200)
            old,_=dataset_overview(text,kind)
            actual=self.payload(response)
            self.assertEqual(actual['summary'],old['summary'])
            self.assertNotIn('dataset_mode',actual)
        self.assertEqual(self.client.post('/research/dataset',data={'kind':'csv','text':CSV}).status_code,400)

    def test_bed_reuses_existing_extractor_names_strand_and_provenance(self):
        bed='chrTest\t0\t4\tfirst\t0\t+\nchrTest\t4\t8\tsecond\t0\t-\nchrTest\t8\t12\tthird\t0\t+'
        response=self.post(split_action='analyze',kind='bed',reference_genome='synthetic',text='',file=(io.BytesIO(bed.encode()),'regions.bed'))
        self.assertEqual(response.status_code,200,response.text[:300])
        data=self.payload(response)
        from genomic_views import normalize_genomic_input
        with self.app.test_request_context():
            rows,provenance=normalize_genomic_input('bed','synthetic',bed,None)
        self.assertEqual([r['sequence'] for r in data['records']],[r['sequence'] for r in rows])
        self.assertEqual([r['id'] for r in data['records']],['first','second','third'])
        self.assertEqual(data['records'][1]['coordinates']['strand'],'-')
        self.assertEqual(data['genomic_checks']['records_checked'],3)
        self.assertEqual(data['genomic_provenance']['reference'],provenance['reference'])

    def test_size_utf8_snapshot_limits_and_no_models_jobs_or_inference(self):
        import lab_compute,lab_jobs
        with patch.object(lab_compute,'train',side_effect=AssertionError('No training')), \
             patch.object(lab_jobs,'submit_job',side_effect=AssertionError('No jobs')):
            self.assertEqual(self.post().status_code,200)
            self.assertEqual(self.post(split_action='analyze').status_code,200)
            self.assertFalse(any(name=='torch' or name.startswith('grelu.') or name=='grelu' for name in sys.modules))
        self.assertEqual(self.post(text='',file=(io.BytesIO(b'x'*550001),'large.fa')).status_code,400)
        self.assertEqual(self.post(text='',file=(io.BytesIO(b'\xff'),'bad.fa')).status_code,400)
        with patch('dataset_split_views.MAX_SNAPSHOT_BYTES',100):
            self.assertEqual(self.post().status_code,400)

    def test_saved_naming_and_renaming_reuses_existing_flow(self):
        sid=self.payload(self.post())['saved_run_id']
        prompt=self.client.post('/experiments/'+sid+'/name-prompt',data={'csrf_token':self.csrf})
        self.assertEqual(prompt.status_code,200)
        renamed=self.client.post('/experiments/'+sid+'/rename',data={'csrf_token':self.csrf,'title':'My split'})
        self.assertEqual(renamed.status_code,200)
        self.assertEqual(self.client.get('/experiments/'+sid+'/record.json').json['title'],'My split')

    def test_production_javascript_mode_and_upload_validation(self):
        import shutil,subprocess
        node=shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).is_file():self.skipTest('JavaScript runtime unavailable')
        for args in ([node,'--check','static/dataset-splitting.js'],[node,'tests/check_dataset_splitting.js']):
            completed=subprocess.run(args,capture_output=True,text=True)
            self.assertEqual(completed.returncode,0,completed.stderr)

    def test_existing_overview_snapshot_is_not_changed_by_split_runs(self):
        overview=self.client.post('/research/dataset',data={'kind':'fasta','text':FASTA})
        sid=self.payload(overview)['saved_run_id']
        original=self.client.get('/experiments/'+sid+'/record.json').json
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.client.get('/experiments/'+sid+'/record.json').json,original)
        with patch('studio_web.model_choices',return_value={'local':{},'zoo':[]}) as choices:
            self.assertEqual(self.client.get('/experiments/'+sid).status_code,200)
            choices.assert_called_once()


if __name__=='__main__':unittest.main()
