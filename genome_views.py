"""My Genomes: private reference upload, inspection and coordinate selection."""
from urllib.parse import urlencode
from flask import Blueprint, abort, current_app, redirect, request, url_for, jsonify
import genome_store as store
from experiment_store import current_owner

my_genomes=Blueprint('my_genomes',__name__)
DESTINATIONS={'qc':'Sequence QC','motifs':'Motif Discovery','pwm-scan':'PWM Motif Scanning',
              'research/dataset':'Dataset Overview','design':'Sequence Design',
              'attribution':'Gradient Attribution','mutagenesis':'Sequence Mutagenesis'}


EXAMPLE_FILENAME='grelu_custom_genome_browser_test.fa'


def genome_example_info(genomes):
    """Bundled canonical FASTA hash identifies duplicates without changing uploads."""
    import hashlib
    from pathlib import Path
    path=Path(current_app.static_folder)/'examples'/EXAMPLE_FILENAME
    checksum=hashlib.sha256(path.read_bytes()).hexdigest()
    existing=next((item for item in genomes if item['status']=='ready' and item.get('sha256')==checksum),None)
    return {'name':'Demo_Genome_01','filename':EXAMPLE_FILENAME,
            'url':url_for('static',filename='examples/'+EXAMPLE_FILENAME),
            'existing_url':url_for('my_genomes.detail',identifier=existing['id']) if existing else None}


@my_genomes.get('/my-genomes/example')
def example():
    response=jsonify(genome_example_info(store.list_genomes(current_owner())))
    response.headers['Cache-Control']='no-store'
    return response


@my_genomes.before_request
def upload_limit():
    if request.endpoint=='my_genomes.page' and request.method=='POST':
        request.max_content_length=store.settings()['MAX_UPLOAD_BYTES']+65536
        request.max_form_memory_size=256*1024
        request.max_form_parts=8


@my_genomes.route('/my-genomes',methods=['GET','POST'])
def page():
    error=None
    if request.method=='POST':
        from lab_views import check_csrf
        check_csrf()
        try:
            upload=request.files.get('genome_file')
            if not upload or not upload.filename:raise ValueError('Choose a .fa, .fasta or .fna genome file.')
            item=store.upload_genome(current_owner(),request.form.get('genome_name',''),upload.filename,upload.stream)
            return redirect(url_for('my_genomes.detail',identifier=item['id']),303)
        except ValueError as exc:error=str(exc)
    from genome_workspace import render_workspace
    return render_workspace(error=error, genome_name=request.form.get('genome_name','') if request.method=='POST' else ''),400 if error else 200


def owned(identifier):
    item=store.get_genome(identifier,current_owner())
    if not item:abort(404,description='Genome is unavailable or not owned by this account/session.')
    return item


@my_genomes.route('/my-genomes/<identifier>',methods=['GET','POST'])
def detail(identifier):
    item=owned(identifier); rows=None; provenance=None; links={}; error=None; bed=''
    if request.method=='POST':
        from lab_views import check_csrf
        from genomic_views import normalize_genomic_input
        from core.genomic_forms import read_upload, manual_region_text
        check_csrf()
        try:
            region_mode=request.form.get('region_mode','manual')
            if region_mode not in ('manual','bed'):raise ValueError('Choose manual coordinates or BED input.')
            if region_mode=='bed':
                upload=request.files.get('regions_file')
                bed=read_upload(upload) if upload and upload.filename else request.form.get('bed','')
            else:
                bed=manual_region_text(request.form)
            rows,provenance=normalize_genomic_input('bed',identifier,bed,None)
            links={path:'/'+path+'?'+urlencode({'genome':identifier,'region':bed}) for path in DESTINATIONS if len(rows)==1 or path not in ('design','attribution','mutagenesis')}
        except ValueError as exc:error=str(exc)
    from genome_workspace import render_workspace
    return render_workspace(section='extract',genome=item,records=rows,provenance=provenance,links=links,error=error,bed=bed),400 if error else 200


@my_genomes.get('/my-genomes/<identifier>/contigs')
def contigs(identifier):
    item=owned(identifier)
    if item['status']!='ready':return jsonify(error='Genome upload is not complete.'),409
    return jsonify(id=item['id'],name=item['name'],contigs=item['contigs'])


@my_genomes.post('/my-genomes/<identifier>/delete')
def delete(identifier):
    from lab_views import check_csrf
    check_csrf();owned(identifier)
    if request.form.get('confirm')!='DELETE':abort(400,description='Confirm deletion by submitting DELETE.')
    store.delete_genome(identifier,current_owner())
    return redirect(url_for('my_genomes.page'),303)


@my_genomes.errorhandler(413)
def too_large(error):
    from genome_workspace import render_workspace
    return render_workspace(error='Genome upload exceeds the configured request size limit. Choose a smaller FASTA or increase GENOME_MAX_UPLOAD_BYTES.'),413
