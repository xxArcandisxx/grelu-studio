"""Live Flask form accessibility, submissions and provenance. No model downloads."""
import io
import json
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from studio_web import app
from test_advanced import record
from core.genomic_inputs import IndexedFasta
from core.pwm import EXAMPLE_MATRIX
from core.sequences import revcomp
from genomic_views import LOCAL_CHR11

HEADER = '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'
ONE = HEADER+'c\t201\trs\tA\tC\t.\tPASS\t.\n'
MULTI = HEADER+'c\t201\trs\tA\tC,G,T\t.\tPASS\t.\n'
BED = 'c\t100\t300\tfirst\t0\t+\nc\t200\t360\tsecond\t0\t-\n'
HUMAN_BED = 'chr11\t5225944\t5228058\trs334_region\t0\t+\nchr11\t5227000\t5227100\treverse_strand_region\t0\t-\n'


class Fields(HTMLParser):
    def __init__(self, html):
        super().__init__(); self.selects={}; self.current=None; self.inputs=[]; self.feed(html)
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=='select': self.current=attrs.get('name'); self.selects[self.current]=[]
        if tag=='option' and self.current: self.selects[self.current].append(attrs)
        if tag in ('input','textarea'): self.inputs.append((tag,attrs))
    def handle_endtag(self,tag):
        if tag=='select': self.current=None


class AccessibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        path=Path(self.tmp.name)/'ref.fa'
        path.write_text('>c\n'+'ACGT'*150+'\n'); Path(str(path)+'.fai').write_text('c\t600\t3\t600\t601\n')
        config={'TESTING':True,'ACCOUNT_DATABASE':self.tmp.name+'/accounts.db','HISTORY_DATABASE':self.tmp.name+'/history.db',
                'LAB_ROOT':self.tmp.name+'/lab','GENOMIC_REFERENCES':{'fixture':{'path':str(path),'name':'Test genome','assembly':'test'}}}
        previous={key:app.config.get(key) for key in config}; app.config.update(config); self.addCleanup(app.config.update,previous)
        transfer_path = patch('genomic_views.transfer_path', return_value=Path(self.tmp.name)/'transfers.sqlite3')
        transfer_path.start(); self.addCleanup(transfer_path.stop)
        self.client=app.test_client(); self.client.get('/experiments')
        with self.client.session_transaction() as session: self.csrf=session['csrf_token']

    def submit(self, route, mode, text, upload=False, **extras):
        key='fasta' if route in ('qc','prioritize','allele-specific','multi-allelic') else 'text'
        fields={'model':'demo','csrf_token':self.csrf,'input_type':mode,'reference_genome':'fixture',
                'start':'101','end':'102','iterations':'1','candidates':'2','target':'0',**extras}
        if route=='research/dataset': fields['kind']=mode
        if upload:
            file_key='sequence-file' if route=='pwm-scan' else 'file'
            fields[file_key]=(io.BytesIO(('\ufeff'+text).encode()),'test.'+mode)
        else: fields[key]=text
        return self.client.post('/'+route,data=fields)

    def check_saved(self, response, format, raw=None):
        self.assertEqual(response.status_code,200,response.text[:2000])
        result=record(response); provenance=result['genomic_provenance']
        self.assertEqual(provenance['input_type'],format.upper())
        sid=result['saved_run_id']; saved=self.client.get('/experiments/'+sid+'/record.json')
        self.assertEqual(saved.status_code,200)
        self.assertEqual(saved.json['payload']['genomic_provenance'],provenance)
        self.assertEqual(self.client.get('/experiments/'+sid).status_code,200)
        report=self.client.get('/experiments/'+sid+'/report.html')
        self.assertEqual(report.status_code,200); self.assertIn('Genomic input provenance',report.text)
        if raw is not None: self.assertIn(raw,saved.json['form'].values())
        replay=self.client.post('/'+saved.json['workflow'] if saved.json['workflow']!='dataset' else '/research/dataset',data={**saved.json['form'],'csrf_token':self.csrf})
        self.assertEqual(replay.status_code,200,replay.text[:1000])
        self.assertEqual(record(replay)['genomic_provenance'],provenance)
        return result

    def test_every_documented_selector_is_in_real_get_html(self):
        expected={'qc':{'sequence','bed'},'motifs':{'sequence','bed'},'pwm-scan':{'sequence','bed','vcf'},
                  'research/dataset':{'fasta','csv','bed'},'design':{'sequence','bed'},'attribution':{'sequence','bed'},
                  'mutagenesis':{'sequence','bed'},'variants':{'sequence','vcf'},'allele-specific':{'sequence','vcf'},
                  'prioritize':{'sequence','vcf'},'multi-allelic':{'sequence','vcf'},'batch-variants':{'csv','vcf'},
                  'genomic-input':{'manual','bed','vcf'}}
        for route,formats in expected.items():
            with self.subTest(route=route):
                response=self.client.get('/'+route); self.assertEqual(response.status_code,200)
                fields=Fields(response.text)
                name='kind' if route=='research/dataset' else 'input_mode' if route=='genomic-input' else 'input_type'
                self.assertEqual({row['value'] for row in fields.selects[name]},formats)
                ref='reference' if route=='genomic-input' else 'reference_genome'
                references={row['value'] for row in fields.selects[ref]}
                self.assertIn('fixture',references)
                if LOCAL_CHR11.is_file(): self.assertIn('hg38-chr11',references)
                self.assertTrue(any(tag=='textarea' for tag,_ in fields.inputs))
                self.assertTrue(any(tag=='input' and attrs.get('type')=='file' for tag,attrs in fields.inputs))

    def test_intentionally_unsupported_pages_have_no_genomic_selector(self):
        for route in ('motif-simulation','model-comparison','models','research/benchmark','research/tracks'):
            response=self.client.get('/'+route); self.assertEqual(response.status_code,200)
            fields=Fields(response.text)
            self.assertFalse({'bed','vcf'} & {option.get('value') for option in fields.selects.get('input_type',[])})
        self.assertIn('href="/genome-workspace"',self.client.get('/qc').text)

    def test_bed_multi_region_paste_upload_save_export_replay(self):
        for route,extras in [('qc',{}),('motifs',{'patterns':'m:ACG','k':'3'}),
                             ('pwm-scan',{'analysis_mode':'standard','matrices':EXAMPLE_MATRIX}),('research/dataset',{})]:
            for upload in (False,True):
                with self.subTest(route=route,upload=upload):
                    result=self.check_saved(self.submit(route,'bed',BED,upload,**extras),'bed',BED)
                    self.assertEqual(len(result['genomic_provenance']['records']),2)

    def test_single_window_bed_paste_upload_and_restrictions(self):
        single=BED.splitlines()[0]+'\n'
        for route in ('design','attribution','mutagenesis'):
            for upload in (False,True):
                with self.subTest(route=route,upload=upload):
                    self.check_saved(self.submit(route,'bed',single,upload),'bed',single)
            for text in (BED,'c\t100\t299'):
                self.assertEqual(self.submit(route,'bed',text).status_code,400)

    def test_vcf_pages_paste_upload_save_export_replay(self):
        candidates=ONE+'c\t250\trs\tC\tT\t.\tPASS\t.\n'
        for route,text,extras in [('allele-specific',ONE,{}),('prioritize',candidates,{}),('multi-allelic',MULTI,{}),
                                ('batch-variants',candidates,{}),('pwm-scan',ONE,{'analysis_mode':'variant','matrices':EXAMPLE_MATRIX,'window_length':'200'})]:
            for upload in (False,True):
                with self.subTest(route=route,upload=upload):
                    self.check_saved(self.submit(route,'vcf',text,upload,**extras),'vcf',text)
        response=self.client.post('/api/compare',json={'model':'demo','input_type':'vcf','reference_genome':'fixture','vcf':ONE})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json['genomic_provenance']['records'][0]['pos'],201)
        sid=response.json['saved_run_id']; saved=self.client.get('/experiments/'+sid+'/record.json').json
        report=self.client.get('/experiments/'+sid+'/report.html'); self.assertEqual(report.status_code,200); self.assertIn('Genomic input provenance',report.text)
        replay=self.client.post('/variants',data={**saved['form'],'csrf_token':self.csrf})
        self.assertEqual(replay.status_code,302)
        for route in ('allele-specific','pwm-scan'):
            self.assertEqual(self.submit(route,'vcf',MULTI,analysis_mode='variant',matrices=EXAMPLE_MATRIX).status_code,400)

    @unittest.skipUnless(LOCAL_CHR11.is_file(),'Local chr11 reference unavailable')
    def test_requested_real_chr11_qc_and_invalid_interval(self):
        reference=IndexedFasta(LOCAL_CHR11)
        expected=[reference.extract('chr11',5225944,5228058),revcomp(reference.extract('chr11',5227000,5227100))]
        for upload in (False,True):
            response=self.submit('qc','bed',HUMAN_BED,upload,reference_genome='hg38-chr11')
            result=self.check_saved(response,'bed',HUMAN_BED)
            self.assertEqual([r['length'] for r in result['records']],[2114,100])
            self.assertEqual([r['sequence'] for r in result['inputs']],expected)
            for sequence,qc in zip(expected,result['records']):
                self.assertEqual(qc['unknown'],sequence.count('N'))
                self.assertAlmostEqual(qc['gc_content'],(sequence.count('G')+sequence.count('C'))/(len(sequence)-sequence.count('N')))
            self.assertEqual(result['genomic_provenance']['records'][1]['strand'],'-')
        with patch('engine.execute_platform_workflow',side_effect=AssertionError('QC must not infer')):
            invalid=self.submit('qc','bed','chr11\t5227100\t5227000',reference_genome='hg38-chr11')
            self.assertEqual(invalid.status_code,400)

    def test_preview_uploads_and_transfers_prefill_genomic_modes(self):
        for destination,format,text in [('qc','bed',BED.splitlines()[0]),('variants','vcf',ONE),('batch-variants','vcf',MULTI)]:
            form={'csrf_token':self.csrf,'input_mode':format,'reference':'fixture','length':'200','destination':destination}
            response=self.client.post('/genomic-input/preview',data={**form,'file':(io.BytesIO(text.encode()),'test.'+format)})
            self.assertEqual(response.status_code,200,response.text)
            self.assertTrue(response.json['records'])
            transfer=self.client.post('/genomic-input/transfer',data={**form,'text':text})
            self.assertEqual(transfer.status_code,200,transfer.text)
            page=self.client.get(transfer.json['url']); self.assertEqual(page.status_code,200)
            fields=Fields(page.text)
            self.assertTrue(any(option['value']==format and 'selected' in option for option in fields.selects['input_type']))
            self.assertTrue(any(option['value']=='fixture' and 'selected' in option for option in fields.selects['reference_genome']))

    def test_missing_model_rejects_without_demo_fallback(self):
        with patch('engine.execute_platform_workflow',side_effect=AssertionError('missing model inferred')):
            for route in ('qc','design','attribution','mutagenesis','prioritize','allele-specific','multi-allelic','batch-variants'):
                response=self.submit(route,'bed' if route in ('qc','design','attribution','mutagenesis') else 'vcf',BED if route=='qc' else ONE,model='unavailable-human')
                self.assertEqual(response.status_code,400,route)


if __name__=='__main__': unittest.main()
