"""Independent expected metrics and strict source/matching contracts; no models."""
import copy
import csv
import io
import math
from pathlib import Path
import unittest

from core.biological_evaluation import (EvaluationError,bootstrap,charts,csv_table,evaluate,exports,
 match_records,model_identity,source_fields,validate_declarations)


def settings(**fields):
    return {'id_column':'id','prediction_column':'predicted','observed_column':'observed','evaluation_type':'regression',
        'prediction_task':'T','measurement_task':'T','prediction_semantics':'sequence_activity','measurement_semantics':'sequence_activity',
        'model_id':'synthetic fixture model','data_nature':'synthetic','experimental_origin':'Synthetic numeric correctness fixture, not biological ground truth',
        'scale_relation':'compatible','prediction_scale':'fixture_units','measurement_scale':'fixture_units',
        'score_transform':'identity','ci_seed':'7','ci_iterations':'40',**fields}


def run(text='id,predicted,observed\na,1,1\nb,2,2\nc,2,3\nd,5,4',**values):
    values=settings(**values);columns,raw=csv_table(text)
    rows,matching=match_records(columns,raw,values)
    declarations=validate_declarations(rows,columns,raw,values)
    return evaluate(rows,matching,declarations,values,{'type':'uploaded'})


def prediction_payload():
    return {'ok':True,'model_provenance':{'model_id':'fixture','checkpoint_sha256':'a'*64},
        'results':{'predictions':[{'id':'a','scores':{'T':1,'Other':10}},{'id':'b','scores':{'T':2,'Other':20}},{'id':'c','scores':{'T':3,'Other':30}}]}}


class BiologicalEvaluationTests(unittest.TestCase):
    def test_shuffled_strict_id_matching_preserves_source_order_and_values(self):
        field=source_fields(prediction_payload())['activity:T']
        columns,raw=csv_table('id,observed\nc,30\na,10\nb,20')
        rows,matching=match_records(columns,raw,settings(),field)
        self.assertEqual([r['id'] for r in rows],['a','b','c'])
        self.assertEqual([r['observed'] for r in rows],[10,20,30]);self.assertEqual(matching['matched'],3)

    def test_duplicate_missing_extra_and_empty_inputs_reject(self):
        for text in ('id,predicted,observed\na,1,1\na,2,2','id,predicted,observed\na,,1','id,predicted,observed',''):
            with self.assertRaises(ValueError):run(text)
        field=source_fields(prediction_payload())['activity:T']
        columns,raw=csv_table('id,observed\na,1\nz,2')
        with self.assertRaisesRegex(EvaluationError,'2 missing.*1 unknown'):match_records(columns,raw,settings(),field)

    def test_hand_calculated_regression_metrics(self):
        data=run();m=data['metrics']
        self.assertAlmostEqual(m['pearson']['point'],6/math.sqrt(45))
        self.assertAlmostEqual(m['spearman']['point'],4.5/math.sqrt(22.5))
        self.assertEqual(m['mse']['point'],.5);self.assertEqual(m['mae']['point'],.5)
        self.assertAlmostEqual(m['rmse']['point'],math.sqrt(.5));self.assertAlmostEqual(m['r_squared']['point'],.6)

    def test_unverified_scales_allow_correlations_but_no_error_metrics_or_identity_line(self):
        data=run(scale_relation='unverified')
        self.assertIsNotNone(data['metrics']['pearson']['point'])
        for key in ('mse','mae','rmse','r_squared'):self.assertIsNone(data['metrics'][key]['point']);self.assertIsNone(data['metrics'][key]['ci95'])
        self.assertIsNone(data['charts'][0]['reference'])
        with self.assertRaises(EvaluationError):run(measurement_scale='other_units')

    def test_binary_raw_score_auroc_ap_counts_and_baseline(self):
        data=run('id,predicted,observed\na,1,0\nb,4,0\nc,3.5,1\nd,8,1',evaluation_type='binary')
        self.assertEqual(data['metrics']['auroc']['point'],.75)
        self.assertAlmostEqual(data['metrics']['average_precision']['point'],5/6)
        self.assertEqual(data['class_counts'],{'positive':2,'negative':2,'prevalence':.5,'ap_baseline':.5})
        self.assertEqual(len(data['charts']),2)
        self.assertNotIn('brier',data['metrics'])

    def test_constant_predictions_and_targets_and_extreme_constant_chart(self):
        data=run('id,predicted,observed\na,5,0\nb,5,1\nc,5,0\nd,5,1',evaluation_type='binary')
        self.assertEqual(data['metrics']['auroc']['point'],.5);self.assertEqual(data['metrics']['average_precision']['point'],.5)
        data=run('id,predicted,observed\na,1,2\nb,2,2\nc,3,2')
        for name in ('pearson','spearman','r_squared'):self.assertIsNone(data['metrics'][name]['point'])
        data=run('id,predicted,observed\na,1e100,1e100\nb,1e100,1e100\nc,1e100,1e100')
        self.assertTrue(all(math.isfinite(p['px']) for p in data['charts'][0]['points']))

    def test_one_class_no_fabricated_metrics_intervals_or_curves(self):
        data=run('id,predicted,observed\na,1,1\nb,3,1\nc,2,1',evaluation_type='binary')
        self.assertEqual(data['charts'],[])
        for metric in data['metrics'].values():self.assertIsNone(metric['point']);self.assertIsNone(metric['ci95']);self.assertEqual(metric['valid_resamples'],0)
        self.assertEqual(data['class_counts']['ap_baseline'],1)

    def test_small_and_imbalanced_sets_warn_without_probability_claim(self):
        text='id,predicted,observed\n'+''.join(f'r{i},{i},{int(i==19)}\n' for i in range(20))
        data=run(text,evaluation_type='binary')
        self.assertEqual(data['class_counts']['positive'],1)
        self.assertTrue(any('Very few' in w for w in data['warnings']))
        self.assertIn('class-stratified',data['uncertainty']['method'])
        small=run('id,predicted,observed\na,1,1\nb,2,2')
        self.assertTrue(all(m['ci95'] is None for m in small['metrics'].values()))

    def test_bootstrap_reproducibility_seed_and_valid_counts(self):
        text='id,predicted,observed\n'+''.join(f'r{i},{i*i%13},{i}\n' for i in range(10))
        first=run(text);second=run(text)
        self.assertEqual(first['metrics'],second['metrics'])
        self.assertEqual(first['uncertainty'],second['uncertainty'])
        different=run(text,ci_seed='29')
        self.assertNotEqual(first['metrics']['mae']['ci95'],different['metrics']['mae']['ci95'])

    def test_cluster_bootstrap_undefined_samples_are_reported(self):
        data=run('id,predicted,observed,donor\na,0,0,A\nb,0,0,A\nc,1,1,B\nd,1,1,B',evaluation_type='binary',group_column='donor')
        self.assertIn('cluster',data['uncertainty']['method'])
        self.assertGreater(data['metrics']['auroc']['invalid_or_skipped'],0)
        self.assertIsNone(data['metrics']['auroc']['ci95'])
        self.assertEqual(data['uncertainty']['group_count'],2)
        with self.assertRaises(EvaluationError):run(group_column='absent')

    def test_settings_limits_nan_infinity_and_invalid_binary_labels(self):
        for fields in ({'ci_iterations':'19'},{'ci_iterations':'1001'},{'ci_seed':'-1'},{'ci_seed':'4294967296'},{'evaluation_type':'unknown'}):
            with self.assertRaises(EvaluationError):run(**fields)
        for score in ('nan','inf','1e101','missing'):
            with self.assertRaises(EvaluationError):run(f'id,predicted,observed\na,{score},1\nb,2,2')
        with self.assertRaises(EvaluationError):run('id,predicted,observed\na,1,0\nb,2,2',evaluation_type='binary')
        with self.assertRaises(EvaluationError):csv_table('id,predicted,observed\n'+''.join(f'r{i},1,2\n' for i in range(5001)))
        with self.assertRaises(EvaluationError):csv_table('x'*550001)
        with self.assertRaises(EvaluationError):run('id,predicted,observed\n'+''.join(f'r{i},1,2\n' for i in range(1001)),ci_iterations='1000')

    def test_wrong_semantics_task_model_metadata_and_mixed_assemblies(self):
        for fields in ({'measurement_task':'wrong'},{'prediction_semantics':'signed_variant_effect'},{'model_id':''},{'data_nature':'measured'},{'experimental_origin':''}):
            with self.assertRaises(EvaluationError):run(**fields)
        for text in ('id,predicted,observed,task\na,1,2,T\nb,2,3,wrong',
                     'id,predicted,observed,model_id\na,1,2,wrong\nb,2,3,wrong',
                     'id,predicted,observed,assembly\na,1,2,hg38\nb,2,3,hg19'):
            with self.assertRaises(EvaluationError):run(text)
        text='id,predicted,observed,chrom\na,1,2,chr1\nb,2,3,chr2'
        with self.assertRaises(EvaluationError):run(text)
        self.assertEqual(run(text,pool_chromosomes='yes')['declarations']['chromosomes'],['chr1','chr2'])

    def test_explicit_variant_absolute_transform_preserves_raw_scores(self):
        data=run('id,predicted,observed\na,-5,1\nb,2,0\nc,-1,0\nd,4,1',evaluation_type='binary',
            prediction_semantics='signed_variant_effect',measurement_semantics='variant_association',score_transform='absolute')
        self.assertEqual([r['raw_predicted'] for r in data['matched_records']],[-5,2,-1,4])
        self.assertEqual([r['predicted'] for r in data['matched_records']],[5,2,1,4])
        self.assertEqual(data['metrics']['auroc']['point'],1)
        with self.assertRaises(EvaluationError):run(score_transform='absolute')

    def test_saved_prediction_adapters_preserve_model_tasks_and_score_types(self):
        payload=prediction_payload();fields=source_fields(payload)
        self.assertEqual(set(fields),{'activity:T','activity:Other'})
        self.assertEqual(model_identity(payload)['checkpoint_sha256'],'a'*64)
        variant={'results':{'variants':[{'variant_id':'rs1','status':'ok','effects':{'T':-.4}},{'variant_id':'rs2','status':'ok','effects':{'T':.1}}]}}
        self.assertEqual(source_fields(variant)['effect:T']['records'][0]['predicted'],-.4)
        pair={'results':{'comparisons':[{'alternate':'a','track':'T','delta':-.1},{'alternate':'b','track':'T','delta':.2}]}}
        self.assertIn('delta:T',source_fields(pair))
        for wrong in ({'history':[{'validation_loss':1}]},{'results':{'designs':[]}},{'status':'partial',**payload}):
            with self.assertRaises(EvaluationError):source_fields(wrong)
        wrong=copy.deepcopy(payload);wrong['results']['predictions'][1]['id']='a'
        with self.assertRaises(EvaluationError):source_fields(wrong)
        wrong=copy.deepcopy(payload);del wrong['results']['predictions'][1]['scores']['Other']
        with self.assertRaises(EvaluationError):source_fields(wrong)
        wrong=copy.deepcopy(payload);wrong['results']['predictions'][0]['scores']['T']='not numeric'
        with self.assertRaises(EvaluationError):source_fields(wrong)

    def test_exports_and_chart_coordinates_are_computed_from_the_same_rows(self):
        data=run();chart=data['charts'][0]
        self.assertEqual([(p['x'],p['y']) for p in chart['points']],[(r['predicted'],r['observed']) for r in data['matched_records']])
        matched=list(csv.DictReader(io.StringIO(exports(data,'matched'))))
        self.assertEqual([r['observed'] for r in matched],['1','2','3','4'])
        metrics={r['metric']:r for r in csv.DictReader(io.StringIO(exports(data,'metrics')))}
        self.assertEqual(float(metrics['mse']['point']),.5)
        self.assertEqual(float(metrics['mae']['ci95_low']),data['metrics']['mae']['ci95'][0])

    def test_existing_local_biological_csv_schemas_and_cached_metric_compatibility(self):
        root=Path('Testing/testing-phase-1')
        dnase=root/'dnase_predictions.csv';dsqtl=root/'dsqtl_predictions.csv'
        if not dnase.is_file() or not dsqtl.is_file():self.skipTest('Optional local biological output artifacts unavailable')
        # Read existing cached outputs only: no inference, source download or new biological labels.
        dnase_data=run(dnase.read_text(),ci_iterations='20',data_nature='measured',independent_confirm='yes',
            experimental_origin='Cached ENCODE ENCFF093VXI GM12878 chr11 measurements; Testing/testing-phase-1 provenance',
            model_id='Genentech GM12878 DNase',prediction_task='ENCFF093VXI',measurement_task='ENCFF093VXI',
            prediction_scale='log1p_sum_central_1000bp',measurement_scale='log1p_sum_central_1000bp',assembly='hg38')
        self.assertEqual(dnase_data['matching']['matched'],500)
        self.assertAlmostEqual(dnase_data['metrics']['mse']['point'],.570838535045015)
        ranking=run(dsqtl.read_text(),ci_iterations='20',data_nature='measured',independent_confirm='yes',
            experimental_origin='Cached dsQTL association labels; Testing/testing-phase-1 provenance; absolute allele2-minus-allele1 ranking',
            model_id='Genentech GM12878 DNase',prediction_task='GM12878 dsQTL association',measurement_task='GM12878 dsQTL association',evaluation_type='binary',prediction_semantics='variant_association',measurement_semantics='variant_association',assembly='hg19')
        self.assertEqual(ranking['matching']['matched'],1000);self.assertEqual(ranking['class_counts']['positive'],16)
        self.assertAlmostEqual(ranking['metrics']['auroc']['point'],.8366996951219512)
        self.assertAlmostEqual(ranking['metrics']['average_precision']['point'],.31954299519812057)


if __name__=='__main__':unittest.main()
