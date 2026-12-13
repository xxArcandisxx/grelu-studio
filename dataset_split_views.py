"""Dataset-only orchestration using existing private experiment snapshots."""
import csv
import json
from flask import abort, make_response, render_template, request
from werkzeug.utils import secure_filename

from core.dataset_splitting import (DEFAULTS, MAX_INPUT_BYTES, MAX_SNAPSHOT_BYTES,
    SplitInputError, analyze, export, generate, parse_dataset, report_tables)

OVERVIEW_DESCRIPTION = 'Explore the contents, quality, and characteristics of your DNA dataset.'
SPLIT_DESCRIPTION = 'Split DNA datasets and check for overlapping or repeated sequences.'


def split_page():
    from core.genomic_forms import reference_context, read_upload
    from lab_views import check_csrf
    from experiment_store import save_experiment
    context = reference_context()
    values = {key:request.form.get(key,default) for key,default in DEFAULTS.items()}
    sample, kind = request.form.get('text',''), request.form.get('kind','fasta')
    action = request.form.get('split_action','analyze')
    result, tables, errors, status, provenance = None, [], {}, 200, None
    if request.method=='POST':
        check_csrf()
        try:
            if action not in ('analyze','generate'):
                raise SplitInputError('split_method','Choose Analyze Leakage or Generate Splits.')
            upload = request.files.get('file')
            if upload and upload.filename:
                if kind=='bed':
                    sample = read_upload(upload)
                else:
                    raw = upload.read(MAX_INPUT_BYTES+1)
                    if len(raw)>MAX_INPUT_BYTES:
                        raise SplitInputError('text','Use a dataset of at most 550,000 input bytes.')
                    sample = raw.decode('utf-8-sig')
            regions = None
            if kind=='bed':
                from genomic_views import normalize_genomic_input
                regions, provenance = normalize_genomic_input('bed',context['reference_id'],sample,None)
            dataset = parse_dataset(sample,kind,regions=regions,provenance=provenance)
            result = analyze(dataset)
            result['requested_split_settings'] = values
            result['dataset_identity'] = {'input_sha256':dataset['input_sha256'],
                'filename':secure_filename(upload.filename) if upload and upload.filename else None}
            if provenance:
                result['genomic_provenance'] = provenance
            if action=='generate':
                result = generate(result,values)
            else:
                result['settings'] = {'method':'not_applied','seed':None}
            tables = report_tables(result)
            if result['status']=='blocked':
                errors['split_method'] = 'Detected cross-split leakage; dataset downloads are blocked. Review the cross-split findings below.'
                status = 400
            else:
                form = {'dataset_mode':'split','split_action':action,'kind':kind,'text':sample,**values}
                if kind=='bed':
                    form['reference_genome'] = context['reference_id']
                presentation = {'tables':[{'title':name,'headings':headers,'rows':rows} for name,headers,rows in tables]}
                # Snapshot retains input once in the replay form and normalized DNA once for durable exports.
                if len(json.dumps({'payload':result,'form':form,'presentation':presentation},ensure_ascii=False).encode())>MAX_SNAPSHOT_BYTES:
                    raise SplitInputError('text','This dataset produces a snapshot above the 4 MiB limit. Reduce records or metadata.')
                result['saved_run_id'] = save_experiment('Dataset Splitting & Leakage Detection','dataset',result,
                    '/research/dataset',form,presentation)
        except (ValueError,csv.Error,UnicodeError) as exc:
            errors[getattr(exc,'field','text')] = 'Upload must be UTF-8 text.' if isinstance(exc,UnicodeError) else str(exc)
            result, tables, status = None, [], 400
    response = make_response(render_template('research.html',mode='dataset',title='Dataset Overview',
        description=SPLIT_DESCRIPTION, dataset_mode='split', split_values=values,split_errors=errors,
        sample=sample,kind=kind,input_type=kind,result=result,tables=tables,error=None,**context),status)
    response.headers['Cache-Control'] = 'no-store'
    return response


def download_split(identifier, artifact):
    from experiment_store import experiment
    saved = experiment(identifier)
    if not saved or saved['workflow']!='dataset' or saved['payload'].get('dataset_mode')!='split':
        abort(404)
    try:
        content, mime, filename = export(saved['payload'],artifact)
    except ValueError as exc:
        abort(400,description=str(exc))
    response = make_response(content)
    response.headers.update({'Content-Type':mime+'; charset=utf-8',
        'Content-Disposition':f'attachment; filename="{filename}"',
        'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    return response
