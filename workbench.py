"""Additional browser views backed by the Studio engine."""
import random
from tempfile import TemporaryDirectory

from flask import Blueprint, abort, jsonify, make_response, render_template, request

from studio_services import length_error
from core.model_lengths import required_length
from variant_views import MODES, comparisons, validate_pairs, build_two_mutations, interaction_scores

workbench = Blueprint("workbench", __name__)
TITLES = {"qc": "Sequence QC", "models": "Model Inspector"}
TITLES.update({key: details[0] for key, details in MODES.items()})


def parse_batch(text, parse_sequence):
    from core.dna_inputs import parse_records
    return parse_records(text)


def quality_report(records, length):
    report = []
    for record in records:
        seq = record["sequence"]
        unknown = seq.count("N")
        known = len(seq) - unknown
        gc = (seq.count("G") + seq.count("C")) / known if known else None
        report.append({"id": record["id"], "length": len(seq), "unknown": unknown, "gc_content": gc,
                       "matches_model_length": len(seq) == length})
    return report


@workbench.route('/multi-allelic/preview', methods=['POST'])
def preview_combinations():
    from lab_views import check_csrf
    from core.dna_inputs import parse_single
    check_csrf()
    try:
        reference = parse_single(request.form.get('fasta', ''), 'reference')
        mutations = [{key: request.form.get(f'{letter}_{key}', '') for key in ('position', 'ref', 'alt')}
                     for letter in ('a', 'b')]
        return jsonify(records=build_two_mutations(reference, *mutations))
    except ValueError as error:
        return jsonify(error=str(error)), 400


@workbench.route("/<mode>", methods=["GET", "POST"])
def analyze(mode):
    from studio_web import MODELS, PROVENANCE, inference_lock, model_choices, parse_sequence, resolve_model

    if mode not in TITLES:
        abort(404)
    choices = model_choices()
    selected = request.form.get("model", "demo")
    model = resolve_model(selected)
    fasta = request.form.get("fasta", "")
    from core.genomic_forms import reference_context
    genomic_context = reference_context() if mode in ('qc', 'prioritize', 'allele-specific', 'multi-allelic') else {}
    input_type = request.form.get('input_type', 'sequence')
    if mode == 'qc':
        from core.genomic_forms import uploaded_region_prefill
        prefill = uploaded_region_prefill() if request.method == 'GET' else None
        if prefill:
            fasta = prefill['text']; input_type = 'bed'; genomic_context['reference_id'] = prefill['reference_id']
    transfer_id = request.args.get('transfer', '') if request.method == 'GET' and mode == 'qc' else ''
    if transfer_id:
        from genomic_views import read_transfer
        from core.genomic_forms import transfer_text
        transfer = read_transfer(transfer_id, 'qc')
        if not transfer:
            abort(404, description='Transfer is unavailable or expired.')
        fasta = transfer_text(transfer['provenance'])
        input_type = 'bed'
        genomic_context['reference_id'] = transfer['provenance']['reference']['id']

    genomic_provenance, genomic_rows, vcf_records = None, None, None
    shuffle = "shuffle" in request.form
    analysis_mode = request.form.get('analysis_mode', 'manual') if mode == 'multi-allelic' else 'manual'
    mutations = {key: request.form.get(key, '') for key in ('a_position', 'a_ref', 'a_alt', 'b_position', 'b_ref', 'b_alt')}
    preview = None
    columns, rows, result, error, status = [], [], None, None, 200
    if request.method == "POST":
        try:
            if analysis_mode not in ('manual', 'builder'):
                raise ValueError('Choose a valid analysis mode.')
            if model is None:
                raise ValueError("Choose an available model.")
            spec = MODELS[model]
            length = required_length(spec)
            if mode != "models":
                upload = request.files.get("file")
                if upload and upload.filename:
                    if input_type in ('bed', 'vcf'):
                        from core.genomic_forms import read_upload
                        fasta = read_upload(upload)
                    else:
                        fasta = upload.read().decode("utf-8-sig")
                if "example" in request.form:
                    rng = random.Random(13)
                    if mode in MODES:
                        reference = "".join(rng.choices("ACGT", k=length))
                        sequences = [reference]
                        for offset in range(1 if mode == "allele-specific" else 3):
                            position = (length // 2 + offset) % length
                            alternate = "A" if reference[position] != "A" else "C"
                            sequences.append(reference[:position] + alternate + reference[position + 1:])
                        fasta = "\n".join(f">example_{i}\n{sequence}" for i, sequence in enumerate(sequences, 1))
                    else:
                        fasta = "\n".join(f">example_{i}\n" + "".join(rng.choices("ACGT", k=length))
                                          for i in range(1, 4))
                if 'example' in request.form:
                    input_type = 'sequence'
                allowed = ('sequence', 'bed') if mode == 'qc' else ('sequence', 'vcf') if mode in MODES else ('sequence',)
                if input_type not in allowed:
                    raise ValueError('Choose a supported input format.')
                normalized = fasta
                if input_type == 'bed':
                    from core.genomic_forms import bed_text
                    normalized, genomic_provenance = bed_text(genomic_context['reference_id'], fasta)
                elif input_type == 'vcf':
                    if analysis_mode == 'builder':
                        raise ValueError('Combination Builder requires explicit mutations against one DNA/FASTA reference; VCF does not imply a combination.')
                    from genomic_views import normalize_genomic_input
                    from core.genomic_variants import comparison_records
                    genomic_rows, genomic_provenance = normalize_genomic_input('vcf', genomic_context['reference_id'], fasta, length)
                    vcf_records = comparison_records(mode, genomic_rows)
                if analysis_mode == 'builder':
                    from core.dna_inputs import parse_single
                    reference = parse_single(fasta, 'reference')
                    records = build_two_mutations(reference,
                        {'position': mutations['a_position'], 'ref': mutations['a_ref'], 'alt': mutations['a_alt']},
                        {'position': mutations['b_position'], 'ref': mutations['b_ref'], 'alt': mutations['b_alt']})
                else:
                    records = vcf_records if vcf_records is not None else parse_batch(normalized, parse_sequence)
                checks = quality_report(records, length)
            provenance = PROVENANCE[model]
            if analysis_mode == 'builder' and request.form.get('action') == 'preview':
                if any(not item['matches_model_length'] for item in checks):
                    raise ValueError(length_error(length, records))
                preview = records
            elif mode == "qc":
                result = {"model": provenance, "records": checks}
                columns = ["Record", "Length", "GC", "Unknown bases", "Window"]
                rows = [[item["id"], item["length"], "—" if item["gc_content"] is None
                         else f"{item['gc_content']:.1%}", item["unknown"],
                         "Exact match" if item["matches_model_length"] else f"Expected {length:,} bp"]
                        for item in checks]
            else:
                from engine import execute_platform_workflow

                params = {"model": spec, "device": "cpu"}
                with inference_lock, TemporaryDirectory(prefix="grelu-studio-") as path:
                    if mode == "predict" or mode in MODES:
                        if any(not item["matches_model_length"] for item in checks):
                            raise ValueError(length_error(length, records))
                        if mode in MODES:
                            counts = {} if input_type == 'vcf' and mode == 'prioritize' else validate_pairs(mode, records)
                            params["batch_size"] = 1
                        params.update(sequences=records, output_dir=path,
                                      n_shuffles=5 if mode == "predict" and shuffle else 0,
                                      center_bins=0, track_bins=100, seed=0)
                    outcome = execute_platform_workflow("info" if mode == "models" else "predict", params)
                if not outcome["ok"]:
                    raise RuntimeError("The engine could not load the model or finish the analysis.")
                result = outcome
                result["provenance"] = provenance
                if mode == "models":
                    card = result["results"]["model"]
                    columns = ["Property", "Value"]
                    rows = [["Backend", card["backend"]], ["Device", card["device"]],
                            ["Input length", card["seq_len"]], ["Output tracks", card["n_tasks"]],
                            ["Tracks", ", ".join(card["tasks"])],
                            ["Training assembly", card.get("train_genome", "Unavailable")]]
                else:
                    result["results"].pop("csv", None)
                    result["model"].pop("path", None)
                    result["inputs"] = records
                    result["settings"] = {"n_shuffles": params["n_shuffles"], "track_bins": 100, "seed": 0}
                    if analysis_mode == 'builder':
                        predictions = result['results'].get('predictions')
                        interaction_effects = interaction_scores(predictions)
                        if [p.get('id') for p in predictions] != [r['id'] for r in records]:
                            raise ValueError('Prediction sequence order does not match the generated combinations.')
                        interaction_scores([{'scores': p.get('reverse_complement_scores')} for p in predictions])
                        if any(set(p['scores']) != set(p['reverse_complement_scores']) for p in predictions):
                            raise ValueError('Forward and reverse-complement prediction tracks do not match.')
                    columns = ["Record", "Track", "Score", "Reverse-complement score", "GC content"]
                    if mode == "predict" and shuffle:
                        columns += ["Shuffle mean", "Score − shuffle mean"]
                    for record in result["results"]["predictions"]:
                        for track, score in record["scores"].items():
                            row = [record["id"], track, f"{score:.6g}",
                                   f"{record['reverse_complement_scores'][track]:.6g}",
                                   f"{record['gc_content']:.1%}" if "gc_content" in record else "—"]
                            if mode == "predict" and shuffle:
                                row += [f"{record[key][track]:.6g}" for key in ("shuffled_baseline", "delta_vs_baseline")]
                            rows.append(row)
                    if mode in MODES:
                        if input_type == 'vcf' and mode == 'prioritize':
                            from core.genomic_variants import independent_comparisons
                            effects = independent_comparisons(genomic_rows, result['results']['predictions'], records)
                        else:
                            effects = comparisons(mode, result["results"]["predictions"], counts)
                        result["results"]["comparisons"] = effects
                        result["analysis"] = mode
                        columns = ["Track", "Baseline", "Alternate", "Differences", "Baseline score",
                                   "Alternate score", "Delta", "Reverse-complement delta"]
                        rows = [[item["track"], item["reference"], item["alternate"], item["differences"],
                                 f"{item['reference_score']:.6g}", f"{item['alternate_score']:.6g}",
                                 f"{item['delta']:+.6g}", f"{item['reverse_complement_delta']:+.6g}"]
                                for item in effects]
                        if mode == "prioritize":
                            columns.insert(0, "Rank")
                            for row, item in zip(rows, effects, strict=True):
                                row.insert(0, item["rank_within_track"])
                        if analysis_mode == 'builder':
                            effects = interaction_effects
                            result['results']['interactions'] = effects
                            result['analysis_mode'] = 'builder'
                            result['mutations'] = mutations
                            result['interpretation'] = ('Interaction is the combined effect minus the additive expectation on the model output scale; it is not evidence of biological epistasis or statistical significance.')
                            columns = ['Track', 'Reference', 'A', 'B', 'A+B', 'Delta A', 'Delta B', 'Combined delta', 'Expected additive', 'Interaction']
                            keys = ['track', 'reference_score', 'a_score', 'b_score', 'ab_score', 'delta_a', 'delta_b', 'delta_ab', 'expected_ab', 'interaction_ab']
                            rows = [[item[key] if key == 'track' else f'{item[key]:.6g}' for key in keys] for item in effects]
        except (ValueError, UnicodeError) as exc:
            result, error, status = None, str(exc), 400
        except RuntimeError as exc:
            result, error, status = None, str(exc), 500
    if result is not None:
        genomic_form = {}
        if genomic_provenance:
            result['genomic_provenance'] = genomic_provenance
            genomic_form = {'input_type': input_type, 'reference_genome': genomic_context['reference_id']}
            if mode == 'qc':
                result['inputs'] = records
        result["selected_model"] = selected
        result["actual_model"] = choices["local"][model]
        from experiment_store import save_experiment
        result["saved_run_id"] = save_experiment(TITLES[mode], mode, result, request.path,
            {"model": selected, "fasta": fasta, "shuffle": shuffle, **genomic_form, **({'analysis_mode': analysis_mode, **mutations} if mode == 'multi-allelic' else {})},
            {"tables": [{"title": "Analysis results", "headings": columns, "rows": rows}]})
    response = make_response(render_template("analysis.html", mode=mode, title=TITLES[mode],
                            choices=choices, selected=selected, fasta=fasta, shuffle=shuffle,
                            variant_help=MODES[mode][1] if mode in MODES else None,
                            result=result, columns=columns, rows=rows, error=error,
                            analysis_mode=analysis_mode, mutations=mutations, preview=preview, input_type=input_type, **genomic_context), status)
    response.headers["Cache-Control"] = "no-store"
    return response

