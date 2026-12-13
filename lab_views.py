"""Training, motif analysis, and installed model management pages."""
import csv
import math
from pathlib import Path
import re
import secrets

from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, send_file, session, url_for

from advanced_views import example_sequence, integer
from lab_compute import motif_analysis, train, training_example, training_rows
from lab_jobs import JobStateError, job_path, owner, read_job, submit_job, update_job
from model_registry import disabled_models, registrations, remove_all_models, remove_registration, rename_registration, save_registration, set_builtin_available, sync_models, validate_display_name
from core.model_lengths import required_length

lab = Blueprint('lab', __name__)


@lab.app_errorhandler(JobStateError)
def invalid_job_state(error):
    current_app.logger.exception('Invalid stored job state')
    return 'Stored job state is unavailable or invalid; no completed result is confirmed. Original data was retained.',500


def check_csrf():
    token = session.get('csrf_token', '')
    if not token or not secrets.compare_digest(token, request.form.get('csrf_token', '')):
        abort(400, description='The form expired. Reload and try again.')


def install_model(job_id, repo, revision=None, offline=False, filename="model.ckpt"):
    from huggingface_hub import HfApi, hf_hub_download
    from core.models import load_model
    from studio_web import inference_lock
    if offline:
        if not revision or not re.fullmatch(r'[0-9a-f]{40}', revision):
            raise ValueError('Provide the 40-character revision of an already cached checkpoint.')
        update_job(job_id, message='Reading the pinned checkpoint from the local cache.')
        path = hf_hub_download(repo, filename, revision=revision, local_files_only=True)
    else:
        update_job(job_id, message='Resolving the published checkpoint revision.')
        info = HfApi().model_info(repo, revision=revision or None, files_metadata=True)
        checkpoint = next((file for file in info.siblings if file.rfilename == filename), None)
        if checkpoint is None:
            raise ValueError(f'This repository does not publish {filename}.')
        if checkpoint.size and checkpoint.size > 2_000_000_000:
            raise ValueError('This local workspace accepts checkpoints up to 2 GB.')
        revision = info.sha
        update_job(job_id, message='Downloading checkpoint at pinned revision ' + revision[:12])
        path = hf_hub_download(repo, filename, revision=revision)
    update_job(job_id, message='Checking checkpoint metadata and input shape.')
    with inference_lock:
        adapter, _ = load_model({'source':'checkpoint','path':path}, 'cpu', batch_size=1)
    if adapter.seq_len > 200000:
        raise ValueError('This model exceeds the workspace input limit of 200,000 bases.')
    key = 'local-' + job_id[:12]
    save_registration(key, {'source':'checkpoint','path':path,'seq_len':adapter.seq_len}, repo, 'Hugging Face revision ' + revision)
    return {'model_key':key,'repository':repo,'revision':revision,'source':'local_cache' if offline else 'download','filename':filename,'input_length':adapter.seq_len,'tracks':len(adapter.task_names)}


@lab.route('/training', methods=['GET','POST'], defaults={'mode':'training'})
@lab.route('/fine-tuning', methods=['GET','POST'], defaults={'mode':'fine-tuning'})
@lab.route('/motifs', methods=['GET','POST'], defaults={'mode':'motifs'})
@lab.route('/model-zoo', methods=['GET','POST'], defaults={'mode':'model-zoo'})
def page(mode):
    from studio_web import MODELS, PROVENANCE, ZOO_MODELS, model_choices, parse_sequence, resolve_model
    from workbench import parse_batch
    from core.genomic_forms import reference_context
    genomic_context = reference_context() if mode == 'motifs' else {}
    input_type = request.form.get('input_type', 'sequence')
    genomic_provenance = None
    sync_models()
    titles = {'training':'Model Training','fine-tuning':'Fine-tuning','motifs':'Motif Discovery','model-zoo':'Model Zoo'}
    values = {key:request.form.get(key, default) for key,default in {
        'text':'','patterns':'Motif_A:TATAAA\nMotif_B:GATA','k':'6','length':'200',
        'epochs':'5','learning_rate':'0.001','target':'0','model':'demo','model_name':''}.items()}
    if mode == 'motifs':
        from core.genomic_forms import uploaded_region_prefill
        prefill = uploaded_region_prefill() if request.method == 'GET' else None
        if prefill:
            values['text'] = prefill['text']; input_type = 'bed'; genomic_context['reference_id'] = prefill['reference_id']
    prepared_source, training_preview, training_readiness_error = None, None, None
    if mode in ('training','fine-tuning'):
        training_defaults = {'training_mode':'single','training_format':'csv','prepared_format':'csv',
            'training_train':'','training_validation':'','training_test':'','training_labels':'',
            'prepared_source_id':'','prepared_source_sha256':'','prepared_token':''}
        values.update({key:request.form.get(key,default) for key,default in training_defaults.items()})
        if request.method == 'GET':
            from training_split_views import resolve_source,prepared_from_source
            token=request.args.get('prepared','')
            if token:
                prepared_source=resolve_source(token=token)
                values.update(training_mode='prepared',prepared_format=prepared_source['kind'],
                    prepared_source_id=prepared_source['id'],prepared_source_sha256=prepared_source['sha256'],prepared_token=token)
                values.update({'training_'+key:text for key,text in prepared_source['texts'].items()})
                if mode=='training' and prepared_source['length'] and 50<=prepared_source['length']<=2000:
                    values['length']=str(prepared_source['length'])
                try:
                    training_preview=prepared_from_source(prepared_source,'',prepared_source['length'] or int(values['length']))['metadata']
                except ValueError as exc:training_readiness_error=str(exc)
                if mode=='training' and prepared_source['length'] and not 50<=prepared_source['length']<=2000:
                    training_readiness_error='New-model training accepts 50–2,000 bases. This source needs '+str(prepared_source['length'])+' bases; use Fine-tuning with a compatible installed model, without resizing.'
            elif request.args.get('training_mode')=='prepared':values['training_mode']='prepared'
    result, error, success, status = None, None, None, 200
    model_name_error = None
    if request.method == 'POST':
        check_csrf()
        try:
            if mode == 'model-zoo':
                if request.form.get('action') == 'remove-all':
                    if request.form.get('confirm') != 'REMOVE ALL':
                        raise ValueError('Type REMOVE ALL to confirm.')
                    try:
                        count = remove_all_models(MODELS)
                    except OSError:
                        current_app.logger.exception('Could not remove workspace models')
                        raise ValueError('Could not save model removal. No removal was confirmed.')
                    sync_models()
                    success = f'{count} model(s) removed from the workspace.'
                elif request.form.get('action') == 'remove':
                    if request.form.get('confirm') != 'yes':
                        raise ValueError('Confirm the model removal first.')
                    key = request.form.get('key','')
                    if key in ('demo', 'human'):
                        if key in disabled_models():
                            raise ValueError('This model is already unavailable.')
                        set_builtin_available(key, False, MODELS)
                    else:
                        remove_registration(key)
                    sync_models()
                    success = 'Model removed from the workspace.'
                elif request.form.get('action') == 'restore':
                    key = request.form.get('key','')
                    if key not in disabled_models():
                        raise ValueError('This model is not disabled.')
                    set_builtin_available(key, True, MODELS)
                    success = 'Model restored to the workspace.'
                elif request.form.get('action') == 'rename':
                    key = request.form.get('key', '')
                    labels = model_choices()['local']
                    name = rename_registration(key, request.form.get('display_name', ''),
                                               (label for other, label in labels.items() if other != key))
                    success = f'Model renamed to {name}.'
                elif request.form.get('action') in ('install','register-cached'):
                    repo = request.form.get('repo','')
                    if repo not in ZOO_MODELS:
                        raise ValueError('Choose a model from the official catalog.')
                    revision = request.form.get('revision','').strip()
                    if revision and not re.fullmatch(r'[0-9a-f]{40}',revision):
                        raise ValueError('Revision must be a 40-character commit SHA, or blank for the latest published revision.')
                    offline = request.form.get('action') == 'register-cached'
                    if offline and not revision:
                        raise ValueError('A pinned revision is required for a cache-only installation.')
                    filename = {'Genentech/enformer-model':'human.ckpt','Genentech/borzoi-model':'human_rep0.ckpt'}.get(repo,'model.ckpt')
                    job_id = submit_job('Model installation', lambda job_id:install_model(job_id, repo, revision, offline, filename))
                    return redirect(url_for('lab.job', job_id=job_id))
            else:
                upload = request.files.get('file')
                if upload and upload.filename and (mode=='motifs' or values.get('training_mode','single')=='single'):
                    if mode == 'motifs' and input_type == 'bed':
                        from core.genomic_forms import read_upload
                        values['text'] = read_upload(upload)
                    else:
                        values['text'] = upload.read().decode('utf-8-sig')
                if mode == 'motifs':
                    if 'example' in request.form:
                        values['text'] = '>region_A\n' + example_sequence(80) + 'TATAAAGATATATAAA' + example_sequence(80) + '\n>region_B\n' + example_sequence(60) + 'TATAAATATAAA' + example_sequence(80)
                    if 'example' in request.form:
                        input_type = 'sequence'
                    if input_type not in ('sequence', 'bed'):
                        raise ValueError('Choose DNA / FASTA or BED input.')
                    normalized_text = values['text']
                    if input_type == 'bed':
                        from core.genomic_forms import bed_text
                        normalized_text, genomic_provenance = bed_text(genomic_context['reference_id'], values['text'])
                    records = parse_batch(normalized_text, parse_sequence)
                    if sum(len(row['sequence']) for row in records) > 50000:
                        raise ValueError('Analyze at most 50,000 input bases per motif run.')
                    patterns = []
                    for index,line in enumerate(values['patterns'].splitlines(),1):
                        if not line.strip():
                            continue
                        name, _, sequence = line.strip().partition(':')
                        if not sequence:
                            sequence, name = name, f'motif_{index}'
                        sequence = sequence.upper()
                        if not re.fullmatch('[ACGT]{3,50}', sequence) or len(name) > 80:
                            raise ValueError('Use motif_name:ACGT with 3–50 known bases per motif.')
                        patterns.append((name,sequence))
                    if len(patterns)>32:
                        raise ValueError('Use at most 32 motif patterns.')
                    result = motif_analysis(records,patterns,integer(values['k'],'Discovery k-mer size',3,10))
                    result['inputs'] = records
                    genomic_form = {}
                    if genomic_provenance:
                        result['genomic_provenance'] = genomic_provenance
                        genomic_form = {'input_type': 'bed', 'reference_genome': genomic_context['reference_id']}
                    from experiment_store import save_experiment
                    result['saved_run_id'] = save_experiment(titles[mode], mode, result, '/motifs',
                        {'text': values['text'], 'patterns': values['patterns'], 'k': values['k'], **genomic_form})
                else:
                    try:
                        values['model_name'] = validate_display_name(values['model_name'], reserved_names=model_choices()['local'].values())
                    except ValueError as exc:
                        model_name_error = str(exc)
                        raise
                    if mode == 'training':
                        length = integer(values['length'],'Input length',50,2000)
                        spec = {'source':'demo','seq_len':length,'n_tasks':1,'seed':0}
                    else:
                        selected = resolve_model(values['model'])
                        if selected is None:
                            raise ValueError('Choose an installed model.')
                        spec = dict(MODELS[selected])
                        length = required_length(spec)
                        if length > 4096:
                            raise ValueError('CPU fine-tuning accepts model windows up to 4,096 bases.')
                    if 'example' in request.form and values['training_mode']=='single' and values['training_format']=='csv':
                        values['text'] = training_example(length)
                    from core.training_inputs import manual_prepared,single_fasta
                    from training_split_views import read_training_file,resolve_source,prepared_from_source
                    if values['training_mode'] not in ('single','prepared'):
                        raise ValueError('Choose Single Dataset or Prepared Dataset Splits.')
                    labels_upload=request.files.get('training_labels_file')
                    if labels_upload and labels_upload.filename:values['training_labels']=read_training_file(labels_upload)
                    prepared, input_metadata = None, None
                    if values['training_mode']=='prepared':
                        prepared_source=resolve_source(token=values['prepared_token'],identifier=values['prepared_source_id'],expected=values['prepared_source_sha256'])
                        if prepared_source:
                            values.update(prepared_format=prepared_source['kind'],prepared_source_id=prepared_source['id'],prepared_source_sha256=prepared_source['sha256'])
                            values.update({'training_'+key:text for key,text in prepared_source['texts'].items()})
                            prepared=prepared_from_source(prepared_source,values['training_labels'],length,request.form)
                        else:
                            for subset in ('train','validation','test'):
                                field='training_'+subset
                                file=request.files.get(field+'_file')
                                if file and file.filename:values[field]=read_training_file(file)
                            prepared=manual_prepared({s:values['training_'+s] for s in ('train','validation','test')},values['prepared_format'],values['training_labels'],length)
                        training_preview=prepared['metadata']
                        rows=[(r['sequence'],r['label']) for s in ('train','validation') for r in prepared['records'] if r['subset']==s]
                    elif values['training_format']=='fasta':
                        records=single_fasta(values['text'],values['training_labels'],length)
                        rows=[(r['sequence'],r['label']) for r in records]
                        input_metadata={'records':records,'source':{'type':'FASTA with explicit labels'}}
                    elif values['training_format']=='csv':
                        rows = training_rows(values['text'],length)
                    else:raise ValueError('Choose labeled CSV or FASTA with labels.')
                    epochs = integer(values['epochs'],'Epochs',1,20)
                    rate = float(values['learning_rate'])
                    if not math.isfinite(rate) or not 0.00001 <= rate <= .01:
                        raise ValueError('Learning rate must be between 0.00001 and 0.01.')
                    target = integer(values['target'],'Target track index',0,100000)
                    data_source = 'synthetic GC-content regression example' if 'example' in request.form and values['training_mode']=='single' and values['training_format']=='csv' else 'uploaded numeric labels'
                    if prepared is not None:data_source='Phase 4 prepared split' if prepared_source else 'manual prepared datasets'
                    extra = {'prepared':prepared} if prepared is not None else {'input_metadata':input_metadata} if input_metadata else {}
                    replay_values={**values}
                    replay_values.pop('prepared_token',None)  # Saved replay re-checks the owned source ID/hash, not an expiring token.
                    job_id = submit_job(titles[mode],lambda job_id:train(job_id,rows,spec,epochs,rate,target,data_source, model_name=values['model_name'],**extra),
                        replay={'path': request.path, 'form': replay_values}, model_name=values['model_name'])
                    return redirect(url_for('lab.job',job_id=job_id))
        except (ValueError,UnicodeError,csv.Error) as exc:
            error,status = (None if model_name_error else str(exc)),400
    return render_template('lab.html',mode=mode,title=titles[mode],values=values,result=result,error=error,
        choices=model_choices(),selected=values['model'],catalog=ZOO_MODELS,installed=registrations(),success=success,model_name_error=model_name_error, input_type=input_type, prepared_source=prepared_source, training_preview=training_preview, training_readiness_error=training_readiness_error, **genomic_context,
        disabled_builtin={key: ('Compact CNN · 200 bp' if key == 'demo' else PROVENANCE[key]['model_id']) for key in disabled_models() if key in MODELS and key in ('demo', 'human')}),status


def owned_job(job_id):
    try:
        state = read_job(job_id)
    except JobStateError:
        raise
    except ValueError:
        abort(404)
    if not state or state['owner'] != owner():
        abort(404)
    return state


@lab.get('/jobs/<job_id>')
def job(job_id):
    state = owned_job(job_id)
    return render_template('job.html',title=state['kind'],mode='training',job=state)


@lab.get('/api/jobs/<job_id>')
def job_status(job_id):
    state = dict(owned_job(job_id))
    state.pop('owner',None)
    response = jsonify(state)
    response.headers['Cache-Control'] = 'no-store'
    return response


@lab.get('/jobs/<job_id>/checkpoint')
def checkpoint(job_id):
    state = owned_job(job_id)
    if state['state'] != 'complete' or not state['result'].get('checkpoint'):
        abort(404)
    path=job_path(job_id)/'model.pt'
    if not path.is_file():abort(404)
    return send_file(path,as_attachment=True,download_name='grelu-trained-model.pt')


@lab.after_request
def training_privacy(response):
    if request.path in ('/training','/fine-tuning'):
        response.headers['Cache-Control']='no-store'
    return response
