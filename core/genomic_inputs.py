"""Bounded coordinate extraction from a local, uncompressed indexed FASTA.

BED uses zero-based, half-open intervals. VCF uses one-based positions. VCF
windows place the variant at zero-based index length // 2, including for even
lengths; chromosome-edge windows are rejected rather than shifted or padded.
"""
import re
from pathlib import Path

MAX_RECORDS = 10
MAX_WINDOW = 20_000
MAX_TOTAL_BASES = 200_000
MAX_INPUT_BYTES = 100_000
_CONTIG = re.compile(r'^[A-Za-z0-9_.-]+$')


class IndexedFasta:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.suffix.lower() in ('.gz', '.bgz', '.bgzf'):
            raise ValueError('Use an uncompressed FASTA with a matching .fai index.')
        index = Path(str(self.path) + '.fai')
        if not self.path.is_file() or not index.is_file():
            raise ValueError('Reference FASTA or its .fai index is missing.')
        self.contigs = {}
        size = self.path.stat().st_size
        with index.open(encoding='utf-8') as stream, self.path.open('rb') as fasta:
            for line in stream:
                fields = line.rstrip('\r\n').split('\t')
                if len(fields) < 5 or not fields[0] or fields[0] in self.contigs:
                    raise ValueError('Invalid or duplicate FASTA index entry.')
                try:
                    length, offset, line_bases, line_bytes = map(int, fields[1:5])
                except ValueError:
                    raise ValueError('Invalid FASTA index values.') from None
                if length <= 0 or offset < 0 or line_bases <= 0 or line_bytes < line_bases or line_bytes - line_bases not in (1, 2):
                    raise ValueError('Invalid FASTA index geometry.')
                last = offset + ((length - 1) // line_bases) * line_bytes + (length - 1) % line_bases
                if offset == 0 or last >= size:
                    raise ValueError('FASTA index points outside the reference file.')
                back = min(offset, 65536)
                fasta.seek(offset - back)
                header_bytes = fasta.read(back)
                if not header_bytes.endswith(b'\n'):
                    raise ValueError('FASTA index does not point immediately after a header.')
                header = header_bytes.rstrip(b'\r\n').split(b'\n')[-1]
                try:
                    indexed_name = header[1:].split(None, 1)[0].decode('ascii') if header.startswith(b'>') else ''
                except (UnicodeDecodeError, IndexError):
                    indexed_name = ''
                if indexed_name != fields[0]:
                    raise ValueError('FASTA index contig does not match the reference header.')
                if length > line_bases:
                    fasta.seek(offset + line_bases)
                    if fasta.read(line_bytes - line_bases) not in (b'\n', b'\r\n'):
                        raise ValueError('FASTA line widths do not match the index.')
                self.contigs[fields[0]] = (length, offset, line_bases, line_bytes)

    def extract(self, chrom, start, end):
        if chrom not in self.contigs:
            raise ValueError(f'Chromosome {chrom!r} is not present in the selected reference; names must match exactly.')
        length, offset, bases, width = self.contigs[chrom]
        if start < 0 or end <= start or end > length:
            raise ValueError(f'Interval {chrom}:{start}-{end} is outside the reference contig.')
        if end - start > MAX_WINDOW:
            raise ValueError('Requested sequence exceeds the maximum window length.')
        first = offset + (start // bases) * width + start % bases
        last = offset + ((end - 1) // bases) * width + (end - 1) % bases
        with self.path.open('rb') as stream:
            stream.seek(first)
            raw = stream.read(last - first + 1)
        cursor, remaining, position = 0, end - start, start
        chunks = []
        while remaining:
            take = min(remaining, bases - position % bases)
            chunks.append(raw[cursor:cursor + take])
            cursor += take
            remaining -= take
            position += take
            if remaining:
                separator = raw[cursor:cursor + width - bases]
                if separator not in (b'\n', b'\r\n'):
                    raise ValueError('FASTA line widths do not match the index.')
                cursor += width - bases
        try:
            sequence = b''.join(chunks).decode('ascii').upper()
        except UnicodeDecodeError:
            raise ValueError('Reference sequence contains non-ASCII bases or an invalid index.') from None
        if len(sequence) != end - start or any(base not in 'ACGTN' for base in sequence):
            raise ValueError('Reference sequence or FASTA index is invalid for the requested interval.')
        return sequence


def _lines(text):
    if not isinstance(text, str) or len(text.encode('utf-8')) > MAX_INPUT_BYTES:
        raise ValueError('Input must be text of at most 100,000 bytes.')
    return text.splitlines()


def _length(length, count, sequences_per_record=1):
    if isinstance(length, bool) or not isinstance(length, int) or not 1 <= length <= MAX_WINDOW:
        raise ValueError('Window length must be an integer between 1 and 20,000.')
    if count > MAX_RECORDS or count * sequences_per_record * length > MAX_TOTAL_BASES:
        raise ValueError('Input exceeds the record or extracted-base limit.')


def extract_bed(reference, text, length):
    rows = []
    for n, line in enumerate(_lines(text), 1):
        if not line.strip() or line.startswith(('#', 'track ', 'browser ')):
            continue
        fields = line.split()
        if len(fields) < 3 or not _CONTIG.fullmatch(fields[0]):
            raise ValueError(f'Invalid BED record at line {n}.')
        try:
            start, end = int(fields[1]), int(fields[2])
        except ValueError:
            raise ValueError(f'Invalid BED coordinates at line {n}.') from None
        interval_length = end - start if length is None else length
        _length(interval_length, len(rows) + 1)
        if start < 0 or end <= start or end - start != interval_length:
            raise ValueError(f'BED line {n} must specify a nonnegative, {interval_length}-base interval.')
        if sum(len(row['sequence']) for row in rows) + interval_length > MAX_TOTAL_BASES:
            raise ValueError('Input exceeds the record or extracted-base limit.')
        strand = fields[5] if len(fields) > 5 else '+'
        if strand not in ('+', '-', '.'):
            raise ValueError(f'Invalid BED strand at line {n}; use +, - or .')
        sequence = reference.extract(fields[0], start, end)
        if strand == '-':
            sequence = sequence.translate(str.maketrans('ACGTN', 'TGCAN'))[::-1]
        rows.append({'id': f'bed_{len(rows)+1}', 'name': fields[3] if len(fields) > 3 else '',
                     'chrom': fields[0], 'start': start, 'end': end, 'strand': strand, 'sequence': sequence})
    if not rows:
        raise ValueError('Provide at least one BED interval.')
    return rows


def extract_vcf(reference, text, length):
    rows, header = [], False
    for n, line in enumerate(_lines(text), 1):
        if not line.strip() or line.startswith('##'):
            continue
        if line.startswith('#CHROM\t'):
            if header or line.split('\t')[:8] != ['#CHROM', 'POS', 'ID', 'REF', 'ALT', 'QUAL', 'FILTER', 'INFO']:
                raise ValueError('Invalid VCF column header.')
            header = True
            continue
        if line.startswith('#') or not header:
            raise ValueError(f'VCF line {n} requires a valid #CHROM header.')
        fields = line.split('\t')
        if len(fields) < 8 or not _CONTIG.fullmatch(fields[0]):
            raise ValueError(f'Invalid VCF record at line {n}.')
        try:
            pos = int(fields[1])
        except ValueError:
            raise ValueError(f'Invalid VCF position at line {n}.') from None
        ref, alts = fields[3].upper(), fields[4].upper().split(',')
        if len(ref) != 1 or ref not in 'ACGT' or any(
                len(alt) != 1 or alt not in 'ACGT' or ref == alt for alt in alts):
            raise ValueError(f'VCF line {n} requires A/C/G/T SNVs; indels, symbolic, missing and REF-equal alleles are unsupported.')
        if len(set(alts)) != len(alts):
            raise ValueError(f'VCF line {n} contains duplicate ALT alleles.')
        _length(length, len(rows) + len(alts), 2)
        if pos < 1:
            raise ValueError(f'VCF position at line {n} must be at least 1.')
        start = pos - 1 - length // 2
        end = start + length
        sequence = reference.extract(fields[0], start, end)
        local = length // 2
        if sequence[local] != ref:
            raise ValueError(f'VCF REF does not match the selected reference at {fields[0]}:{pos}.')
        for allele_index, alt in enumerate(alts, 1):
            alternate = sequence[:local] + alt + sequence[local + 1:]
            rows.append({'id': f'vcf_{len(rows)+1}', 'variant_id': fields[2], 'chrom': fields[0],
                         'source_line': n, 'allele_index': allele_index,
                         'pos': pos, 'start': start, 'end': end, 'local_position': local + 1,
                         'ref': ref, 'alt': alt, 'reference': sequence, 'alternate': alternate})
    # Keep existing unique short IDs, while disambiguating repeated IDs and ALT expansions.
    from collections import Counter
    ids = Counter(row['variant_id'] for row in rows)
    reserved = {row['variant_id'] for row in rows if ids[row['variant_id']] == 1
                and row['variant_id'] != '.' and 1 <= len(row['variant_id']) <= 100}
    used = set(reserved)
    for row in rows:
        identifier = row['variant_id']
        if identifier not in reserved:
            identifier = row['id']
            while identifier in used:
                identifier = '_' + identifier
            used.add(identifier)
        row['analysis_id'] = identifier
    if not header or not rows:
        raise ValueError('Provide a VCF header and at least one variant.')
    return rows
