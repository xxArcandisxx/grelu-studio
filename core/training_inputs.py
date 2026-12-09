"""Model-free supervised input validation and explicit subset boundaries."""
import copy
import csv
import hashlib
import io
import json
import math
from collections import Counter

from core.dataset_splitting import analyze, cross_split, parse_dataset
from core.dna_inputs import parse_records

SUBSETS=('train','validation','test')
MAX_RECORDS=256
MAX_BYTES=550_000


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def numeric_label(raw):
    try:label=float(raw)
    except (ValueError,TypeError):raise ValueError('Labels must be finite numeric targets.') from None
    if not math.isfinite(label) or abs(label)>1e6:
        raise ValueError('Labels must be finite with magnitude at most 1,000,000.')
    return label


def attach_labels(records, text):
    if not text.strip():raise ValueError('FASTA requires a separate labels CSV with exactly id,label columns. No labels are invented.')
    if len(text.encode('utf-8'))>MAX_BYTES:raise ValueError('Labels CSV exceeds 550,000 bytes.')
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')),strict=True)
    if reader.fieldnames!=['id','label']:raise ValueError('FASTA labels CSV needs exactly id,label columns.')
    labels={}
    for row in reader:
        if None in row or any(v is None for v in row.values()):raise ValueError('Labels CSV has missing or extra fields.')
        identifier=row['id']
        if identifier in labels:raise ValueError('Duplicate label ID; each FASTA ID needs exactly one label.')
        labels[identifier]=numeric_label(row['label'])
        if len(labels)>MAX_RECORDS:raise ValueError('Use at most 256 labeled records.')
    ids=[row['id'] for row in records]
    if len(set(ids))!=len(ids):raise ValueError('FASTA IDs must be unique across all supplied subsets.')
    missing=set(ids)-labels.keys(); extra=labels.keys()-set(ids)
    if missing or extra:
        raise ValueError(f'FASTA/labels IDs must match exactly: {len(missing)} missing label(s), {len(extra)} unexpected label ID(s).')
    return [dict(row,label=labels[row['id']]) for row in records]


def parse_supervised(text,kind,subset='train'):
    if len(text.encode('utf-8'))>MAX_BYTES:raise ValueError('Dataset input exceeds 550,000 bytes.')
    if kind not in ('csv','fasta'):raise ValueError('Choose labeled CSV or FASTA with labels.')
    if kind=='csv':
        data=parse_dataset(text,'csv')
        generated='id' not in data['columns']
        records=data['records']
        if generated:
            for row in records:row['id']=subset+'_'+row['id']
    else:
        # Supervised FASTA needs explicit IDs, not a guessed coordinate or raw-DNA identifier.
        records=[dict(row,label=None,metadata={},coordinates=None,length=len(row['sequence']))
                 for row in parse_records(text.lstrip('\ufeff'),max_records=MAX_RECORDS,allow_raw=False)]
    return [dict(row,subset=subset) for row in records]


def validate_prepared(records,length,source=None):
    records=copy.deepcopy(records)
    if not 8<=len(records)<=MAX_RECORDS:raise ValueError('Prepared inputs need 8–256 total records, including any held-out test records.')
    counts=Counter(row.get('subset') for row in records)
    if set(counts)-set(SUBSETS):raise ValueError('Each record must have an explicit train, validation or test assignment.')
    if counts['train']<6 or counts['validation']<2:
        raise ValueError('Prepared mode requires at least 6 training and 2 validation records; subsets are never mixed to fill these limits.')
    ids=[row['id'] for row in records]
    if len(set(ids))!=len(ids):raise ValueError('Record IDs must be unique across subsets; generated CSV IDs are prefixed by subset.')
    for row in records:
        if len(row['sequence'])!=length:raise ValueError(f"Record {row['id']!r} must contain exactly {length:,} bases. No resizing is performed.")
        row['label']=numeric_label(row['label'])
        if not row['sequence'] or any(base not in 'ACGTN' for base in row['sequence']):raise ValueError('Use nonempty A/C/G/T/N DNA.')
    for subset in SUBSETS:
        sequences=[row['sequence'] for row in records if row['subset']==subset]
        if len(set(sequences))!=len(sequences):raise ValueError(f'Use distinct sequences within {subset}; duplicate records are not silently removed.')
    findings=analyze({'records':records,'format':'prepared','columns':[],'input_sha256':fingerprint(records)})
    checks=cross_split(findings)
    if any(check['pair_count'] for check in checks.values()):
        raise ValueError('Prepared subsets contain cross-split exact duplicates, reverse complements or compatible genomic overlaps. No training was started.')
    metadata={'input_mode':'prepared','source':source or {'type':'manual'},'required_length':length,
              'subset_counts':{s:counts[s] for s in SUBSETS},
              'actual_percentages':{s:100*counts[s]/len(records) for s in SUBSETS},
              'subsets':{s:{'ids':[r['id'] for r in records if r['subset']==s],
                            'sha256':fingerprint([r for r in records if r['subset']==s]),
                            'records':[{**{k:r.get(k) for k in ('id','label','coordinates','source_id','original_group')}, 'sequence_sha256':hashlib.sha256(r['sequence'].encode()).hexdigest()} for r in records if r['subset']==s]}
                         for s in SUBSETS},
              'leakage_checks':checks,'genomic_checks':findings['genomic_checks'],
              'warnings':[findings['method'], 'Held-out test records are not encoded, trained on, validated on, or used for checkpoint selection. No test performance was evaluated.']}
    if findings['genomic_checks']['records_unavailable']:
        metadata['warnings'].append('Genomic overlap checks are unavailable for records lacking explicit compatible coordinates; filenames do not establish genomic identity.')
    return {'records':records,'metadata':metadata,'sha256':fingerprint(records)}


def manual_prepared(texts,kind,labels,length):
    if sum(len(text.encode('utf-8')) for text in texts.values())+len(labels.encode('utf-8'))>MAX_BYTES:
        raise ValueError('Combined prepared datasets and labels must contain at most 550,000 bytes.')
    records=[]
    for subset in SUBSETS:
        text=texts.get(subset,'')
        if not text.strip() and subset=='test':continue
        if not text.strip():raise ValueError(f'Provide a nonempty {subset} dataset.')
        records.extend(parse_supervised(text,kind,subset))
    if kind=='fasta':records=attach_labels(records,labels)
    return validate_prepared(records,length)


def single_fasta(text,labels,length):
    records=attach_labels(parse_supervised(text,'fasta'),labels)
    if not 8<=len(records)<=MAX_RECORDS:raise ValueError('Provide 8–256 distinct labeled FASTA records.')
    if len({r['sequence'] for r in records})!=len(records):raise ValueError('Use distinct sequences; duplicates are not removed.')
    if any(len(r['sequence'])!=length for r in records):raise ValueError(f'Every FASTA record must contain exactly {length:,} bases.')
    return records


def training_plan(rows,prepared=None):
    """The only index policy used by the trainer. Test records never enter the returned rows."""
    if prepared is not None:
        if fingerprint(prepared['records'])!=prepared['sha256']:raise ValueError('Prepared input changed after validation.')
        length=prepared['metadata']['required_length']
        checked=validate_prepared(prepared['records'],length,prepared['metadata']['source'])
        train=[r for r in checked['records'] if r['subset']=='train']
        validation=[r for r in checked['records'] if r['subset']=='validation']
        engine_rows=[(r['sequence'],r['label']) for r in train+validation]
        return engine_rows,list(range(len(train))),list(range(len(train),len(train)+len(validation))),checked['metadata']
    import numpy as np
    permutation=np.random.default_rng(0).permutation(len(rows))
    count=max(2,round(len(rows)*.2))
    return rows,permutation[count:],permutation[:count],None


def subset_texts(payload):
    kind='csv' if payload['format']=='csv' else 'fasta'
    texts={}
    for subset in SUBSETS:
        rows=[r for r in payload['records'] if r['subset']==subset]
        if kind=='fasta':
            texts[subset]=''.join(f">{r.get('fasta_header',r['id'])}\n{r['sequence']}\n" for r in rows)
        else:
            # Include explicit IDs and coordinates so the visible prefill remains traceable.
            columns=['id','sequence','label','assembly','reference_id','chrom','start','end','strand']
            stream=io.StringIO();writer=csv.writer(stream,lineterminator='\n');writer.writerow(columns)
            for row in rows:
                fields={**(row['coordinates'] or {}),**{k:row[k] for k in ('id','sequence','label')}}
                writer.writerow([fields.get(k,'') for k in columns])
            texts[subset]=stream.getvalue() if rows else ''
    return kind,texts


def automatic_metadata(rows,train_indices,validation_indices,input_metadata=None):
    source_records=(input_metadata or {}).get('records') or [dict(id=f'record_{i+1}',sequence=s,label=y) for i,(s,y) in enumerate(rows)]
    return {'input_mode':'single','policy':'automatic 80/20, seed 0','subset_counts':{'train':len(train_indices),'validation':len(validation_indices),'test':0},
            'actual_percentages':{'train':100*len(train_indices)/len(rows),'validation':100*len(validation_indices)/len(rows),'test':0},
            'source':(input_metadata or {}).get('source',{'type':'single CSV'}),
            'subsets':{name:{'ids':[source_records[int(i)]['id'] for i in indices],
                            'sha256':fingerprint([source_records[int(i)] for i in indices])}
                       for name,indices in [('train',train_indices),('validation',validation_indices)]},
            'warnings':['Automatic single-dataset splitting retains the existing behavior; reverse-complement and genomic cross-split checks are not performed in this mode.']}
