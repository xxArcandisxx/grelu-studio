"""Evaluation and numerical summaries for researcher-supplied CSV data."""
import csv
import io

from flask import Blueprint, abort, make_response, render_template, request
import numpy as np

from core.stats import auroc, expected_calibration_error, pearson, spearman
from core.dataset import dataset_overview

from feature_flags import biological_evaluation_enabled, require_biological_evaluation

research = Blueprint("research", __name__)


@research.context_processor
def feature_visibility():
    return {'biological_evaluation_enabled': biological_evaluation_enabled()}


@research.before_request
def guard_biological_access():
    if request.endpoint in {'research.prediction_sources', 'research.prediction_source',
                            'research.biological_export', 'research.held_out_predict'}:
        require_biological_evaluation()
    elif request.endpoint == 'research.run' and request.view_args.get('mode') == 'benchmark':
        # Reject even conflicting/duplicate mode declarations while disabled.
        if 'biological' in request.args.getlist('benchmark_mode') + request.form.getlist('benchmark_mode'):
            require_biological_evaluation()

PAGES = {
    "benchmark": ("Benchmark Evaluation", "Compare prediction scores against measured values. Upload CSV with observed and predicted columns."),
    "tracks": ("Track Analysis", "Compare numerical tracks across matched rows. Upload a CSV with two to sixteen numeric columns."),
    "dataset": ("Dataset Overview", "Understand your sequences before analysis: inspect lengths, GC content, duplicates, unknown bases, and numeric labels."),
}
EXAMPLES = {
    "benchmark": "observed,predicted\n0,0.15\n1,0.8\n0,0.3\n1,0.7",
    "tracks": "track_a,track_b,track_c\n1,3,9\n2,6,7\n3,9,4\n4,12,1",
    "dataset": ">region_a\nACGTACGT\n>region_b\nGGCCGGCCNN\n>region_a_repeat\nACGTACGT\n>unknown_region\nNNNN\n",
}


def numeric_table(text):
    with io.StringIO(text) as source:
        reader = csv.reader(source, strict=True)
        headers = [value.strip() for value in next(reader, [])]
        if not 2 <= len(headers) <= 16 or not all(headers) or len(set(headers)) != len(headers):
            raise ValueError("Use two to sixteen nonempty, unique column headers.")
        rows = []
        for row in reader:
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            if len(row) != len(headers):
                raise ValueError(f"Line {reader.line_num}: expected {len(headers)} values.")
            try:
                values = [float(field) for field in row]
            except ValueError as error:
                raise ValueError(f"Line {reader.line_num}: all values must be numeric.") from error
            if not all(np.isfinite(values)) or any(abs(value) > 1e100 for value in values):
                raise ValueError(f"Line {reader.line_num}: use finite values with magnitude at most 1e100.")
            rows.append(values)
            if len(rows) > 5000:
                raise ValueError("Use at most 5,000 data rows.")
    if len(rows) < 3:
        raise ValueError("Provide at least three paired data rows.")
    return headers, np.array(rows, dtype=float)


def benchmark(text, kind):
    headers, values = numeric_table(text)
    if set(headers) != {"observed", "predicted"}:
        raise ValueError("Use exactly the observed and predicted columns.")
    y = values[:, headers.index("observed")]
    pred = values[:, headers.index("predicted")]
    count = len(y)
    if kind == "binary":
        if not np.isin(y, [0, 1]).all() or not ((pred >= 0) & (pred <= 1)).all():
            raise ValueError("Binary evaluation requires 0/1 labels and predictions between 0 and 1.")
        from sklearn.metrics import average_precision_score

        positives = int(np.sum(y))
        ece, bins = expected_calibration_error(y, pred)
        both = 0 < positives < count
        metrics = {"Samples": count, "Positive fraction": positives / count, "AUROC": auroc(y, pred),
                   "Average precision": float(average_precision_score(y, pred)) if both else None,
                   "Brier score": float(np.mean((pred - y) ** 2)), "Calibration error (10 bins)": ece}
        return {"mode": kind, "metrics": metrics, "calibration_bins": bins}, [
            ("Benchmark metrics", ["Metric", "Value"], metrics.items()),
            ("Calibration bins", ["Bin", "Samples", "Mean prediction", "Observed fraction"],
             [(entry["bin"] + 1, entry["n"], entry["mean_pred"], entry["frac_pos"]) for entry in bins]),
        ]
    if kind != "regression":
        raise ValueError("Choose regression or binary classification.")
    mse = float(np.mean((pred - y) ** 2))
    metrics = {"Samples": count, "MAE": float(np.mean(np.abs(pred - y))), "RMSE": mse ** 0.5,
               "Pearson r": pearson(y, pred), "Spearman rho": spearman(y, pred)}
    return {"mode": kind, "metrics": metrics}, [("Benchmark metrics", ["Metric", "Value"], metrics.items())]


def track_analysis(text):
    headers, data = numeric_table(text)
    tracks = [{"name": name, "mean": float(values.mean()), "sd": float(values.std()),
               "min": float(values.min()), "max": float(values.max())}
              for name, values in zip(headers, data.T, strict=True)]
    matrix = [[pearson(first, second) for second in data.T] for first in data.T]
    return {"samples": len(data), "tracks": tracks, "pearson": matrix}, [
        ("Track summaries", ["Track", "Mean", "Population SD", "Minimum", "Maximum"],
         [(r["name"], r["mean"], r["sd"], r["min"], r["max"]) for r in tracks]),
        ("Pearson correlation", ["Track", *headers], [(name, *row) for name, row in zip(headers, matrix, strict=True)]),
    ]


@research.route("/research/<mode>", methods=["GET", "POST"])
def run(mode):
    if mode not in PAGES:
        abort(404)
    if mode == 'benchmark':
        benchmark_mode=request.form.get('benchmark_mode',request.args.get('benchmark_mode','standard'))
        if benchmark_mode not in ('standard','biological'):abort(400,description='Choose Standard Benchmark or Biological Evaluation.')
        if benchmark_mode=='biological':
            from biological_views import biological_page
            return biological_page()
    if mode == 'dataset':
        dataset_mode = request.form.get('dataset_mode', request.args.get('dataset_mode','overview'))
        if dataset_mode not in ('overview','split'):
            abort(400,description='Choose Dataset Overview or Dataset Splitting & Leakage Detection.')
        if dataset_mode == 'split':
            from dataset_split_views import split_page
            return split_page()
    title, description = PAGES[mode]
    sample = request.form.get("text", "")
    kind = request.form.get("kind", "fasta" if mode == "dataset" else "regression")
    from core.genomic_forms import reference_context
    genomic_context = reference_context() if mode == 'dataset' else {}
    genomic_provenance = None
    if mode == 'dataset':
        from core.genomic_forms import uploaded_region_prefill
        prefill = uploaded_region_prefill() if request.method == 'GET' else None
        if prefill:
            sample = prefill['text']; kind = 'bed'; genomic_context['reference_id'] = prefill['reference_id']
    result, tables, error, status = None, [], None, 200
    if request.method == "POST":
        try:
            upload = request.files.get("file")
            if "example" in request.form:
                sample = EXAMPLES[mode]
                if mode == "dataset":
                    kind = "fasta"
            elif upload and upload.filename:
                if mode == 'dataset' and kind == 'bed':
                    from core.genomic_forms import read_upload
                    sample = read_upload(upload)
                else:
                    sample = upload.read().decode("utf-8-sig")
            if mode == "benchmark":
                result, tables = benchmark(sample, kind)
            elif mode == "dataset":
                if kind == 'bed':
                    from core.genomic_forms import bed_text
                    normalized, genomic_provenance = bed_text(genomic_context['reference_id'], sample)
                    result, tables = dataset_overview(normalized, 'fasta')
                else:
                    result, tables = dataset_overview(sample, kind)
            else:
                result, tables = track_analysis(sample)
            result["analysis"] = mode
        except (ValueError, csv.Error, UnicodeError) as exc:
            error, status = str(exc), 400
    if result is not None:
        genomic_form = {}
        if genomic_provenance:
            result['genomic_provenance'] = genomic_provenance
            genomic_form['reference_genome'] = genomic_context['reference_id']
        from experiment_store import save_experiment
        result["saved_run_id"] = save_experiment(title, mode, result, request.path,
            {"text": sample, "kind": kind, **genomic_form}, {"tables": [
                {"title": name, "headings": headings, "rows": list(rows)} for name, headings, rows in tables]})
    page = render_template("research.html", mode=mode, title=title, description=description,
                           sample=sample, kind=kind, result=result, tables=tables, error=error, input_type=kind,
                           dataset_mode='overview', split_values={}, split_errors={}, **genomic_context)
    response = make_response(page, status)
    response.headers["Cache-Control"] = "no-store"
    return response


@research.get('/research/dataset/splits/<identifier>/<artifact>')
def dataset_export(identifier, artifact):
    from dataset_split_views import download_split
    return download_split(identifier, artifact)


@research.post('/research/dataset/splits/<identifier>/training')
def training_handoff(identifier):
    from training_split_views import create_handoff
    return create_handoff(identifier)


@research.get('/research/benchmark/prediction-sources')
def prediction_sources():
    from flask import jsonify
    from biological_views import source_options
    response=jsonify(sources=source_options());response.headers['Cache-Control']='no-store';return response


@research.get('/research/benchmark/predictions/<identifier>')
def prediction_source(identifier):
    from flask import jsonify
    from biological_views import public_source
    from core.biological_evaluation import EvaluationError
    try:response=jsonify(public_source(identifier))
    except EvaluationError as exc:return jsonify(error=str(exc)),400
    response.headers['Cache-Control']='no-store';return response


@research.get('/research/benchmark/biological/<identifier>/<artifact>')
def biological_export(identifier,artifact):
    from biological_views import download
    return download(identifier,artifact)


@research.post('/research/benchmark/held-out/<identifier>/predict')
def held_out_predict(identifier):
    from biological_lineage import start_held_out_prediction
    return start_held_out_prediction(identifier)
