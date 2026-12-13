"""Real handoff/training routes, mocked workers and private temporary snapshots."""
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

from flask import Flask,request,session
from core.dataset_splitting import DEFAULTS
from core.dna_inputs import parse_single
from core.training_inputs import automatic_metadata,training_plan
from experiment_views import experiments
from lab_views import lab
from research_views import research
from test_prepared_training_lightweight import datasets,sequence


class PreparedTrainingWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        folder=Path(self.tmp.name)
        self.app=Flask(__name__,root_path=str(Path.cwd()),instance_path=str(folder/'instance'))
        self.app.secret_key='test-only'
        self.app.config.update(TESTING=True,HISTORY_DATABASE=str(folder/'history.db'),ACCOUNT_DATABASE=str(folder/'accounts.db'),
            LAB_ROOT=str(folder/'lab'),GENOME_STORAGE_ROOT=str(folder/'genomes'),GENOMIC_REFERENCES={},TRAIN_BATCH_SIZE=8)
        self.app.register_blueprint(research);self.app.register_blueprint(experiments);self.app.register_blueprint(lab)
        @self.app.context_processor
        def context():
            session.setdefault('csrf_token','test-csrf')
            return {'current_user':None,'csrf_token':session['csrf_token']}
        studio=types.ModuleType('studio_web')
        studio.MODELS={'demo':{'source':'demo','seq_len':50},'fake':{'source':'demo','seq_len':50}}
        studio.PROVENANCE={key:{'model_id':key} for key in studio.MODELS};studio.ZOO_MODELS=()
        studio.resolve_model=lambda key:key if key in studio.MODELS else None
        studio.parse_sequence=parse_single
        studio.model_choices=lambda:{'local':{'demo':'Demo','fake':'Fake'},'lengths':{'demo':50,'fake':50},'length_errors':{},'zoo':[]}
        self.patchers=[patch.dict(sys.modules,{'studio_web':studio}),patch('lab_views.sync_models',lambda:None)]
        self.calls=[];self.submissions=[]
        def mocked_train(job,rows,spec,epochs,rate,target,data_source,model_name=None,prepared=None,input_metadata=None):
            actual,train_indices,val_indices,metadata=training_plan(rows,prepared)
            metadata=metadata or automatic_metadata(actual,train_indices,val_indices,input_metadata)
            self.calls.append({'rows':actual,'train':list(train_indices),'validation':list(val_indices),'metadata':metadata,'prepared':prepared})
            return {'input_mode':metadata['input_mode'],'training_inputs':metadata,'training_records':len(train_indices),'validation_records':len(val_indices),
                'held_out_test_records':metadata['subset_counts']['test'],'test_evaluated':False,'initial_validation_mse':1.,'best_validation_mse':.5,
                'history':[{'epoch':1,'training_loss':.4,'validation_loss':.5}],'epochs':epochs,'learning_rate':rate,'data_source':data_source,
                'model_provenance':{'model_id':'mock-only'},'warnings':metadata.get('warnings',[])}
        def submit(kind,task,**kwargs):
            self.submissions.append(kwargs)
            outcome=task('a'*32)
            from experiment_store import save_experiment
            sid=save_experiment(kind,request.path.strip('/'),outcome,request.path,kwargs['replay']['form'])
            self.last_saved=sid
            return 'a'*32
        self.patchers.extend([patch('lab_views.train',mocked_train),patch('lab_views.submit_job',submit)])
        for p in self.patchers:p.start();self.addCleanup(p.stop)
        self.client=self.app.test_client();self.client.get('/training')

    def post(self,**fields):
        return self.client.post('/training',data={'csrf_token':'test-csrf','model_name':'My model','length':'50','epochs':'1','learning_rate':'0.001','target':'0',**fields})

    def source(self,kind='csv'):
        if kind=='csv':text='id,sequence,label\n'+''.join(f'r{i},{sequence(i)},{i}\n' for i in range(20))
        else:text=''.join(f'>r{i}\n{sequence(i)}\n' for i in range(20))
        response=self.client.post('/research/dataset',data={'csrf_token':'test-csrf','dataset_mode':'split','split_action':'generate','kind':kind,'text':text,**DEFAULTS})
        self.assertEqual(response.status_code,200,response.text[:200])
        return json.loads(re.search(r'id="run-record"[^>]*>(.*?)</script>',response.text,re.S)[1])

    def token(self,source):
        response=self.client.post('/research/dataset/splits/'+source['saved_run_id']+'/training',data={'csrf_token':'test-csrf'})
        self.assertEqual(response.status_code,303,response.text)
        return response.location.split('prepared=')[1]

    def test_single_csv_existing_behavior_and_saved_mode(self):
        text='sequence,label\n'+''.join(f'{sequence(i)},{i}\n' for i in range(10))
        response=self.post(text=text)
        self.assertEqual(response.status_code,302,response.text[:200])
        call=self.calls[-1]
        self.assertIsNone(call['prepared'])
        self.assertEqual(call['metadata']['subset_counts'],{'train':8,'validation':2,'test':0})
        self.assertEqual(len(call['rows']),10)
        saved=self.client.get('/experiments/'+self.last_saved+'/record.json').json
        self.assertEqual(saved['payload']['input_mode'],'single')

    def test_prepared_uploads_and_optional_test_preserve_actual_boundaries(self):
        texts,_=datasets()
        response=self.post(training_mode='prepared',prepared_format='csv',**{
            'training_'+subset+'_file':(io.BytesIO(text.encode()),subset+'.csv') for subset,text in texts.items()})
        self.assertEqual(response.status_code,302,response.text[:200])
        call=self.calls[-1]
        self.assertEqual(call['metadata']['subset_counts'],{'train':6,'validation':2,'test':2})
        self.assertEqual([s for s,y in call['rows']],[sequence(i) for i in range(8)])
        self.assertEqual(call['metadata']['genomic_checks']['status'],'unavailable')
        self.assertNotIn(sequence(9),[s for s,y in call['rows']])

    def test_handoff_prefills_counts_and_never_starts_automatically(self):
        source=self.source();token=self.token(source)
        page=self.client.get('/training?prepared='+token)
        self.assertEqual(page.status_code,200,page.text[:200])
        for expected in ('value="prepared" selected','Training 16','Validation 2','Held-out test 2','name="prepared_source_id"','readonly',source['saved_run_id']):self.assertIn(expected,page.text)
        self.assertEqual(page.headers['Cache-Control'],'no-store')
        self.assertFalse(self.calls);self.assertFalse(self.submissions)
        self.assertNotIn(sequence(0),'/training?prepared='+token)

    def test_direct_source_start_verifies_provenance_and_durable_replay(self):
        source=self.source();token=self.token(source)
        self.client.get('/training?prepared='+token)
        response=self.post(training_mode='prepared',prepared_token=token)
        self.assertEqual(response.status_code,302,response.text[:200])
        metadata=self.calls[-1]['metadata']
        self.assertEqual(metadata['source']['experiment_id'],source['saved_run_id'])
        self.assertEqual(metadata['subset_counts'],source['split_counts'])
        for subset in ('train','validation','test'):
            self.assertEqual(metadata['subsets'][subset]['ids'],[r['id'] for r in source['records'] if r['subset']==subset])
        saved=self.client.get('/experiments/'+self.last_saved+'/record.json').json
        self.assertNotIn('prepared_token',saved['form'])
        self.assertEqual(saved['form']['prepared_source_id'],source['saved_run_id'])
        self.assertEqual(saved['payload']['held_out_test_records'],2)
        self.assertFalse(saved['payload']['test_evaluated'])
        report=self.client.get('/experiments/'+self.last_saved+'/report.html')
        self.assertIn('Training input boundaries',report.text)
        self.assertIn('Training subset identities',report.text)
        repeated=self.client.post('/training',data={**saved['form'],'csrf_token':'test-csrf'})
        self.assertEqual(repeated.status_code,302,repeated.text[:300])
        self.assertEqual(self.calls[-1]['metadata']['source']['sha256'],metadata['source']['sha256'])

    def test_owner_missing_expired_invalid_and_blocked_handoffs_reject(self):
        source=self.source();token=self.token(source)
        other=self.app.test_client();other.get('/training')
        self.assertEqual(other.get('/training?prepared='+token).status_code,404)
        self.assertEqual(other.post('/research/dataset/splits/'+source['saved_run_id']+'/training',data={'csrf_token':'test-csrf'}).status_code,404)
        self.assertEqual(self.client.get('/training?prepared=missing').status_code,404)
        with patch('genomic_transfer_store.time.time',return_value=time.time()+1000):self.assertEqual(self.client.get('/training?prepared='+token).status_code,404)
        self.assertEqual(self.client.post('/research/dataset/splits/'+source['saved_run_id']+'/training',data={'csrf_token':'wrong'}).status_code,400)
        from experiment_store import save_experiment
        with self.app.test_request_context():
            # Store invalid/blocked fixtures under the same explicit owner as the source.
            with self.client.session_transaction() as cookie:owner='guest:'+cookie['lab_owner']
            bad=save_experiment('Blocked','dataset',{'dataset_mode':'split','operation':'generate','status':'blocked','exportable':False},'/research/dataset',{},owner_id=owner)
        self.assertEqual(self.client.post('/research/dataset/splits/'+bad+'/training',data={'csrf_token':'test-csrf'}).status_code,400)
        self.assertFalse(self.calls)

    def test_unlabeled_source_requires_exact_fasta_labels(self):
        source=self.source('fasta');token=self.token(source)
        page=self.client.get('/training?prepared='+token)
        self.assertIn('FASTA requires a separate labels CSV',page.text)
        self.assertFalse(self.calls)
        invalid=self.post(training_mode='prepared',prepared_token=token)
        self.assertEqual(invalid.status_code,400)
        labels='id,label\n'+''.join(f'r{i},{i}\n' for i in range(20))
        response=self.post(training_mode='prepared',prepared_token=token,training_labels=labels)
        self.assertEqual(response.status_code,302,response.text[:300])
        self.assertEqual(self.calls[-1]['metadata']['subset_counts'],source['split_counts'])
        self.assertEqual(sorted(r['label'] for r in self.calls[-1]['prepared']['records']),list(range(20)))

    def test_single_fasta_with_labels_upload_and_malformed_labels(self):
        texts,labels=datasets('fasta')
        joined=''.join(texts.values())
        response=self.post(training_format='fasta',text=joined,training_labels_file=(io.BytesIO(labels.encode()),'labels.csv'))
        self.assertEqual(response.status_code,302,response.text[:300])
        self.assertEqual(self.calls[-1]['metadata']['source']['type'],'FASTA with explicit labels')
        count=len(self.calls)
        response=self.post(training_format='fasta',text=joined,training_labels=labels+'r0,7\n')
        self.assertEqual(response.status_code,400);self.assertEqual(len(self.calls),count)

    def test_manual_readiness_errors_and_source_editing_never_queue(self):
        texts,_=datasets()
        for fields in ({'training_validation':''},{'length':'51'},{'training_train':texts['train'].replace(sequence(1),sequence(0))},{'training_validation':texts['validation'].replace(sequence(6),sequence(0))}):
            values={'training_'+s:t for s,t in texts.items()};values.update(fields)
            response=self.post(training_mode='prepared',prepared_format='csv',**values)
            self.assertEqual(response.status_code,400)
        source=self.source();token=self.token(source)
        self.assertEqual(self.post(training_mode='prepared',prepared_token=token,training_train='edited').status_code,400)
        self.assertFalse(self.calls)

    def test_fine_tuning_uses_same_prepared_plan(self):
        texts,_=datasets()
        response=self.client.post('/fine-tuning',data={'csrf_token':'test-csrf','model_name':'Adapted','model':'fake','epochs':'1','learning_rate':'0.001','target':'0',
            'training_mode':'prepared','prepared_format':'csv',**{'training_'+s:t for s,t in texts.items()}})
        self.assertEqual(response.status_code,302,response.text[:300])
        self.assertEqual(self.calls[-1]['metadata']['required_length'],50)
        self.assertEqual(self.calls[-1]['metadata']['subset_counts']['test'],2)

    def test_source_checksum_change_deleted_source_and_missing_hash_reject(self):
        source=self.source();token=self.token(source)
        self.assertEqual(self.post(training_mode='prepared',prepared_source_id=source['saved_run_id']).status_code,400)
        from experiment_store import database
        with self.app.app_context():
            db=database();db.execute('UPDATE experiments SET payload=? WHERE id=?',(json.dumps({'dataset_mode':'split'}),source['saved_run_id']));db.commit();db.close()
        self.assertEqual(self.client.get('/training?prepared='+token).status_code,400)
        with self.app.app_context():
            db=database();db.execute('DELETE FROM experiments WHERE id=?',(source['saved_run_id'],));db.commit();db.close()
        self.assertEqual(self.client.get('/training?prepared='+token).status_code,404)
        self.assertFalse(self.calls)

    def test_production_training_controller_and_syntax(self):
        import shutil,subprocess
        node=shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).is_file():self.skipTest('JavaScript runtime unavailable')
        for args in ([node,'--check','static/training-inputs.js'],[node,'--check','static/lab-job.js'],[node,'tests/check_training_inputs.js']):
            result=subprocess.run(args,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
