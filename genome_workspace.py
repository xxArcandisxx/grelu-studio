"""Shared presentation context; storage and extraction remain in existing services."""
from flask import abort, render_template, request
from experiment_store import current_owner
import genome_store as store


def render_workspace(*, section='genomes', genome=None, error=None, records=None,
                     provenance=None, links=None, bed='', genome_name=''):
    from genomic_views import references
    from genome_views import genome_example_info, DESTINATIONS
    from core.genomic_inputs import IndexedFasta
    library = store.list_genomes(current_owner())
    try:
        registry = references()
    except ValueError as exc:
        registry = {}
        error = error or str(exc)
    selected = genome['id'] if genome else request.args.get('genome', '')
    if selected and selected not in registry and not genome:
        abort(404, description='Reference is unavailable or not owned by this account/session.')
    selected = selected or ('hg38-chr11' if 'hg38-chr11' in registry else 'synthetic')
    choices = {}
    installed = []
    for key, ref in registry.items():
        public = {field: ref.get(field) for field in ('name', 'assembly', 'source', 'sha256', 'upload_sha256', 'uploaded', 'normalization')}
        choices[key] = public
        if ref.get('uploaded'):
            continue
        item = dict(public, id=key, status='ready')
        try:
            index = IndexedFasta(ref['path'])
            item['contigs'] = [{'name': name, 'length': geometry[0]} for name, geometry in index.contigs.items()]
            item['total_bases'] = sum(row['length'] for row in item['contigs'])
        except (OSError, ValueError, KeyError):
            item.update(status='unavailable', contigs=[], total_bases=0)
        installed.append(item)
    if not genome:
        genome = next((row for row in library if row['id'] == selected), None)
    return render_template('genome_workspace.html', title='Genome Workspace', mode='genome-workspace',
        references=choices, reference_id=selected, installed=installed, genomes=library, genome=genome,
        example_info=genome_example_info(library), limits=store.settings(), error=error,
        genome_name=genome_name, records=records, provenance=provenance, links=links or {},
        destinations=DESTINATIONS, bed=bed, workspace_section='preview' if records else section)
