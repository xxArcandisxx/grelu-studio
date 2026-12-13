"""Bounded, model-free dataset relationships, deterministic splits and exports.

Coordinates are explicit metadata, never inferred from FASTA headers. N is a
literal unknown symbol for identity checks, not a wildcard or similarity score.
"""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import heapq
import io
import json
import math
import random
import re

from core.dataset import MAX_RECORDS, MAX_BASES
from core.dna_inputs import normalize_dna, parse_records
from core.export_values import csv_cell

MAX_INPUT_BYTES = 550_000
MAX_SNAPSHOT_BYTES = 4 * 1024 * 1024
SUBSETS = ('train', 'validation', 'test')
DEFAULTS = {'split_method':'group_random', 'train_percent':'80', 'validation_percent':'10',
            'test_percent':'10', 'seed':'0', 'train_chromosomes':'', 'validation_chromosomes':'', 'test_chromosomes':''}
LIMITATION = ('Checks cover exact DNA, reverse complements and compatible explicit genomic intervals only. '
              'They do not establish complete independence or detect approximate similarity, donors, batches or biological confounding.')
TRAINING_NOTE = ('Single Dataset training/fine-tuning creates its own 80/20 split with seed 0, is not group-aware and does not honor these assignments. '
                 'Use Prepared Dataset Splits to retain train/validation boundaries. FASTA needs explicit numeric labels. Never merge held-out test records into training or validation. Input-count, duplicate and model-length restrictions still apply.')


class SplitInputError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def fail(field, message):
    raise SplitInputError(field, message)


def _coordinates(metadata, length):
    keys = ('chrom', 'start', 'end')
    supplied = [bool(str(metadata.get(key, '')).strip()) for key in keys]
    if not any(supplied):
        return None
    if not all(supplied):
        fail('text', 'Coordinate metadata needs chrom, start and end together.')
    chrom, start, end = (str(metadata[key]) for key in keys)
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', chrom) or not re.fullmatch(r'[0-9]+', start) or not re.fullmatch(r'[0-9]+', end):
        fail('text', 'Coordinates need a valid contig and nonnegative whole-number start/end (zero-based, half-open).')
    start, end = int(start), int(end)
    if end <= start or end - start != length:
        fail('text', 'Coordinates must have end > start and span exactly the supplied DNA length; no resizing is performed.')
    strand = metadata.get('strand', '+') or '+'
    if strand not in ('+', '-', '.'):
        fail('text', 'Coordinate strand must be +, - or .')
    assembly = str(metadata.get('assembly', '')).strip()
    if not assembly:
        return None
    return {'assembly':assembly, 'reference_id':str(metadata.get('reference_id', '')).strip(),
            'chrom':chrom, 'start':start, 'end':end, 'strand':strand}


def parse_dataset(text, kind='fasta', *, regions=None, provenance=None):
    if not isinstance(text, str) or len(text.encode('utf-8')) > MAX_INPUT_BYTES:
        fail('text', 'Use a dataset of at most 550,000 input bytes.')
    text = text.lstrip('\ufeff')
    records, columns = [], []
    if kind == 'fasta':
        try:
            parsed = parse_records(text, max_records=MAX_RECORDS, max_length=MAX_BASES)
        except ValueError as exc:
            fail('text', str(exc))
        headers = [line.strip()[1:].strip() for line in text.splitlines() if line.strip().startswith('>')]
        records = [dict(row, label=None, metadata={}, fasta_header=headers[i] if headers else row['id'], coordinates=None)
                   for i, row in enumerate(parsed)]
    elif kind == 'csv':
        reader = csv.DictReader(io.StringIO(text), strict=True)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or any(not name for name in columns) or not {'sequence','label'} <= set(columns):
            fail('text', 'CSV requires unique, nonempty headers including sequence,label; optional id and metadata columns are preserved.')
        if len(columns) > 64:
            fail('text', 'Use at most 64 CSV columns.')
        try:
            for line, values in enumerate(reader, 2):
                if len(records) >= MAX_RECORDS:
                    fail('text', 'Use at most 5,000 records.')
                if None in values or any(value is None for value in values.values()):
                    fail('text', f'CSV row {line} has missing or extra fields.')
                try:
                    label = float(values['label'])
                    sequence = normalize_dna(values['sequence'], max_length=MAX_BASES)
                except ValueError as exc:
                    fail('text', f'CSV row {line}: {exc}')
                if not math.isfinite(label) or abs(label) > 1e6:
                    fail('text', f'CSV row {line} needs a finite numeric label with magnitude at most 1,000,000.')
                identifier = values['id'] if 'id' in columns else f'record_{len(records)+1}'
                records.append({'id':identifier, 'sequence':sequence, 'label':label, 'metadata':{key:value for key,value in values.items() if key!='sequence'},
                                'coordinates':_coordinates(values, len(sequence))})
        except csv.Error as exc:
            fail('text', f'Invalid CSV: {exc}')
    elif kind == 'bed':
        if not regions or not provenance:
            fail('text', 'BED splitting requires extraction through a selected reference genome.')
        reference = provenance['reference']
        bed_fields = [line.split() for line in text.splitlines() if line.strip() and not line.startswith(('#','track ','browser '))]
        if len(bed_fields) != len(regions):
            fail('text','BED records must correspond exactly to the extracted regions.')
        for row, original in zip(regions,bed_fields):
            metadata = {'assembly':reference['assembly'], 'reference_id':reference['id'],
                        'chrom':row['chrom'], 'start':str(row['start']), 'end':str(row['end']), 'strand':row['strand']}
            records.append({'id':row.get('name') or row['id'], 'sequence':row['sequence'], 'label':None,
                            'metadata':metadata, 'coordinates':_coordinates(metadata, len(row['sequence'])),
                            'name':row.get('name', ''), 'source_id':row['id'], 'bed_fields':original})
    else:
        fail('kind', 'Choose FASTA / DNA, labeled CSV or BED with a selected reference.')
    if not records:
        fail('text', 'Provide at least one record.')
    if len(records) > MAX_RECORDS or sum(len(row['sequence']) for row in records) > MAX_BASES:
        fail('text', 'Use at most 5,000 records and 200,000 total bases.')
    seen = set()
    for row in records:
        identifier = row['id']
        if not identifier or len(identifier) > 200 or any(ord(char) < 32 or ord(char) == 127 for char in identifier):
            fail('text', 'Each record needs a nonempty ID of at most 200 characters without control characters.')
        if identifier in seen:
            fail('text', f'Duplicate record ID {identifier!r}; use unique IDs. No records were dropped.')
        seen.add(identifier)
        row['length'] = len(row['sequence'])
    return {'format':kind, 'columns':columns, 'records':records,
            'input_sha256':hashlib.sha256(text.encode('utf-8')).hexdigest()}


class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))
        self.size = [1] * n

    def find(self, item):
        while item != self.parent[item]:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, first, second):
        first, second = self.find(first), self.find(second)
        if first == second:
            return
        if self.size[first] < self.size[second]:
            first, second = second, first
        self.parent[second] = first
        self.size[first] += self.size[second]

    def groups(self):
        groups = defaultdict(list)
        for index in range(len(self.parent)):
            groups[self.find(index)].append(index)
        return sorted(groups.values(), key=lambda items:items[0])


def reverse_complement(sequence):
    return sequence.translate(str.maketrans('ACGTN','TGCAN'))[::-1]


def _intervals(records):
    intervals = defaultdict(list)
    for index, row in enumerate(records):
        c = row['coordinates']
        if c:
            intervals[(c['assembly'], c['reference_id'], c['chrom'])].append((c['start'], c['end'], index))
    return intervals


def _overlaps(records, union=None):
    """Count all overlapping pairs via heaps; build components without enumerating pairs."""
    separate = UnionFind(len(records))
    samples, pairs, cross_pairs = [], 0, 0
    for intervals in _intervals(records).values():
        active, per_split = [], defaultdict(list)
        max_end, representative = -1, None
        for start, end, index in sorted(intervals):
            while active and active[0] <= start:
                heapq.heappop(active)
            pairs += len(active)
            split = records[index].get('subset')
            if split:
                same = per_split[split]
                while same and same[0] <= start:
                    heapq.heappop(same)
                cross_pairs += len(active) - len(same)
                heapq.heappush(same, end)
            heapq.heappush(active, end)
            if start < max_end:
                separate.union(representative, index)
                if union:
                    union.union(representative, index)
                if len(samples) < 50:
                    samples.append({'first':representative, 'second':index, 'overlap_bases':min(max_end,end)-start})
            if end > max_end:
                max_end, representative = end, index
    groups = [members for members in separate.groups() if len(members)>1]
    return {'groups':groups, 'pair_count':pairs, 'cross_split_pair_count':cross_pairs,
            'samples':samples, 'samples_limit':50}


def analyze(dataset):
    records = dataset['records']
    exact, canonical = defaultdict(list), defaultdict(list)
    union = UnionFind(len(records))
    for index, row in enumerate(records):
        sequence = row['sequence']
        exact[sequence].append(index)
        canonical[min(sequence, reverse_complement(sequence))].append(index)
    exact_groups = [group for group in exact.values() if len(group)>1]
    rc_groups = [group for group in canonical.values() if len({records[i]['sequence'] for i in group})>1]
    for members in canonical.values():
        for index in members[1:]:
            union.union(members[0], index)
    overlaps = _overlaps(records, union)
    groups = [{'id':f'group_{i+1:04d}', 'members':members} for i,members in enumerate(union.groups())]
    for group in groups:
        for index in group['members']:
            records[index]['group'] = group['id']
    conflicts = [members for members in exact_groups if len({records[i]['label'] for i in members if records[i]['label'] is not None})>1]
    available = sum(row['coordinates'] is not None for row in records)
    namespaces = sorted({(r['coordinates']['assembly'], r['coordinates']['reference_id']) for r in records if r['coordinates']})
    warnings = [LIMITATION, TRAINING_NOTE]
    if exact_groups or rc_groups or overlaps['groups']:
        warnings.append('Repeated, reverse-complement or overlapping records were detected. Splitting individual records could place related DNA in different subsets; group-aware splitting keeps their connected groups together.')
    if available < len(records):
        warnings.append(f'Genomic overlap checks unavailable for {len(records)-available} record(s): explicit compatible assembly/chrom/start/end metadata are missing. FASTA headers are not interpreted as coordinates.')
    if len(namespaces)>1:
        warnings.append('Multiple assembly/reference identities are present. Coordinates are compared only within each compatible identity; chromosome splitting is unavailable across these identities.')
    if conflicts:
        warnings.append(f'{len(conflicts)} exact-duplicate group(s) have conflicting numeric labels. All labels were retained; review the targets.')
    if len(groups)<3:
        warnings.append('Fewer than three connected groups: three nonempty group-aware subsets cannot be generated.')
    return {**dataset, 'dataset_mode':'split', 'operation':'analyze', 'status':'complete', 'exportable':False,
            'summary':{'records':len(records), 'unique_sequences':len(exact), 'exact_duplicate_groups':len(exact_groups),
                       'exact_affected_records':sum(map(len,exact_groups)), 'extra_duplicate_records':sum(len(g)-1 for g in exact_groups),
                       'reverse_complement_groups':len(rc_groups), 'reverse_complement_affected_records':sum(map(len,rc_groups)),
                       'overlapping_interval_groups':len(overlaps['groups']), 'overlapping_interval_pairs':overlaps['pair_count'],
                       'connected_groups':len(groups), 'conflicting_label_groups':len(conflicts)},
            'exact_duplicates':exact_groups, 'reverse_complement_duplicates':rc_groups,
            'overlaps':overlaps, 'groups':groups, 'conflicting_labels':conflicts,
            'genomic_checks':{'status':'unavailable' if not available else 'partial' if available<len(records) else 'performed', 'records_checked':available, 'records_unavailable':len(records)-available,
                              'namespaces':[{'assembly':a,'reference_id':r} for a,r in namespaces],
                              'chromosome_split_available':available==len(records) and len(namespaces)==1},
            'warnings':warnings, 'method':LIMITATION, 'training_integration':TRAINING_NOTE}


def settings(values):
    method = values.get('split_method', DEFAULTS['split_method'])
    if method not in ('group_random','chromosome'):
        fail('split_method', 'Choose group-aware random or chromosome-based splitting.')
    percentages = {}
    for subset in SUBSETS:
        field = subset+'_percent'
        raw = str(values.get(field, DEFAULTS[field]))
        if not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,6})?',raw):
            fail(field, 'Enter a percentage using up to six decimal places.')
        try:
            value = Decimal(raw)
        except (InvalidOperation, ValueError):
            fail(field, 'Enter a positive percentage.')
        if not value.is_finite() or not 0 < value < 100:
            fail(field, 'Each subset needs a percentage greater than 0 and less than 100.')
        percentages[subset] = value
    if sum(percentages.values()) != 100:
        fail('train_percent', 'Training, validation and test percentages must total exactly 100%.')
    seed = str(values.get('seed', '0'))
    if not re.fullmatch(r'[0-9]{1,10}',seed) or int(seed)>2**32-1:
        fail('seed', 'Seed must be a whole number from 0 to 4,294,967,295.')
    return {'method':method, 'algorithm_version':1, 'seed':int(seed), 'requested_percentages':{k:float(v) for k,v in percentages.items()}}


def cross_split(result):
    records = result['records']
    def related(groups, rc=False):
        matched, pairs = [], 0
        for members in groups:
            counts = Counter(records[i]['subset'] for i in members)
            total = len(members)*(len(members)-1)//2 - sum(n*(n-1)//2 for n in counts.values())
            if rc:
                for sequence in {records[i]['sequence'] for i in members}:
                    local = Counter(records[i]['subset'] for i in members if records[i]['sequence']==sequence)
                    n = sum(local.values())
                    total -= n*(n-1)//2 - sum(v*(v-1)//2 for v in local.values())
            if total:
                matched.append(members); pairs += total
        return {'status':'performed', 'groups':matched, 'pair_count':pairs}
    overlap = _overlaps(records)
    groups = [members for members in overlap['groups'] if len({records[i]['subset'] for i in members})>1]
    return {'exact':related(result['exact_duplicates']), 'reverse_complement':related(result['reverse_complement_duplicates'],True),
            'overlap':{'status':result['genomic_checks']['status'], 'groups':groups, 'pair_count':overlap['cross_split_pair_count'],
                       'records_checked':result['genomic_checks']['records_checked'],
                       'records_unavailable':result['genomic_checks']['records_unavailable']}}


def generate(result, values):
    config = settings(values)
    records = result['records']
    if len(records)<3:
        fail('text', 'At least three records are required for nonempty training, validation and test subsets.')
    if config['method']=='group_random':
        if len(result['groups'])<3:
            fail('split_method', 'At least three independent connected groups are required; related records cannot be separated to fill subsets.')
        order = list(result['groups'])
        random.Random(config['seed']).shuffle(order)
        order.sort(key=lambda group:-len(group['members']))
        counts = dict.fromkeys(SUBSETS, 0)
        target = {name:len(records)*config['requested_percentages'][name]/100 for name in SUBSETS}
        for offset, group in enumerate(order):
            size = len(group['members'])
            empty = [name for name in SUBSETS if counts[name]==0]
            choices = empty if len(order)-offset==len(empty) else SUBSETS
            selected = min(choices, key=lambda name: (2*size*(counts[name]-target[name])+size*size, SUBSETS.index(name)))
            counts[selected] += size
            for index in group['members']:
                records[index]['subset'] = selected
    else:
        if not result['genomic_checks']['chromosome_split_available']:
            fail('split_method', 'Chromosome splitting requires explicit valid coordinates for every record and one compatible assembly/reference identity.')
        mapping = {}
        chromosomes = {r['coordinates']['chrom'] for r in records}
        for subset in SUBSETS:
            field = subset+'_chromosomes'
            names = [name.strip() for name in values.get(field,'').split(',') if name.strip()]
            if not names:
                fail(field, 'Assign at least one chromosome to each subset.')
            for name in names:
                if name in mapping:
                    fail(field, f'Chromosome {name!r} is assigned more than once.')
                if name not in chromosomes:
                    fail(field, f'Chromosome {name!r} is not present in this dataset.')
                mapping[name] = subset
        if chromosomes != set(mapping):
            fail('train_chromosomes', 'Assign every dataset chromosome exactly once across the three subsets.')
        for row in records:
            row['subset'] = mapping[row['coordinates']['chrom']]
        config['chromosomes'] = {subset:[name for name, assigned in mapping.items() if assigned==subset] for subset in SUBSETS}
    counts = Counter(row['subset'] for row in records)
    if any(not counts[name] for name in SUBSETS):
        fail('split_method', 'All three subsets must be nonempty; no success exports were generated.')
    result.update(operation='generate', settings=config, split_counts={name:counts[name] for name in SUBSETS},
                  actual_percentages={name:100*counts[name]/len(records) for name in SUBSETS})
    result['cross_split'] = cross_split(result)
    leakage = sum(check['pair_count'] for check in result['cross_split'].values())
    result['exportable'] = not leakage
    if leakage:
        result['status'] = 'blocked'
        result['warnings'].append('Detected cross-split relationships. Chromosome assignments were retained, but dataset exports are blocked; change the assignments or data and try again.')
    else:
        result['warnings'].append('No cross-split relationships detected by the available checks. Unavailable checks and other biological sources of leakage remain unassessed.')
    if any(abs(result['actual_percentages'][name]-config['requested_percentages'][name])>1e-9 for name in SUBSETS):
        result['warnings'].append('Actual proportions differ from requested percentages. Related groups were not broken to force exact percentages; chromosome assignments were not changed.')
    return result


def report_tables(result):
    tables = [('Leakage summary', ['Statistic','Value'], [(key.replace('_',' ').title(),value) for key,value in result['summary'].items()])]
    if result.get('split_counts'):
        tables.append(('Split proportions',['Subset','Records','Requested %','Actual %'],
            [(s,result['split_counts'][s],result['settings']['requested_percentages'][s],result['actual_percentages'][s]) for s in SUBSETS]))
        tables.append(('Cross-split checks',['Check','Status','Detected pairs','Records unavailable'],
            [(name,check['status'],check['pair_count'],check.get('records_unavailable',0)) for name,check in result['cross_split'].items()]))
    tables.append(('Record assignments (first 200)',['ID','Connected group','Subset','Length','Label','Assembly','Chromosome','Start','End'],
        [(row['id'],row['group'],row.get('subset','Not assigned'),row['length'],row['label'],
          (row['coordinates'] or {}).get('assembly'),(row['coordinates'] or {}).get('chrom'),
          (row['coordinates'] or {}).get('start'),(row['coordinates'] or {}).get('end')) for row in result['records'][:200]]))
    return tables


def _csv(rows, safe=False):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\n')
    for row in rows:
        writer.writerow([csv_cell(value) for value in row] if safe else row)
    return stream.getvalue()


def export(result, artifact):
    """Return text, MIME type and a fixed filename; only saved owner-checked callers serve it."""
    if artifact in SUBSETS or artifact in {s+suffix for s in SUBSETS for suffix in ('-training','-bed')}:
        if not result.get('exportable') or result.get('operation')!='generate':
            raise ValueError('Dataset exports require three nonempty subsets with no detected cross-split leakage.')
        subset = artifact.split('-')[0]
        rows = [row for row in result['records'] if row['subset']==subset]
        if artifact.endswith('-bed'):
            if result['format']!='bed':
                raise ValueError('BED exports require original BED region input.')
            return ''.join('\t'.join(r['bed_fields'])+'\n' for r in rows), 'text/plain', f'grelu-{subset}-regions.bed'
        if artifact.endswith('-training'):
            if result['format']!='csv':
                raise ValueError('Training CSV requires existing numeric labels; none are invented.')
            return _csv([['sequence','label'], *[[r['sequence'],r['metadata']['label']] for r in rows]]), 'text/csv', f'grelu-{subset}-sequence-label.csv'
        if result['format']=='csv':
            columns = result['columns']
            data = [columns]+[[r['sequence'] if c=='sequence' else r['metadata'][c] for c in columns] for r in rows]
            return _csv(data), 'text/csv', f'grelu-{subset}-dataset.csv'
        fasta = ''.join(f">{r.get('fasta_header',r['id'])}\n{r['sequence']}\n" for r in rows)
        return fasta, 'text/plain', f'grelu-{subset}-dataset.fasta'
    if artifact=='assignments':
        headers = ['id','subset','group','length','label','assembly','reference_id','chrom','start','end','strand']
        data = [headers]
        for row in result['records']:
            fields = {**(row['coordinates'] or {}), **{key:row.get(key,'') for key in ('id','subset','group','length','label')}}
            data.append([fields.get(key,'') for key in headers])
        return _csv(data,True), 'text/csv', 'grelu-split-assignments.csv'
    if artifact=='leakage-json':
        # Keep a full, traceable report without repeating DNA in this report-only export.
        report = {key:value for key,value in result.items() if key not in ('records','saved_run_id')}
        report['records'] = [{key:value for key,value in row.items() if key!='sequence' and key!='fasta_header' and key!='metadata'} for row in result['records']]
        return json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2), 'application/json', 'grelu-leakage-report.json'
    if artifact=='leakage-csv':
        rows = [['check','value']]+[[key,value] for key,value in result['summary'].items()]
        rows.extend([['warning',note] for note in result['warnings']])
        rows.extend([['genomic_records_checked',result['genomic_checks']['records_checked']],['genomic_records_unavailable',result['genomic_checks']['records_unavailable']]])
        if result.get('cross_split'):
            rows.extend([[f'cross_split_{name}_pairs',check['pair_count']] for name,check in result['cross_split'].items()])
        return _csv(rows,True), 'text/csv', 'grelu-leakage-report.csv'
    raise ValueError('Choose a supported dataset export.')
