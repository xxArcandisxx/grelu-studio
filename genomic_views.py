"""Model-free genomic input preview using explicitly configured local references."""
import json
import os
import secrets
from pathlib import Path
from flask import Blueprint, current_app, jsonify, request, session

from core.genomic_inputs import IndexedFasta, MAX_INPUT_BYTES, extract_bed, extract_vcf

genomic = Blueprint('genomic', __name__)
SYNTHETIC = Path(__file__).resolve().parent / 'inputs/references/synthetic/genomic_synthetic.txt'
LOCAL_CHR11 = Path(__file__).resolve().parent / 'inputs/references/hg38/chr11.fa'


def transfer_path():
    path = Path(current_app.instance_path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path / 'genomic-transfers.sqlite3'


def transfer_owner():
    if 'genomic_owner' not in session:
        session['genomic_owner'] = secrets.token_hex(32)
    return session['genomic_owner']


def read_transfer(identifier, destination):
    from genomic_transfer_store import get_transfer
    if not identifier or 'genomic_owner' not in session:
        return None
    item = get_transfer(transfer_path(), session['genomic_owner'], identifier)
    return item if item and item.get('destination') == destination else None


def matching_provenance(identifier, destination, fields):
    item = read_transfer(identifier, destination)
    def canonical(value):
        return value.replace('\r\n', '\n').replace('\r', '\n') if isinstance(value, str) else value
    if item and all(canonical(fields.get(key)) == canonical(value) for key, value in item['fields'].items()):
        return {'source': 'Genomic Input', **item['provenance']}
    return None


def references():
    configured = current_app.config.get('GENOMIC_REFERENCES')
    if configured is None:
        try:
            configured = json.loads(os.environ.get('GRELU_GENOMIC_REFERENCES', '{}'))
        except ValueError:
            raise ValueError('Reference configuration is invalid; check GRELU_GENOMIC_REFERENCES.') from None
    if not isinstance(configured, dict) or any(not isinstance(value, dict) for value in configured.values()):
        raise ValueError('Reference configuration must map reference IDs to metadata objects.')
    local = {}
    if LOCAL_CHR11.is_file() and Path(str(LOCAL_CHR11) + '.fai').is_file():
        local['hg38-chr11'] = {'name': 'Human hg38 — chr11 only (assembly unverified)',
                               'assembly': 'hg38', 'source': 'Local chr11 FASTA; assembly not independently verified',
                               'path': str(LOCAL_CHR11)}
    uploaded = {}
    from flask import has_request_context
    from genome_store import list_genomes, root, ID
    if has_request_context() and (root()/'genomes.sqlite3').exists():
        from experiment_store import current_owner
        for item in list_genomes(current_owner()):
            if item['status'] == 'ready':
                uploaded[item['id']] = {'name': item['name'], 'assembly': item['assembly'],
                    'source': 'User-uploaded reference genome', 'sha256': item['sha256'],
                    'upload_sha256': item['upload_sha256'], 'uploaded': True, 'normalization': item['normalization'],
                    'path': str(root()/item['id']/'reference.fa')}
    return {'synthetic': {'name': 'Synthetic reference — demonstration only',
                          'assembly': 'synthetic', 'source': 'Bundled demonstration fixture',
                          'path': str(SYNTHETIC)}, **local, **{key: value for key, value in configured.items() if key != 'synthetic' and not ID.fullmatch(key)}, **uploaded}


def normalize_genomic_input(mode, reference_id, text, length):
    """Extract records and provenance from a trusted server-side reference."""
    if mode not in ('bed', 'vcf'):
        raise ValueError('Choose BED or VCF input.')
    reference = references().get(reference_id)
    if not reference or not reference.get('assembly') or not reference.get('path'):
        raise ValueError('Uploaded genome is unavailable or deleted.' if reference_id.startswith('custom-') else 'Choose a configured reference genome with an assembly.')
    try:
        if reference.get('uploaded'):
            from genome_store import lease
            from experiment_store import current_owner
            with lease(reference_id, current_owner()) as path:
                rows = (extract_bed if mode == 'bed' else extract_vcf)(IndexedFasta(path), text, length)
        else:
            rows = (extract_bed if mode == 'bed' else extract_vcf)(IndexedFasta(reference['path']), text, length)
    except (OSError, KeyError):
        raise ValueError('The configured reference FASTA or index could not be read.') from None
    identity = {'id': reference_id, **{key: reference.get(key) for key in ('name', 'assembly', 'source', 'sha256')}}
    if reference.get('uploaded'):
        identity.update({key: reference.get(key) for key in ('uploaded', 'upload_sha256', 'normalization')})
    provenance = {'input_type': mode.upper(), 'reference': identity,
                  'coordinate_policy': 'BED zero-based half-open' if mode == 'bed' else 'VCF POS 1-based; local position 1-based',
                  'records': [{key: row[key] for key in ('id', 'name', 'variant_id', 'analysis_id', 'source_line', 'allele_index', 'chrom', 'pos', 'start', 'end', 'strand', 'local_position', 'ref', 'alt') if key in row} | ({'sequence_length': len(row.get('sequence', row.get('reference', '')))} if reference.get('uploaded') else {}) for row in rows]}
    return rows, provenance


@genomic.get('/genome-workspace')
@genomic.get('/genomic-input')
def page():
    from genome_workspace import render_workspace
    return render_workspace(section='extract' if request.path == '/genomic-input' else 'genomes')


@genomic.get('/genome-workspace/references/<identifier>/contigs')
def reference_contigs(identifier):
    from flask import abort
    reference = references().get(identifier)
    if not reference:
        abort(404, description='Reference is unavailable or not owned by this session/account.')
    if reference.get('uploaded'):
        from genome_views import contigs
        return contigs(identifier)
    try:
        index = IndexedFasta(reference['path'])
        return jsonify(id=identifier, name=reference['name'],
                       contigs=[{'name': name, 'length': row[0]} for name, row in index.contigs.items()])
    except (OSError, ValueError, KeyError):
        return jsonify(error='Reference FASTA or its index is unavailable.'), 400


@genomic.post('/genomic-input/preview')
def preview():
    from lab_views import check_csrf
    check_csrf()
    try:
        mode = request.form.get('input_mode', '')
        if mode not in ('manual', 'bed', 'vcf'):
            raise ValueError('Choose manual coordinates, BED or VCF input.')
        reference_id = request.form.get('reference', '')
        reference = references().get(reference_id)
        if reference is None:
            raise ValueError('Choose a configured reference genome.')
        raw_length = request.form.get('length', '')
        if raw_length and (not raw_length.isascii() or not raw_length.isdigit()):
            raise ValueError('Target length must be a positive integer.')
        if mode == 'vcf' and not raw_length:
            raise ValueError('VCF requires an explicit window length.')
        upload = request.files.get('file')
        if upload and upload.filename:
            raw = upload.read(MAX_INPUT_BYTES + 1)
            if len(raw) > MAX_INPUT_BYTES:
                raise ValueError('Input file exceeds 100,000 bytes.')
            text = raw.decode('utf-8-sig')
        else:
            text = request.form.get('text', '')
        if mode == 'manual':
            from core.genomic_forms import manual_region_text
            text = manual_region_text(request.form)
            mode = 'bed'
        rows, provenance = normalize_genomic_input(mode, reference_id, text, int(raw_length) if raw_length else None)
        analysis_links = {}
        if mode == 'bed':
            from urllib.parse import urlencode
            from core.genomic_forms import transfer_text
            from genome_views import DESTINATIONS
            analysis_links = {path: {'label': label, 'url': '/' + path + '?' + urlencode({
                'genome': reference_id, 'region': transfer_text(provenance)})}
                for path, label in DESTINATIONS.items() if path != 'qc' and
                (len(rows) == 1 or path not in ('design', 'attribution', 'mutagenesis'))}
        return jsonify(mode=mode, analysis_links=analysis_links, genomic_provenance=provenance, reference={'id': reference_id, 'name': reference.get('name', reference_id),
                        'assembly': reference.get('assembly', ''), 'source': reference.get('source', ''),
                        'sha256': reference.get('sha256'), 'uploaded': reference.get('uploaded', False),
                        'upload_sha256': reference.get('upload_sha256'), 'normalization': reference.get('normalization')}, records=rows,
                       coordinate_policy='BED zero-based half-open' if mode == 'bed' else
                       'VCF POS 1-based; variant at zero-based window offset floor(length/2); no edge padding')
    except (ValueError, UnicodeDecodeError, OSError, KeyError) as error:
        # Never return OS errors or configured paths to the client.
        message = str(error) if isinstance(error, ValueError) and not isinstance(error, UnicodeDecodeError) else 'The reference or input file could not be read. Check the configured FASTA and .fai index.'
        return jsonify(error=message), 400


@genomic.post('/genomic-input/transfer')
def transfer():
    from core.genomic_transfer import prepare_transfer
    from genomic_transfer_store import save_transfer
    # Re-extract from the trusted reference; never accept client-supplied provenance.
    response = current_app.make_response(preview())
    if response.status_code != 200:
        return response
    try:
        raw_index = request.form.get('variant_index', '0')
        if not raw_index.isascii() or not raw_index.isdigit():
            raise ValueError('Choose a variant from the preview.')
        item = prepare_transfer(response.get_json(), request.form.get('destination', ''), int(raw_index))
        token = save_transfer(transfer_path(), transfer_owner(), item)
        result = jsonify(url=f"/{item['destination']}?transfer={token}")
        result.headers['Cache-Control'] = 'no-store'
        return result
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
