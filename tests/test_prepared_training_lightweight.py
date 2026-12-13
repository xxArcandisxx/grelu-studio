"""Prepared inputs and training index policy, independent of neural-network imports."""
import copy
import csv
import io
import unittest
from unittest.mock import patch
import numpy as np
from core.training_inputs import (attach_labels,automatic_metadata,fingerprint,manual_prepared,
 parse_supervised,single_fasta,training_plan,validate_prepared)
from lab_compute import training_rows


def sequence(i,length=50):
    return 'AAAACC'+''.join('ACGT'[(i//4**j)%4] for j in range(8))+'A'*(length-14)


def datasets(kind='csv',length=50):
    texts={};indices={'train':range(6),'validation':range(6,8),'test':range(8,10)}
    for subset,items in indices.items():
        if kind=='csv':texts[subset]='id,sequence,label\n'+''.join(f'r{i},{sequence(i,length)},{i}\n' for i in items)
        else:texts[subset]=''.join(f'>r{i}\n{sequence(i,length)}\n' for i in items)
    return texts,'id,label\n'+''.join(f'r{i},{i}\n' for i in range(10))


class PreparedTrainingTests(unittest.TestCase):
    def test_prepared_csv_preserves_ids_labels_counts_and_test_boundary(self):
        data=manual_prepared(datasets()[0],'csv','',50)
        rows,train,validation,metadata=training_plan([],data)
        self.assertEqual(len(rows),8);self.assertEqual(train,list(range(6)));self.assertEqual(validation,[6,7])
        self.assertEqual([s for s,y in rows],[sequence(i) for i in range(8)])
        self.assertEqual([y for s,y in rows],list(range(8)))
        self.assertEqual(metadata['subset_counts'],{'train':6,'validation':2,'test':2})
        self.assertEqual(metadata['subsets']['test']['ids'],['r8','r9'])
        self.assertNotIn(sequence(8),[s for s,y in rows])

    def test_prepared_bypasses_rng(self):
        package=manual_prepared(datasets()[0],'csv','',50)
        with patch('numpy.random.default_rng',side_effect=AssertionError('No re-split')):
            self.assertEqual(len(training_plan([],package)[0]),8)

    def test_single_policy_is_exact_existing_numpy_permutation(self):
        rows=[(sequence(i),i) for i in range(10)]
        actual,train,validation,_=training_plan(rows)
        old=np.random.default_rng(0).permutation(10)
        self.assertIs(actual,rows);self.assertEqual(list(validation),list(old[:2]));self.assertEqual(list(train),list(old[2:]))
        metadata=automatic_metadata(rows,train,validation)
        self.assertEqual(metadata['subset_counts'],{'train':8,'validation':2,'test':0})
        self.assertEqual(metadata['subsets']['validation']['ids'],[f'record_{i+1}' for i in old[:2]])

    def test_fasta_exact_id_labels_and_single_input_ids(self):
        texts,labels=datasets('fasta')
        data=manual_prepared(texts,'fasta',labels,50)
        self.assertEqual([r['label'] for r in data['records']],list(range(10)))
        joined=''.join(texts.values())
        records=single_fasta(joined,labels,50)
        self.assertEqual([r['id'] for r in records],[f'r{i}' for i in range(10)])

    def test_fasta_label_missing_extra_duplicate_nonfinite_and_conflicting_reject(self):
        texts,labels=datasets('fasta')
        for invalid in ('',labels.replace('r0,0\n',''),labels+'extra,1\n',labels+'r0,2\n',labels.replace('r0,0','r0,nan'),labels.replace('r0,0','r0,1000001')):
            with self.subTest(labels=invalid[:20]),self.assertRaises(ValueError):manual_prepared(texts,'fasta',invalid,50)
        with self.assertRaises(ValueError):single_fasta('>a\nAAAA\n>a\nCCCC','id,label\na,1',4)

    def test_wrong_length_empty_undersized_and_limits_reject_without_mixing(self):
        texts,_=datasets()
        for values,length in [(texts,51),({**texts,'train':''},50),({**texts,'validation':''},50),({**texts,'validation':texts['validation'].splitlines()[0]+'\n'+texts['validation'].splitlines()[1]},50)]:
            with self.assertRaises(ValueError):manual_prepared(values,'csv','',length)
        records=[dict(id=f'r{i}',sequence=sequence(i),label=1,coordinates=None,metadata={},subset='train' if i<255 else 'validation') for i in range(257)]
        with self.assertRaises(ValueError):validate_prepared(records,50)

    def test_optional_test_is_not_required(self):
        texts,_=datasets();texts['test']=''
        data=manual_prepared(texts,'csv','',50)
        self.assertEqual(data['metadata']['subset_counts']['test'],0)
        self.assertEqual(sum(data['metadata']['actual_percentages'].values()),100)

    def test_exact_rc_and_within_subset_duplicates_reject(self):
        texts,_=datasets()
        from core.dataset_splitting import reverse_complement
        for replacement in (sequence(0),reverse_complement(sequence(0))):
            invalid={**texts,'validation':texts['validation'].replace(sequence(6),replacement)}
            with self.assertRaisesRegex(ValueError,'cross-split'):manual_prepared(invalid,'csv','',50)
        invalid={**texts,'train':texts['train'].replace(sequence(1),sequence(0))}
        with self.assertRaisesRegex(ValueError,'distinct sequences'):manual_prepared(invalid,'csv','',50)

    def test_genomic_overlap_checked_only_when_compatible(self):
        texts,_=datasets()
        for subset,text in texts.items():
            rows=list(csv.DictReader(io.StringIO(text)))
            stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=['id','sequence','label','assembly','chrom','start','end']);writer.writeheader()
            for i,row in enumerate(rows):writer.writerow({**row,'assembly':'hg38','chrom':'chr1' if subset!='test' else 'chr2','start':i*100,'end':i*100+50})
            texts[subset]=stream.getvalue()
        with self.assertRaisesRegex(ValueError,'cross-split'):manual_prepared(texts,'csv','',50)
        texts['validation']=texts['validation'].replace('hg38','hg19')
        data=manual_prepared(texts,'csv','',50)
        self.assertEqual(data['metadata']['leakage_checks']['overlap']['pair_count'],0)
        self.assertEqual(data['metadata']['genomic_checks']['records_checked'],10)

    def test_generated_csv_ids_are_explicitly_namespaced(self):
        texts,_=datasets();texts={name:'\n'.join(','.join(line.split(',')[1:]) for line in text.splitlines()) for name,text in texts.items()}
        package=manual_prepared(texts,'csv','',50)
        self.assertEqual(package['records'][0]['id'],'train_record_1')
        self.assertEqual(len({r['id'] for r in package['records']}),10)

    def test_invalid_labels_ids_formats_and_mutated_packages_reject(self):
        texts,_=datasets()
        for invalid in ({**texts,'train':texts['train'].replace('r0,','r6,')},{**texts,'train':texts['train'].replace(',0\n',',inf\n')}):
            with self.assertRaises(ValueError):manual_prepared(invalid,'csv','',50)
        with self.assertRaises(ValueError):manual_prepared(texts,'vcf','',50)
        package=manual_prepared(texts,'csv','',50);package['records'][0]['label']=99
        with self.assertRaisesRegex(ValueError,'changed'):training_plan([],package)

    def test_single_csv_validator_is_unchanged(self):
        import sys,types
        from core.dna_inputs import parse_single
        studio=types.ModuleType('studio_web');studio.parse_sequence=lambda text,label:parse_single(text)
        text='sequence,label\n'+''.join(f'{sequence(i)},{i}\n' for i in range(8))
        with patch.dict(sys.modules,{'studio_web':studio}):
            self.assertEqual(training_rows(text,50),[(sequence(i),i) for i in range(8)])
            with self.assertRaises(ValueError):training_rows(text.replace('sequence,label','id,sequence,label'),50)

    def test_actual_trainer_uses_prepared_plan_before_any_model_import(self):
        import builtins
        from lab_compute import train
        package=manual_prepared(datasets()[0],'csv','',50)
        original_import=builtins.__import__
        class StopBeforeModels(Exception):pass
        def guarded_import(name,*args,**kwargs):
            if name=='torch':raise StopBeforeModels()
            return original_import(name,*args,**kwargs)
        with patch('core.training_inputs.training_plan',wraps=training_plan) as plan, patch('numpy.random.default_rng',side_effect=AssertionError('No resplit')),patch('builtins.__import__',side_effect=guarded_import):
            with self.assertRaises(StopBeforeModels):train('a'*32,[],{},1,.001,0,prepared=package)
            self.assertEqual(plan.call_count,1)
        rows,training,validation,metadata=training_plan([],package)
        self.assertEqual(len(rows),8)
        self.assertEqual(metadata['subset_counts']['test'],2)
        self.assertNotIn(sequence(8),[s for s,y in rows])


if __name__=='__main__':unittest.main()
