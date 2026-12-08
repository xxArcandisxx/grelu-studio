"""Presentation demo uses the real upload, indexing and analysis routes."""
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from studio_web import app
from test_advanced import record
import test_custom_genomes as fixtures
import genome_store as store

EXAMPLE=Path('static/examples/grelu_custom_genome_browser_test.fa')


class GenomeExampleTests(unittest.TestCase):
    setUp=fixtures.CustomGenomeTests.setUp
    upload=fixtures.CustomGenomeTests.upload
    metadata=fixtures.CustomGenomeTests.metadata

    def test_page_and_bundled_multicontig_resource_no_auto_upload(self):
        page=self.client.get('/my-genomes')
        self.assertIn('type="button" class="quiet" data-load-genome-example=',page.text)
        self.assertIn('filename=\'my-genomes.js\'',Path('templates/genome_workspace.html').read_text())
        info=self.client.get('/my-genomes/example')
        self.assertEqual(info.status_code,200)
        self.assertEqual(info.json['name'],'Demo_Genome_01');self.assertIsNone(info.json['existing_url'])
        fasta=self.client.get(info.json['url']);self.addCleanup(fasta.close)
        self.assertEqual(fasta.status_code,200);self.assertEqual(fasta.data,EXAMPLE.read_bytes())
        blocks=fasta.data.decode().split('>')[1:]
        self.assertEqual([(block.splitlines()[0],len(''.join(block.splitlines()[1:]))) for block in blocks],
                         [('chrDemoSmall',240),('chrDemoLarge',2300)])
        with self.client.session_transaction() as session:owner='guest:'+session['lab_owner']
        with app.app_context():self.assertEqual(store.list_genomes(owner),[])

    def test_normal_upload_index_regions_and_compatible_mutagenesis(self):
        info=self.client.get('/my-genomes/example').json
        response=self.upload(EXAMPLE.read_bytes(),name=info['name'],filename=info['filename'])
        self.assertEqual(response.status_code,303,response.text)
        identifier=response.location.rsplit('/',1)[-1];metadata=self.metadata(identifier)
        self.assertEqual(metadata['total_bases'],2540)
        self.assertEqual(metadata['sha256'],hashlib.sha256(EXAMPLE.read_bytes()).hexdigest())
        self.assertEqual(metadata['contigs'],[{'name':'chrDemoSmall','length':240},{'name':'chrDemoLarge','length':2300}])
        for data in [{'chrom':'chrDemoSmall','start':'0','end':'200','strand':'+'},
                     {'region_mode':'bed','bed':'chrDemoLarge\t100\t300\tregion\t0\t-'}]:
            preview=self.client.post('/my-genomes/'+identifier,data={'csrf_token':self.csrf,**data})
            self.assertEqual(preview.status_code,200,preview.text)
            regions=json.loads(re.search(r'id="genome-regions"[^>]*>(.*?)</script>',preview.text,re.S).group(1))
            self.assertEqual(len(regions['records'][0]['sequence']),200)
        analysis=self.client.post('/mutagenesis',data={'model':'demo','input_type':'bed','reference_genome':identifier,
              'text':'chrDemoLarge\t100\t300','start':'101','end':'102','target':'0'})
        self.assertEqual(analysis.status_code,200,analysis.text)
        result=record(analysis);self.assertEqual(result['genomic_provenance']['reference']['name'],'Demo_Genome_01')
        self.assertEqual(result['results']['substitutions'],6)
        self.assertEqual(self.client.get('/experiments/'+result['saved_run_id']+'/record.json').status_code,200)

    def test_existing_example_is_owner_scoped_and_normal_duplicate_validation_remains(self):
        info=self.client.get('/my-genomes/example').json
        response=self.upload(EXAMPLE.read_bytes(),name='Renamed demo',filename=info['filename'])
        self.assertEqual(response.status_code,303)
        found=self.client.get('/my-genomes/example').json
        self.assertEqual(found['existing_url'],response.location)
        page=self.client.get('/my-genomes');self.assertIn('href="'+response.location+'"',page.text)
        duplicate=self.upload(EXAMPLE.read_bytes(),name='Demo_Genome_01',filename=info['filename'])
        self.assertEqual(duplicate.status_code,400);self.assertIn('already uploaded',duplicate.text)
        self.assertIn('href="'+response.location+'"',duplicate.text)
        other=app.test_client();self.assertIsNone(other.get('/my-genomes/example').json['existing_url'])
        self.assertNotIn(response.location,other.get('/my-genomes').text)

    def test_example_requires_normal_csrf_and_validation(self):
        self.assertEqual(self.upload(EXAMPLE.read_bytes(),name='Demo_Genome_01',csrf='bad').status_code,400)
        self.assertEqual(self.upload(b'not FASTA',name='Demo_Genome_01',filename=EXAMPLE.name).status_code,400)

    def test_file_population_javascript_without_browser(self):
        node=shutil.which('node') or '.test-tools/venv/lib/python3.14/site-packages/playwright/driver/node'
        if not Path(node).is_file():self.skipTest('JavaScript runtime unavailable')
        result=subprocess.run([node,'--check','static/my-genomes.js'],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
        result=subprocess.run([node,'tests/check_genome_example.js'],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
