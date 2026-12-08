"""Owner-scoped, expiring handoffs; saved source records remain authoritative."""
import copy
from flask import abort, redirect, request, url_for
from core.training_inputs import attach_labels, fingerprint, subset_texts, validate_prepared


def source_split(identifier,expected=None):
    from experiment_store import experiment,StoredExperimentError
    try:saved=experiment(identifier)
    except StoredExperimentError:abort(400,description='Saved split integrity verification failed; the original record was retained.')
    if not saved:abort(404,description='Prepared split is missing or unavailable to this account/session.')
    payload=saved['payload']
    if saved['workflow']!='dataset' or payload.get('dataset_mode')!='split' or payload.get('operation')!='generate' or not payload.get('exportable') or payload.get('status')!='complete':
        abort(400,description='Choose a successful generated split with dataset exports enabled.')
    records=payload.get('records',[])
    if not isinstance(records,list) or not records or any(not isinstance(row,dict) or row.get('subset') not in ('train','validation','test') or not isinstance(row.get('sequence'),str) or not isinstance(row.get('id'),str) for row in records):abort(400,description='Saved split assignments are invalid.')
    counts={s:sum(r['subset']==s for r in records) for s in ('train','validation','test')}
    if not all(counts.values()) or counts!=payload.get('split_counts'):
        abort(400,description='Saved split counts do not match its assignments.')
    digest=fingerprint(payload)
    if saved.get('metadata',{}).get('payload_sha256') not in (None,digest):
        abort(400,description='Saved split checksum verification failed.')
    if expected and digest!=expected:abort(400,description='The saved split changed after handoff. Open a new handoff.')
    return saved,digest


def create_handoff(identifier):
    from lab_views import check_csrf
    from genomic_views import transfer_path,transfer_owner
    from genomic_transfer_store import save_transfer
    check_csrf();saved,digest=source_split(identifier)
    token=save_transfer(transfer_path(),transfer_owner(),{'destination':'prepared-training','split_run_id':saved['id'],'sha256':digest})
    return redirect(url_for('lab.page',mode='training',prepared=token),303)


def resolve_source(token='',identifier='',expected=''):
    if token:
        from genomic_views import transfer_path,transfer_owner
        from genomic_transfer_store import get_transfer
        item=get_transfer(transfer_path(),transfer_owner(),token)
        if not item or item.get('destination')!='prepared-training':abort(404,description='Prepared handoff is missing, expired or unavailable. Open it again from the saved split.')
        identifier,expected=item['split_run_id'],item['sha256']
    if not identifier:return None
    if not expected:abort(400,description='The source split checksum is required.')
    saved,digest=source_split(identifier,expected)
    kind,texts=subset_texts(saved['payload'])
    records=saved['payload']['records']
    lengths=sorted({len(row['sequence']) for row in records})
    return {'id':saved['id'],'title':saved['title'],'sha256':digest,'payload':saved['payload'],
            'kind':kind,'texts':texts,'counts':{s:sum(r['subset']==s for r in records) for s in ('train','validation','test')},
            'length':lengths[0] if len(lengths)==1 else None,'token':token}


def prepared_from_source(source,labels,length,posted=None):
    if posted is not None:
        for subset,text in source['texts'].items():
            value=posted.get('training_'+subset,text)
            if value.replace('\r\n','\n')!=text.replace('\r\n','\n'):
                raise ValueError('Source split inputs are fixed. Switch to manual prepared inputs to edit datasets.')
    records=copy.deepcopy(source['payload']['records'])
    for row in records:row['original_group']=row.get('group')
    if source['kind']=='fasta':records=attach_labels(records,labels)
    return validate_prepared(records,length,{'type':'phase4','experiment_id':source['id'],'sha256':source['sha256'],
        'input_sha256':source['payload'].get('input_sha256'),'split_settings':source['payload'].get('settings'),
        'genomic_provenance':source['payload'].get('genomic_provenance')})


def read_training_file(upload):
    raw=upload.read(550001)
    if len(raw)>550000:raise ValueError('Training input file exceeds 550,000 bytes.')
    return raw.decode('utf-8-sig')
