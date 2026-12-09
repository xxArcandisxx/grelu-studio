"""Model-free ID matching, numeric evaluation and bounded bootstrap uncertainty."""
import csv
import hashlib
import io
import json
import math
from collections import Counter

import numpy as np
from core.stats import pearson, spearman
from core.export_values import csv_cell

MAX_RECORDS=5000
MAX_BYTES=550000
MAX_BOOTSTRAP_ROWS=1_000_000
LIMITATION=('Evaluation quantifies agreement with supplied measurements, not universal biological accuracy. '
            'Correlations are not percentage accuracy; association ranking is not causal validation. '
            'Declared experimental origin, task semantics, assemblies and independence are not independently verified.')
DEFINITIONS={'pearson':'Pearson linear correlation; undefined for constant inputs or fewer than 3 records.',
 'spearman':'Pearson correlation of average ranks (ties averaged); undefined for constant ranks or fewer than 3 records.',
 'mse':'Mean squared difference on explicitly compatible prediction/measurement scales.',
 'rmse':'Square root of mean squared error on explicitly compatible scales.',
 'mae':'Mean absolute error on explicitly compatible scales.',
 'r_squared':'1 − sum squared errors / sum squared deviations of observations from their mean; undefined for constant targets.',
 'auroc':'ROC area using tied raw decision scores; no probability calibration or classification threshold.',
 'average_precision':'Non-interpolated average precision: sum of recall increments times precision at each score threshold.',
 'positive_prevalence':'Positive fraction; no-skill AP baseline for the supplied sample.'}


class EvaluationError(ValueError):
    def __init__(self,field,message):super().__init__(message);self.field=field


def fail(field,message):raise EvaluationError(field,message)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def csv_table(text):
    if not isinstance(text,str) or len(text.encode('utf-8'))>MAX_BYTES:fail('bio_text','Use at most 550,000 input bytes.')
    try:
        reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')),strict=True)
        columns=reader.fieldnames or []
        if not columns or len(columns)>64 or len(set(columns))!=len(columns) or any(not c for c in columns):
            fail('bio_text','Use 1–64 unique, nonempty CSV column names.')
        rows=[]
        for row in reader:
            if None in row or any(v is None for v in row.values()):fail('bio_text',f'CSV row {reader.line_num} has missing or extra fields.')
            rows.append(row)
            if len(rows)>MAX_RECORDS:fail('bio_text','Use at most 5,000 evaluated records.')
    except csv.Error as exc:fail('bio_text',f'Invalid CSV: {exc}')
    if not rows:fail('bio_text','Provide at least one data row.')
    return columns,rows


def number(value,field):
    if isinstance(value,bool):fail(field,'Boolean values are not numeric scores.')
    try:result=float(value)
    except (ValueError,TypeError,OverflowError):fail(field,'All selected scores and measurements must be numeric; missing values are not dropped.')
    if not math.isfinite(result) or abs(result)>1e100:fail(field,'Use finite scores/measurements with magnitude at most 1e100; NaN/infinity are not allowed.')
    return result


def identifier(value):
    if not isinstance(value,str) or not value or len(value)>200 or any(ord(c)<32 or ord(c)==127 for c in value):
        fail('id_column','Record IDs must be nonempty strings of at most 200 characters without control characters.')
    return value


def indexed(rows,id_column):
    result={}
    for row in rows:
        key=identifier(row.get(id_column))
        if key in result:fail('id_column',f'Duplicate ID {key!r}; exactly one value per ID/task is required.')
        result[key]=row
    return result


def source_fields(payload):
    """Strict adapters for actual per-record score tables; no design/training/motif metrics."""
    if payload.get('ok') is False or payload.get('status') in ('failed','partial','blocked','running','queued'):
        fail('saved_prediction_id','This experiment is incomplete or failed.')
    results=payload.get('results',{})
    fields={}
    if not isinstance(results,dict):fail('saved_prediction_id','No compatible per-record prediction table is stored.')
    for rows,key,prefix,semantics,idkey in [(results.get('predictions'),'scores','activity','sequence_activity','id'),
                                          (results.get('variants'),'effects','effect','signed_variant_effect','variant_id')]:
        if rows is None:continue
        if not isinstance(rows,list) or not rows or len(rows)>MAX_RECORDS:fail('saved_prediction_id','Saved prediction table is empty or too large.')
        if any(not isinstance(row,dict) or row.get('status','ok')!='ok' or not isinstance(row.get(key),dict) or not row[key] for row in rows):
            fail('saved_prediction_id','Saved prediction table has skipped, missing or invalid records; records are not silently dropped.')
        ids=[identifier(row.get(idkey)) for row in rows]
        if len(set(ids))!=len(ids):fail('saved_prediction_id','Saved prediction IDs are ambiguous or duplicated.')
        tasks=set(rows[0][key])
        if any(set(row[key])!=tasks for row in rows):fail('saved_prediction_id','All records must contain the same explicitly selected task set.')
        if len(rows)*len(tasks)>100000:fail('saved_prediction_id','Saved score table exceeds 100,000 cells; upload an explicit selected-task CSV.')
        if len(tasks)>128:fail('saved_prediction_id','This table has more than 128 tasks; supply an explicit selected-task CSV instead.')
        if any(not isinstance(task,str) or not task or len(task)>200 for task in tasks):fail('saved_prediction_id','Invalid task identity.')
        for task in sorted(tasks):
            values=[{'id':name,'predicted':number(row[key][task],'selected_score'),'prediction_text':str(row[key][task])} for name,row in zip(ids,rows)]
            fields[prefix+':'+task]={'task':task,'semantics':semantics,'score_definition':'Stored pooled sequence score' if prefix=='activity' else 'Stored signed alternate minus reference effect', 'records':values}
    comparisons=results.get('comparisons')
    if comparisons and not results.get('variants'):
        grouped={}
        for row in comparisons:
            if not isinstance(row,dict) or not isinstance(row.get('track'),str):fail('saved_prediction_id','Invalid comparison table.')
            task=row['track'];grouped.setdefault(task,[]).append({'id':identifier(row.get('analysis_id') or row.get('alternate')),
                'predicted':number(row.get('delta'),'selected_score'),'prediction_text':str(row.get('delta'))})
        for task,rows in grouped.items():
            if len(rows)>MAX_RECORDS or len({r['id'] for r in rows})!=len(rows):fail('saved_prediction_id','Comparison IDs are duplicated or too numerous.')
            fields['delta:'+task]={'task':task,'semantics':'signed_variant_effect','score_definition':'Stored signed alternate minus reference effect','records':rows}
    if not fields:fail('saved_prediction_id','This workflow has no compatible per-record prediction table. Training validation metrics and held-out counts are not test predictions.')
    return fields


def model_identity(payload):
    model=payload.get('model') if isinstance(payload.get('model'),dict) else {}
    provenance=payload.get('model_provenance') or payload.get('provenance') or model.get('provenance') or model
    if not isinstance(provenance,dict):fail('saved_prediction_id','Multiple/ambiguous model identities are not supported in one evaluation.')
    return {key:provenance.get(key) for key in ('model_id','checkpoint_sha256','revision','train_genome')}


def match_records(columns,measurements,values,saved_field=None):
    id_col=values.get('id_column','');observed_col=values.get('observed_column','')
    for field,column in [('id_column',id_col),('observed_column',observed_col)]:
        if not column or column not in columns:fail(field,'Explicitly select an existing CSV column.')
    if id_col==observed_col:fail('observed_column','ID and measurement columns must differ.')
    measured=indexed(measurements,id_col)
    if saved_field:
        predictions={row['id']:row for row in saved_field['records']}
        missing=predictions.keys()-measured.keys();extra=measured.keys()-predictions.keys()
        if missing or extra:
            fail('bio_text',f'ID matching failed: {len(missing)} missing measurement ID(s), {len(extra)} unknown/extra ID(s). Missing examples: {", ".join(sorted(missing)[:3]) or "none"}; extra examples: {", ".join(sorted(extra)[:3]) or "none"}. No records were discarded.')
    else:
        pred_col=values.get('prediction_column','')
        if pred_col not in columns or pred_col in (id_col,observed_col):fail('prediction_column','Select a prediction column distinct from ID and measurement columns.')
        predictions={key:{'predicted':number(row[pred_col],'prediction_column'),'prediction_text':row[pred_col]} for key,row in measured.items()}
    group_col=values.get('group_column','')
    if group_col and group_col not in columns:fail('group_column','The selected bootstrap grouping column is missing.')
    rows=[]
    for key,prediction in predictions.items():
        raw=measured[key]
        group=raw.get(group_col) if group_col else None
        if group_col and not group:fail('group_column','Every record needs an explicit nonempty group ID; missing groups are not invented.')
        rows.append({'id':key,'predicted':prediction['predicted'],'observed':number(raw[observed_col],'observed_column'),
                     'prediction_text':prediction['prediction_text'],'observed_text':raw[observed_col], 'group':group,
                     'assembly':raw.get('assembly',''),'chrom':raw.get('chrom','')})
    return rows,{'policy':'strict one-to-one ID equality; no dropped or position-matched records','matched':len(rows),'missing':0,'extra':0}


def validate_declarations(rows,columns,raw_rows,values,source=None,field=None):
    kind=values.get('evaluation_type','')
    if kind not in ('regression','binary'):fail('evaluation_type','Choose continuous regression or binary ranking.')
    if values.get('data_nature') not in ('measured','synthetic'):fail('data_nature','Declare independently measured outcomes or synthetic correctness fixtures.')
    if not values.get('experimental_origin','').strip():fail('experimental_origin','Describe the experimental measurement source or identify the synthetic fixture.')
    if len(values.get('experimental_origin',''))>1000:fail('experimental_origin','Use at most 1,000 characters for the source description.')
    if values['data_nature']=='measured' and values.get('independent_confirm')!='yes':fail('independent_confirm','Confirm that observations are supplied measurements, not derived from the predictions.')
    task=field['task'] if field else values.get('prediction_task','').strip()
    if not task or task!=values.get('measurement_task','').strip():fail('measurement_task','Prediction and measurement task identities must match explicitly. Choose the correct task; no task mixing is performed.')
    semantics=field['semantics'] if field else values.get('prediction_semantics','')
    measured_semantics=values.get('measurement_semantics','')
    allowed=('sequence_activity','signed_variant_effect','variant_association')
    if semantics not in allowed or measured_semantics not in allowed:fail('measurement_semantics','Choose explicit prediction and measurement semantics.')
    transform=values.get('score_transform','identity')
    if transform not in ('identity','absolute','negate'):fail('score_transform','Choose an explicit supported score transformation.')
    if kind=='regression' and (transform!='identity' or measured_semantics=='variant_association'):
        fail('score_transform','Regression uses untransformed continuous scores and targets; association labels require binary ranking.')
    if semantics!=measured_semantics:
        if not (kind=='binary' and semantics=='signed_variant_effect' and measured_semantics=='variant_association' and transform=='absolute'):
            fail('measurement_semantics','Incompatible task semantics. Signed variant effects require explicit absolute-value ranking for association labels.')
    if transform=='absolute' and not (kind=='binary' and semantics in ('signed_variant_effect','variant_association')):
        fail('score_transform','Absolute-value transformation is supported only for explicitly declared variant-association ranking.')
    identity=source['model'] if source else {'model_id':values.get('model_id','').strip(),'checkpoint_sha256':values.get('checkpoint_sha256','').strip() or None}
    if not identity.get('model_id'):fail('model_id','Declare a model identity (or explicitly enter unknown).')
    for name,expected in [('task',task),('model_id',identity['model_id']),('checkpoint_sha256',identity.get('checkpoint_sha256'))]:
        if name in columns:
            provided={row[name] for row in raw_rows}
            if len(provided)!=1 or expected is None or provided!={expected}:fail('bio_text',f'CSV {name} metadata is mixed or does not match the selected source.')
    source_assembly=(source or {}).get('assembly','')
    assemblies={row['assembly'] for row in rows if row['assembly']}
    declared=values.get('assembly','').strip()
    if len(assemblies)>1:fail('assembly','Mixed assemblies cannot be pooled in one evaluation.')
    known={a for a in (source_assembly,declared,*assemblies) if a}
    if len(known)>1:fail('assembly','Prediction and measurement assembly identifiers conflict.')
    chromosomes={row['chrom'] for row in rows if row['chrom']} | set((source or {}).get('chromosomes',[]))
    if len(chromosomes)>1 and values.get('pool_chromosomes')!='yes':fail('pool_chromosomes','Multiple chromosomes are present. Explicitly confirm pooling, or provide a single-chromosome dataset.')
    compatible=False
    if values.get('scale_relation')=='compatible':
        p,m=values.get('prediction_scale','').strip(),values.get('measurement_scale','').strip()
        if not p or p!=m:fail('scale_relation','Compatible error scales require identical explicit scale identifiers. No calibration or normalization is applied.')
        compatible=True
    elif values.get('scale_relation','unverified')!='unverified':fail('scale_relation','Choose unverified or explicitly compatible scales.')
    for row in rows:
        row['raw_predicted']=row['predicted']
        if transform=='absolute':row['predicted']=abs(row['predicted'])
        elif transform=='negate':row['predicted']=-row['predicted']
        if kind=='binary' and row['observed'] not in (0,1):fail('observed_column','Binary labels must be exactly 0 or 1; scores can be raw decision values.')
    return {'evaluation_type':kind,'task':task,'prediction_semantics':semantics,'measurement_semantics':measured_semantics,
            'model':identity,'assembly':next(iter(known),'unknown'),'chromosomes':sorted(chromosomes),
            'scales_compatible_declared':compatible,'prediction_scale':values.get('prediction_scale',''),
            'measurement_scale':values.get('measurement_scale',''),'score_transform':transform}


def estimates(y,p,kind,compatible):
    if kind=='binary':
        if not 0<int(y.sum())<len(y):return {'auroc':None,'average_precision':None}
        from sklearn.metrics import roc_auc_score,average_precision_score
        return {'auroc':float(roc_auc_score(y,p)),'average_precision':float(average_precision_score(y,p))}
    result={'pearson':pearson(y,p),'spearman':spearman(y,p),'mse':None,'rmse':None,'mae':None,'r_squared':None}
    if compatible:
        error=p-y;mse=float(np.mean(error*error));denominator=float(np.sum((y-y.mean())**2))
        result.update(mse=mse,rmse=math.sqrt(mse),mae=float(np.mean(np.abs(error))))
        if denominator>0:
            with np.errstate(over='ignore',invalid='ignore'):r2=float(1-np.sum(error*error)/denominator)
            result['r_squared']=r2 if math.isfinite(r2) else None
    return result


def bootstrap(rows,points,kind,compatible,values):
    try:
        raw_seed=str(values.get('ci_seed','0'));raw_iterations=str(values.get('ci_iterations','200'))
        if not raw_seed.isascii() or not raw_seed.isdigit() or len(raw_seed)>10:raise ValueError()
        if not raw_iterations.isascii() or not raw_iterations.isdigit() or len(raw_iterations)>4:raise ValueError()
        seed=int(raw_seed);iterations=int(raw_iterations)
    except ValueError:fail('ci_iterations','Use integer bootstrap iterations and a nonnegative integer seed.')
    if not 0<=seed<=2**32-1:fail('ci_seed','Seed must be between 0 and 4,294,967,295.')
    if not 20<=iterations<=1000 or iterations*len(rows)>MAX_BOOTSTRAP_ROWS:
        fail('ci_iterations','Use 20–1,000 bootstrap iterations and at most 1,000,000 requested resampled rows (records × iterations).')
    rng=np.random.default_rng(seed);n=len(rows);y=np.asarray([r['observed'] for r in rows]);p=np.asarray([r['predicted'] for r in rows])
    grouped=bool(values.get('group_column'));groups={}
    for i,row in enumerate(rows):groups.setdefault(row['group'],[]).append(i)
    eligible=[key for key,value in points.items() if value is not None]
    draws={key:[] for key in eligible};cost=0;skipped=0
    enough=n>=3 and (not grouped or len(groups)>=2)
    if enough and eligible:
        cluster_indices=list(groups.values())
        for _ in range(iterations):
            if grouped:
                selected=rng.integers(0,len(cluster_indices),size=len(cluster_indices))
                size=sum(len(cluster_indices[int(i)]) for i in selected)
                if size>4*n or cost+size>MAX_BOOTSTRAP_ROWS:skipped+=1;continue
                indices=np.concatenate([cluster_indices[int(i)] for i in selected])
            elif kind=='binary' and 0<y.sum()<n:
                pos=np.flatnonzero(y==1);neg=np.flatnonzero(y==0)
                indices=np.concatenate([rng.choice(pos,len(pos)),rng.choice(neg,len(neg))])
            else:indices=rng.integers(0,n,size=n)
            cost+=len(indices)
            current=estimates(y[indices],p[indices],kind,compatible)
            for key in eligible:
                if current[key] is not None and math.isfinite(current[key]):draws[key].append(current[key])
    results={}
    minimum=max(20,math.ceil(.8*iterations))
    for key,point in points.items():
        samples=draws.get(key,[])
        valid=len(samples)
        reason=None
        if point is None:reason='Point estimate undefined or unavailable; no interval fabricated.'
        elif not enough:reason='At least 3 records and (for cluster bootstrap) 2 groups are required.'
        elif valid<minimum:reason='Fewer than 80% (and at least 20) valid resamples; interval unavailable.'
        interval=[float(v) for v in np.quantile(samples,[.025,.975])] if reason is None else None
        results[key]={'point':point,'definition':DEFINITIONS[key],'ci95':interval,'valid_resamples':valid,
                      'invalid_or_skipped':iterations-valid,'ci_unavailable_reason':reason}
    return results,{'method':'cluster bootstrap of whole supplied groups' if grouped else 'class-stratified row bootstrap (fixed class counts)' if kind=='binary' else 'ordinary row bootstrap',
                    'seed':seed,'iterations':iterations,'quantiles':[.025,.975],'minimum_valid':minimum,
                    'group_column':values.get('group_column',''),'group_count':len(groups) if grouped else None,
                    'resampled_rows':cost,'resource_skipped_draws':skipped,
                    'invalid_strategy':'Undefined metric draws are skipped per metric; intervals require at least 80% valid draws and 20 valid draws. Oversized cluster draws are skipped and recorded.'}


def charts(rows,kind,compatible):
    def make(title,xlabel,ylabel,points,xrange,yrange,reference=None):
        x0,x1=xrange;y0,y1=yrange
        if x0==x1:
            delta=max(abs(x0)*.1,1.);x0-=delta;x1+=delta
        if y0==y1:
            delta=max(abs(y0)*.1,1.);y0-=delta;y1+=delta
        projected=[{'x':float(x),'y':float(y),'px':70+480*(x-x0)/(x1-x0),'py':270-220*(y-y0)/(y1-y0)} for x,y in points]
        return {'title':title,'xlabel':xlabel,'ylabel':ylabel,'points':projected,'xrange':[x0,x1],'yrange':[y0,y1],
                'polyline':' '.join(f"{v['px']:.4f},{v['py']:.4f}" for v in projected),'reference':reference}
    if kind=='regression':
        p=[r['predicted'] for r in rows];y=[r['observed'] for r in rows]
        if compatible:
            lo,hi=min(p+y),max(p+y);xr=yr=[lo,hi]
        else:xr=[min(p),max(p)];yr=[min(y),max(y)]
        chart=make('Prediction vs measurement','Prediction score','Measured outcome',list(zip(p,y))[:500],xr,yr,'identity' if compatible else None)
        chart.update(kind='scatter',displayed=min(500,len(rows)),total=len(rows))
        return [chart]
    y=np.asarray([r['observed'] for r in rows]);p=np.asarray([r['predicted'] for r in rows])
    if not 0<y.sum()<len(y):return []
    from sklearn.metrics import roc_curve,precision_recall_curve
    fpr,tpr,_=roc_curve(y,p,drop_intermediate=False);precision,recall,_=precision_recall_curve(y,p)
    roc=make('ROC curve','False positive rate','True positive rate',list(zip(fpr,tpr)),[0,1],[0,1],'chance')
    pr=make('Precision–recall curve','Recall','Precision',list(zip(recall,precision)),[0,1],[0,1],float(y.mean()))
    roc['kind']=pr['kind']='line'
    return [roc,pr]


def evaluate(rows,matching,declarations,values,source):
    if len(rows)<2:fail('bio_text','At least two matched records are required; smaller samples cannot support this evaluation.')
    y=np.asarray([r['observed'] for r in rows]);p=np.asarray([r['predicted'] for r in rows])
    kind=declarations['evaluation_type'];compatible=declarations['scales_compatible_declared']
    points=estimates(y,p,kind,compatible)
    metrics,uncertainty=bootstrap(rows,points,kind,compatible,values)
    warnings=[LIMITATION]
    if values['data_nature']=='synthetic':warnings.append('Synthetic correctness fixture: these metrics do not establish biological accuracy.')
    if not compatible and kind=='regression':warnings.append('Numeric scale compatibility is unverified. MSE, RMSE, MAE and R² are unavailable; correlations are not scale calibration.')
    if len(rows)<30:warnings.append('Small sample: point estimates and bootstrap intervals may be unstable.')
    if not values.get('group_column'):warnings.append('Row-wise resampling assumes independent records. Overlapping regions, donors or linked variants can make uncertainty too narrow; supply a trustworthy group column for whole-group bootstrap.')
    if len(set(p))==1:warnings.append('Predictions are constant; correlation is undefined and ranking has no discrimination.')
    if kind=='regression' and len(set(y))==1:warnings.append('Measurements are constant: correlation and R² are undefined.')
    counts=None
    if kind=='binary':
        positives=int(y.sum());counts={'positive':positives,'negative':len(y)-positives,'prevalence':float(y.mean()),'ap_baseline':float(y.mean())}
        if positives in (0,len(y)):warnings.append('Only one outcome class is present. AUROC and AP discrimination estimates and curves are reported unavailable.')
        elif min(positives,len(y)-positives)<10:warnings.append('Very few records in one class: ranking and confidence intervals may be unstable. AP must be compared with prevalence.')
        warnings.append('Scores are ranking values, not calibrated probabilities. No classification threshold or calibration metric was applied.')
    if any(m['point'] is not None and m['ci95'] is None for m in metrics.values()):warnings.append('Some confidence intervals are unavailable; inspect the per-metric valid resample counts and reasons.')
    return {'benchmark_mode':'biological','analysis':'benchmark','evaluation_type':kind,'matched_records':rows,
            'matching':matching,'declarations':declarations,'prediction_source':source,'experimental_source':{'origin_declared':values['experimental_origin'],'data_nature':values['data_nature'],'independent_confirm':values.get('independent_confirm')=='yes'},
            'metrics':metrics,'class_counts':counts,'uncertainty':uncertainty,'charts':charts(rows,kind,compatible),
            'warnings':warnings,'method':LIMITATION,'settings':{'selected_score':values.get('selected_score',''),'score_transform':declarations['score_transform'],
                'ci_seed':uncertainty['seed'],'ci_iterations':uncertainty['iterations'],'group_column':values.get('group_column','')},
            'unavailable_metrics':{key:m['ci_unavailable_reason'] if m['point'] is None else None for key,m in metrics.items() if m['point'] is None}}


def exports(payload,artifact):
    stream=io.StringIO();writer=csv.writer(stream,lineterminator='\n')
    if artifact=='matched':
        writer.writerow(['id','original_prediction','evaluated_prediction','observed','group','assembly','chrom'])
        for r in payload['matched_records']:writer.writerow([csv_cell(r['id']),r['prediction_text'],r['predicted'],r['observed_text'],csv_cell(r.get('group')),csv_cell(r.get('assembly')),csv_cell(r.get('chrom'))])
    elif artifact=='metrics':
        writer.writerow(['metric','definition','point','ci95_low','ci95_high','valid_resamples','interval_unavailable_reason'])
        for key,m in payload['metrics'].items():writer.writerow([key,m['definition'],m['point'],*(m['ci95'] or [None,None]),m['valid_resamples'],m['ci_unavailable_reason']])
        if payload.get('class_counts'):
            for key,value in payload['class_counts'].items():writer.writerow([key,'Class count/prevalence; AP baseline equals prevalence',value,'','','',''])
    else:raise ValueError('Choose matched or metrics CSV.')
    return stream.getvalue()
