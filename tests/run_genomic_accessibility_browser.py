"""Optional bounded Chromium checks over real Flask responses, without a listening server.
Run with .venv/bin/python; uses cached browser tooling and isolated temporary data.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT)); sys.path.append(str(ROOT/'.test-tools/venv/lib/python3.14/site-packages'))
os.environ.update(OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
    PLAYWRIGHT_BROWSERS_PATH=str(ROOT/'.test-tools/browsers'),
    LD_LIBRARY_PATH=str(ROOT/'.test-tools/libraries/usr/lib/x86_64-linux-gnu'))
from playwright.sync_api import sync_playwright, Error
from studio_web import app
from core.pwm import EXAMPLE_MATRIX


def available_mb():
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'): return int(line.split()[1])/1024
    return 0


def main():
    if available_mb()<1400:
        print(json.dumps({'status':'SKIP','reason':'Less than 1,400 MB available before browser launch'}));return 3
    with tempfile.TemporaryDirectory(prefix='grelu-browser-') as directory, sync_playwright() as playwright:
        path=Path(directory)/'ref.fa'; path.write_text('>c\n'+'ACGT'*150+'\n')
        Path(str(path)+'.fai').write_text('c\t600\t3\t600\t601\n')
        app.config.update(TESTING=True,ACCOUNT_DATABASE=directory+'/accounts.db',HISTORY_DATABASE=directory+'/history.db',LAB_ROOT=directory+'/lab',
            GENOMIC_REFERENCES={'fixture':{'path':str(path),'name':'Browser test fixture','assembly':'test'}})
        client=app.test_client()
        try: browser=playwright.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        except Error as error:
            print(json.dumps({'status':'SKIP','reason':'Cached Chromium could not launch','detail':str(error)[:700]}));return 3
        context=browser.new_context(accept_downloads=True); page=context.new_page();page.set_default_timeout(6000)
        errors=[]; page.on('pageerror',lambda error:errors.append(str(error)))
        started=time.monotonic(); checks=[]
        def serve(route):
            if available_mb()<700 or time.monotonic()-started>55:
                route.abort();raise RuntimeError('Browser run exceeded memory reserve or 55-second budget')
            request=route.request; url=urlsplit(request.url)
            response=client.open(url.path+('?' + url.query if url.query else ''),method=request.method,
                data=request.post_data_buffer,content_type=request.headers.get('content-type'))
            headers={key:value for key,value in response.headers.items() if key.lower() not in ('content-length','set-cookie')}
            route.fulfill(status=response.status_code,headers=headers,body=response.data)
        context.route('http://grelu.test/**',serve)
        bed='c\t100\t300\tfirst\t0\t+\nc\t200\t360\tsecond\t0\t-\n'
        one='#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nc\t201\trs\tA\tC\t.\tPASS\t.\n'
        try:
            specs=[('qc','bed'),('motifs','bed'),('pwm-scan','bed'),('research/dataset','bed'),('design','bed'),('attribution','bed'),('mutagenesis','bed'),
                   ('allele-specific','vcf'),('prioritize','vcf'),('multi-allelic','vcf'),('variants','vcf'),('batch-variants','vcf')]
            for route,kind in specs:
                page.goto('http://grelu.test/'+route,wait_until='networkidle')
                selector='select[name="kind"]' if route=='research/dataset' else 'select[name="input_type"]'
                page.locator(selector).select_option(kind)
                page.locator('select[name="reference_genome"]').select_option('fixture')
                assert page.locator('select[name="reference_genome"]').is_visible(),route
                editor='#fasta' if route in ('qc','allele-specific','prioritize','multi-allelic') else '#vcf' if route=='variants' else '#text'
                content=bed.splitlines()[0] if route in ('design','attribution','mutagenesis') else bed if kind=='bed' else one
                if route=='pwm-scan':page.locator('#matrices').fill(EXAMPLE_MATRIX)
                if route=='design':page.locator('#iterations').fill('1');page.locator('#candidates').fill('2')
                if route in ('attribution','mutagenesis'):page.locator('#start').fill('101');page.locator('#end').fill('102')
                if route=='qc':
                    page.locator('#file').set_input_files({'name':'regions.bed','mimeType':'text/plain','buffer':content.encode()})
                    page.wait_for_function("document.querySelector('#fasta').value.includes('first')")
                else:page.locator(editor).fill(content)
                assert page.locator(editor).evaluate('(field)=>field.checkValidity()'),route
                page.locator('main form button[type="submit"], main form button:not([type])').first.click()
                if route=='variants':
                    page.wait_for_function("document.querySelector('#status').textContent==='Comparison complete.'")
                else:page.wait_for_selector('#run-record',state='attached')
                if route=='qc':
                    data=json.loads(page.locator('#run-record').text_content());assert [r['length'] for r in data['records']]==[200,160]
                checks.append(route+' '+kind+' native submit')
            # Real mode switching, upload and standalone preview, not just HTTP submissions.
            page.goto('http://grelu.test/pwm-scan',wait_until='networkidle')
            page.locator('#analysis-mode').select_option('variant');page.locator('#input-type').select_option('vcf')
            assert page.locator('#alternate-text').is_disabled();assert page.locator('#window-length').is_enabled()
            page.locator('#analysis-mode').select_option('standard');assert page.locator('#input-type').input_value()=='sequence'
            assert page.locator('#window-length').is_disabled();checks.append('PWM switches')
            page.goto('http://grelu.test/multi-allelic',wait_until='networkidle');page.locator('#input-type').select_option('vcf')
            page.locator('#analysis-mode').select_option('builder');assert page.locator('#input-type').input_value()=='sequence'
            assert page.locator('#input-type option[value="vcf"]').is_disabled();checks.append('Combination Builder excludes VCF')
            page.goto('http://grelu.test/genomic-input',wait_until='networkidle');page.locator('#input-mode').select_option('vcf')
            page.locator('#reference-genome').select_option('fixture');page.locator('#genomic-length').fill('200')
            page.locator('#genomic-text').fill(one);page.locator('#genomic-form button[type="submit"]').click()
            page.wait_for_function("document.querySelector('#genomic-status').textContent.startsWith('Preview ready')")
            with page.expect_download() as download:page.locator('#genomic-json').click()
            assert 'records' in json.loads(Path(download.value.path()).read_text());checks.append('Genomic Input preview and native JSON download')
            assert not errors,errors
            print(json.dumps({'status':'PASS','checks':checks,'browser_errors':errors,'seconds':round(time.monotonic()-started,2)}))
        finally:context.close();browser.close()
    return 0


if __name__=='__main__':raise SystemExit(main())
