"""Biological mode within the existing benchmark page; no implicit inference."""
import json
from flask import abort,make_response,render_template,request
from core.biological_evaluation import (EvaluationError,csv_table,digest,evaluate,exports,match_records,
    model_identity,source_fields,validate_declarations)

DEFAULTS={'benchmark_mode':'biological','prediction_path':'combined','saved_prediction_id':'','selected_score':'',
 'id_column':'id','prediction_column':'predicted','observed_column':'observed','group_column':'',
 'evaluation_type':'regression','prediction_task':'','measurement_task':'','prediction_semantics':'sequence_activity',
 'measurement_semantics':'sequence_activity','score_transform':'identity','model_id':'','checkpoint_sha256':'',
 'data_nature':'','experimental_origin':'','independent_confirm':'','assembly':'','pool_chromosomes':'','pool_subsets':'',
 'prediction_scale':'','measurement_scale':'','scale_relation':'unverified','ci_seed':'0','ci_iterations':'200',
 'evaluation_split':'unknown','training_run_id':'','bio_text':'','source_sha256':''}


def load_source(identifier):
    from experiment_store import experiment
    saved=experiment(identifier)
    if not saved:abort(404,description='Prediction source is missing or not owned by this account/session.')
    if saved.get('metadata',{}).get('status')!='complete':raise EvaluationError('saved_prediction_id','Prediction snapshot is incomplete; only complete predictions can be evaluated.')
    payload=saved['payload'];fields=source_fields(payload);model=model_identity(payload)
    genomic=payload.get('genomic_provenance') or {};reference=genomic.get('reference') or {}
    inputs=payload.get('inputs',[])
    sequences={}
    if isinstance(inputs,list):sequences={r['id']:r['sequence'] for r in inputs if isinstance(r,dict) and isinstance(r.get('id'),str) and isinstance(r.get('sequence'),str)}
    elif isinstance(inputs,dict):sequences={key:inputs[key] for key in ('reference','alternate') if isinstance(inputs.get(key),str)}
    source={'type':'saved','experiment_id':saved['id'],'title':saved['title'],'workflow':saved['workflow'],'payload_sha256':digest(payload),
            'model':model,'assembly':reference.get('assembly',''),'chromosomes':sorted({r['chrom'] for r in genomic.get('records',[]) if r.get('chrom')}),
            'input_sequences':sequences,'aggregation':payload.get('settings',{}).get('aggregation','Stored scores; no new aggregation'),
            'lineage':payload.get('evaluation_lineage'),'demo':bool(payload.get('demo'))}
    return source,fields


def source_options():
    from experiment_store import database,current_owner,experiment,StoredExperimentError
    db=database()
    try:rows=db.execute('SELECT id,title FROM experiments WHERE owner=? ORDER BY created DESC,rowid DESC LIMIT 30',(current_owner(),)).fetchall()
    finally:db.close()
    options=[]
    for row in rows:
        try:
            source,fields=load_source(row['id'])
            options.append({'id':source['experiment_id'],'title':source['title'],'workflow':source['workflow'],'fields':[
                {'key':key,'task':value['task'],'semantics':value['semantics'],'definition':value['score_definition'],'count':len(value['records'])} for key,value in fields.items()]})
        except (EvaluationError,StoredExperimentError):continue
    return options


def public_source(identifier):
    source,fields=load_source(identifier)
    source.pop('input_sequences',None)
    return {'source':source,'fields':[{'key':key,'task':field['task'],'semantics':field['semantics'],'definition':field['score_definition'],'count':len(field['records'])} for key,field in fields.items()]}


def result_tables(result):
    rows=[]
    for name,metric in result['metrics'].items():
        rows.append([name,metric['point'],*(metric['ci95'] or [None,None]),metric['valid_resamples'],metric['ci_unavailable_reason']])
    tables=[{'title':'Biological evaluation metrics','headings':['Metric','Estimate','95% low','95% high','Valid resamples','Unavailable interval reason'],'rows':rows},
        {'title':'ID matching','headings':['Policy','Matched','Missing','Extra'],'rows':[[result['matching']['policy'],result['matching']['matched'],0,0]]},
        {'title':'Evaluation identity','headings':['Model','Task','Assembly','Verified split','Declared split'],
         'rows':[[result['declarations']['model'].get('model_id'),result['declarations']['task'],result['declarations']['assembly'],result['split_provenance']['verified_status'],result['split_provenance']['declared_status']]]},
        {'title':'Matched records (first 200)','headings':['ID','Original score','Evaluated score','Measurement','Group'],
         'rows':[[r['id'],r['raw_predicted'],r['predicted'],r['observed'],r['group']] for r in result['matched_records'][:200]]}]
    if result['class_counts']:tables.insert(1,{'title':'Binary class composition','headings':['Statistic','Value'],'rows':list(result['class_counts'].items())})
    return tables


def biological_page():
    from lab_views import check_csrf
    from experiment_store import save_experiment
    from biological_lineage import split_provenance
    values={key:request.form.get(key,default) for key,default in DEFAULTS.items()}
    source,fields,result,errors=None,{},None,{}
    if request.method=='POST':
        check_csrf()
        try:
            if values['prediction_path'] not in ('saved','combined'):raise EvaluationError('prediction_path','Choose saved predictions or a combined CSV.')
            if values['prediction_path']=='saved':
                source,fields=load_source(values['saved_prediction_id'])
                if values['source_sha256'] and values['source_sha256']!=source['payload_sha256']:
                    raise EvaluationError('saved_prediction_id','The saved prediction source changed since this evaluation. Select a fresh source explicitly.')
                values['source_sha256']=source['payload_sha256']
                field=fields.get(values['selected_score'])
                if not field:raise EvaluationError('selected_score','Explicitly select one compatible stored score/task.')
                source['selected_task']=field['task']
            else:field=None
            text=values['bio_text'];file=request.files.get('bio_file')
            if file and file.filename:
                raw=file.read(550001)
                if len(raw)>550000:raise EvaluationError('bio_text','CSV upload exceeds 550,000 bytes.')
                text=raw.decode('utf-8-sig');values['bio_text']=text
            columns,raw_rows=csv_table(text)
            rows,matching=match_records(columns,raw_rows,values,field)
            declarations=validate_declarations(rows,columns,raw_rows,values,source,field)
            if source is None:source={'type':'uploaded','model':declarations['model'],'selected_task':declarations['task'],'input_sequences':{},'lineage':None}
            provenance=split_provenance(source,rows,values)
            result=evaluate(rows,matching,declarations,values,{k:v for k,v in source.items() if k!='input_sequences'})
            result['split_provenance']=provenance
            result['warnings'].extend(provenance['notes'])
            if source.get('demo'):result['warnings'].append('Saved predictions use a demonstration model; this is not validation of a pretrained biological model.')
            result['dataset_identity']={'csv_sha256':__import__('hashlib').sha256(text.encode()).hexdigest(),'prediction_records_sha256':digest(field['records']) if field else digest([{k:r[k] for k in ('id','raw_predicted')} for r in rows])}
            result['experimental_source'].update(measurement_column=values['observed_column'],measurement_task=values['measurement_task'],
                independent_status='user declared, not independently verified')
            tables=result_tables(result)
            if len(json.dumps({'payload':result,'form':values,'presentation':tables},ensure_ascii=False).encode())>4*1024*1024:
                raise EvaluationError('bio_text','Evaluation snapshot exceeds 4 MiB. Reduce records, metadata or CSV width.')
            result['saved_run_id']=save_experiment('Biological Evaluation','benchmark',result,'/research/benchmark',values,{'tables':tables})
        except (ValueError,UnicodeError) as exc:
            errors[getattr(exc,'field','bio_text')]='Upload must be UTF-8 CSV text.' if isinstance(exc,UnicodeError) else str(exc)
            result=None
    response=make_response(render_template('research.html',mode='benchmark',title='Benchmark Evaluation',description='Compare stored model scores with independently supplied measurements.',
        benchmark_mode='biological',bio_values=values,bio_errors=errors,bio_source=source,bio_fields=fields,
        result=result,error=None,kind='regression',sample='',tables=[]),400 if errors else 200)
    response.headers['Cache-Control']='no-store'
    return response


def download(identifier,artifact):
    from experiment_store import experiment
    saved=experiment(identifier)
    if not saved or saved['workflow']!='benchmark' or saved['payload'].get('benchmark_mode')!='biological':abort(404)
    try:body=exports(saved['payload'],artifact)
    except ValueError as exc:abort(400,description=str(exc))
    response=make_response(body)
    response.headers.update({'Content-Type':'text/csv; charset=utf-8','Content-Disposition':f'attachment; filename="grelu-biological-{artifact}.csv"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    return response
