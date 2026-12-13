# Custom genome upload and analysis

**Current interface:** Genome Workspace at `/genome-workspace` consolidates the former Genomic Input and My Genomes pages. See [the consolidation report](#genome-workspace-consolidation) below; earlier sections document the underlying services and original implementation.

Implemented in the current working tree on 8 December 2026. No commit or push was made. Existing uncommitted genomic-input work was retained.

Users can upload a private reference at **My Genomes**, inspect its contigs, extract manual/BED regions, and open an existing analysis with the genomic coordinates prefilled. Uploaded references also appear under **Uploaded genomes** in the existing BED/VCF reference selectors. No new inference engine or variant caller was added.

## Routes and interface

| Route | Purpose |
|---|---|
| `GET /my-genomes` | Upload form, owned genome cards, status and metadata |
| `POST /my-genomes` | CSRF-protected streaming validation/indexing; redirects to the completed genome |
| `GET /my-genomes/<id>` | Owned genome details, contig lengths, checksums, region controls and deletion confirmation |
| `POST /my-genomes/<id>` | Manual zero-based, half-open coordinates or pasted/uploaded BED; exact sequence extraction and analysis links |
| `GET /my-genomes/<id>/contigs` | Owner-checked contig metadata for analysis-page region selectors |
| `POST /my-genomes/<id>/delete` | Requires CSRF and an explicit `DELETE` confirmation; removes genome files/index and metadata |

My Genomes is linked in navigation. Analysis links prefill BED mode and the selected genome without running the model. On BED-capable analysis pages, choosing an uploaded reference exposes contig/start/end/strand controls; **Use region** prepares BED text for the existing analysis route. Users can instead paste/upload BED. VCF pages retain their explicit allele inputs; selecting a custom reference never invents a variant or combination.

The management page provides extracted-region JSON and FASTA downloads. JSON retains coordinates, strand and reference identity alongside sequence. Browser download-button execution remains unverified; server responses and the embedded region data were tested.

## Storage and indexing

Private storage defaults to `instance/genomes/`, outside static hosting. A SQLite manifest stores generated `custom-<128-bit random ID>` identifiers, owner, name, creation time, upload status, file sizes, contig metadata and checksums. Uploaded filenames are used only to validate the extension and never become storage paths.

Each ready genome has a generated directory containing:

- `original.fa`: the exact uploaded bytes, with their SHA-256.
- `reference.fa`: validated DNA indexed in uppercase, 60-column lines and LF newlines.
- `reference.fa.fai`: a standard FASTA index, with its own checksum.

The existing `core.genomic_inputs.IndexedFasta` reader is reused for extraction. Its standard FAI format permits a bounded streaming writer without adding a pyfaidx/pysam dependency or changing existing model adapters. Existing analysis FASTA parsing is unsuitable for genome ingestion because it reads bounded sequence batches into memory; it was left unchanged.

Ingestion streams bounded lines, validates FASTA and builds the canonical reference/index without loading a contig or genome into RAM. Standard FASTA first-token contig IDs are preserved in input order; descriptions remain in the original upload. Case, wrapping and newline normalization do not change base positions and are recorded explicitly. There is no silent removal of sequence whitespace, invalid characters, Ns or positions.

Quota capacity is reserved in an immediate SQLite transaction before indexing. Completed, fsynced files are atomically renamed from a private staging directory, then the manifest is marked ready. Normal validation/publication failures remove only that new upload and its reservation. A process killed during ingestion can leave an `uploading` entry; it is not offered for analysis and can be removed from My Genomes before retrying. Upload/indexing is synchronous; no fake progress percentage is displayed.

Extraction holds a shared filesystem lock; deletion takes an exclusive lock. Canonical reference and index hashes are verified on first use and after a file's inode/size/mtime/ctime signature changes, with a bounded in-process verification cache. Hashing streams data rather than loading the reference. The original upload hash is archival metadata; inference uses the canonical reference. Administrators and the local filesystem remain trusted.

## Accepted files and validation

Supported genome files: uncompressed `.fa`, `.fasta`, `.fna`, including multiple contigs and lowercase DNA. Sequence bases are limited to A/C/G/T/N. Headers and contig IDs use ASCII; IDs must contain 1–200 letters, numbers, underscores, dots or hyphens and must be unique. Empty records, preamble sequence, internal whitespace, blank sequence lines, unsupported alphabets, invalid encodings and oversized lines/uploads reject with an actionable error. UTF-8 BOM genome files reject as malformed; BED/VCF upload handling retains its existing BOM normalization.

FASTQ, compressed genomes, VCF-as-genome and raw sequencing reads are unsupported. Duplicate canonical genome content/contig structure is rejected within one owner’s library; other owners’ uploads are never disclosed through deduplication. Different names or header descriptions do not bypass that duplicate policy.

## Resource configuration

Use Flask configuration keys below, or equivalent environment names prefixed with `GRELU_`, such as `GRELU_GENOME_MAX_UPLOAD_BYTES`. `GENOME_STORAGE_ROOT` also accepts `GRELU_GENOME_STORAGE_ROOT`.

| Configuration | Default | Meaning |
|---|---:|---|
| `GENOME_STORAGE_ROOT` | `instance/genomes` | Private root; paths inside Flask static hosting are rejected |
| `GENOME_MAX_UPLOAD_BYTES` | 67,108,864 (64 MiB) | Maximum original reference upload |
| `GENOME_MAX_BASES` | 60,000,000 | Maximum total sequence bases |
| `GENOME_MAX_LINE_BYTES` | 1,048,576 | Maximum FASTA line length; wrap longer lines before upload |
| `GENOME_MAX_CONTIGS` | 1,000 | Maximum contigs per genome |
| `GENOME_MAX_GENOMES` | 5 | Maximum retained or pending genomes per owner |
| `GENOME_OWNER_QUOTA_BYTES` | 268,435,456 (256 MiB) | Original + canonical + index file quota per owner |
| `GENOME_GLOBAL_QUOTA_BYTES` | 1,073,741,824 (1 GiB) | File quota across all owners, including reservations |
| `GENOME_GLOBAL_MAX_GENOMES` | 100 | Global ready/pending entry cap, including small genomes |

All numeric limits must be positive. The upload reservation allows for the original file, canonical wrapping and bounded index/header overhead, so a new upload can be refused before the remaining disk quota is completely full. Manifest overhead and framework temporary multipart spooling are not charged as genome file bytes. The upload route raises its own request-body limit with bounded multipart overhead; the existing 600,000-byte analysis request limit is unchanged. The multipart parser keeps bounded form buffers and spools larger files to temporary disk.

The defaults target local, resource-constrained development, not full human genome hosting. Larger references require increasing upload, base and quota limits together and ensuring enough disk space and request time. Genome files are not downloaded automatically. Existing automatically discovered `hg38-chr11` and explicit installed-reference configuration remain intact.

Region extraction retains the existing limits: 10 records/expanded alleles, 20,000 bases per window, 100,000 input-text bytes and 200,000 extracted bases. BED is zero-based and half-open. Manual coordinates use the same convention. Missing/out-of-range contigs and reversed/empty intervals reject; negative strand is reverse complemented. No region is cropped, padded or resized. Single-window model workflows enforce the model’s actual length.

## Analysis integration

| Workflow | Custom genome support | Required additional input |
|---|---|---|
| Sequence QC | BED or manual region controls; multiple variable-length regions | Explicit coordinates; model choice determines QC compatibility flags |
| Motif Discovery | BED/manual regions, multiple | Motif patterns and discovery settings |
| Standard PWM Motif Scanning | BED/manual regions, multiple | PWM matrices and scoring settings |
| Dataset Overview | BED/manual regions, multiple | No labels inferred from a reference |
| Sequence Design | BED/manual region, exactly one model-length window | Targets, edit range and optimization settings |
| Gradient Attribution | BED/manual region, exactly one model-length window | Output track and display positions |
| Sequence Mutagenesis | BED/manual region, exactly one model-length window | Output track and mutation range |
| Predicted Regulatory Effects | Custom reference in VCF mode | One explicit record with one ALT allele |
| Allele-Specific Regulation | Custom reference in VCF mode | One explicit record with one ALT allele |
| Variant Prioritization | Custom reference in VCF mode | Independent explicit variants, including distinct positions |
| Batch Variant Analysis | Custom reference in VCF mode | Explicit records/ALT alleles; existing CPU and batch limits |
| Multi-Allelic manual comparison | Custom reference in VCF mode | Defined alternatives at one locus, independently evaluated |
| Variant Motif Comparison | Custom reference in VCF mode | One explicit allele, window length and motif matrices |
| Genomic Input preview | Custom BED/VCF extraction and existing transfers | Coordinates or explicit variants; target preview length |

The region detail page offers direct prefill links for the seven BED analysis destinations. When multiple regions are selected, single-window destination links are omitted rather than dropping records. VCF destinations use their existing reference dropdowns and allele editors, since a genome alone does not supply variants.

No direct custom-source mode was added to **Model Comparison** (two model-length/explicit transformation policies), **Motif Simulations** (placement/partner settings) or **Combination Builder** (explicit A/B substitutions). The exported region FASTA can be supplied through their existing DNA input methods, but that manual handoff does not automatically carry genomic provenance. Training/fine-tuning still needs measured labels; benchmark/track pages need numeric tables; curated saturation uses its existing pinned loci/checkpoint. Model Inspector and Model Zoo are not genomic analyses. These workflows are not claimed as integrated.

## Ownership, deletion and reproducibility

Genomes use the existing experiment owner identity: authenticated account or random guest session. Every metadata lookup, contig API, selection, extraction and deletion is owner-checked. Private IDs are not authorization by themselves. Guest genomes are claimed by the account when the guest signs in, matching experiment-history ownership; an old guest session cannot access the claimed genomes. Guest users must retain their browser session. Losing a guest cookie does not grant another session access or automatically delete the stranded data.

Upload, extraction forms and deletion use the existing CSRF protection. Deletion additionally requires typing `DELETE`. Uploaded data is never executed. Generated directories and files stay outside public static hosting; no browser response contains internal storage paths. The app never accepts a client-supplied FASTA filesystem path.

Custom-genome experiments retain the genome ID/name, canonical and original checksums, indexing normalization, contig/start/end/strand, coordinate convention and extracted length. Existing workflow snapshots retain actual sequence inputs, model/checkpoint identity, selected tracks, settings, warnings and effective-input details where those workflows provide them. Full JSON, experiment details and HTML reports show the relevant reference identity/checksum. Existing saved records do not need migration and are not rewritten.

Deleting a source genome leaves saved experiment snapshots and report/JSON exports readable. Reruns requiring that genome fail clearly before inference. An unavailable reference remains selected with an unavailable label in the error form, preventing implicit substitution of a preset reference on the next submission. No alternative reference or demo model is silently selected.

## Test results

These are executed test methods; subcases and repeated verification runs are not added as unique tests.

| Suite | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| New custom-genome lifecycle/security/integration tests | 15 | 0 | 0 |
| Existing lightweight parser/form/builder/motif/transfer tests | 65 | 0 | 0 |
| Existing genomic accessibility integration | 8 | 0 | 0 |
| Existing genomic inference integration | 6 | 0 | 0 |
| Existing batch CSV/VCF compatibility | 5 | 0 | 0 |
| Existing advanced/studio/example regression | 22 | 0 | 0 |
| Local hg38 chr11 extraction regression | 1 | 0 | 0 |
| Real human checkpoint inference | 0 | 0 | 1 |
| Native browser lifecycle suite | 0 | 0 | 1 attempted suite |

New tests cover valid single/multi-contig uploads and exact index/checksum values; malformed/empty/duplicate/invalid-encoding inputs; bytes/bases/line/contig/owner/global limits; upload requests larger than 600 KB without loosening analysis limits; unsafe filenames; owner isolation and authenticated claiming; first/last-base and negative-strand regions; BED files; every genomic reference dropdown; management prefill links; model-length validation; saved provenance; deletion/index cleanup and historical readability; fresh-interpreter persistence; integrity rejection; concurrent quota reservation; and cleanup after a simulated atomic-publication failure.

For numerical consistency, uploaded-reference mutagenesis matched the identical existing DNA/FASTA input **exactly** with the same demo model, track and settings, including replay. Custom VCF pair predictions matched directly supplied reference/alternate DNA predictions exactly. No pretrained model was loaded for those tests; demo results were not represented as biological validation.

The browser runner was attempted with a cached Chromium and memory guards. It returned **SKIP** because Chromium failed during launch (`BrowserType.launch: Target page, context or browser has been closed`). No browser interaction or native download pass is claimed. Production JavaScript region preparation and syntax checks ran separately with DOM doubles.

The complete repository suite was not run. The two previously documented unrelated capitalization assertions in broader exploration/dataset tests were not changed or rerun in this feature pass. `git diff --check` passes. Existing human reference/index files, datasets, checkpoints and production experiment records were not modified.

Reproduce the new tests:

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_custom_genomes.py
```

Optional bounded browser verification, using only already-installed tooling:

```bash
.venv/bin/python tests/run_custom_genome_browser.py
```

## Files added and modified

Added:

- `genome_store.py`: streaming ingestion, FAI creation, checksums, quotas, atomic publication, owner-scoped metadata, integrity leases and deletion.
- `genome_views.py`: My Genomes routes, region selection, contig API, upload-specific request limits and CSRF/confirmation handling.
- `templates/my_genomes.html`, `templates/genome_detail.html`: upload/list/detail/region/delete interface.
- `templates/uploaded_region_controls.html`, `static/uploaded-region.js`: analysis-page contig/coordinate/strand preparation.
- `static/my-genomes.js`: region-mode switching and region JSON/FASTA export.
- `tests/test_custom_genomes.py`, `tests/check_uploaded_region.js`: lifecycle, security, resource and inference checks plus production JS unit execution.
- `tests/run_custom_genome_browser.py`: optional browser lifecycle test with isolated storage and Flask responses.
- `CUSTOM_GENOMES.md`: this implementation report.

Modified in this feature pass:

- `genomic_views.py`: merge only owned ready uploads into the reference registry; integrity-checked extraction; custom identity/length provenance; preview source metadata.
- `core/genomic_forms.py`: validate management links and prefill owned coordinate regions.
- `workbench.py`, `advanced_views.py`, `lab_views.py`, `research_views.py`, `exploration_views.py`: accept the optional management-page BED prefill without running analysis automatically.
- `studio_web.py`: register My Genomes; existing inference logic unchanged.
- `experiment_store.py`: claim guest genomes on sign-in alongside experiments.
- `report_builder.py`, `templates/genomic_result.html`: display genome name/checksum with saved genomic provenance.
- `templates/genomic_controls.html`, `templates/advanced.html`, `templates/genomic_input.html`: distinguish installed/uploaded references, expose region preparation and retain unavailable source IDs.
- `templates/base.html`, `templates/analysis_nav.html`: load region preparation and link My Genomes.
- `static/field-validation.js`: honor explicit per-file byte limits for genome uploads, retaining old defaults for other upload fields.
- `GENOMIC_INPUT_SETUP.md`, `BED_VCF_AUDIT.md`: reflect custom reference availability and link this report.

No changes were made to the existing DNA/FASTA parser, CSV validator, model-loading implementation or model inference workflows. No dependencies, large downloads, commits or pushes were added.

## Manual browser verification and limitations

Restart the development server, then open **My Genomes**. Upload a small multi-contig FASTA, inspect status/contigs/checksums, select a forward and negative-strand region, download both region exports and open Sequence Mutagenesis. Select the intended model, use a matching model-length interval and run. Check Full JSON/history/report, then delete the genome with confirmation. The saved experiment must remain readable and its rerun must fail as missing-source. Repeat in another session/account to verify isolation, and test BED upload plus a VCF page using explicit matching REF/ALT alleles.

Native browser interaction and downloads remain unverified here. Indexing is synchronous; there is no resumable upload, background queue, genome sharing, rename/edit API or automatic recovery of interrupted upload entries. Uploaded references are immutable through the app; replace one by deleting and uploading again. Strict ASCII IDs/ACGTN and the configurable line limit exclude some otherwise legal broader FASTA/IUPAC conventions. No compressed/FASTQ/raw-read support, automatic assembly verification, indel/haplotype inference or universal workflow integration is claimed.

## My Genomes presentation example

**Load example** on the upload page sets the name to `Demo_Genome_01` and populates the existing file input with the bundled `grelu_custom_genome_browser_test.fa` using browser `File` and `DataTransfer`. It does not submit the form; click **Upload and index** separately. All existing validation, indexing, ownership and quota checks still apply.

The deterministic synthetic FASTA contains `chrDemoSmall` (240 bp) and `chrDemoLarge` (2,300 bp), totaling 2,540 bp. The named fixture was not present in the repository, so this small bundled resource was added under `static/examples/`, with an exact Git-ignore exception. Example regions for presentation are `chrDemoSmall:0-200` for the 200 bp demo model, or `chrDemoLarge:100-2214` for a separately selected compatible 2,114 bp model. No model is selected or run by Load example.

`GET /my-genomes/example` supplies the bundled resource URL and an owner-scoped existing-genome link. Duplicate detection compares the bundled canonical checksum with ready genomes, so renaming an existing example does not cause a duplicate. A repeated load still fills the actual file field, explains that the genome is already uploaded and offers **Open already-uploaded example**. Normal duplicate-upload validation remains enforced. Loading failures and unsupported file-population APIs show feedback and a manual download fallback. Input changes during loading prevent stale results from overwriting user edits.

Changed: `genome_views.py`, `templates/my_genomes.html`, `static/my-genomes.js`, `.gitignore`, and this report. Added: `static/examples/grelu_custom_genome_browser_test.fa`, `tests/test_genome_example.py`, `tests/check_genome_example.js`.

Verification: **5 new tests passed**, covering bundled lengths, rendered controls, file/filename population and change dispatch, repeated/failing/unsupported/stale loads without submission, owner-scoped duplicate links, normal upload/indexing, manual/BED extraction, compatible demo-model mutagenesis, saved JSON and CSRF/validation. **15 existing custom-genome tests passed.** JavaScript was executed with DOM doubles; no browser verification is claimed for the native selected-file display. Existing user genomes and inference logic were not modified. No commit or push was made.

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_genome_example.py
```

## Genome Workspace consolidation

Implemented on 8 December 2026 in the existing uncommitted working tree. **Genome Workspace** is the single primary navigation entry at `/genome-workspace`. It contains **My Genomes**, **Extract Regions** and **Preview & Analyze**, with responsive buttons, labeled panels and keyboard tab navigation (Left/Right/Home/End). The previously removed explanatory paragraphs under Load Example remain removed.

The implementation was preceded by inspection of Git status, both page controllers/templates/scripts, reference registration, upload/index services, genomic form adapters, transfer storage, navigation, documentation and existing tests. The preservation checklist covered upload/example handling, owner isolation, indexing/quotas, installed-reference discovery, manual/BED/VCF extraction, strand/length validation, every existing transfer destination, downloads, legacy URLs, saved provenance, deletion and reruns. Storage and inference modules were not rewritten.

### Route compatibility

| Route | Current behavior |
|---|---|
| `GET /genome-workspace` | New unified workspace; library section initially selected |
| `GET /genomic-input` | Same workspace; extraction section initially selected |
| `GET /my-genomes` | Same workspace; library initially selected |
| `POST /my-genomes` | Original CSRF/upload/streaming validation/indexing service and upload-specific request limits; successful 303 still opens `/my-genomes/<id>` |
| `GET /my-genomes/<id>` | Owner-checked workspace with that reference selected, extraction section open, and its metadata/deletion inspector in My Genomes |
| `POST /my-genomes/<id>` | Original manual/BED request contract retained; extracted results, original JSON/FASTA controls and analysis buttons appear within the workspace preview panel |
| `GET /my-genomes/<id>/contigs` | Original owner-checked metadata API retained |
| `POST /my-genomes/<id>/delete` | Original owner/CSRF/typed-confirmation checks and cleanup; redirect still returns to `/my-genomes` |
| `GET /my-genomes/example` | Original owner-scoped example/duplicate metadata API retained |
| `POST /genomic-input/preview` | Original preview API, extended with explicit manual coordinates and optional exact BED length |
| `POST /genomic-input/transfer` | Original revalidated, session-bound QC/pair/batch transfer API retained |
| `GET /genome-workspace/references/<id>/contigs` | Shared installed/uploaded contig selector metadata; uploaded references delegate to the existing owner-checked API |

No legacy POST endpoint is redirected before handling its request. Bookmarks and existing saved analysis forms retain their endpoints. Existing page-template names remain thin compatibility aliases to the shared workspace template. APIs never return private FASTA paths.

### Shared components and behavior

`genome_workspace.py` builds owner-scoped presentation context, installed-reference status/size/contigs and public metadata without model execution or full-reference loading. Installed references are visibly separate from uploads; their assembly/checksum labels remain supplied metadata rather than newly claimed assembly verification. Installed references have no deletion controls. Uploaded inspectors retain name, ID, status, contigs, canonical/original checksums and normalization.

The shared workspace template includes one upload/library component, one reference/manual/BED/VCF extraction form, one inspector and one live preview/export/transfer component. A small compatibility preview handles responses to original detail-page POSTs without displaying a second active preview. Analysis pages keep their specialized coordinate controls. Both old and unified manual requests serialize coordinates through `manual_region_text`, then use the existing `normalize_genomic_input`, indexed FASTA reader and BED/VCF extractors.

Manual coordinates and BED use zero-based, half-open positions. Strand `-` is reverse complemented; names and genomic coordinates are retained. Empty optional BED length preserves each interval exactly; an explicit length enforces equality and never resizes DNA. VCF requires a window length, retains standard header/SNV/REF validation and independently expands ALT alleles. The existing 10-record/allele, input-byte, per-window and total-extracted-base limits remain enforced. Selecting a genome alone never creates an allele.

Preview shows source identity, assembly/source labels, sequence IDs/names, coordinates, strand/length and reference/alternate DNA as applicable. Uploaded identity/checksums/normalization and genomic provenance remain in JSON. FASTA, JSON and CSV exports use the existing download controller. No preview inference or experiment is created; run at the destination to save.

BED/manual destinations are Sequence QC, Motif Discovery, standard PWM Scanning, Dataset Overview, Sequence Design, Gradient Attribution and Sequence Mutagenesis. The last three are offered only for a single interval and enforce the selected model's length on submission. Their prefill adapter now validates installed references too, alongside owner-scoped uploads. VCF retains its existing selected-pair Predicted Regulatory Effects and complete Batch Variant Analysis transfers. No new unsupported transfer destination or inferred mutation combination was added. Every transfer prefills inputs without running the model; destination submission revalidates coordinates and saves genomic provenance.

Tabs hide/show existing DOM panels; switching tabs preserves pasted text, selected files, coordinates, reference and preview. The selected reference is recorded in the URL when it changes. Refresh retains that reference and the tab URL fragment; unsaved coordinate text, native file selections and previews are not persisted in browser storage. Refresh/re-entry may require re-entering those inputs. Export before leaving if needed. This avoids retaining private sequences in browser storage.

### Load Example

The same bundled `grelu_custom_genome_browser_test.fa` is reused: `chrDemoSmall` 240 bp plus `chrDemoLarge` 2,300 bp, total 2,540 bp. Load Example populates `Demo_Genome_01` and the actual native file input using `File` and `DataTransfer`, dispatches field changes and shows feedback. The separate **Upload Genome** button submits to the unchanged upload service. Owner-scoped duplicate links, normal duplicate validation, failure feedback and manual-download fallback remain intact. The existing small BED/VCF region example is separately labeled **Load region example**.

Presentation intervals: `chrDemoSmall:0–200` for the explicitly selected 200 bp demo model; `chrDemoLarge:100–2214` for an explicitly selected compatible 2,114 bp model. Reverse-strand extraction and BED regions use the same fixture. No model or checkpoint is selected/downloaded by loading an example or rendering the workspace.

### Files in this consolidation pass

Added:

- `genome_workspace.py` — shared presentation context.
- `templates/genome_workspace.html`, `genome_library.html`, `genome_inspector.html`, `genome_extract_form.html`, `genome_preview.html`, `genome_legacy_preview.html` — shared interface components.
- `static/genome-workspace.js` — tabs, keyboard access, reference/contig selection and input-mode state.
- `tests/test_genome_workspace.py`, `tests/check_genome_workspace.js`, `tests/check_genome_preview.js` — real Flask-page/service/integration tests and production JavaScript execution with DOM doubles.

Modified:

- `genome_views.py`, `genomic_views.py`, `core/genomic_forms.py` — shared rendering, contig metadata, manual preparation and installed BED destination prefills; secure original endpoints retained.
- `templates/my_genomes.html`, `genome_detail.html`, `genomic_input.html` — compatibility aliases.
- `templates/analysis_nav.html`, `uploaded_region_controls.html` — consolidated navigation and management destination.
- `static/my-genomes.css`, `my-genomes.js`, `genomic_input.js` — scoped spacing/layout, upload button feedback, preview and transfer integration.
- `tests/test_genome_example.py`, `test_genomic_accessibility.py` — shared-template and intentional new-navigation/manual-mode expectations.
- `tests/run_custom_genome_browser.py`, `run_genomic_accessibility_browser.py` — updated bounded browser scenarios/selectors.
- `CUSTOM_GENOMES.md`, `GENOMIC_INPUT_SETUP.md`, `BED_VCF_AUDIT.md` — current interface and verification report.

Existing uncommitted changes were retained. No storage, model/checkpoint, inference, experiment database or underlying DNA/FASTA/CSV parser change was made in this pass. No commit or push was made.

### Executed verification

| Verification | Pass | Fail/error | Skip |
|---|---:|---:|---:|
| New workspace test methods | 8 | 0 | 0 |
| Existing relevant custom-genome, example, genomic parser/form/transfer, accessibility, inference, batch CSV/VCF, analysis, history/naming and local chr11 regressions | 112 | 0 | 1 |
| Total selected unittest run | 120 | 0 | 1 |
| Optional native browser suite attempt | 0 | 0 | 1 |

The unit-test skip is opt-in real Genentech checkpoint inference, conserving WSL memory. Synthetic demo inference verified numerical equality, saved JSON, deletion/history preservation and missing-reference replay rejection. The bundled 200 bp and 2,114 bp regions were extracted; no human-checkpoint inference is claimed. Existing CSV and FASTA regressions passed. This was the relevant selected suite, not every repository test.

Production JavaScript checks cover actual upload file/filename population, duplicate/error cases, tab switching without loss of form values, keyboard navigation, manual/BED/VCF enabled/required fields, contig population, preview submission, destination visibility/navigation, JSON/FASTA/CSV generation, transfer payloads and failure feedback. These checks use DOM doubles and are not browser passes.

Cached Chromium was attempted via `tests/run_custom_genome_browser.py`; it failed during launch with `BrowserType.launch: Target page, context or browser has been closed`. **Native browser interaction, visual/responsive layout and browser-managed downloads remain unverified (SKIP).** JavaScript syntax and `git diff --check` pass.

Run the new focused suite:

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_genome_workspace.py
```

Manual browser checklist: restart Studio; open Genome Workspace; Load Example and confirm its filename; click Upload Genome; inspect contigs/checksums; extract `chrDemoSmall:0–200` forward and reverse, then two BED intervals; switch between Extract Regions and Preview & Analyze and confirm inputs remain; download JSON/FASTA; open Sequence Mutagenesis, explicitly choose the demo model and a small mutation range, run and inspect history/provenance. Separately preview VCF with matching REF and explicit ALT, transfer to pair/batch, and confirm alleles. Delete only the synthetic example with `DELETE`; its saved experiment should remain readable and its genomic rerun should report the missing reference.
