"""Prepare bounded destination inputs from server-generated genomic previews."""
import csv
import io


def prepare_transfer(preview, destination, selected_index=0):
    """Return form values and provenance; callers must authenticate and store them safely."""
    if destination not in ('qc', 'variants', 'batch-variants'):
        raise ValueError('Choose a supported destination.')
    mode, records = preview.get('mode'), preview.get('records')
    if not isinstance(records, list) or not 1 <= len(records) <= 10:
        raise ValueError('Preview must contain between 1 and 10 records.')
    if destination == 'qc' and mode != 'bed':
        raise ValueError('Sequence QC transfer requires a BED preview.')
    if destination != 'qc' and mode != 'vcf':
        raise ValueError('Variant workflow transfers require a VCF preview.')
    reference = preview.get('reference')
    if not isinstance(reference, dict) or not reference.get('id') or not reference.get('assembly'):
        raise ValueError('Preview reference identity and assembly are required.')
    if destination == 'qc':
        selected = records
        fields = {'fasta': ''.join(f">{row['id']}\n{row['sequence']}\n" for row in selected)}
    elif destination == 'variants':
        if isinstance(selected_index, bool) or not isinstance(selected_index, int) or not 0 <= selected_index < len(records):
            raise ValueError('Choose a variant from the preview.')
        selected = [records[selected_index]]
        fields = {'reference': selected[0]['reference'], 'alternate': selected[0]['alternate']}
    else:
        selected = records
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(['variant_id', 'sequence', 'pos', 'ref', 'alt'])
        for row in selected:
            writer.writerow([row.get('analysis_id', row['id']), row['reference'], row['local_position'], row['ref'], row['alt']])
        fields = {'text': stream.getvalue()}
    provenance = {'input_type': mode.upper(), 'reference': {key: reference.get(key) for key in ('id', 'name', 'assembly', 'source', 'sha256')},
                  'coordinate_policy': preview.get('coordinate_policy'),
                  'records': [{key: row[key] for key in ('id', 'name', 'variant_id', 'analysis_id', 'source_line', 'allele_index', 'chrom', 'pos', 'start', 'end', 'strand', 'local_position', 'ref', 'alt') if key in row}
                              for row in selected]}
    return {'destination': destination, 'fields': fields, 'provenance': provenance}
