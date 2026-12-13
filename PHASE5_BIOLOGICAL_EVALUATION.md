# Phase 5: Automatic Biological Evaluation

Implemented on `NewFeatures`, 8 December 2026. No Phase 6 work, commits, pushes, branch changes, dependency installation, downloads, browser/Playwright runs, Flask server launches, real checkpoint loading, real model inference or training were performed. Existing biological outputs were read; existing experiments, checkpoints and genomic references were not modified.

## Existing functionality and integration

The existing `/research/benchmark` page now offers **Standard Benchmark** and **Biological Evaluation**. Standard remains the default and retains its original exact `observed,predicted` CSV contract, minimum three rows, metrics, probability-only binary input, calibration and Brier calculations. No duplicate evaluation page was created.

The biological mode reuses `core.stats` Pearson and average-rank Spearman helpers, installed NumPy/scikit-learn numerical routines, existing Flask templates/theme, private experiment snapshots, replay forms, JSON downloads and standalone report generation. Its binary ranking deliberately accepts finite raw scores and does not run calibration or invent classification thresholds.

Audited the current benchmark handlers/templates, dataset splitting, training input/index policy, prediction/variant result schemas, experiment storage/ownership/replay, reports, local biological protocols, cached outputs and testing evidence before implementation. Training results store validation metrics and held-out counts, but **do not contain held-out predictions**.

## Inputs and exact matching

Two paths are supported, by paste or UTF-8 CSV upload:

1. **Combined CSV:** select explicit ID, prediction and measurement column names, for example:

   ```csv
   id,predicted,observed
   sample_A,1.2,1.4
   sample_B,2.1,1.8
   sample_C,3.0,2.9
   ```

2. **Saved predictions:** select an owned complete experiment, explicitly select its stored score/task, and supply a CSV such as:

   ```csv
   id,observed
   sample_C,2.9
   sample_A,1.4
   sample_B,1.8
   ```

Every selected source ID must have exactly one measurement. Missing, unknown/extra and duplicate IDs reject, with counts and bounded examples. Row order is irrelevant; saved prediction order is retained. There is no silent intersection, dropping, averaging or position-based matching. Combined CSV IDs are also unique. Different columns must be selected for ID, prediction and measurement.

Limits: 2–5,000 matched records, 550,000 CSV bytes, 1–64 unique nonempty column names, IDs of at most 200 characters without control characters, finite numeric magnitudes at most `1e100`. Two records permit point estimates where mathematically defined; correlations require at least three, and confidence intervals require at least three. Missing/non-numeric cells, NaN/infinity, malformed CSV and excess rows reject before saving. Uploads populate the same server input path as pasted text.

Optional `group`-like columns can be explicitly selected for whole-group bootstrap. Every row then needs a group value. Optional `assembly`, `chrom`, `task`, `model_id` and `checkpoint_sha256` metadata are checked when supplied. Mixed assemblies reject. Known multiple chromosomes require explicit pooling; different subset categories also require explicit pooling and cannot be labeled wholly held-out test.

Users declare prediction/measurement task identity, outcome origin, semantics, assembly if known and scale identifiers. Task identities must match. Saved task/model/checkpoint identity is authoritative. CSV identity metadata must agree. Combined CSV model identity may explicitly be `unknown`; it is never inferred from a filename. Experimental outcomes require confirmation that observations were supplied independently of prediction values. Origin and independence declarations are retained, not independently certified.

Regression error metrics and the scatter identity line require an explicit compatible-scale declaration and identical nonempty scale identifiers. Unverified scales retain correlations but suppress MSE/RMSE/MAE/R². Scores are never silently normalized or calibrated. Raw numeric strings are retained in snapshots and matched CSV; parsed numeric values support computation. Explicit supported binary transformations are identity, negation of ranking direction, and absolute effect magnitude for variant association. Transform definitions and both original/evaluated scores are saved. Signed effect versus association labels requires explicit absolute-value ranking.

## Supported saved prediction tables

| Stored result | Selectable score | Meaning |
|---|---|---|
| `results.predictions[].scores` | `activity:<task>` | Stored pooled sequence activity, forward score |
| `results.variants[].effects` | `effect:<task>` | Stored signed alternate-minus-reference effect |
| `results.comparisons[].delta` | `delta:<task>` | Stored comparison effect, using analysis ID or alternate ID |
| New explicit held-out prediction job | `activity:<task>` | Existing prediction engine, with archived test DNA and checkpoint lineage |

These adapters support actual compatible result tables rather than assuming a workflow title guarantees compatibility. They reject failed/incomplete/partial tables, skipped variants, duplicate IDs, missing/non-numeric scores and inconsistent task sets. Main score tables are bounded to 128 tasks and 100,000 score cells. Training curves, QC, motif/design results and validation metrics without per-record predictions are not usable prediction sources. Reference/alternate activity values, reverse-complement values and shuffled baselines are not silently substituted for selected effect/forward scores.

The source chooser lists compatible records among the latest 30 owned experiments; an older owned ID may be entered directly. Metadata requests do not expose source DNA. Replay binds to the original prediction payload hash and rejects changed or deleted sources. Selecting or evaluating a saved source performs no inference.

## Metrics and uncertainty

| Evaluation | Point estimates | Undefined/suppressed cases |
|---|---|---|
| Continuous regression | Pearson, Spearman, MSE, RMSE, MAE, R² | Constant inputs make correlations undefined; constant measured targets make R² undefined; unverified scales suppress error metrics and R² |
| Binary ranking | Raw-score AUROC, non-interpolated Average Precision | One-class data have no AUROC/AP discrimination estimate or curves |
| Binary composition | Positive/negative counts, positive prevalence, AP baseline equal to prevalence | No invented classification threshold or probability claim |

Correlations are not percentage accuracy. Constant binary scores have no discrimination (AUROC 0.5 and AP equal to prevalence when both classes exist). Small samples, constant inputs, scarce positives and dependency assumptions produce explicit warnings.

95% percentile bootstrap intervals use a recorded NumPy RNG seed (`0`–`2^32−1`) and 20–1,000 iterations (default 200). Requested rows × iterations must not exceed 1,000,000. Only one index sample is allocated at a time; no large resampling matrix is created.

- Regression without groups uses ordinary row bootstrap.
- Binary without groups resamples positive and negative classes separately, preserving original class counts. Its uncertainty is conditional on those counts; prevalence is reported directly, not given a fabricated bootstrap interval.
- An explicitly selected trustworthy grouping column samples whole groups with replacement. It takes precedence over class stratification; one-class cluster draws are invalid for ranking metrics.
- At least three rows and, for clustered sampling, at least two groups are required. Each metric needs at least 80% valid iterations and at least 20 valid draws. Undefined draws are skipped per metric and counted. Otherwise its interval is unavailable, with a reason.
- Cluster draws exceeding four times the original row count or the cumulative one-million-row budget are skipped and recorded. Seed, iterations, method, group count, actual sampled row cost and valid/invalid counts are saved.

Ordinary row bootstrap can underestimate uncertainty for nearby/overlapping loci, linked variants or repeated donors. Group IDs are user supplied; grouping is not inferred from record names and does not prove independence. Small samples, few independent groups and extreme imbalance limit any bootstrap's reliability.

## Charts, history and exports

Scatter coordinates and ROC/precision–recall thresholds are computed on the server from the same evaluated values used for metrics. SVGs use the stored projected coordinates; JSON and standalone HTML share those values. Scatter shows at most the first 500 records, explicitly labeled; all matched records contribute to metrics. ROC/PR use all records and genuine scikit-learn curve points. Identity appears only for compatible regression scales. Binary reference lines show chance ROC and positive-prevalence precision. One-class curves show an unavailable state.

Successful evaluations create new owned Benchmark experiment snapshots with raw/evaluated records, IDs and matching policy, prediction source/hash, CSV/selected-prediction hashes, origin declarations, task/model/checkpoint/scale identity, split evidence, metric definitions, unavailable metrics, confidence settings/counts, warnings and limitations. Input text and settings are retained for replay. A 4 MiB evaluation snapshot bound supplements existing storage/request limits. Invalid requests do not save successful evaluations.

Downloads: full existing experiment JSON; matched-record CSV; metrics CSV including intervals/definitions and binary composition; existing standalone HTML report including genuine XY charts and provenance tables. Existing ownership, checksum, escaping and CSV text-cell safeguards are reused. Private pages/metadata/exports use `no-store`; JSON/history/report routes retain existing access checks. No old experiments are migrated or overwritten.

## Phase 4 and prepared training

New prepared training metadata records per-record DNA SHA-256 alongside existing ID/label/coordinate/subset hashes. Training input order, optimizer, test exclusion and checkpoint selection are unchanged.

Evaluation can link an owned training run and distinguishes declared status from verified status. It records previous leakage evidence separately from checks freshly rerun on the archived prepared dataset. Verification requires compatible checkpoint hash, selected trained target, exact IDs and archived prediction DNA. A split name alone does not verify held-out membership. Contradictory DNA/checkpoints and false held-out declarations reject. Unknown/unverifiable status stays unknown; external declarations conflicting with recorded training/validation membership reject. Fresh checks do not establish donor independence or detect all approximate similarity.

Legacy prepared snapshots are reconstructed from archived forms and checked against existing subset hashes. Older Phase 4 handoffs whose rich records cannot be reproduced by canonical CSV require the unchanged owned original Phase 4 snapshot for identity proof. New per-record hashes avoid that dependency for new runs. Unverifiable legacy data cannot acquire a held-out claim.

Prepared training history offers **Generate held-out test predictions**, a CSRF-protected intentional POST. It supports 1–24 test records and at most 100,000 bases, rejects unavailable/mismatched checkpoints without selecting a demo model, and uses existing session-owned jobs and the existing `predict` engine on CPU, batch size one, strict sequence lengths, no shuffled baseline and no output tracks. The prediction engine also computes reverse-complement scores; evaluation explicitly selects the stored forward scores. Checkpoint bytes are hashed before and after inference. No train/validation inputs enter this test prediction request. Prediction snapshots retain test inputs and training/checkpoint/source hashes. They can then be selected in Biological Evaluation and matched to user-supplied measurements.

No inference starts on evaluation, page GET, source selection or replay. Test inference does not run training, use test metrics for checkpoint selection, or alter the trained model. The intentional prediction workflow was tested only with a stubbed engine/job, never a real model. Actual runtime model execution remains unverified in this pass.

## Existing biological evidence inspected

Read `datasets/gm12878/biological/README.md`, `sources.json`, and `Testing/testing-phase-1/REPORT.md`, prediction CSVs and provenance JSON. No preparation/downloading scripts or inference scripts were run. Existing provenance records checkpoint SHA-256 `f266b296f49b4e97e3ac52e94594da0aaae1d467778ea58b421e1ee7c4482bea`; this pass did not load or rehash the real checkpoint.

| Evidence | Verified local schema/protocol | Compatibility and limits |
|---|---|---|
| DNase | 500 rows, `id,observed,predicted`; hg38 chr11, 2,114-base input; observed `log1p(sum central 1000 bp)` ENCODE ENCFF093VXI signal; cached single-forward predictions | Continuous regression with declared matching target/scale. Original protocol identifies chr11 as held out from that published experiment; imported CSV alone does not verify current Phase 4 lineage. Nearby intervals can overlap. Pooled model output is not a base-resolution profile. |
| dsQTL | 1,000 rows, 16 positives; `id,observed,predicted,signed_effect,abs_gkm_SVM`; hg19; original allele2-minus-allele1 after forward/RC averaging; `predicted` is absolute effect for ranking | Binary association ranking using raw cached magnitude; AP baseline 0.016. Allele1 is not assumed genomic reference. No signed measured effect sizes. Loci may overlap training chromosomes; this is not a verified chromosome-held-out or causal effect study. |

The cached-output compatibility test reproduces DNase MSE `0.570838535045015`, dsQTL AUROC `0.8366996951219512` and AP `0.31954299519812057`. These are existing cached results, not new inference or evidence that arbitrary workflows are biologically accurate. The dsQTL `score/(1+score)` export required by the old probability-only Standard mode is unnecessary in Biological Evaluation; raw ranking scores are accepted without calibration claims. The two biological protocols must not be pooled into one evaluation.

## Files

Added:

- `core/biological_evaluation.py`: strict matching/adapters/declarations, metrics, bounded bootstrap, XY chart values and CSV exports.
- `biological_views.py`: existing-page orchestration, source discovery, private result saving and exports.
- `biological_lineage.py`: archived prepared identity checks, declared/verified split provenance and intentional held-out prediction jobs.
- `templates/biological_controls.html`, `biological_results.html`, `biological_charts.html`: controls, metric/warning presentation and common web/report charts.
- `static/biological-evaluation.js`, `static/biological-evaluation.css`: mode/source/task/file state and scoped existing-theme styling.
- `tests/test_biological_evaluation_lightweight.py`, `test_biological_evaluation_web_lightweight.py`, `check_biological_evaluation.js`: numerical, actual Flask handler/template/export and production JS controller tests.
- `PHASE5_BIOLOGICAL_EVALUATION.md`: this report.

Modified:

- `research_views.py`, `templates/research.html`: extend the existing Benchmark and add source/export/intentional-prediction endpoints.
- `core/training_inputs.py`: add per-record DNA hashes to prepared provenance; no training policy change.
- `experiment_views.py`, `templates/experiment.html`: biological history/export/replay integration, no model inspection for biological history, explicit held-out prediction button.
- `report_builder.py`, `templates/report_content.html`: include the same genuine charts in standalone reports.
- `README.md`: link to this implementation report.

## Executed verification

| Suite | Passed | Failed/errors | Skipped |
|---|---:|---:|---:|
| New numerical/matching/uncertainty/cached-output tests | 16 | 0 | 0 |
| New Flask/history/export/lineage and JS controller tests | 11 | 0 | 0 |
| Existing biological protocol tests | 3 | 0 | 0 |
| Existing prepared-training extension | 24 | 0 | 0 |
| Existing Phase 4 splitting | 41 | 0 | 0 |
| Selected Phase 1–3 genomic/motif/combinatorial regressions | 44 | 0 | 0 |
| Existing model-name/job regressions | 5 | 0 | 0 |
| **Combined selected lightweight suite** | **144** | **0** | **0** |

Tests use one numeric-library thread and temporary Flask instances/databases, synthetic DNA/measurements, mocked jobs/model registrations and a dummy checkpoint byte file. An import guard rejects `torch` and `grelu`; neither was loaded. Cached biological CSV tests use existing real outputs and identify their protocols separately from synthetic fixtures. No biological labels were generated.

Coverage includes independently calculated correlations/errors/AUROC/AP/prevalence, shuffled strict ID matching, empty/missing/duplicate/unknown IDs, invalid score types, finite/size limits, constants/extreme values, one class/imbalance, bootstrap reproducibility/invalid draws, task/model/assembly/scale mismatches, explicit transformations, incomplete and unauthorized sources, CSRF, verified/unverified/mixed held-out membership, intentional test-only mocked inference, missing test/checkpoint rejection, no automatic jobs, Standard behavior, history/replay and JSON/CSV/HTML consistency.

Production JavaScript executes directly with Node and DOM doubles to verify Standard/Biological switching, disabled/required inputs, file-only submission, saved-source discovery, explicit score selection, authoritative task/model prefill, source failure feedback and preserved Standard inputs. This is **not browser testing**. The regression suites include the production training index policy and test exclusion tests; no neural training path ran.

Focused command:

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m unittest discover -s tests -p 'test_biological_evaluation*_lightweight.py'
```

The combined run additionally included the three existing biological protocol tests, prepared training, dataset splitting, model-name/job, PWM variant, combinatorial builder, Phase 2 extended and genomic input/audit/transfer/interface/normalization tests. `git diff --check` passes. This selected suite is not every repository test.

## Remaining manual verification and scientific limitations

Browser verification was **not run**, as explicitly instructed. After restarting the normal application to register the new routes (no additional server is needed), manually check:

1. Standard CSV regression/binary and examples still work; switching modes preserves inputs and native required/file validation.
2. Biological combined paste/upload, explicit task/scale/origin declarations, field errors and responsive spacing.
3. Owned saved-source selection, multi-task explicit choice, shuffled measurement IDs, missing/extra IDs and foreign-source refusal.
4. Metric/interval/warning display, one-class empty states, scatter/ROC/PR axes/reference lines and history/replay/download links.
5. An existing legitimate prepared model's intentional held-out prediction action, original model ownership/availability, failure feedback and prediction selection for evaluation. This step needs separately authorized real inference; it was not executed here.

Actual checkpoint loading, real held-out prediction jobs, real training and end-to-end neural evaluation remain unverified. No automatic dataset download or biological demo inference was added. Large test sets above the intentional inference limits are rejected rather than truncated. Unsupported experiment schemas need an explicitly prepared compatible CSV.

Numeric task/scale/origin and assembly declarations cannot independently verify experimental design, model-training contamination or allele direction. The workflow measures agreement with supplied data; association ranking is not causal validation, and these tests do not validate sequence design, attribution, motifs or multi-variant haplotypes. No synthetic/mocked test establishes biological accuracy. No Phase 6 implementation was added.

## Load example improvement — 9 December 2026

Biological Evaluation now exposes its own **Load example** control using the existing example API and production loader. Choose **Continuous regression** or **Binary ranking** at the top of the biological controls, click Load example, review/edit the populated form and submit **Evaluate biological outcomes** separately. A saved prediction experiment or upload is unnecessary. Standard Benchmark keeps its existing fixtures and loader.

The example endpoint returns input records/settings only. All estimates, bootstrap intervals and SVG coordinates are calculated by the real Biological Evaluation backend on submission; there are no canned results or graphs.

| Example | Records | Meaning and settings |
|---|---:|---|
| Continuous regression | 8 | Predictions `0,1,2,3,4,5,6,7`; synthetic observations `0.5,1.5,1,4,3.5,5.5,5,8`. Nonconstant, imperfect correlation. Both scales explicitly use `synthetic_demo_units`, enabling error metrics, R² and the identity line. |
| Binary ranking | 12 | Raw scores `-3,-2,-1,0,1,2,3,4,5,6,7,8`; labels `0,0,1,0,1,0,1,1,0,1,0,1`. Six positives/six negatives, nonperfect ranking, prevalence/AP baseline 0.5. Scores are explicitly not calibrated probabilities. Scale compatibility stays unverified; no classification threshold is introduced. |

Both examples display **“Synthetic example — for software demonstration only.”** They declare synthetic outcome origin and a descriptive fixture source, `unknown` model identity, matching `synthetic_demo_activity` task identifiers, sequence-activity semantics, identity transformation, seed 0, 200 bootstrap iterations and unknown/unverified split provenance. These identifiers describe a fixture, not an actual biological model or experiment. The observations-independence checkbox is **unchecked**; the backend legitimately allows synthetic fixtures without an experimental-independence claim.

All biological form defaults are restored before fixture-specific values are applied. Actual named CSV column fields are filled with `id`, `predicted`, `observed` (these are text controls, not inferred dropdowns). Saved experiment/score/hash selections, checkpoint hash, assembly, group column, related training run and pooling confirmations are cleared. The biological upload selection and its upload summary are cleared so they cannot override the example text. Standard's CSV, type and uploaded file are left intact. Standard example loading likewise leaves biological fields intact.

Conditional disabled/required/read-only states refresh after loading. Old saved-source requests are invalidated so their eventual responses cannot overwrite the fixture. Prior biological field errors are cleared when loading a new example. Form reset refreshes mode-dependent state. Loading never submits, creates a successful experiment or starts a job. Users can edit any fixture field before submission.

Files changed for this improvement (the earlier uncommitted Phase 5 implementation was preserved):

- `example_views.py`: deterministic biological input fixtures and a mode/type-specific branch before any model-service imports.
- `templates/biological_controls.html`: accessible Load example control beside the evaluation-type selector, using the existing shared example-control component.
- `static/examples.js`: send benchmark mode/type to the API; scope status messages and file/summary resets to the active Benchmark section; notify controllers when all fields have been applied. Other workflows retain the existing whole-form behavior.
- `static/biological-evaluation.js`: refresh conditional state after loading/reset and reject stale source responses.
- `templates/base.html`: increment the shared loader asset version so browsers request the updated script.
- `tests/test_biological_examples_lightweight.py` (new): actual example API, independent metric expectations, real handler submissions, bootstrap, history/replay and exports.
- `tests/check_biological_examples.js` (new): execute both production JavaScript files with API fixtures and DOM doubles; serialize the actual enabled field values back to Flask tests.
- `tests/test_biological_evaluation_web_lightweight.py`: register the real example blueprint in the temporary app; preload installed numeric extensions before `sys.modules` test isolation to avoid unloading/reimporting native NumPy extensions.
- `PHASE5_BIOLOGICAL_EVALUATION.md`: this update.

Final verification: **4 new tests passed**, and **148 selected lightweight tests passed overall; 0 failed/errors, 0 skipped**. The import guard confirmed neither PyTorch nor gReLU loaded. `git diff --check` passes. Regression expectations use independent scalar covariance/rank/error formulas; binary expectations enumerate positive/negative ranking pairs and ranked precision contributions. Tests verify intervals and valid draw counts, genuine scatter/ROC/PR values, matching IDs, saved results, consistent JSON/CSV/HTML exports, deterministic replay, API loading without saving, invalid example types, and unchanged Standard fixture text.

The production-script test starts from conflicting saved-source fields and stale uploads, loads regression then binary, verifies optional fields/checkboxes/required states and Standard input retention, resolves an outdated source request, edits the example, loads Standard's existing example, exercises reset synchronization, then submits the serialized biological form fields through actual Flask handlers. It uses Node DOM doubles only, **not a browser**.

Browser checks still needed: open Benchmark → Biological Evaluation, select each type and Load example, inspect native file clearing/field visibility, edit and submit, check metric/chart/export rendering, switch to Standard and back, and repeat from a previously selected saved source. No browser automation, server launch, actual inference/training, checkpoint loading, downloads, commits, pushes or Phase 6 work occurred. No known backend validation issues remain for either provided fixture; visual/native-browser behavior remains unverified.
