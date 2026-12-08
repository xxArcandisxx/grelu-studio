"""Optional cached Chromium lifecycle check; isolated Flask transport, no live server."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.append(str(ROOT/'.test-tools/venv/lib/python3.14/site-packages'))
os.environ.update(OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
    PLAYWRIGHT_BROWSERS_PATH=str(ROOT/'.test-tools/browsers'),LD_LIBRARY_PATH=str(ROOT/'.test-tools/libraries/usr/lib/x86_64-linux-gnu'))
from playwright.sync_api import sync_playwright,Error
from studio_web import app


def available_mb():
    return next(int(line.split()[1])/1024 for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))


def main():
    if available_mb()<1400:print('SKIP: less than 1,400 MB available before browser launch');return 3
    with tempfile.TemporaryDirectory(prefix='genome-browser-') as folder,sync_playwright() as playwright:
        app.config.update(TESTING=True,GENOME_STORAGE_ROOT=folder+'/genomes',ACCOUNT_DATABASE=folder+'/accounts.db',HISTORY_DATABASE=folder+'/history.db',LAB_ROOT=folder+'/lab')
        try:browser=playwright.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        except Error as error:
            print(json.dumps({'status':'SKIP','reason':'Cached Chromium could not launch','detail':str(error).splitlines()[0]}));return 3
        context=browser.new_context(accept_downloads=True);page=context.new_page();page.set_default_timeout(8000)
        client=app.test_client();started=time.monotonic();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        def serve(route):
            if available_mb()<700 or time.monotonic()-started>45:route.abort();raise RuntimeError('Browser memory/time reserve reached')
            req=route.request;url=urlsplit(req.url)
            response=client.open(url.path+('?' + url.query if url.query else ''),method=req.method,data=req.post_data_buffer,content_type=req.headers.get('content-type'))
            route.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('set-cookie','content-length')},body=response.data)
        context.route('http://grelu.test/**',serve)
        try:
            page.goto('http://grelu.test/genome-workspace',wait_until='networkidle')
            page.get_by_role('button',name='Load example',exact=True).click()
            page.wait_for_function("document.querySelector('#genome-file').files.length === 1")
            assert page.locator('#genome-name').input_value()=='Demo_Genome_01'
            assert page.locator('#genome-file').evaluate("el => el.files[0].name")=='grelu_custom_genome_browser_test.fa'
            page.get_by_role('button',name='Upload Genome',exact=True).click();page.wait_for_url('**/my-genomes/custom-*')
            genome_url=page.url;identifier=urlsplit(genome_url).path.rsplit('/',1)[-1]
            page.locator('#workspace-contig').select_option('chrDemoSmall')
            page.locator('#workspace-start').fill('0');page.locator('#workspace-end').fill('200')
            page.get_by_role('tab',name='My Genomes',exact=True).click()
            page.get_by_role('tab',name='Extract Regions',exact=True).click()
            assert page.locator('#workspace-end').input_value()=='200'
            page.get_by_role('button',name='Preview Sequences',exact=True).click()
            page.wait_for_function("document.querySelector('#genomic-status').textContent.startsWith('Preview ready')")
            assert page.get_by_role('tab',name='Preview & Analyze').get_attribute('aria-selected')=='true'
            with page.expect_download() as download:page.locator('#genomic-json').click()
            assert json.loads(Path(download.value.path()).read_text())['reference']['id']==identifier
            with page.expect_download() as download:page.locator('#genomic-fasta').click()
            assert Path(download.value.path()).read_text().startswith('>bed_1')
            page.get_by_role('button',name='Sequence Mutagenesis',exact=True).click();page.wait_for_selector('#text')
            assert page.locator('[name="input_type"]').input_value()=='bed'
            assert page.locator('[name="reference_genome"]').input_value()==identifier
            page.locator('#model').select_option('demo');page.locator('#start').fill('101');page.locator('#end').fill('102')
            page.get_by_role('button',name='Run sequence scan').click();page.wait_for_selector('#run-record',state='attached')
            result=json.loads(page.locator('#run-record').text_content());assert result['genomic_provenance']['reference']['id']==identifier
            sid=result['saved_run_id']
            page.goto(genome_url,wait_until='networkidle');page.get_by_role('tab',name='My Genomes',exact=True).click();page.get_by_text('Delete genome',exact=True).click();page.locator('#confirm-delete').fill('DELETE')
            page.get_by_role('button',name='Delete genome permanently').click();page.wait_for_url('**/my-genomes')
            page.goto('http://grelu.test/experiments/'+sid,wait_until='networkidle');assert 'Demo_Genome_01' in page.locator('main').inner_text()
            page.locator('form[action="/mutagenesis"] button[type="submit"]').click();page.wait_for_selector('[role="alert"]')
            assert 'unavailable or deleted' in page.locator('[role="alert"]').inner_text()
            assert not errors,errors
            print(json.dumps({'status':'PASS','checks':'Workspace, actual example file population, upload, tab state, extraction, JSON/FASTA downloads, analysis transfer, inference/save, deletion/history and missing-source rerun','browser_errors':errors}))
        finally:context.close();browser.close()
    return 0


if __name__=='__main__':raise SystemExit(main())
