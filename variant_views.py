"""Compare user-supplied, aligned regulatory sequence windows."""
import math
from numbers import Real
MODES = {
    "allele-specific": (
        "Allele-Specific Regulation",
        "Provide exactly two aligned FASTA records from the same locus. The first is the baseline haplotype.",
    ),
    "prioritize": (
        "Variant Prioritization",
        "Provide a reference as the first FASTA record, followed by up to 11 supplied single-substitution variants at that locus.",
    ),
    "multi-allelic": (
        "Multi-Allelic & Combinatorial",
        "Provide a reference as the first FASTA record, followed by up to 11 supplied alternate sequences for the same locus.",
    ),
}


def validate_pairs(mode, records):
    if len(records) < 2 or (mode == "allele-specific" and len(records) != 2):
        raise ValueError("Provide exactly two FASTA records." if mode == "allele-specific"
                         else "Provide a reference and at least one alternate FASTA record.")
    reference = records[0]["sequence"]
    counts = {}
    for index, row in enumerate(records[1:], 2):
        differences = 0
        for ref, alt in zip(reference, row["sequence"], strict=True):
            if ref != alt:
                if "N" in (ref, alt):
                    raise ValueError(f"Record {index} contains a difference involving an unknown base (N).")
                differences += 1
        if not differences:
            raise ValueError(f"Record {index} is identical to the first sequence.")
        if mode == "prioritize" and differences != 1:
            raise ValueError(f"Record {index} must differ from the reference at exactly one position.")
        counts[row["id"]] = differences
    return counts


def comparisons(mode, predictions, counts):
    baseline = predictions[0]
    output = []
    for track, reference_score in baseline["scores"].items():
        entries = []
        for alternate in predictions[1:]:
            score = alternate["scores"][track]
            reverse_delta = (alternate["reverse_complement_scores"][track]
                             - baseline["reverse_complement_scores"][track])
            entries.append({
                "track": track, "reference": baseline["id"], "alternate": alternate["id"],
                "differences": counts[alternate["id"]], "reference_score": reference_score,
                "alternate_score": score, "delta": score - reference_score,
                "reverse_complement_delta": reverse_delta,
            })
        if mode == "prioritize":
            entries.sort(key=lambda entry: -abs(entry["delta"]))
            for i, entry in enumerate(entries, 1):
                entry["rank_within_track"] = i
        output.extend(entries)
    return output


def build_two_mutations(reference, mutation_a, mutation_b):
    """Construct independent substitutions against the same original sequence."""
    if not reference or any(base not in 'ACGTN' for base in reference):
        raise ValueError('Reference must contain only A, C, G, T or N.')
    validated = []
    for label, mutation in (('A', mutation_a), ('B', mutation_b)):
        position = mutation.get('position', '')
        if not isinstance(position, str) or not position.isascii() or not position.isdigit():
            raise ValueError(f'Mutation {label}: position must be a 1-based integer.')
        position = int(position)
        if not 1 <= position <= len(reference):
            raise ValueError(f'Mutation {label}: position is outside the reference sequence.')
        ref = mutation.get('ref', '').strip().upper()
        alt = mutation.get('alt', '').strip().upper()
        if len(ref) != 1 or len(alt) != 1 or ref not in 'ACGT' or alt not in 'ACGT':
            raise ValueError(f'Mutation {label}: use single A, C, G or T bases; indels are not supported.')
        if reference[position - 1] != ref:
            raise ValueError(f'Mutation {label}: reference base does not match position {position}.')
        if ref == alt:
            raise ValueError(f'Mutation {label}: alternate base must differ from the reference.')
        validated.append((position - 1, alt))
    if validated[0][0] == validated[1][0]:
        raise ValueError('Mutations A and B must target different positions.')
    def apply(changes):
        sequence = list(reference)
        for position, alt in changes:
            sequence[position] = alt
        return ''.join(sequence)
    return [{'id': name, 'sequence': sequence} for name, sequence in (
        ('reference', reference), ('mutation_A', apply(validated[:1])),
        ('mutation_B', apply(validated[1:])), ('mutation_AB', apply(validated)))]


def interaction_scores(predictions):
    """Calculate effects on each prediction track without rounding."""
    if not isinstance(predictions, (list, tuple)) or len(predictions) != 4:
        raise ValueError('Exactly four predictions are required.')
    if any(not isinstance(prediction, dict) or not isinstance(prediction.get('scores'), dict)
           or not prediction['scores'] for prediction in predictions):
        raise ValueError('Each prediction must include output-track scores.')
    score_sets = [prediction['scores'] for prediction in predictions]
    if any(set(scores) != set(score_sets[0]) for scores in score_sets[1:]):
        raise ValueError('Prediction tracks do not match.')
    if any(isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value)
           for scores in score_sets for value in scores.values()):
        raise ValueError('Prediction scores must be finite numbers.')
    output = []
    for track in score_sets[0]:
        ref, a, b, ab = (scores[track] for scores in score_sets)
        delta_a, delta_b, delta_ab = a - ref, b - ref, ab - ref
        expected = delta_a + delta_b
        output.append({'track': track, 'reference_score': ref, 'a_score': a,
                       'b_score': b, 'ab_score': ab, 'delta_a': delta_a,
                       'delta_b': delta_b, 'delta_ab': delta_ab,
                       'expected_ab': expected, 'interaction_ab': delta_ab - expected})
    return output
