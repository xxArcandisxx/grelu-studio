"""VCF-only adapters; independent candidates never share a prediction baseline."""
from variant_views import comparisons


def comparison_records(mode, rows):
    if mode == 'allele-specific' and len(rows) != 1:
        raise ValueError('Provide exactly one VCF allele for this pair comparison; use Batch Variant Analysis for multiple alleles.')
    if mode == 'multi-allelic':
        locus = {(row['chrom'], row['pos'], row['ref']) for row in rows}
        if len(locus) != 1:
            raise ValueError('Multi-allelic VCF comparison requires alternatives at one genomic position. Use prioritization for independent positions or the explicit Combination Builder for simultaneous mutations.')
    used = {row['analysis_id'] for row in rows}
    def baseline_id(name):
        while name in used:
            name = '_' + name
        used.add(name)
        return name
    if mode == 'prioritize':
        return [record for row in rows for record in (
            {'id': baseline_id(row['id'] + '_reference'), 'sequence': row['reference']},
            {'id': row['analysis_id'], 'sequence': row['alternate']})]
    return [{'id': baseline_id('reference'), 'sequence': rows[0]['reference']}] + [
        {'id': row['analysis_id'], 'sequence': row['alternate']} for row in rows]


def independent_comparisons(rows, predictions, records):
    if [p['id'] for p in predictions] != [r['id'] for r in records]:
        raise ValueError('Prediction order does not match the VCF candidates.')
    effects = []
    for index, row in enumerate(rows):
        pair = predictions[2 * index:2 * index + 2]
        entries = comparisons('allele-specific', pair, {row['analysis_id']: 1})
        for entry in entries:
            entry.update({key: row[key] for key in ('id', 'variant_id', 'chrom', 'pos', 'ref', 'alt')})
        effects.extend(entries)
    output = []
    for track in dict.fromkeys(entry['track'] for entry in effects):
        ranked = sorted((e for e in effects if e['track'] == track), key=lambda e: -abs(e['delta']))
        for rank, entry in enumerate(ranked, 1):
            entry['rank_within_track'] = rank
        output.extend(ranked)
    return output
