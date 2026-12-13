"""Phase 4 correctness: small deterministic fixtures, no models or application startup."""
import copy
import csv
import io
import json
import unittest

from core.dataset_splitting import (DEFAULTS, SplitInputError, analyze, cross_split,
    export, generate, parse_dataset, settings)

FASTA = '>a original description\nACGTAA\n>b\nTTACGT\n>c\nACGTAA\n>d\nCCCCCC\n>e\nAAAAAC\n>f\nGGGGGA\n'
CSV = ('id,sequence,label,assembly,chrom,start,end,note\n'
       'a,AAAA,0,hg38,chr1,100,104,first\n'
       'b,CCCC,1,hg38,chr1,102,106,second\n'
       'c,ACGA,2,hg38,chr1,105,109,third\n'
       'd,AAAC,3,hg38,chr2,100,104,fourth\n'
       'e,CAAC,4,hg38,chr3,100,104,fifth\n')


def result(text=FASTA, kind='fasta'):
    return analyze(parse_dataset(text,kind))


class DatasetSplittingTests(unittest.TestCase):
    def test_fasta_ids_description_wrapping_and_normalization(self):
        data = parse_dataset('>first description\nacgt\naa\n>second\nNNNN')
        self.assertEqual([r['id'] for r in data['records']], ['first','second'])
        self.assertEqual(data['records'][0]['sequence'],'ACGTAA')
        self.assertEqual(data['records'][0]['fasta_header'],'first description')
        self.assertTrue(all(r['coordinates'] is None for r in data['records']))

    def test_raw_dna_uses_existing_explicit_generated_id(self):
        self.assertEqual(parse_dataset('acgt')['records'][0]['id'],'sequence_1')

    def test_csv_labels_and_all_metadata_columns_preserved(self):
        data = parse_dataset(CSV,'csv')
        self.assertEqual(data['columns'],['id','sequence','label','assembly','chrom','start','end','note'])
        self.assertEqual([r['label'] for r in data['records']],[0,1,2,3,4])
        self.assertEqual(data['records'][0]['metadata']['note'],'first')
        self.assertEqual(data['records'][0]['coordinates']['start'],100)
        basic = parse_dataset('sequence,label\nAAAA,1\nCCCC,0','csv')
        self.assertEqual([r['id'] for r in basic['records']],['record_1','record_2'])

    def test_duplicate_and_invalid_ids_rejected_without_dropping(self):
        for text,kind in [('>a\nAAAA\n>a\nCCCC','fasta'),('id,sequence,label\na,AAAA,0\na,CCCC,1','csv'),('id,sequence,label\n,AAAA,0','csv')]:
            with self.assertRaises(SplitInputError): parse_dataset(text,kind)

    def test_invalid_fasta_csv_and_labels(self):
        for text,kind in [('', 'fasta'),('>empty','fasta'),('ACGX','fasta'),('sequence,label\nAAAA,nan','csv'),
                          ('sequence,label\nAAAA,1000001','csv'),('sequence,label\nAAAA,0,extra','csv'),
                          ('sequence,sequence,label\nAAAA,CCCC,1','csv'),('sequence,label\nAAAA','csv'),('AAAA','unknown')]:
            with self.subTest(text=text), self.assertRaises(ValueError):parse_dataset(text,kind)

    def test_exact_duplicate_counts_case_insensitive(self):
        data = result('>a\nacgtAA\n>b\nACGTAA\n>c\nACGTAA\n>d\nCCCCCC')
        self.assertEqual(data['exact_duplicates'],[[0,1,2]])
        self.assertEqual(data['summary']['exact_affected_records'],3)
        self.assertEqual(data['summary']['extra_duplicate_records'],2)
        self.assertEqual(data['summary']['unique_sequences'],2)

    def test_reverse_complements_separate_from_exact_matches(self):
        data = result()
        self.assertEqual(data['exact_duplicates'],[[0,2]])
        self.assertEqual(data['reverse_complement_duplicates'],[[0,1,2]])
        self.assertEqual(data['groups'][0]['members'],[0,1,2])

    def test_palindromes_and_n_are_literal_not_wildcards(self):
        data = result('>a\nACGT\n>b\nACGT\n>c\nNN\n>d\nAN\n>e\nNT\n>f\nAA')
        self.assertEqual(data['summary']['exact_duplicate_groups'],1)
        self.assertEqual(data['reverse_complement_duplicates'],[[3,4]])
        self.assertNotEqual(data['records'][2]['group'],data['records'][5]['group'])

    def test_overlap_and_transitive_interval_components(self):
        data = result(CSV,'csv')
        self.assertEqual(data['overlaps']['groups'],[[0,1,2]])
        self.assertEqual(data['overlaps']['pair_count'],2)
        self.assertEqual(data['overlaps']['samples'][0]['overlap_bases'],2)
        self.assertEqual(data['overlaps']['samples'][1]['overlap_bases'],1)
        self.assertEqual(data['groups'][0]['members'],[0,1,2])

    def test_adjacent_different_chromosomes_and_assemblies_do_not_overlap(self):
        for changed in (CSV.replace('102,106','104,108').replace('105,109','108,112'),
                        CSV.replace('hg38,chr1,102','hg19,chr1,102').replace('hg38,chr1,105','hg18,chr1,105'),
                        CSV.replace('hg38,chr1,102','hg38,chr4,102').replace('hg38,chr1,105','hg38,chr5,105')):
            self.assertEqual(result(changed,'csv')['overlaps']['pair_count'],0)

    def test_overlap_is_fifty_bases_for_requested_example(self):
        text='id,sequence,label,assembly,chrom,start,end\na,'+'A'*200+',0,hg38,chr1,100,300\nb,'+'C'*200+',1,hg38,chr1,250,450'
        self.assertEqual(result(text,'csv')['overlaps']['samples'][0]['overlap_bases'],50)

    def test_invalid_coordinate_metadata_rejected(self):
        for changed in (CSV.replace('100,104','-1,3'),CSV.replace('100,104','104,100'),CSV.replace('100,104','100,105'),
                        CSV.replace('100,104','bad,104'), CSV.replace('100,104',',104')):
            with self.assertRaises(SplitInputError):parse_dataset(changed,'csv')

    def test_missing_coordinates_are_explicitly_unavailable(self):
        data = result('>chr1:100-104\nAAAA\n>b\nCCCC\n>c\nACGA')
        self.assertEqual(data['genomic_checks']['records_checked'],0)
        self.assertFalse(data['genomic_checks']['chromosome_split_available'])
        self.assertTrue(any('unavailable' in w for w in data['warnings']))
        no_assembly = CSV.replace('hg38','')
        self.assertEqual(result(no_assembly,'csv')['genomic_checks']['records_unavailable'],5)

    def test_transitive_sequence_and_overlap_relationships_group_together(self):
        changed = CSV.replace('d,AAAC','d,AAAA')
        self.assertEqual(result(changed,'csv')['groups'][0]['members'],[0,1,2,3])

    def test_fixed_seed_reproducibility_group_integrity_and_no_loss(self):
        a,b = generate(result(),DEFAULTS),generate(result(),DEFAULTS)
        self.assertEqual(a,b)
        self.assertEqual(len(a['records']),6)
        self.assertEqual(len({r['id'] for r in a['records']}),6)
        for group in a['groups']:
            self.assertEqual(len({a['records'][i]['subset'] for i in group['members']}),1)
        self.assertTrue(a['exportable'])
        self.assertTrue(all(check['pair_count']==0 for check in a['cross_split'].values()))

    def test_different_seeds_can_change_assignment(self):
        text=''.join(f'>r{i}\n'+format(i,'06b').translate(str.maketrans('01','AC'))+'\n' for i in range(20))
        a=generate(result(text),DEFAULTS)
        b=generate(result(text),{**DEFAULTS,'seed':'9'})
        self.assertNotEqual([r['subset'] for r in a['records']],[r['subset'] for r in b['records']])
        self.assertEqual(a['split_counts'],{'train':16,'validation':2,'test':2})

    def test_actual_percentages_and_large_groups_never_split(self):
        data = generate(result(),DEFAULTS)
        self.assertEqual(sum(data['split_counts'].values()),6)
        self.assertEqual(data['actual_percentages']['validation'],100*data['split_counts']['validation']/6)
        self.assertNotEqual(data['actual_percentages'],data['settings']['requested_percentages'])
        self.assertTrue(any('Actual proportions differ' in w for w in data['warnings']))

    def test_too_small_and_too_few_groups(self):
        for text in ('>a\nAAAA\n>b\nCCCC','>a\nAAAA\n>b\nAAAA\n>c\nTTTT'):
            with self.assertRaises(SplitInputError):generate(result(text),DEFAULTS)

    def test_conflicting_exact_labels_are_reported_and_preserved(self):
        data = result('id,sequence,label\na,AAAA,0\nb,AAAA,1\nc,CCCC,2\nd,ACGA,3','csv')
        self.assertEqual(data['conflicting_labels'],[[0,1]])
        split = generate(data,DEFAULTS)
        self.assertEqual([r['label'] for r in split['records']],[0,1,2,3])
        self.assertEqual(split['records'][0]['subset'],split['records'][1]['subset'])

    def test_chromosome_assignment_counts_and_integrity(self):
        split = generate(result(CSV,'csv'),{**DEFAULTS,'split_method':'chromosome','train_chromosomes':'chr1','validation_chromosomes':'chr2','test_chromosomes':'chr3'})
        self.assertTrue(split['exportable'])
        self.assertEqual(split['split_counts'],{'train':3,'validation':1,'test':1})
        self.assertEqual([r['subset'] for r in split['records']],['train']*3+['validation','test'])

    def test_chromosome_cross_exact_and_rc_relationships_block_export(self):
        for sequence,key in [('AAAA','exact'),('TTTT','reverse_complement')]:
            changed=CSV.replace('d,AAAC','d,'+sequence)
            split=generate(result(changed,'csv'),{**DEFAULTS,'split_method':'chromosome','train_chromosomes':'chr1','validation_chromosomes':'chr2','test_chromosomes':'chr3'})
            self.assertFalse(split['exportable'])
            self.assertGreater(split['cross_split'][key]['pair_count'],0)
            self.assertEqual(split['records'][3]['subset'],'validation')
            with self.assertRaises(ValueError):export(split,'train')

    def test_chromosome_missing_mixed_metadata_and_assignments_rejected(self):
        base={**DEFAULTS,'split_method':'chromosome','train_chromosomes':'chr1','validation_chromosomes':'chr2','test_chromosomes':'chr3'}
        for data,values in [(result(),base),(result(CSV.replace('d,AAAC,3,hg38','d,AAAC,3,hg19'),'csv'),base),
                           (result(CSV,'csv'),{**base,'test_chromosomes':'chr2'}),(result(CSV,'csv'),{**base,'test_chromosomes':'missing'}),
                           (result(CSV,'csv'),{**base,'test_chromosomes':''})]:
            with self.assertRaises(SplitInputError):generate(data,values)

    def test_cross_split_hand_counts_exact_rc_overlap(self):
        data = result()
        for row,subset in zip(data['records'],['train','test','validation','train','validation','test']):row['subset']=subset
        checks=cross_split(data)
        self.assertEqual(checks['exact']['pair_count'],1)
        self.assertEqual(checks['reverse_complement']['pair_count'],2)
        data=result(CSV,'csv')
        for row,subset in zip(data['records'],['train','test','validation','train','test']):row['subset']=subset
        self.assertEqual(cross_split(data)['overlap']['pair_count'],2)

    def test_invalid_settings_and_exact_percentage_sum(self):
        for fields in ({'train_percent':'79'},{'test_percent':'0'},{'validation_percent':'nan'},{'seed':'-1'},
                       {'seed':'4294967296'},{'seed':'1.5'},{'split_method':'random_individual'}, {'train_percent':'80.0000001'}):
            with self.assertRaises(SplitInputError):settings({**DEFAULTS,**fields})
        self.assertEqual(sum(settings({**DEFAULTS,'train_percent':'33.333333','validation_percent':'33.333333','test_percent':'33.333334'})['requested_percentages'].values()),100)

    def test_subset_exports_preserve_ids_descriptions_labels_metadata_and_counts(self):
        data=generate(result(),DEFAULTS)
        ids=[]
        for subset in ('train','validation','test'):
            text,mime,name=export(data,subset)
            self.assertTrue(name.endswith('.fasta'))
            parsed=parse_dataset(text)
            ids.extend(r['id'] for r in parsed['records'])
            self.assertEqual(len(parsed['records']),data['split_counts'][subset])
        self.assertEqual(sorted(ids),sorted(r['id'] for r in data['records']))
        data=generate(result(CSV,'csv'),DEFAULTS)
        original={r['id']:r for r in csv.DictReader(io.StringIO(CSV))}
        for subset in ('train','validation','test'):
            text,_,_=export(data,subset)
            for row in csv.DictReader(io.StringIO(text)):
                self.assertEqual(row,original[row['id']])
            two_column,_,_=export(data,subset+'-training')
            self.assertEqual(csv.DictReader(io.StringIO(two_column)).fieldnames,['sequence','label'])

    def test_report_assignment_and_json_export_integrity(self):
        data=generate(result(CSV,'csv'),DEFAULTS)
        assignment=list(csv.DictReader(io.StringIO(export(data,'assignments')[0])))
        self.assertEqual(len(assignment),5)
        self.assertEqual({r['id'] for r in assignment},{r['id'] for r in data['records']})
        report=json.loads(export(data,'leakage-json')[0])
        self.assertEqual(report['groups'],data['groups'])
        self.assertEqual(report['settings'],data['settings'])
        self.assertNotIn('sequence',report['records'][0])
        self.assertIn('exact_duplicate_groups',export(data,'leakage-csv')[0])
        with self.assertRaises(ValueError):export(result(),'train')

    def test_size_limits_and_dense_overlaps_do_not_enumerate_all_pairs(self):
        for text in ('A'*200001,'>a\n'+'A'*550001, ''.join(f'>r{i}\nA\n' for i in range(5001))):
            with self.assertRaises(ValueError):parse_dataset(text)
        text='id,sequence,label,assembly,chrom,start,end\n'+''.join(f'r{i},AAAA,0,hg38,chr1,100,104\n' for i in range(1000))
        data=result(text,'csv')
        self.assertEqual(data['overlaps']['pair_count'],499500)
        self.assertLessEqual(len(data['overlaps']['samples']),50)
        self.assertEqual(data['summary']['connected_groups'],1)

    def test_bed_exports_preserve_all_original_fields_without_inventing_scores(self):
        rows=[{'id':f'bed_{i+1}','name':name,'sequence':seq,'chrom':f'chr{i+1}','start':0,'end':4,'strand':strand}
              for i,(name,seq,strand) in enumerate([('one','AAAA','+'),('two','CCCC','-'),('three','ACGA','.')])]
        text='chr1\t0\t4\tone\t7\t+\nchr2\t0\t4\ttwo\t15\t-\nchr3\t0\t4\tthree\t0\t.\n'
        dataset=parse_dataset(text,'bed',regions=rows,provenance={'reference':{'id':'fixture','assembly':'test'}})
        data=generate(analyze(dataset),DEFAULTS)
        combined=[]
        for subset in ('train','validation','test'):
            combined.extend(export(data,subset+'-bed')[0].splitlines())
            self.assertTrue(export(data,subset)[2].endswith('.fasta'))
        self.assertEqual(sorted(combined),sorted(text.splitlines()))
        self.assertEqual(data['genomic_checks']['status'],'performed')
        no_coordinates=generate(result(),DEFAULTS)
        self.assertEqual(no_coordinates['cross_split']['overlap']['status'],'unavailable')


if __name__=='__main__':unittest.main()
