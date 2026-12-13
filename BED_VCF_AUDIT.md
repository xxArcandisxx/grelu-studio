# BED and VCF accessibility audit

**Workspace consolidation:** the current primary interface is **Genome Workspace** (`/genome-workspace`). Both legacy page URLs render the same workspace; all original upload, extraction and transfer POST endpoints remain available. The workspace adds manual extraction for installed and uploaded references, optional exact BED length and all seven existing BED destinations. See [the implementation and verification report](CUSTOM_GENOMES.md#genome-workspace-consolidation).

Verified against the current working tree on 8 December 2026. This report replaces the earlier cumulative audit snapshots, whose claims did not match the active templates and routes. No commit was made. Pre-existing Batch VCF changes and uncommitted genomic extraction utilities were preserved.

Every documented genomic input now has a selector in its actual rendered Flask page, a reference selector, paste/upload handling and a connected route. Tests enumerate all 13 applicable page URLs and inspect their real GET responses. Genomic submissions reuse the existing indexed extractor; the model workflows and DNA/FASTA/CSV parsers were not rewritten.

Browser interactions remain **unverified**. A bounded attempt to launch the cached Chromium failed with `BrowserType.launch: Target page, context or browser has been closed`. No browser checks passed. JavaScript format-change/upload tests execute the production controllers with DOM doubles, separately from HTTP submission tests.

## Workflow accessibility matrix

“DNA/FASTA” below means the existing sequence input path. VCF means A/C/G/T SNVs only. The remaining issue **B** means native browser interaction/download verification is still required; it does not indicate a known missing selector.

| Workflow | Supported formats | Frontend before this pass | Frontend after this pass | Tests | Remaining issues |
|---|---|---|---|---|---|
| Sequence QC `/qc` | DNA/FASTA; BED, 1–10 variable-length intervals | DNA/FASTA only; BED route adapter also absent | BED selector, reference, paste/upload; independent QC records and visible provenance | Real GET options; BED paste/upload, save, JSON/report export and replay; requested real chr11 case; invalid BED rejection | B; QC model compatibility depends on the explicitly selected model |
| Motif Discovery `/motifs` | DNA/FASTA; BED, 1–10 intervals, 50,000 total bases | DNA/FASTA only; no active BED adapter | BED selector/reference and existing motif analysis fed by independently extracted sequences | Real GET; variable-length BED paste/upload, save/export/replay; controller tests | B |
| PWM standard `/pwm-scan` | DNA/FASTA; BED, 1–10 intervals, 50,000 total bases | Sequence and matrix inputs; no BED selector/adapter | BED option in standard mode, reference, paste/upload; matrices and scoring unchanged | Real GET; BED paste/upload, save/export/replay; standard/variant mode changes in JS unit tests | B; existing motif-scoring budgets apply |
| Dataset Overview `/research/dataset` | DNA/FASTA; labeled CSV; BED, 1–10 variable-length intervals | FASTA/plain DNA and CSV only | BED option in existing kind selector, reference, paste/upload; no labels inferred | Real GET; BED paste/upload, save/export/replay; existing dataset regression checks | B |
| Sequence Design `/design` | DNA/FASTA; BED, exactly one model-length interval | DNA/FASTA only | One-interval BED selector/reference, paste/upload and exact-length validation | Real GET; valid BED paste/upload, save/export/replay; multiple/wrong-length rejection; existing design tests | B |
| Gradient Attribution `/attribution` | DNA/FASTA; BED, exactly one model-length interval | DNA/FASTA only | One-interval BED selector/reference, paste/upload and exact-length validation | Real GET; valid BED paste/upload, save/export/replay; multiple/wrong-length rejection; existing attribution tests | B |
| Sequence Mutagenesis `/mutagenesis` | DNA/FASTA; BED, exactly one model-length interval | DNA/FASTA only | One-interval BED selector/reference, paste/upload and exact-length validation | Real GET; valid BED paste/upload, save/export/replay; multiple/wrong-length rejection; existing mutagenesis tests | B |
| Predicted Regulatory Effects `/variants`, `/api/compare` | Existing DNA/FASTA pair; VCF, one record and one ALT | Sequence pair only; API rejected genomic fields | VCF option, reference and paste/upload editor; correct JSON payload and saved-form replay | Real GET; VCF API submission, source identity, saved JSON/report and replay; production upload/controller JS executed with doubles | B; pair-only restriction retained |
| Allele-Specific Regulation `/allele-specific` | Existing DNA/FASTA pair; VCF, one record and one ALT | FASTA comparison only | VCF option/reference and independent extracted pair | Real GET; VCF paste/upload, save/export/replay; multi-ALT rejection | B; pair-only restriction retained |
| Variant Prioritization `/prioritize` | Existing FASTA reference/alternates; VCF, up to 10 independent expanded alleles across positions | FASTA only; genomic adapter absent | VCF option/reference; each candidate gets its own model-length reference/alternate window | Real GET; multiple-position VCF paste/upload, save/export/replay; actual demo effects match direct pair and batch predictions | B; SNVs only |
| Multi-Allelic manual `/multi-allelic` | Existing FASTA comparison; VCF, up to 10 alternatives at one locus | FASTA manual comparison and explicit builder only | VCF option/reference; comma ALT or separate same-position records evaluated independently | Real GET; multi-ALT paste/upload, save/export/replay; three separate records match comma ALT; different-position rejection | B; no inferred combinations/phasing |
| Combination Builder `/multi-allelic` | Existing DNA/FASTA reference plus explicit A/B mutations | Already supported explicit construction | Retained; VCF option disabled when builder selected, with no deletion of editor contents | Existing construction/interaction tests; controller mode tests; FASTA regressions | B; no VCF combination feature added |
| Batch Variant Analysis `/batch-variants` | CSV; VCF, up to 10 independent expanded alleles | **Already working** after the preceding batch fix | Retained selector/normalizer; genomic provenance now also appears in result details and reports | Five focused CSV/VCF tests; real GET; VCF paste/upload/save/export/replay; score equivalence; controller tests | B; existing CPU budget applies |
| Genomic Input `/genomic-input` | BED and VCF preview, uploads, downloads and transfers | Template/JS/utilities existed, but blueprint was unregistered and navigation link absent | Registered page/API routes and navigation link; preview and transfers connected to destination coordinate forms | Real GET options; BED/VCF upload previews; QC/pair/batch transfer links prefill genomic mode and selected reference; extraction/CSRF/transfer tests | B; preview itself is not an inference experiment—transfer and run at destination to save |

The intentionally unsupported pages remain unchanged: Saturation Mutagenesis uses curated loci; Motif Simulations uses a supplied sequence; Model Comparison uses supplied sequences; training/fine-tuning uses labeled training data; benchmark/track pages consume numeric tables; Model Inspector and Model Zoo inspect/manage models. No BED/VCF selectors were added to those workflows. Negative rendered-page tests cover the sequence simulation/comparison, inspector and numeric research pages.

## Root cause and corrections

The extractor existed in `core/genomic_inputs.py` and `genomic_views.normalize_genomic_input`, but most active routes did not call it and their templates did not render genomic selectors. The old documentation described earlier integrations rather than the current tree. This was not merely CSS hiding controls. Batch was the already-connected exception.

The missing routes now normalize only explicitly selected BED/VCF inputs. Existing sequence/CSV inputs follow their prior parsers and inference paths. BED supplies intervals, never mutations. The three advanced single-sequence workflows enforce one interval and the model length. QC, motifs, standard PWM and dataset overview accept independent variable-length BED records within their existing budgets.

VCF pair views enforce one expanded allele. Prioritization uses a reference/alternate pair per candidate and ranks absolute effects within each track while preserving the signed delta. Multi-allelic comparison requires one genomic position; independent ALT alternatives are not combined. Batch retains its existing normalization, validation, ordering, ranking and evaluation budget.

`templates/genomic_controls.html` and `static/coordinate-input.js` connect the missing forms consistently. Format changes update labels, placeholders, file filters, reference visibility and native field requirements. BED/VCF text bypasses FASTA validation and stale DNA validity is cleared. Coordinate uploads are bounded at 100,000 bytes, normalize a UTF-8 BOM, and populate the appropriate editor. DNA/FASTA and CSV upload handlers remain responsible for their original formats.

PWM disables irrelevant alternate-upload/window-length controls when switching formats. Combination Builder disables VCF and retains explicit mutation construction. Existing examples retain their original content and switch back to their original sequence format. Product help is limited to concise format labels and a short BED limits line; no long VCF explanation was added.

## Reference, history and export preservation

Automatic `hg38-chr11` discovery, stable reference IDs and explicit reference configuration are reused unchanged. Extraction uses indexed random access; it does not load the human genome into memory. Reference FASTA/index files and model checkpoint files were not edited.

Selecting an unavailable model returns an error before inference; no demo fallback was introduced. Missing-model tests cover every genomic model route. The existing default demo selection on a new form remains visible and unchanged. Human checkpoint inference was not run.

Successful genomic runs retain raw genomic text, reference selection, computed inputs/results and coordinate/allele provenance. QC also retains its actual extracted sequences. JSON exports preserve that data, while HTML reports and result details display reference identity and coordinates. New saved metadata uses the selected genomic assembly. Existing saved records lacking genomic provenance still render without migration or rewriting.

Preview transfers prefill equivalent coordinate text and the selected reference, rather than silently treating derived sequences as unrelated DNA. The destination re-extracts and validates before saving, so replay remains a genomic submission. Links stay session-bound and expire after 15 minutes. Tests isolate transfer storage and experiment databases in temporary directories.

General extraction limits remain 10 BED records or expanded VCF alleles, 100,000 input bytes, 20,000 bases per window and 200,000 extracted bases; VCF counts both reference and alternate. Batch additionally retains its 24-row CSV limit and CPU budget of 256 demo or 48 non-demo sequence evaluations. Symbolic alleles, indels, REF mismatches and out-of-range windows reject. No parser, model-preparation or inference algorithm was replaced.

## Requested human chr11 QC verification

Both pasted and uploaded BED submissions were exercised through `/qc` against the automatically discovered reference:

```bed
chr11	5225944	5228058	rs334_region	0	+
chr11	5227000	5227100	reverse_strand_region	0	-
```

Verified:

- Two independently extracted sequences with lengths **2,114 and 100 bp**.
- Exact equality to independent indexed reference extraction; the second sequence equals the reverse complement of `chr11:5227000-5227100`.
- QC length, N count and GC content match direct calculations from each extracted sequence.
- The negative strand, names, interval coordinates and `hg38-chr11` identity remain in provenance.
- Successful save, history detail, JSON export, HTML report and replay.
- A reversed interval (`chr11 5227100 5227000`) rejects with HTTP 400.

QC was exercised with explicitly selected demo-model length metadata and does not perform model inference. Model compatibility flags therefore compare against that selected model's length. The human sequences and QC statistics are real reference-derived data; no biological prediction scores were invented.

## Verification results

Counts are test methods, not individual subtests. Suites overlap where indicated.

| Suite | PASS | FAIL | SKIP | Evidence |
|---|---:|---:|---:|---|
| Lightweight suite | 65 | 0 | 0 | Existing parser/extraction/builder/motif/transfer tests plus template and actual JS controller execution with DOM doubles |
| New accessibility integration | 8 | 0 | 0 | All 13 real rendered page selectors/reference options; intentionally absent formats; genomic paste/upload submissions, save/export/replay, real chr11 QC, transfer prefills and unavailable-model rejection |
| Existing genomic inference integration | 6 | 0 | 0 | Actual demo-model batch/pair/priority effect agreement, multi-allelic cases, model tensors, BED restrictions, history exports |
| Focused Batch CSV/VCF suite | 5 | 0 | 0 | Existing CSV defaults/paste/upload unchanged, VCF equivalence, saved replay, invalid input and batch JS switching |
| Existing broader regression | 36 | 2 | 0 | 38 methods from advanced, studio web, examples, exploration and dataset suites; includes the 22 advanced/studio/example methods that pass |
| Local chr11 extraction regression | 1 | 0 | 0 | BED/VCF window identity, 2,114 bases, local variant position 1058, ALT=A,C,G |
| Real Genentech checkpoint inference | 0 | 0 | 1 | Existing explicit opt-in test skipped to avoid heavyweight checkpoint loading |
| Native browser checks | 0 | 0 | 1 attempted suite | Cached Chromium failed during launch; all native interactions remain unverified |

The two broader failures are the previously documented case-sensitive title assertions:

1. `test_exploration.ExplorationTests.test_private_history_rerun_and_safe_standalone_report` expects `Predicted regulatory effects`, while the existing title is `Predicted Regulatory Effects`.
2. `test_dataset_overview.DatasetOverviewTests.test_file_examples_save_and_export_without_models_or_jobs` expects `Dataset overview`, while the existing title is `Dataset Overview`.

They were left unchanged as unrelated to genomic accessibility. The complete repository test suite is not claimed green or fully executed. Isolated tests using request doubles were updated to provide reference metadata; old interface tests were updated to check the current concise controls and production controller rather than an unused legacy help component. No browser pass is inferred from Flask, template or DOM-double tests. `git diff --check` passes.

Reproduce without a browser:

```bash
.venv/bin/python -m unittest discover -s tests -p '*lightweight.py'
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_genomic_accessibility.py
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_genomic_audit_integration.py
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_batch_vcf.py
.venv/bin/python -m unittest discover -s tests -p test_genomic_audit_real.py
```

The existing opt-in human inference regression remains available with `GRELU_AUDIT_REAL_MODEL=1`. It uses only the cached pinned GM12878 checkpoint and checks reference `4.281106948852539`, alternate `4.30686092376709`, effect `+0.02575397491455078` to tolerance `1e-5`. Those scores were not recomputed in this pass.

## Files changed in this pass

- `core/genomic_forms.py` (new): shared reference context, bounded genomic upload reading, BED form adaptation and coordinate transfer prefills. It delegates extraction to the existing parser.
- `workbench.py`: BED QC and VCF comparison adapters; independent prioritization; provenance/raw genomic replay fields; QC transfer handling.
- `advanced_views.py`: BED adapters for design/attribution/mutagenesis, retaining the previously fixed batch CSV/VCF path; coordinate batch-transfer prefill.
- `lab_views.py`, `research_views.py`: BED motif-discovery and dataset adapters and replay metadata.
- `exploration_views.py`: BED standard PWM and single-allele VCF motif-pair adapters, explicit window length and replay metadata.
- `studio_web.py`: VCF pair API/form connection, genomic transfer prefill and registration of the existing Genomic Input blueprint.
- `templates/genomic_controls.html` (new), `static/coordinate-input.js` (new): shared concise input controls, validation state, upload and format switching.
- `templates/analysis.html`, `templates/advanced.html`, `templates/lab.html`, `templates/research.html`, `templates/exploration.html`, `templates/studio.html`: expose the supported formats/reference controls in their actual forms.
- `templates/base.html`, `templates/analysis_nav.html`: load the coordinate controller and expose the Genomic Input navigation link.
- `templates/genomic_result.html` (new), `report_builder.py`, `experiment_store.py`: visible provenance, report coordinates and correct assembly metadata without changing existing records.
- `static/model-inputs.js`, `static/studio.js`: bypass FASTA checks only for genomic text; exact VCF model-length hint; correct pair request payload.
- `templates/genomic_input.html`: concise preview help; existing preview/export JavaScript retained.
- `tests/test_genomic_accessibility.py`, `tests/check_coordinate_input.js` (new): current rendered interface contract, HTTP submissions/provenance/replay, human QC and production-controller execution.
- `tests/run_genomic_accessibility_browser.py` (new): optional bounded cached-browser runner using intercepted real Flask responses and temporary data, without a listening server or external downloads; launch was unavailable here.
- `tests/test_genomic_interface_lightweight.py`, `tests/test_genomic_audit_integration.py`, `tests/test_combination_builder_lightweight.py`, `tests/test_pwm_variant_lightweight.py`: align interface expectations and isolated request mocks with the connected routes.
- `GENOMIC_INPUT_SETUP.md`, `BED_VCF_AUDIT.md`: document the actual current connection and transfer behavior.

DNA/FASTA parsing, CSV validation, model adapters, model inference workflows, reference files and checkpoints were not edited. Existing uncommitted work was preserved. Earlier report/source snapshots for this session are in `/tmp/grelu-accessibility-current/`.

## Remaining manual verification

Restart the development server to load the registered routes, then refresh pages. These browser checks were **not performed successfully here**:

1. On every matrix row, select the genomic format and human reference; verify the editor, file extensions, short labels and correct field requirements. Switch back to DNA/FASTA/CSV and run an existing example.
2. Paste/upload the two real QC intervals above; inspect lengths, strand, GC/N values, visible provenance and native downloads. Repeat with an invalid interval.
3. Submit several BED intervals in QC, motif discovery, standard PWM and dataset overview. On design/attribution/mutagenesis use exactly one model-length interval, and verify rejection of multiple/wrong-length input.
4. Exercise VCF paste/upload, including a UTF-8 BOM, on each applicable page. Pair views must reject multiple ALT alleles; multi-allelic must accept same-position alternatives and reject distinct positions; priority/batch must accept independent positions.
5. Switch PWM standard/variant and DNA/BED/VCF; hidden alternate/window fields must not block another format. Switch manual/builder on multi-allelic; VCF must be disabled in builder.
6. Open Genome Workspace → Extract Regions from navigation, preview and download BED/VCF, then transfer to QC, pair analysis and batch. Confirm prefilled genomic mode/reference and choose the desired model before running.
7. Verify native JSON/CSV/FASTA download buttons where provided, Experiment History, reports and Repeat for both new genomic runs and an older saved run. An unavailable model must display an error, never a demo prediction.

Custom reference upload and private management are now implemented in My Genomes; see [CUSTOM_GENOMES.md](CUSTOM_GENOMES.md) for ownership, indexing, integrations, limits and verification. Indels, complex variants, phased haplotypes and VCF combinations remain intentionally unsupported. Reference files changed externally at the same configured path can change a later extraction; provenance records the configured identity, not an automatically verified full-genome checksum.
