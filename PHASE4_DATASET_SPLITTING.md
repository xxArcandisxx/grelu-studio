# Phase 4: Dataset Splitting & Leakage Detection

Implemented on `NewFeatures`, 8 December 2026. Only Phase 4 was added. No commits, pushes, servers, browsers, model execution, training, downloads or dependency installs were performed.

## Interface and supported inputs

Open **Dataset Overview** (`/research/dataset`) and select **Dataset Splitting & Leakage Detection**. Standard Dataset Overview remains the default and retains its original calculations and strict CSV schema. The new mode supplies Analyze Leakage and Generate Splits actions, field-local validation, settings, relationship summaries, assignment tables and exports. The existing fonts, green banner and responsive layout are retained; descriptions change without a page reload. Results appear below the inputs after execution.

| Input in the new mode | Requirements and preservation policy |
|---|---|
| FASTA | Existing case-insensitive A/C/G/T/N parser; first header token is the unique record ID. Full header descriptions are retained for FASTA exports. Duplicate IDs reject without dropping records. |
| Plain DNA | Existing parser supplies the explicit ID `sequence_1`; one record can be analyzed but cannot produce three nonempty subsets. |
| Labeled CSV | Required exact column names `sequence` and `label`, in any column order. Optional `id` and up to 64 total unique columns are preserved. If `id` is absent, IDs are deterministically `record_1`, `record_2`, etc. Provided IDs must be nonempty, unique and at most 200 characters without control characters. Labels must be finite numeric values with magnitude at most 1,000,000. Original metadata and label text remain in dataset CSV exports; normalized DNA is uppercase. |
| Explicit CSV coordinates | Optional `assembly,chrom,start,end`, plus `strand` and `reference_id`. Coordinate fields must occur together; start/end are nonnegative whole numbers, end exceeds start, and the interval spans the supplied DNA length. Missing assembly makes genomic checks unavailable rather than inventing an identity. Other CSV metadata is retained. |
| BED | Reuses the existing owner-scoped installed/uploaded reference selector and indexed extraction service. Variable-length regions, names and strands are preserved. A supplied BED name becomes the record ID; otherwise the extractor's `bed_N` ID is used. Duplicate resulting IDs reject. Original BED fields are retained for corresponding BED downloads. No labels are invented. |

FASTA headers are never interpreted as coordinates. Coordinates use BED zero-based, half-open semantics; adjacent intervals do not overlap. Comparisons require matching assembly, explicit reference namespace when supplied, and chromosome. Assembly identifiers in CSV are user declarations, not independently verified assemblies. BED coordinates are tied to the selected reference identity, including the uploaded genome ID; reference selection does not load an entire genome.

Limits: 550,000 input bytes, 5,000 records and 200,000 total sequence bases. BED additionally retains existing genomic limits (100,000 input bytes, 10 intervals, 20,000 bases per interval and 200,000 extracted bases). Newly saved split payload, replay form and presentation together are bounded to 4 MiB before storage, excluding the existing framework-generated metadata. No existing experiment or storage schema is migrated.

## Leakage checks and connected groups

- Exact duplicates use hash-map sequence buckets after the existing DNA normalization. The report includes groups, affected records and extra records beyond the first occurrence.
- Reverse-complement buckets use `min(sequence, reverse_complement(sequence))`. Exact matches and matches between distinct reverse-complement orientations are reported separately. Palindromes are not counted again as distinct-orientation reverse-complement matches. `N` is a literal symbol, not a wildcard.
- Compatible intervals are sorted by start, with endpoint heaps counting overlapping pairs. A running maximum endpoint connects overlap components without enumerating all pairs. Overlap examples report base counts; pair examples are capped at 50 while complete component memberships and pair counts remain available.
- Union-find combines exact, reverse-complement and overlap relationships transitively. Connected groups receive deterministic IDs in original record order. No relationship detection uses a large pairwise sequence-comparison matrix.
- Identical sequences with different numeric labels are flagged. All records and labels remain intact; no label is selected on the user's behalf.
- Cross-split checks separately report exact, reverse-complement and overlap findings. Genomic checks have explicit performed/partial/unavailable states and record coverage. Different assemblies/reference namespaces are not treated as a common coordinate system.

Runtime is linear in input DNA plus approximately O(n log n) for interval sorting/heaps and allocation ordering. Memory is bounded by input data, linear-size groups, records and limited overlap examples; dense overlap pair counts do not create quadratic-size output.

These checks **do not establish that a dataset is completely leakage-free**. Approximate sequence similarity, donor/family relationships, batches, experimental confounding and other unprovided biological relationships are not assessed.

## Splitting

### Group-aware random

Defaults are 80/10/10 and seed 0. Each percentage must be positive and less than 100, with at most six decimal places; the Decimal sum must be exactly 100. Seed is a whole number in 0–4,294,967,295.

Groups are shuffled using the requested seed and then stably ordered by descending size. A deterministic greedy allocator minimizes the incremental squared deviation from requested record counts. The last available groups are reserved for still-empty subsets. This is a bounded heuristic, not a claim of globally optimal proportions. Randomness affects ties between group sizes; a different seed need not change every dataset's assignment.

Every record is assigned exactly once, and connected groups remain intact. The generator refuses fewer than three records or fewer than three connected groups. Requested and actual counts/percentages are reported; groups are never broken to force exact percentages. Algorithm version 1 and the seed are recorded.

### Chromosome-based

Requires valid explicit coordinates on every record and one compatible assembly/reference identity. Users list chromosomes for each subset. Every chromosome must be assigned once, all three subsets must be nonempty, and unknown or repeated chromosome names reject. The requested percentages are comparison targets; the seed is recorded but does not change explicit chromosome assignments.

Exact and reverse-complement relationships are still checked after assignment. If related records cross subsets, the original chromosome assignments and findings are shown, the attempt is marked blocked, dataset exports are withheld, and no successful experiment is saved. The implementation never silently rearranges chromosome assignments to conceal these conflicts.

## Exports and saved experiments

Successful leakage-only analyses and successful split generation use the existing private experiment store, naming/renaming, JSON, reports and replay forms. Invalid operations and blocked split attempts do not create successful snapshots. Stored records retain IDs, normalized DNA, numeric labels, original CSV/BED metadata, coordinate/reference metadata, input SHA-256, group memberships, assignments, settings, warnings and findings. Group member indices refer to the zero-based position in the report's record array.

Downloads use owner-checked `GET /research/dataset/splits/<run-id>/<artifact>` routes:

| Artifact | Content |
|---|---|
| `train`, `validation`, `test` | Original-column labeled CSV, or FASTA with original IDs/descriptions. BED inputs produce extracted FASTA. |
| `train-bed`, `validation-bed`, `test-bed` | For BED inputs only: corresponding original BED fields, including supplied scores and strand. Keep the leakage JSON alongside these files for reference identity. |
| `train-training`, `validation-training`, `test-training` | For labeled CSV only: optional `sequence,label` projections. Filenames identify the subset and sequence/label schema; IDs/extra metadata remain in the full dataset and assignment exports. |
| `assignments` | Complete record IDs, group/subset assignments, lengths, labels and recognized genomic metadata. |
| `leakage-json` | Findings, settings, full memberships, record identities and coordinates without repeating the DNA sequences. |
| `leakage-csv` | Summary, coverage, warnings and cross-split counts. |

Dataset CSV preserves original logical metadata values. Assignment/report CSV uses the existing spreadsheet-safe escaping utility for sensitive text; JSON retains exact values. Full saved-run JSON retains the complete normalized dataset and replay input. Stored normalized DNA permits downloads without consulting a source reference again; replay of BED input still uses the original reference and its existing validation.

Dataset downloads require three nonempty subsets and no detected cross-split relationships. Leakage-only runs offer report/assignment exports, not misleading train/validation/test downloads. Blocked attempts can be inspected in their rendered analysis JSON but are not saved as completed experiments. Existing experiment records are not rewritten. Saved split detail pages skip model-choice inspection, so viewing a split does not require loading a model or checkpoint.

## Training integration

The prepared-split extension is now implemented; see [the integration report](PHASE4_TRAINING_INTEGRATION.md). Single Dataset training retains the original automatic 80/20 split, while **Prepared Dataset Splits** uses supplied train/validation boundaries without resplitting and keeps test data out of optimization, validation and checkpoint selection.

Successful generated splits can open Model Training through an owner-checked, expiring server-side handoff. FASTA/BED sources require a separate exact `id,label` mapping; labels are not inferred. CSV labels and source assignments are preserved. Readiness and Phase 4 cross-split checks are revalidated before a job can be queued. Current prepared limits are at least 6 train and 2 validation records, 8–256 total including held-out test records, distinct sequences within subsets and exact selected model length. Some successful Phase 4 splits therefore require data revision before training.

Model Training/Fine-tuning still enforce their existing model/CPU limits. Test records are not evaluated, and no independent test-performance claim is made. The 85-test results below describe the original Phase 4 pass; the extension report records the subsequent 114-test combined run and its mocked-training limitations.

## Files

Added:

- `core/dataset_splitting.py` — bounded parsing, identity/RC/overlap analysis, connected groups, splitting, reports and exports.
- `dataset_split_views.py` — dataset-only request handling, validation, snapshot limits, saving and private downloads.
- `static/dataset-splitting.js` — mode/banner/action state and upload submission validation.
- `templates/dataset_split_controls.html`, `dataset_split_results.html`, `dataset_split_downloads.html` — reusable controls/results/downloads.
- `tests/test_dataset_splitting_lightweight.py`, `test_dataset_splitting_web_lightweight.py`, `check_dataset_splitting.js` — independent core fixtures, actual Flask routes and production JS checks.
- `PHASE4_DATASET_SPLITTING.md` — this report.

Modified:

- `research_views.py` — dispatch only the new dataset mode and expose owner-checked exports; original overview calculations remain unchanged.
- `templates/research.html`, `static/dataset-overview.css` — mode selector, exact requested banner descriptions, scoped controls and responsive results.
- `experiment_views.py`, `templates/experiment.html` — model-free split history and reusable saved split downloads; existing experiments keep their original behavior.
- `README.md` — link to this implementation report.

## Executed verification

| Suite | Passed | Failed/errors | Skipped | Blocked |
|---|---:|---:|---:|---:|
| Phase 4 core tests | 28 | 0 | 0 | 0 |
| Phase 4 Flask/UI/history/export tests | 13 | 0 | 0 | 0 |
| Phase 4 total | 41 | 0 | 0 | 0 |
| Selected existing Phase 1–3 lightweight regressions | 44 | 0 | 0 | 0 |
| Combined lightweight total | 85 | 0 | 0 | 0 |

Tests include FASTA/CSV/IDs, literal Ns/palindromes, exact and reverse-complement relationships, hand-calculated overlaps (including 50 bases), adjacency, missing/invalid/mixed metadata, transitive grouping, seed reproducibility, group integrity, requested/actual proportions, small/impossible splits, label conflicts, chromosome leakage blocking, no dropped/repeated records, original-column/BED and schema exports, CSV/JSON integrity, private endpoints, CSRF, limits, naming, saved report/detail/replay, unchanged overview calculations/schema and old snapshots, no training/jobs/inference, dynamic banner/field state and upload validation. The dense 1,000-interval fixture checks all 499,500 overlapping pairs without enumerating them into the output.

The selected prior suites cover PWM Variant Motif Comparison, Combination Builder, Phase 2 extended checks, genomic parsers, BED/VCF policies, transfer security, rendered form contracts and shared genomic normalization. They are not the entire repository suite. An import guard rejected any attempted PyTorch/gReLU import during the combined run; the final loaded-module check was empty. Temporary fixtures, instances and databases were used, with numeric-library threads set to one. JavaScript ran with DOM doubles using an already-installed Node runtime; no browser was launched. `git diff --check` passes.

Focused reproduction:

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m unittest discover -s tests -p 'test_dataset_splitting*_lightweight.py'
```

Browser testing was **not run, as instructed**. Manual verification still required: switch modes and confirm the banner/actions; paste and upload FASTA/CSV; analyze duplicates/RCs; generate twice with the same seed; inspect actual proportions and download all subset/report files; test coordinate CSV chromosome assignments and a deliberately conflicting duplicate across chromosomes; confirm blocked export behavior and field-local errors; open history, rename, download and replay. Check narrow-screen layout and native downloads in that manual pass.

Known limitations: checks are exact rather than approximate; labels are not stratified; assemblies/CSV metadata are not independently verified; chromosome mode is restricted to one declared coordinate identity; target proportions are heuristic and group-constrained; training integration is schema-only/manual; datasets are bounded; browser appearance and native interactions remain unverified.
