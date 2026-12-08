"""Private custom-genome lifecycle and existing-workflow integration, no browser/network."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlencode
from unittest.mock import patch

from studio_web import app
from test_advanced import record
from core.genomic_inputs import IndexedFasta
from core.sequences import revcomp
import genome_store as store
from experiment_store import current_owner

FASTA=b'>chrOne description\n'+b'ACGT'*150+b'\n>chrTwo\nTTGCAACCN\n'
HEADER='#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'
VCF=HEADER+'chrOne\t201\trs\tA\tC\t.\tPASS\t.\n'


class CustomGenomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        config={'TESTING':True,'ACCOUNT_DATABASE':self.tmp.name+'/accounts.db','HISTORY_DATABASE':self.tmp.name+'/history.db',
                'LAB_ROOT':self.tmp.name+'/lab','GENOME_STORAGE_ROOT':self.tmp.name+'/genomes','GENOMIC_REFERENCES':{}}
        self.previous={key:app.config.get(key) for key in config}; app.config.update(config); self.addCleanup(app.config.update,self.previous)
        self.client=app.test_client();self.client.get('/my-genomes')
        with self.client.session_transaction() as session:self.csrf=session['csrf_token']

    def upload(self,text=FASTA,name='My reference',filename='genome.fa',client=None,csrf=None):
        return (client or self.client).post('/my-genomes',data={'csrf_token':csrf or self.csrf,'genome_name':name,
            'genome_file':(io.BytesIO(text),filename)})

    def create(self,text=FASTA):
        response=self.upload(text);self.assertEqual(response.status_code,303,response.text)
        return response.location.rsplit('/',1)[-1]

    def metadata(self,identifier):
        with self.client.session_transaction() as session: owner='guest:'+session['lab_owner']
        with app.app_context(): return store.get_genome(identifier,owner)

    def test_single_multi_contig_index_checksum_and_boundaries(self):
        for text in (b'>single\nacgtn\n',FASTA):
            identifier=self.create(text); metadata=self.metadata(identifier)
            self.assertEqual(metadata['upload_sha256'],hashlib.sha256(text).hexdigest())
            self.assertNotIn('path',metadata)
            path=Path(app.config['GENOME_STORAGE_ROOT'])/identifier/'reference.fa'
            ref=IndexedFasta(path)
            if b'single' in text:
                self.assertEqual(ref.extract('single',0,5),'ACGTN')
                self.assertEqual(ref.extract('single',0,1),'A');self.assertEqual(ref.extract('single',4,5),'N')
            else:
                self.assertEqual(ref.extract('chrOne',599,600),'T')
                self.assertEqual(ref.extract('chrTwo',0,9),'TTGCAACCN')
            self.assertEqual(metadata['sha256'],hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual((path.parent/'original.fa').read_bytes(),text)

    def test_malformed_duplicate_identifiers_invalid_encoding_and_cleanup(self):
        for text in (b'',b'ACGT',b'>\nACGT',b'>x\n',b'>x\nACGT\n>x\nTT',b'>x\nACX',b'>x\nAC GT',
                     b'>x\nACGT\n\n',b'>x\n\xff',b'>\xc3\xa9\nACGT',b'>x\nACGT\n>empty',b'>../x\nACGT'):
            with self.subTest(text=text):self.assertEqual(self.upload(text).status_code,400)
        with app.app_context():
            root=store.root();self.assertFalse(list(root.glob('custom-*')));self.assertFalse(list(root.glob('.upload-*')))
        for filename in ('genome.fastq','genome.vcf','genome.fa.gz'):
            self.assertEqual(self.upload(filename=filename).status_code,400)

    def test_unsafe_filename_duplicate_upload_and_owner_isolation(self):
        response=self.upload(filename='../../escape.fa');self.assertEqual(response.status_code,303)
        identifier=response.location.rsplit('/',1)[-1]
        self.assertFalse((Path(self.tmp.name)/'escape.fa').exists())
        self.assertEqual(self.upload().status_code,400)
        other=app.test_client();other.get('/my-genomes')
        with other.session_transaction() as session:token=session['csrf_token']
        for url in ('/my-genomes/'+identifier,'/my-genomes/'+identifier+'/contigs'):
            self.assertEqual(other.get(url).status_code,404)
        self.assertNotIn('My reference',other.get('/my-genomes').text)
        denied=other.post('/qc',data={'model':'demo','input_type':'bed','reference_genome':identifier,'fasta':'chrOne\t0\t200'})
        self.assertEqual(denied.status_code,400)
        self.assertEqual(other.post('/my-genomes/'+identifier+'/delete',data={'csrf_token':token,'confirm':'DELETE'}).status_code,404)
        # Duplicates are scoped to one owner, not a cross-user existence oracle.
        self.assertEqual(self.upload(client=other,csrf=token).status_code,303)

    def test_byte_base_line_contig_quota_limits_and_csrf(self):
        self.assertEqual(self.upload(csrf='invalid').status_code,400)
        for key,value,text in [('GENOME_MAX_UPLOAD_BYTES',10,FASTA),('GENOME_MAX_BASES',5,b'>x\nACGTAC'),
                               ('GENOME_MAX_LINE_BYTES',10,b'>x\n'+b'A'*20),('GENOME_MAX_CONTIGS',1,FASTA)]:
            with patch.dict(app.config,{key:value}):self.assertEqual(self.upload(text).status_code,400)
        with patch.dict(app.config,GENOME_OWNER_QUOTA_BYTES=100):self.assertEqual(self.upload().status_code,400)
        with patch.dict(app.config,GENOME_GLOBAL_QUOTA_BYTES=100):self.assertEqual(self.upload().status_code,400)
        with patch.dict(app.config,GENOME_MAX_UPLOAD_BYTES=10):self.assertEqual(self.upload(b'A'*100000).status_code,413)
        identifier=self.create()
        with patch.dict(app.config,GENOME_MAX_GENOMES=1):self.assertEqual(self.upload(b'>other\nACGT').status_code,400)

    def test_large_upload_does_not_raise_global_analysis_request_limit(self):
        text=b'>large\n'+(b'ACGT'*15+b'\n')*11000
        self.assertGreater(len(text),600000)
        self.assertEqual(self.upload(text).status_code,303)
        self.assertEqual(self.client.post('/api/compare',data=b'x'*600001,content_type='application/json').status_code,413)

    def test_manual_bed_regions_reverse_strand_and_invalid_coordinates(self):
        identifier=self.create();url='/my-genomes/'+identifier
        for start,end,expected in [(0,1,'A'),(8,9,'N'),(0,9,revcomp('TTGCAACCN'))]:
            response=self.client.post(url,data={'csrf_token':self.csrf,'region_mode':'manual','chrom':'chrTwo','start':str(start),'end':str(end),'strand':'-'})
            self.assertEqual(response.status_code,200,response.text)
            import re
            preview=json.loads(re.search(r'id="genome-regions"[^>]*>(.*?)</script>',response.text,re.S).group(1))
            self.assertEqual(preview['records'][0]['sequence'],expected)
            self.assertIn('my-genomes.css',response.text)
            self.assertIn('type="button" data-analysis-url="/mutagenesis?',response.text)
            self.assertIn('genome-download-actions',response.text)
        bed='chrOne\t100\t300\tfirst\t0\t+\nchrTwo\t0\t9\tsecond\t0\t-'
        response=self.client.post(url,data={'csrf_token':self.csrf,'region_mode':'bed','regions_file':(io.BytesIO(bed.encode()),'regions.bed')})
        self.assertEqual(response.status_code,200)
        import re
        preview=json.loads(re.search(r'id="genome-regions"[^>]*>(.*?)</script>',response.text,re.S).group(1))
        self.assertEqual([len(row['sequence']) for row in preview['records']],[200,9])
        self.assertIn('type="button" data-analysis-url="/qc?',response.text)
        self.assertNotIn('data-analysis-url="/mutagenesis?',response.text)
        self.assertEqual(preview['records'][1]['sequence'],revcomp('TTGCAACCN'))
        for chrom,start,end in [('missing',0,1),('chrTwo',0,10),('chrTwo',2,1),('chrTwo',-1,1)]:
            response=self.client.post(url,data={'csrf_token':self.csrf,'chrom':chrom,'start':str(start),'end':str(end)})
            self.assertEqual(response.status_code,400)

    def test_all_genomic_selectors_include_owned_upload_and_region_prefills(self):
        identifier=self.create()
        for path in ('qc','motifs','pwm-scan','research/dataset','design','attribution','mutagenesis','prioritize','multi-allelic','allele-specific','variants','batch-variants','genomic-input'):
            page=self.client.get('/'+path);self.assertEqual(page.status_code,200,path)
            self.assertIn(identifier,page.text,path)
        for path in ('qc','motifs','pwm-scan','research/dataset','design','attribution','mutagenesis'):
            page=self.client.get('/'+path+'?'+urlencode({'genome':identifier,'region':'chrOne\t100\t300'}))
            self.assertEqual(page.status_code,200,path);self.assertIn('chrOne\t100\t300',page.text)
            self.assertIn('value="'+identifier+'" selected',page.text)

    def test_existing_sequence_and_uploaded_region_inference_equivalence(self):
        identifier=self.create();sequence='ACGT'*50
        fields={'model':'demo','target':'0','start':'101','end':'102'}
        expected=self.client.post('/mutagenesis',data={**fields,'text':'>region\n'+sequence})
        actual=self.client.post('/mutagenesis',data={**fields,'input_type':'bed','reference_genome':identifier,'text':'chrOne\t100\t300'})
        self.assertEqual(expected.status_code,200);self.assertEqual(actual.status_code,200,actual.text)
        first,second=record(expected),record(actual)
        self.assertEqual(first['results'],second['results'])
        provenance=second['genomic_provenance']
        self.assertEqual(provenance['reference']['sha256'],self.metadata(identifier)['sha256'])
        self.assertEqual(provenance['records'][0]['sequence_length'],200)
        sid=second['saved_run_id'];snapshot=self.client.get('/experiments/'+sid+'/record.json').json
        self.assertEqual(snapshot['payload']['genomic_provenance'],provenance)
        self.assertIn(identifier,self.client.get('/experiments/'+sid+'/report.html').text)
        rerun=self.client.post('/mutagenesis',data=snapshot['form']);self.assertEqual(rerun.status_code,200)
        self.assertEqual(record(rerun)['results'],second['results'])
        self.assertEqual(self.client.post('/mutagenesis',data={**fields,'input_type':'bed','reference_genome':identifier,'text':'chrOne\t100\t299'}).status_code,400)

    def test_custom_vcf_keeps_explicit_variants_and_matches_dna_pair(self):
        identifier=self.create()
        actual=self.client.post('/api/compare',json={'model':'demo','input_type':'vcf','reference_genome':identifier,'vcf':VCF})
        self.assertEqual(actual.status_code,200,actual.text)
        inputs=actual.json['inputs']
        expected=self.client.post('/api/compare',json={'model':'demo','reference':inputs['reference'],'alternate':inputs['alternate']})
        self.assertEqual(actual.json['results']['predictions'],expected.json['results']['predictions'])
        self.assertEqual(actual.json['genomic_provenance']['records'][0]['variant_id'],'rs')

    def test_persistence_integrity_deletion_and_history_after_delete(self):
        identifier=self.create();metadata=self.metadata(identifier)
        # Re-open metadata/index without any in-memory registration, as on restart.
        store._verified.clear();self.assertEqual(self.metadata(identifier),metadata)
        import subprocess,sys
        with self.client.session_transaction() as session:owner='guest:'+session['lab_owner']
        code="""import json,sys
from flask import Flask
import genome_store as store
from core.genomic_inputs import IndexedFasta
config=json.loads(sys.stdin.read()); app=Flask(__name__);app.config['GENOME_STORAGE_ROOT']=config['root']
with app.app_context():
 item=store.get_genome(config['id'],config['owner'])
 with store.lease(config['id'],config['owner']) as path: sequence=IndexedFasta(path).extract('chrOne',0,4)
 print(json.dumps({'sha256':item['sha256'],'sequence':sequence}))
"""
        reopened=subprocess.run([sys.executable,'-c',code],input=json.dumps({'root':app.config['GENOME_STORAGE_ROOT'],'id':identifier,'owner':owner}),capture_output=True,text=True)
        self.assertEqual(reopened.returncode,0,reopened.stderr)
        self.assertEqual(json.loads(reopened.stdout),{'sha256':metadata['sha256'],'sequence':'ACGT'})
        response=self.client.post('/qc',data={'model':'demo','input_type':'bed','reference_genome':identifier,'fasta':'chrOne\t0\t200'})
        saved=record(response);sid=saved['saved_run_id'];snapshot=self.client.get('/experiments/'+sid+'/record.json').json
        delete='/my-genomes/'+identifier+'/delete'
        self.assertEqual(self.client.post(delete,data={'csrf_token':self.csrf}).status_code,400)
        self.assertEqual(self.client.post(delete,data={'csrf_token':'bad','confirm':'DELETE'}).status_code,400)
        self.assertEqual(self.client.post(delete,data={'csrf_token':self.csrf,'confirm':'DELETE'}).status_code,303)
        self.assertFalse((Path(app.config['GENOME_STORAGE_ROOT'])/identifier).exists())
        self.assertEqual(self.client.get('/experiments/'+sid+'/record.json').json,snapshot)
        self.assertEqual(self.client.get('/experiments/'+sid+'/report.html').status_code,200)
        rerun=self.client.post('/qc',data=snapshot['form']);self.assertEqual(rerun.status_code,400)
        self.assertIn('unavailable or deleted',rerun.text)
        self.assertIn('value="'+identifier+'" selected',rerun.text)
        self.assertIn('Unavailable reference',rerun.text)

    def test_authenticated_owner_claim_and_signin_persistence(self):
        from account_views import database
        from werkzeug.security import generate_password_hash
        identifier=self.create()
        with self.client.session_transaction() as session:guest=session['lab_owner']
        with app.app_context():
            db=database()
            db.execute("INSERT INTO users(name,email,password,active) VALUES (?,?,?,1)",('Owner','owner@example.test',generate_password_hash('strong password 123')));db.commit()
        login=self.client.post('/account/login',data={'csrf_token':self.csrf,'email':'owner@example.test','password':'strong password 123'})
        self.assertEqual(login.status_code,302)
        self.assertEqual(self.client.get('/my-genomes/'+identifier).status_code,200)
        old_guest=app.test_client()
        with old_guest.session_transaction() as session:session['lab_owner']=guest
        self.assertEqual(old_guest.get('/my-genomes/'+identifier).status_code,404)
        returning=app.test_client();returning.get('/account/login')
        with returning.session_transaction() as session:token=session['csrf_token']
        self.assertEqual(returning.post('/account/login',data={'csrf_token':token,'email':'owner@example.test','password':'strong password 123'}).status_code,302)
        self.assertEqual(returning.get('/my-genomes/'+identifier).status_code,200)

    def test_uploaded_region_javascript_and_syntax(self):
        import shutil,subprocess
        node=shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).exists():self.skipTest('JavaScript runtime unavailable')
        for path in ('static/uploaded-region.js','static/my-genomes.js'):
            result=subprocess.run([node,'--check',path],text=True,capture_output=True);self.assertEqual(result.returncode,0,result.stderr)
        result=subprocess.run([node,'tests/check_uploaded_region.js'],text=True,capture_output=True);self.assertEqual(result.returncode,0,result.stderr)

    def test_concurrent_upload_quota_reservation(self):
        from concurrent.futures import ThreadPoolExecutor
        with self.client.session_transaction() as session:owner='guest:'+session['lab_owner']
        def upload_one(index):
            with app.app_context():
                try:return store.upload_genome(owner,'Parallel '+str(index),'ref.fa',io.BytesIO(f'>c{index}\nACGT\n'.encode()))['id']
                except ValueError:return None
        with patch.dict(app.config,GENOME_MAX_GENOMES=1),ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(upload_one,[1,2]))
        self.assertEqual(sum(value is not None for value in results),1)
        with app.app_context():self.assertEqual(len(store.list_genomes(owner)),1)

    def test_atomic_publication_failure_cleans_only_new_upload(self):
        identifier=self.create();before=self.metadata(identifier)
        with self.client.session_transaction() as session:owner='guest:'+session['lab_owner']
        with app.app_context(),patch('genome_store.os.replace',side_effect=OSError('simulated rename failure')):
            with self.assertRaises(OSError):store.upload_genome(owner,'Failed','ref.fa',io.BytesIO(b'>other\nACGT\n'))
        self.assertEqual(self.metadata(identifier),before)
        with app.app_context():
            self.assertEqual(len(store.list_genomes(owner)),1)
            self.assertFalse(list(store.root().glob('.upload-*')))
            self.assertEqual(len(list(store.root().glob('custom-*'))),1)

    def test_index_tampering_rejected(self):
        identifier=self.create()
        index=Path(app.config['GENOME_STORAGE_ROOT'])/identifier/'reference.fa.fai'
        index.write_text('invalid index\n')
        response=self.client.post('/qc',data={'model':'demo','input_type':'bed','reference_genome':identifier,'fasta':'chrOne\t0\t200'})
        self.assertEqual(response.status_code,400);self.assertIn('integrity check failed',response.text)


if __name__=='__main__':unittest.main()
