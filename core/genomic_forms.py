"""Shared form adapters for the existing indexed genomic extractor."""
from core.genomic_inputs import MAX_INPUT_BYTES


def reference_context():
    from flask import request
    from genomic_views import references
    try:
        choices = references()
    except ValueError:
        choices = {}
    return {'reference_choices': choices, 'reference_id': request.form.get(
        'reference_genome', 'hg38-chr11' if 'hg38-chr11' in choices else 'synthetic')}


def read_upload(upload):
    raw = upload.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError('Genomic input file exceeds 100,000 bytes.')
    return raw.decode('utf-8-sig')


def manual_region_text(form):
    """Serialize explicit coordinates as BED for the existing indexed extractor."""
    chrom, start, end = (form.get(key, '') for key in ('chrom', 'start', 'end'))
    strand = form.get('strand', '+')
    if not start.isascii() or not start.isdigit() or not end.isascii() or not end.isdigit():
        raise ValueError('Start and end must be nonnegative whole numbers, using zero-based, half-open coordinates.')
    if strand not in ('+', '-', '.'):
        raise ValueError('Choose +, - or unspecified strand.')
    if not chrom or any(character.isspace() for character in chrom):
        raise ValueError('Choose a valid chromosome / contig.')
    return f'{chrom}\t{start}\t{end}\tregion\t0\t{strand}'


def bed_text(reference_id, text, length=None, single=False):
    from genomic_views import normalize_genomic_input
    rows, provenance = normalize_genomic_input('bed', reference_id, text, length)
    if single and len(rows) != 1:
        raise ValueError('Provide exactly one BED interval spanning the selected model input length.')
    return ''.join(f">{row['id']}\n{row['sequence']}\n" for row in rows), provenance


def transfer_text(provenance):
    """Recreate coordinate input for destination forms; keep replay reference-derived."""
    rows = provenance['records']
    if provenance['input_type'] == 'BED':
        return '\n'.join('\t'.join(map(str, [r['chrom'], r['start'], r['end'], r.get('name') or r['id'], 0, r.get('strand', '+')])) for r in rows)
    header = '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n'
    return header + '\n'.join('\t'.join(map(str, [r['chrom'], r['pos'], r.get('variant_id', '.'), r['ref'], r['alt'], '.', '.', '.'])) for r in rows)


def uploaded_region_prefill():
    """Optional workspace BED link, validated against owner-scoped references."""
    from flask import request
    if request.method != 'GET' or not request.args.get('genome'):
        return None
    from genomic_views import references
    from flask import abort
    identifier = request.args['genome']
    if identifier not in references():
        abort(404, description='Uploaded genome is unavailable or not owned by this session/account.')
    text = request.args.get('region', '')
    from genomic_views import normalize_genomic_input
    try:
        normalize_genomic_input('bed', identifier, text, None)
    except ValueError as exc:
        abort(400, description=str(exc))
    return {'reference_id': identifier, 'text': text}
