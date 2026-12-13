# Phase 4 extension: prepared splits in Model Training

Implemented on the existing `NewFeatures` branch on 8 December 2026. Previous uncommitted Phase 4 work was retained. No Phase 5/6 implementation, branch change, commit, push, dependency installation, browser/server launch, download, real model execution or real training was performed.

## Input modes

**Single Dataset** retains the original strict `sequence,label` CSV validator, 8–256 distinct records, fixed-seed NumPy permutation and automatic 80/20 validation allocation (`max(2, round(0.2 * n))` validation records). It does not gain group-aware splitting silently. The existing synthetic labeled CSV example remains unchanged.

Single mode additionally accepts FASTA with a separate `id,label` CSV. FASTA IDs and labels must match exactly. Duplicate/missing/extra IDs, nonfinite labels, values above magnitude 1,000,000, duplicate sequences and wrong lengths reject. Labels are never derived from DNA or GC content. Original FASTA IDs are retained in training provenance.

**Prepared Dataset Splits** accepts separate training and validation datasets plus an optional held-out test dataset. This mode is available on both Model Training and Fine-tuning. Manual datasets may be labeled CSV with optional IDs/coordinate metadata, or FASTA plus one global `id,label` table covering all included IDs (including supplied test records). Existing CSV columns/metadata are parsed through Phase 4's validator. CSVs without an ID column receive documented `train_record_N`, `validation_record_N` or `test_record_N` IDs; explicit IDs remain unchanged and must be unique across all subsets.

Prepared mode requires at least **6 training and 2 validation records**, with **8–256 records overall including test records**. This retains the original trainer's minimum effective train/validation capacities while bounding held-out input too. Every record must match the selected model length. Exact duplicates within a subset reject; records are never removed to satisfy limits. Combined manually prepared dataset/label text is limited to 550,000 bytes; the existing global request-body limit remains authoritative.

New-model training still accepts lengths 50–2,000. Fine-tuning still requires an installed model, its verified input length and the existing CPU limit of 4,096 bases; the trainer's existing parameter-count limit remains in effect. Handoffs outside new-model length limits explain the restriction and offer Fine-tuning. The extension does not silently select another model or resize DNA.

## Direct Phase 4 handoff

Successful generated split results and their history pages offer **Use in Model Training**. The button submits a CSRF-protected POST to `/research/dataset/splits/<id>/training`. The server:

1. Resolves the experiment under the current owner and verifies that it is a complete, export-enabled generated split with consistent subset counts.
2. Uses the existing snapshot integrity checks and binds the handoff to the exact source payload SHA-256.
3. Stores only the source ID/hash and destination in the existing private, session-bound transfer store, with its existing 15-minute expiry.
4. Redirects to `/training?prepared=<opaque-token>`, which opens Prepared Dataset Splits, prefills all subsets, displays the source/counts/proportions and checks readiness. No job starts on transfer or GET.

DNA is never placed in URLs or session cookies. Missing, expired, foreign, invalid, blocked or changed sources reject. Source fields are displayed read-only; the server reloads the authoritative saved records and rejects edited posted prefill text. Users can deliberately open manual prepared inputs instead to edit their own data without claiming unchanged source provenance.

A uniform compatible source window length prefills the new model's length field. Different lengths or incompatible model restrictions produce readiness errors rather than normalization. Successful Phase 4 splitting does not automatically imply training readiness: duplicates, count limits, model lengths and labels are rechecked.

Unlabeled FASTA/BED split handoffs are allowed as a labeling workflow, with an explicit labels-required message. The browser disables Start while required labels are empty; server-side label validation is always authoritative. All included IDs need exactly one numeric target. No labels are invented and no test subset is dropped to avoid supplying labels.

Saved training replay stores the source experiment ID/hash, raw input/label forms and settings but removes the expiring transfer token. Replay rechecks the owned source and its checksum. A deleted or changed source fails clearly; it is never silently replaced by manual input or another source. Source genomes need not be re-extracted for training from an intact Phase 4 snapshot: the saved normalized DNA and archived genomic provenance are the approved inputs.

## Leakage validation and trainer execution

Before prepared inputs can be queued, Phase 4 analysis and cross-split utilities are rerun on the actual supplied records. Exact DNA, reverse-complement relationships and compatible explicit genomic interval overlaps across any subsets reject. Manual filenames are not treated as evidence of independence. CSV coordinate declarations use the same validated half-open interval/assembly/reference rules as Phase 4; assemblies are not independently verified. Missing genomic metadata is explicitly reported as unavailable. Approximate similarity, donor relationships and other unprovided biological sources remain unassessed.

`core.training_inputs.training_plan` supplies the actual training indices used by `lab_compute.train`:

- Single mode uses exactly the original NumPy seed-0 permutation and allocation.
- Prepared mode verifies the package fingerprint and revalidates it, returns rows in **training then validation** order and creates fixed disjoint index ranges. No random subset permutation is called.
- Test rows are omitted from returned engine rows. They never enter one-hot encoding, target tensors, optimizer batches, validation metrics, validation baseline or checkpoint selection. Only their identities/counts/hashes remain in provenance.
- The loaded adapter length is checked again before DNA encoding, preventing a changed/incompatible model from causing silent resizing.

The original optimizer, gradient clipping, epoch loop, validation-only best-checkpoint selection, checkpoint saving and model registration remain in place. Model initialization still uses seed 0; prepared mode records no automatic split seed. The test set is **not evaluated**, and no independent test-performance claim is made.

## Results and history

Training results/snapshots retain input mode, source ID/hash/settings, subset IDs/counts/percentages, per-subset hashes, labels/coordinates where available, length, leakage status and warnings. Normal replay forms retain input data; source identity is verified again when used. Results also retain the existing model provenance/checkpoint identity, training settings, validation metrics and learning history. New records include `training_seed`, `input_length`, `held_out_test_records` and `test_evaluated: false`.

Job results distinguish automatic from prepared splitting and label held-out test counts as not evaluated. Reports add input-boundary, subset-identity/hash and prepared leakage-check tables. IDs are previewed in bounded report cells; full identities are retained in JSON. Existing records are not migrated. A small history-template fallback preserves rendering when an older/minimal record lacks a payload field.

## Files in this extension

Added:

- `core/training_inputs.py`: supervised FASTA/CSV validation, label association, prepared leakage/readiness validation, fingerprints, subset presentation, shared training index policy and automatic-mode provenance.
- `training_split_views.py`: owner-scoped handoff creation/resolution, source integrity validation and bounded training-file reads.
- `templates/training_inputs.html`, `static/training-inputs.js`, `static/training-inputs.css`: two-mode controls, subset/label uploads, source prefill, readiness display and scoped styling.
- `tests/test_prepared_training_lightweight.py`, `tests/test_prepared_training_web_lightweight.py`, `tests/check_training_inputs.js`: core/route/worker-mock and production JS checks.
- `PHASE4_TRAINING_INTEGRATION.md`: this report.

Modified, preserving earlier uncommitted Phase 4 work:

- `lab_views.py`: prepared and labeled-FASTA orchestration, source readiness/prefill, validation and explicit job submission; private response caching policy.
- `lab_compute.py`: use the shared index policy, omit held-out rows before encoding, check actual adapter length and retain input provenance in results.
- `research_views.py`: CSRF-protected Phase 4 training handoff endpoint.
- `templates/lab.html`: integrate the controls without changing motif/model-zoo behavior.
- `templates/dataset_split_downloads.html`: training handoff button on split results/history and labels-required guidance.
- `core/dataset_splitting.py`, `templates/dataset_split_controls.html`: accurately distinguish the unchanged automatic trainer from prepared mode.
- `report_builder.py`, `static/lab-job.js`: mode, held-out counts, source and subset provenance reporting.
- `templates/experiment.html`: retain the Phase 4 export component while tolerating missing payload in legacy/minimal render contexts.
- `PHASE4_DATASET_SPLITTING.md`, `README.md`: current integration status and documentation links.

`lab_jobs.py` is unchanged: its existing session ownership, worker lifecycle, snapshot saving, checkpoint cleanup and model-registration handling are reused. No real model or experiment files were modified.

## Executed tests

| Suite | Passed | Failed/errors | Skipped |
|---|---:|---:|---:|
| New prepared-input/index-policy tests | 13 | 0 | 0 |
| New handoff/training route/JS tests | 11 | 0 | 0 |
| New extension total | 24 | 0 | 0 |
| Existing Phase 4 tests | 41 | 0 | 0 |
| Selected Phase 1–3 regressions | 44 | 0 | 0 |
| Existing model-name/job regressions | 5 | 0 | 0 |
| Combined lightweight total | 114 | 0 | 0 |

Tests use synthetic data, real Flask routes/templates, temporary databases/instances and mocked job submission/training. They cover unchanged single CSV validation/permutation, prepared uploads, optional test input, original IDs/labels, owner isolation, expiry and invalid sources, source checksums and edited prefill, FASTA label requirements, input lengths/counts, within/across-subset duplicates and RCs, compatible interval leakage, unavailable checks, disjoint engine indices, exclusion of test DNA, saved input metadata/replay, fine-tuning integration and no automatic jobs on handoff.

Production training-plan execution is tested with NumPy RNG forbidden in prepared mode. A separate production-trainer test confirms it invokes that plan before stopping deliberately at the model-import boundary. The real optimizer/tensor/checkpoint path was **not executed**. Mocked metrics do not demonstrate model learning or biological accuracy. Production JavaScript runs with DOM doubles to check mode/format state, file-only submission, labels gating, source locking, preserved inputs and example reset.

The combined test process rejected actual `torch`/`grelu` imports and confirmed neither was loaded. Numeric-library threads were set to one. No browsers, servers or real training were launched. `git diff --check` passes. This is a selected lightweight suite, not every repository test.

Focused tests:

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m unittest discover -s tests -p 'test_prepared_training*_lightweight.py'
```

## Remaining manual verification and limitations

Browser testing was not run, as instructed. Manually verify Single CSV, Single FASTA + label upload, prepared manual paste/uploads, optional test input, source handoff/read-only prefill, labels-required feedback, expired handoff feedback and Fine-tuning model selection. Confirm native file/required-field behavior, mobile spacing and saved-result/report links.

A separate explicitly authorized real-training smoke test is still needed to exercise the unchanged optimizer/checkpoint/registration pipeline with the new index plan. It should verify train/validation counts, no test encoding/evaluation, checkpoint selection using validation only, saved provenance and replay. No neural numerical-training pass is claimed here.

The local size/window/parameter limits remain, including the total prepared-record cap that counts test records. Labels are one numeric regression target per record; multi-target labels and classification losses were not added. Prepared-mode exact duplicates within a subset are rejected, so some otherwise successful Phase 4 splits need deliberate data revision before training. Genomic checks require explicit metadata; unknown biological relationships and approximate similarity are not covered. Test evaluation is intentionally absent. Handoff links expire after 15 minutes and require the originating session plus access to the source experiment. Durable replay requires the original owned source to remain available and unchanged.
