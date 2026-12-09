"""Recorded training/test identity and intentional held-out prediction jobs."""
import hashlib
from pathlib import Path
from flask import abort, redirect, request, url_for
from core.biological_evaluation import digest, EvaluationError


def training_records(saved):
    from core.training_inputs import manual_prepared
    payload=saved['payload'];form=saved['form'];info=payload.get('training_inputs',{})
    if payload.get('input_mode')!='prepared' or not info.get('subsets'):raise ValueError('This run has no recorded prepared subsets.')
    length=payload.get('input_length') or info.get('required_length')
    if not isinstance(length,int):raise ValueError('The training window length was not recorded.')
    package=manual_prepared({s:form.get('training_'+s,'') for s in ('train','validation','test')},form.get('prepared_format','csv'),form.get('training_labels',''),length)
    original_source=None
    source=info.get('source',{})
    for subset in ('train','validation','test'):
        records=[r for r in package['records'] if r['subset']==subset]
        actual=[r['id'] for r in records]
        recorded=info['subsets'].get(subset,{})
        if set(actual)!=set(recorded.get('ids',[])) or len(actual)!=len(recorded.get('ids',[])):
            raise ValueError('Stored training inputs do not match their recorded subset identities.')
        details={r['id']:r for r in recorded.get('records',[])}
        if records and all(details.get(r['id'],{}).get('sequence_sha256') for r in records):
            for row in records:
                expected=details[row['id']]
                if hashlib.sha256(row['sequence'].encode()).hexdigest()!=expected['sequence_sha256'] or row['label']!=expected.get('label'):
                    raise ValueError('Archived training DNA or labels differ from recorded input hashes.')
        elif package['metadata']['subsets'][subset]['sha256']!=recorded.get('sha256'):
            # Older Phase 4 handoffs retained rich source records, which canonical CSV prefills do not reproduce byte-for-byte.
            if source.get('type')!='phase4':raise ValueError('Legacy training input identity cannot be verified from this snapshot.')
            if original_source is None:
                from experiment_store import experiment
                archived=experiment(source.get('experiment_id',''))
                if not archived or digest(archived['payload'])!=source.get('sha256'):
                    raise ValueError('The original Phase 4 source is unavailable or changed; legacy input identity cannot be verified.')
                original_source={r['id']:r for r in archived['payload']['records']}
            for row in records:
                original=original_source.get(row['id'])
                if not original or original['sequence']!=row['sequence'] or original['subset']!=subset or row['label']!=details.get(row['id'],{}).get('label'):
                    raise ValueError('Archived training data no longer match their verified Phase 4 source.')
    return package


def split_provenance(source,rows,values):
    """Never infer test status from a filename, a count or a validation metric."""
    from experiment_store import experiment
    lineage=(source or {}).get('lineage') or {}
    declared=values.get('evaluation_split','unknown')
    if declared not in ('unknown','external','training','validation','held_out_test'):
        raise EvaluationError('evaluation_split','Choose a supported evaluation split declaration.')
    training_id=values.get('training_run_id','').strip() or lineage.get('training_run_id','')
    if lineage.get('training_run_id') and training_id!=lineage['training_run_id']:
        raise EvaluationError('training_run_id','The selected training experiment conflicts with saved prediction lineage.')
    result={'declared_status':declared,'verified_status':'unknown','training_run_id':training_id or None,
            'recorded_checks':None,'fresh_checks':None,'records':[], 'notes':[]}
    if not training_id:
        if declared=='held_out_test':raise EvaluationError('training_run_id','Held-out test status requires recorded compatible training and prediction provenance.')
        result['notes'].append('Split status is a declaration or unknown; no recorded held-out membership was verified.')
        return result
    trained=experiment(training_id)
    if not trained or trained['workflow'] not in ('training','fine-tuning'):abort(404,description='Training source is missing or unavailable to this session/account.')
    payload=trained['payload'];info=payload.get('training_inputs',{})
    result['recorded_checks']=info.get('leakage_checks')
    if lineage.get('training_sha256') and lineage['training_sha256']!=digest(payload):
        raise EvaluationError('training_run_id','Training snapshot identity changed after prediction.')
    expected=(payload.get('model_provenance') or {}).get('checkpoint_sha256')
    current=(source or {}).get('model',{}).get('checkpoint_sha256')
    if expected and current and expected!=current:raise EvaluationError('training_run_id','Prediction checkpoint does not match this trained model.')
    if payload.get('target_track') and (source or {}).get('selected_task')!=payload['target_track']:
        raise EvaluationError('training_run_id','Selected prediction task differs from the recorded trained target.')
    try:package=training_records(trained)
    except ValueError as exc:
        if declared=='held_out_test':raise EvaluationError('training_run_id',str(exc))
        result['notes'].append(str(exc));return result
    result['fresh_checks']=package['metadata']['leakage_checks']
    result['fresh_check_definition']='Recomputed cross-split Phase 4 checks on the archived training/validation/test input snapshots; no training or inference.'
    originals={r['id']:r for r in package['records']}
    inputs=(source or {}).get('input_sequences',{})
    verified=bool(expected and current and expected==current and (source or {}).get('type')=='saved')
    statuses=[]
    for row in rows:
        original=originals.get(row['id']);status=original['subset'] if original else 'unknown'
        if original and row['id'] in inputs and inputs[row['id']]!=original['sequence']:
            raise EvaluationError('training_run_id','A prediction ID matches a recorded subset but its DNA differs.')
        known=bool(verified and original and inputs.get(row['id'])==original['sequence'])
        result['records'].append({'id':row['id'],'recorded_subset':status,'input_and_model_verified':known})
        statuses.append(status if known else 'unknown')
    categories=set(statuses)
    if len(categories)>1 and values.get('pool_subsets')!='yes':
        raise EvaluationError('pool_subsets','Evaluated records span different or unverified subsets. Explicit pooling is required; pooled data cannot be called held-out test.')
    result['verified_status']=next(iter(categories)) if len(categories)==1 else 'mixed'
    if result['verified_status']=='test':result['verified_status']='held_out_test'
    if declared=='held_out_test' and result['verified_status']!='held_out_test':
        raise EvaluationError('evaluation_split','The evaluated records cannot be verified as the trained model’s held-out test inputs.')
    if declared=='external' and any(r['recorded_subset'] in ('train','validation') for r in result['records']):
        raise EvaluationError('evaluation_split','External independence declaration conflicts with recorded training/validation membership.')
    if result['verified_status']=='unknown':result['notes'].append('Record membership may be recorded, but saved prediction/checkpoint/DNA identity could not all be verified. No held-out claim is made.')
    result['notes'].append('Recorded split checks and freshly recomputed checks do not guarantee biological independence or detect approximate similarity.')
    return result


def start_held_out_prediction(identifier):
    """Only a user POST queues inference. Implementation/tests never call a real model."""
    from lab_views import check_csrf
    from experiment_store import experiment
    from model_registry import registrations
    from lab_jobs import submit_job
    check_csrf();saved=experiment(identifier)
    if not saved or saved['workflow'] not in ('training','fine-tuning'):abort(404)
    if saved.get('metadata',{}).get('status')!='complete':abort(400,description='Training is not complete.')
    payload=saved['payload']
    try:package=training_records(saved)
    except ValueError as exc:abort(400,description=str(exc))
    test=[r for r in package['records'] if r['subset']=='test']
    if not test or len(test)>24 or sum(len(r['sequence']) for r in test)>100000:
        abort(400,description='Explicit held-out prediction supports 1–24 test records and at most 100,000 bases; no subset is silently truncated.')
    entry=registrations().get(payload.get('model_key'))
    expected=(payload.get('model_provenance') or {}).get('checkpoint_sha256')
    if not entry or not expected or entry.get('provenance',{}).get('checkpoint_sha256')!=expected:
        abort(400,description='The original trained checkpoint is unavailable or does not match the training snapshot.')
    spec=dict(entry['spec']);path=Path(spec.get('path',''))
    def checksum():
        try:
            with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
        except OSError:raise ValueError('The trained checkpoint is unavailable.') from None
    try:actual_checksum=checksum()
    except ValueError as exc:abort(400,description=str(exc))
    if actual_checksum!=expected:abort(400,description='Trained checkpoint integrity check failed.')
    sequences=[{'id':r['id'],'sequence':r['sequence']} for r in test]
    source_sha=digest(payload)
    provenance=dict(entry['provenance'])
    def work(job_id):
        from engine import execute_platform_workflow
        from studio_web import inference_lock
        from tempfile import TemporaryDirectory
        if checksum()!=expected:raise ValueError('Checkpoint changed before inference.')
        with inference_lock,TemporaryDirectory(prefix='grelu-held-out-') as folder:
            result=execute_platform_workflow('predict',{'model':spec,'sequences':sequences,'device':'cpu','batch_size':1,
                'max_sequences':24,'n_shuffles':0,'center_bins':0,'return_tracks':False,'input_policy':'strict','seed':0,'output_dir':folder})
        if not result.get('ok') or checksum()!=expected:raise ValueError('Held-out prediction failed or checkpoint identity changed.')
        from core.biological_evaluation import source_fields
        candidates=source_fields(result)
        task=payload.get('target_track')
        if 'activity:'+str(task) not in candidates:raise ValueError('Original trained target is missing from predictions.')
        field=candidates['activity:'+str(task)]
        if [r['id'] for r in field['records']]!=[r['id'] for r in sequences]:raise ValueError('Engine prediction IDs/order differ from submitted test records.')
        result.update(inputs=sequences,model_provenance=provenance,provenance=provenance,
            evaluation_lineage={'training_run_id':identifier,'training_sha256':source_sha,'subset':'test',
                'record_sha256':{r['id']:hashlib.sha256(r['sequence'].encode()).hexdigest() for r in sequences}},
            settings={'aggregation':'Mean across all model output bins; forward scores selected explicitly','seed':0,'n_shuffles':0},
            warnings=list(result.get('warnings',[]))+['Held-out predictions only: no measurements evaluated, no training, no test-based checkpoint selection.'])
        result.get('model',{}).pop('path',None)
        return result
    job=submit_job('Held-out prediction',work,replay={'path':'/held-out-prediction','form':{}})
    return redirect(url_for('lab.job',job_id=job),303)
