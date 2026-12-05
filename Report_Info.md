# gReLU Studio — Project Report Information

> **Purpose of this file:** A detailed source document for preparing the final project report. It follows the report structure shown in the supplied reference pages. The final report may shorten, combine, or reorder sections as required by the institution's formatting rules.

## Suggested report organization

1. Introduction
2. Literature Survey
3. Proposed Model
4. Implementation
5. Results and Discussion
6. Testing
7. Conclusion and Future Scope
8. References

---

## Front matter

### List of Figures

The final report should generate this list automatically if possible. The following figures are recommended:

| Figure | Suggested caption | What the figure should show |
|---|---|---|
| Figure 3.1 | gReLU Studio system architecture | [A layered diagram showing the browser interface connected to Flask routes, validation and workflow handlers, the gReLU/PyTorch model adapter, numerical utilities, persistence, jobs, and exported results.] |
| Figure 3.2 | gReLU Studio use-case diagram | [A use-case diagram showing a user interacting with sequence prediction, quality control, variant analysis, motif analysis, model management, training, experiment history, and report export.] |
| Figure 3.3 | gReLU Studio system flow | [A flowchart showing model selection, example or file upload, input validation, sequence encoding, model execution, result calculation, visualization, experiment saving, and export.] |
| Figure 4.1 | Application home/workspace screen | [A screenshot showing the running gReLU Studio interface, navigation, model selection, and the available analysis workflow cards.] |
| Figure 4.2 | Sequence prediction workflow | [A screenshot showing a valid DNA input loaded into the Sequence Prediction page before execution.] |
| Figure 4.3 | Prediction results | [A screenshot showing predicted track scores, output-bin/profile information, diagnostics, and an export or report control.] |
| Figure 4.4 | Variant-effect comparison | [A screenshot showing reference and alternate sequences, the detected change, per-track score differences, and the interpretation panel.] |
| Figure 4.5 | Sequence quality-control results | [A screenshot showing sequence length, GC content, unknown-base count, model-length compatibility, and validation messages.] |
| Figure 4.6 | Attribution or mutagenesis visualization | [A screenshot showing an importance plot or heatmap that identifies positions whose bases influence the model output.] |
| Figure 4.7 | Training progress and checkpoint | [A screenshot showing a training job's status, epoch metrics, best epoch, loss values, and the saved/registered model result.] |
| Figure 4.8 | Experiment history and report export | [A screenshot showing saved experiments, metadata, rerun/open controls, and downloadable JSON/HTML output.] |
| Figure 5.1 | Results screen for a selected analysis | [A screenshot showing the completed result view with tables, plots, diagnostics, and the selected model identity.] |
| Figure 6.1 | Unit-testing evidence | [A screenshot or terminal capture showing the unit-test command and passing test summary.] |
| Figure 6.2 | Integration-testing evidence | [A screenshot showing a Flask workflow test exercising input parsing, model execution, result processing, and persistence.] |
| Figure 6.3 | User-acceptance testing evidence | [A screenshot showing a user completing a representative workflow from example loading to exported result.] |
| Figure 6.4 | Performance-testing evidence | [A chart or table showing runtime and memory for representative CPU workflows and clearly identifying the tested hardware.] |

### List of Tables

| Table | Suggested caption | Contents |
|---|---|---|
| Table 1.1 | Project objectives | Objective, motivation, expected project contribution, and success indicator. |
| Table 1.2 | Technology stack | Layer, technology, and role in the application. |
| Table 3.1 | User roles and use cases | User type, workflow, input, and expected output. |
| Table 4.1 | Implemented feature catalogue | Workflow, route/page, computation, output, and boundary. |
| Table 5.1 | Representative result metrics | Workflow, metric, observation, and interpretation. |
| Table 6.1 | Testing strategy | Test level, target, method, and evidence. |
| Table 6.2 | Resource measurements | Hardware, model/input, runtime, memory, and notes. |
| Table 7.1 | Current limitations and future improvements | Limitation, effect, and proposed improvement. |

### List of Abbreviations

| Abbreviation | Meaning |
|---|---|
| AI | Artificial Intelligence |
| API | Application Programming Interface |
| CNN | Convolutional Neural Network |
| CSV | Comma-Separated Values |
| DNA | Deoxyribonucleic Acid |
| FASTA | Text format for nucleotide or protein sequences |
| gReLU | Genentech Regulatory Learning Utilities |
| GPU | Graphics Processing Unit |
| HTML | HyperText Markup Language |
| JSON | JavaScript Object Notation |
| ML | Machine Learning |
| PWM | Position Weight Matrix |
| QC | Quality Control |
| SNV | Single-Nucleotide Variant |
| SQL | Structured Query Language |
| UI | User Interface |
| VCF | Variant Call Format |
| WSGI | Web Server Gateway Interface |

---

# 1. Introduction

## 1.1 Problem statement

Regulatory genomics investigates how DNA sequence influences biological activity such as chromatin accessibility and gene regulation. Modern deep-learning models can learn relationships between DNA sequences and measured biological targets, but using these models often requires repeated Python scripting. A user may need to locate a compatible checkpoint, determine the required sequence length, parse FASTA or CSV files, encode DNA, run inference, compare outputs, create visualizations, and manually record model settings and results.

This repeated setup creates several practical problems:

- Users may provide sequences with incorrect lengths, invalid symbols, duplicate identifiers, or inconsistent reference/alternate alignment.
- Different workflows may use different score aggregation and output conventions.
- Results can be difficult to reproduce when model identity, parameters, input files, and software versions are not recorded together.
- Small educational experiments are difficult to demonstrate when every operation requires a separate script.
- Training and interpretation workflows require additional code for progress tracking, checkpoint retention, and result presentation.

The project addresses this problem by providing a local browser-based workbench that integrates selected regulatory sequence workflows behind validated forms and reusable model-aware utilities.

## 1.2 Project objectives

The objectives of gReLU Studio are:

1. Provide a single local interface for selected regulatory DNA analyses.
2. Validate DNA inputs before expensive computation where possible.
3. Display model identity, required input length, output tasks, and workflow constraints.
4. Support prediction, variant comparison, quality control, motif analysis, attribution, and bounded mutagenesis.
5. Demonstrate small-scale training and fine-tuning with progress tracking and checkpoint reuse.
6. Preserve successful experiments with inputs, parameters, model metadata, and outputs.
7. Provide clear exports and reports suitable for review and reproducibility.
8. Remain usable on modest CPU hardware for a college-level demonstration.

## 1.3 Relevance of the problem

The project is relevant because regulatory genomics tools are increasingly dependent on computational models, while many learners and early-stage researchers need accessible ways to understand model inputs and outputs. A workflow-oriented interface can reduce repeated scripting and bookkeeping without hiding the scientific assumptions behind a score.

The application is also relevant from a software-engineering perspective. It combines input validation, model integration, numerical processing, visualization, persistence, background jobs, and testing in one working system. This makes it possible to evaluate both scientific workflow behavior and practical web-application design.

The contribution is an integrated prototype, not a new neural-network architecture or a claim of improved biological prediction accuracy.

## 1.4 Technology stack

| Layer | Technology | Role |
|---|---|---|
| Front end | HTML, Jinja templates, CSS, vanilla JavaScript | Forms, navigation, feedback, tables, plots, downloads |
| Web server | Flask | Routes, sessions, validation, rendering, API-style responses |
| Model execution | gReLU and PyTorch | DNA models, tensors, gradients, training, fine-tuning |
| Numerical processing | Python and NumPy | Encoding, statistics, ranking, motif and PWM calculations |
| Persistence | SQLite and local files | Accounts, experiments, jobs, checkpoints, reports |
| Model distribution | Hugging Face Hub | Revision-pinned downloads and cache discovery |
| Verification | Python `unittest`, Flask integration checks, optional Chromium | Automated and browser-oriented validation |

---

# 2. Literature Survey

**[content already in ppt/docs already made for review 1]**

---

# 3. Proposed Model

## 3.1 Proposed system architecture

gReLU Studio follows a layered architecture. The browser presents the workflow and collects user input. Flask routes perform server-side validation and coordinate the selected operation. Lightweight utilities handle tasks that do not require a neural network, while the model adapter provides a consistent interface for gReLU and PyTorch models. Results are normalized into tables, plots, diagnostics, downloadable files, and saved experiment records.

The architecture separates presentation from computation:

1. **Presentation layer:** templates, styles, JavaScript helpers, forms, and result components.
2. **Application layer:** Flask routes, sessions, validation, workflow dispatch, and user feedback.
3. **Workflow layer:** prediction, variant, attribution, design, motif, research, training, and model-management handlers.
4. **Model layer:** model loading, DNA encoding, forward prediction, gradients, output normalization, and checkpoint handling.
5. **Persistence layer:** SQLite records, local job state, model registry, checkpoints, and reports.

```text
User
  |
  v
Browser UI --> Flask route --> Validation and workflow handler
                                  |                 |
                                  v                 v
                         Numerical utility     Model adapter
                                                      |
                                             gReLU / PyTorch model
                                                      |
                                  +-------------------+------------------+
                                  |                                      |
                           Result visualizations                   Persistence
                                  |                         (experiments, jobs, reports)
                                  v                                      |
                              Exports <----------------------------------+
```

[A system architecture diagram showing the browser UI, Flask application, validation layer, workflow modules, gReLU/PyTorch model adapter, numerical utilities, database, job manager, and exported results.] 

## 3.2 Use-case design

The primary actor is a user who wants to explore regulatory DNA sequence behavior. The user can load examples or upload files, select a compatible model, run a workflow, inspect results, and save or export an experiment.

### Primary use cases

| Use case | User action | System response |
|---|---|---|
| Sequence prediction | Select a model and submit one or more sequences | Validate inputs, run inference, display task scores and diagnostics |
| Sequence QC | Upload FASTA or DNA records | Report length, GC content, unknown bases, and compatibility |
| Variant comparison | Submit reference and alternate sequences | Detect changes, compute score differences, and show affected tracks |
| Variant prioritization | Submit candidate alternatives | Rank candidates by absolute score change per output track |
| Mutagenesis | Choose a sequence or locus and a bounded region | Evaluate permitted substitutions and render a heatmap/table |
| Attribution | Select a sequence and target | Calculate gradient-based contribution scores and top positions |
| Motif analysis | Enter patterns or PWM files | Scan both strands and report positions and scores |
| Model inspection | Select an installed model | Display input length, tasks, backend, device, and metadata |
| Training | Upload labeled sequences and configure a short run | Start a bounded job, show progress, and retain the best checkpoint |
| Experiment management | Save, reopen, rerun, or export an analysis | Store metadata and create a reproducible result record |

[A use-case diagram showing the user connected to prediction, QC, variant analysis, mutagenesis, attribution, motif analysis, training, model inspection, history, and export use cases.] 

## 3.3 System flow design

The general system flow is:

1. The user opens a workflow and selects a model or example.
2. The interface displays the expected input length, output tasks, and constraints.
3. The user loads an example or submits FASTA, CSV, DNA text, or a supported motif file.
4. Browser helpers provide early feedback; server-side validation remains authoritative.
5. The application normalizes accepted sequences and encodes DNA into model-ready tensors.
6. The model adapter loads the selected checkpoint and executes the requested operation.
7. The workflow computes summaries, comparisons, diagnostics, statistics, and plots.
8. The result page displays outputs and provides download/report controls.
9. Successful analyses can be saved in experiment history with model and parameter metadata.

The application uses explicit limits to avoid accidentally starting workloads that are unsuitable for the local machine. Long-running training, fine-tuning, installation, and selected analyses use local background jobs with status polling.

[A system flowchart showing model selection, example/file input, validation, sequence encoding, model execution, result calculation, visualization, experiment saving, and export.] 

## 3.4 Data and model assumptions

DNA is represented using A, C, G, and T; N denotes an unknown base where a workflow permits it. Models may require exact input windows. The built-in demonstration model uses 200 bases, while the supported GM12878 model uses 2,114-base windows.

The model output is conceptually normalized to:

```text
(number of sequences, number of tasks, number of output bins)
```

For workflows that need one score per task, the application generally summarizes output bins using their mean. A plotted profile and a mean score answer different questions and should not be interpreted as interchangeable.

---

# 4. Implementation

## 4.1 Application and interface implementation

The application is started by [run_studio.sh](run_studio.sh) and served by a Flask application. Routes are divided across modules according to workflow families. Shared templates provide navigation, forms, model requirements, feedback messages, result tables, download controls, and report links.

The interface is designed around a repeated workflow pattern:

1. Select a model or load an example.
2. Enter or upload inputs.
3. Review validation and requirements.
4. Submit the computation.
5. Inspect results and diagnostics.
6. Save or export the completed analysis.

The browser improves usability, but it does not replace server-side validation. This prevents a user from bypassing constraints by submitting a request directly.

[A screenshot of the main gReLU Studio workspace showing navigation, model selection, example loading, workflow cards, and input controls.] 

## 4.2 DNA input validation and preprocessing

Input validation checks include:

- Accepted DNA symbols and case normalization.
- Empty records and blank FASTA identifiers.
- Duplicate identifiers where uniqueness is required.
- Sequence-length compatibility with the selected model.
- Unknown-base counts and GC content.
- Reference/alternate alignment for variant workflows.
- CSV field presence, text preservation, and row limits.
- Workflow-specific limits on number of records, positions, motifs, or bases.

The application parses wrapped FASTA lines and normalizes permitted ASCII edge whitespace. It does not silently convert an incompatible input into a different scientific question. Any explicit transformation policy, such as a demo padding policy, should be shown in the result metadata.

## 4.3 Sequence encoding

Accepted bases are converted into a four-channel representation suitable for convolutional models. Each position is represented by a one-hot vector for A, C, G, or T. Unknown bases are handled according to the selected workflow's policy and are reported in quality-control output.

The preprocessing layer also supports reverse complementation, GC calculation, deterministic shuffling for controls, and conversion between user-facing sequence records and model tensors. These operations are centralized so that prediction, variant, attribution, and testing workflows use consistent behavior.

## 4.4 Model adapter and inference

The model adapter hides differences between the built-in PyTorch demonstration model and supported gReLU checkpoints. It is responsible for:

- Loading the selected model and device configuration.
- Reading model metadata such as input length and task names.
- Encoding sequences and constructing tensors.
- Running forward prediction.
- Normalizing supported output shapes.
- Computing reverse-complement or randomized controls where requested.
- Providing gradients for attribution workflows.
- Recording model identity, revision, and fallback information where available.

The built-in demonstration model is a compact CNN with two convolutional feature layers and a task-output layer. Its initial weights are untrained. The pretrained GM12878 workflow uses the published checkpoint and should be described using the publisher's model documentation rather than as a newly trained model in this project.

[A screenshot of the Model Inspector page showing model name, backend, device, input length, output tasks, and checkpoint metadata.] 

## 4.5 Prediction and variant workflows

Sequence prediction returns task-level scores and, where supported, profile information. Variant workflows use aligned reference and alternate sequences. A typical effect is calculated as:

```text
effect = alternate_score - reference_score
```

The sign indicates the direction of the model score change under that model and target definition. It is not automatically a biological, clinical, or causal conclusion.

Variant prioritization ranks supplied candidates by absolute effect within each track. Multi-allelic and allele-specific workflows compare multiple user-supplied sequences without inferring population phasing or discovering variants from a genome-wide source.

[A screenshot showing a reference sequence, an alternate sequence, the detected base change, per-track predictions, and alternate-minus-reference effects.] 

## 4.6 Quality control and research utilities

Sequence QC reports the properties most likely to cause an invalid or misleading run: sequence length, GC fraction, unknown-base count, duplicate identifiers, and model-window compatibility. It does not certify that a sequence is biologically appropriate.

Research utilities provide descriptive dataset summaries, correlation and error metrics, binary classification metrics, and track comparisons. These utilities operate on supplied values and do not automatically establish a held-out biological evaluation protocol.

[A screenshot showing a QC result table with record identifiers, sequence length, GC content, unknown bases, validation status, and explanatory messages.] 

## 4.7 Interpretation and perturbation

The project implements several bounded interpretation workflows:

- **Local mutagenesis:** substitute allowed bases at selected positions and compare outputs.
- **Saturation scan:** evaluate a fixed set of alternatives in a curated context.
- **Attribution:** calculate corrected gradient × input contributions and identify high-magnitude positions.
- **Shuffled controls:** compare a result with deterministic shuffled-input baselines.
- **Greedy design:** propose single-base changes that improve a selected objective within a strict budget.

These methods provide different views of model behavior. A gradient highlights local sensitivity, while mutagenesis measures the effect of explicit sequence replacements. A designed sequence may exploit a model's learned correlations and requires independent validation.

[A heatmap or attribution plot showing nucleotide positions on the x-axis, bases on the y-axis, and positive/negative model contribution values.] 

## 4.8 Motif and PWM analysis

Exact motif scanning checks supplied patterns on both strands. PWM scanning calculates position-dependent scores from supported matrix formats and reports hit coordinates and scores. K-mer enrichment provides a small exploratory comparison against shuffled backgrounds.

Motif results should be presented as computational observations. A motif hit or high PWM score does not prove transcription-factor binding, regulatory activity, or biological causality.

[A screenshot showing motif/PWM input, strand-aware hits, positions, scores, and a visual summary of the strongest matches.] 

## 4.9 Training and fine-tuning

The training workflow accepts a bounded labeled dataset and runs a real PyTorch optimization loop. It records configuration, epoch metrics, validation information where available, the best checkpoint, and model registration metadata.

The current prototype is deliberately limited. Suitable training examples should have distinct sequence identifiers, valid DNA, compatible lengths, and numeric labels. Training on synthetic GC-fraction labels demonstrates data loading and optimizer behavior; it does not demonstrate biological learning.

Fine-tuning updates a selected installed model under explicit parameter and input-size limits. Saved artifacts may depend on the base checkpoint and architecture specification, so a fine-tuned file should be accompanied by its provenance metadata.

[A screenshot showing a training job progressing through epochs, loss values, best epoch, completion status, and checkpoint registration.] 

## 4.10 Jobs, persistence, and reports

Long-running work uses local worker threads and status polling. Job states include queued, running, complete, and failed. The current implementation serializes model-heavy work with a shared lock and does not provide distributed scheduling or durable resume after process restart.

SQLite stores local accounts and experiment snapshots. A saved experiment can include the workflow, parameters, model identity, input metadata, outputs, diagnostics, and links to generated artifacts. Reports are rendered as standalone HTML and can be printed to PDF by the user.

[A screenshot showing the experiment-history page with saved records, metadata, reopen/rerun controls, and report/export actions.] 

---

# 5. Results and Discussion

## 5.1 Functional results

The prototype demonstrates an end-to-end workflow from input preparation to model output and export. Representative successful behaviors include:

- Valid sequence examples can be loaded into the relevant forms.
- Invalid characters, incompatible lengths, malformed records, and unsupported combinations are rejected with explanatory feedback.
- Supported models produce task-level predictions and workflow-specific comparisons.
- Variant pages identify supplied changes and calculate score differences.
- Motif and PWM utilities return strand-aware matches and scores.
- Training and fine-tuning can create and retain bounded checkpoints when the required environment and memory are available.
- Completed experiments can be reopened and exported with associated metadata.

The exact evidence level differs by workflow. Automated checks, browser checks, pretrained-checkpoint checks, and measured-data benchmarks must be reported separately rather than combined into one unsupported accuracy claim.

## 5.2 Results presentation guidance

For each result table or figure, report:

1. The selected model and revision, if applicable.
2. The input type, length, and source of the sequences.
3. The output task or track being discussed.
4. The score definition and aggregation convention.
5. The control or baseline used.
6. Any synthetic labels, constructed variants, exclusions, or missing data.
7. The computational environment and relevant resource limits.

### Suggested results table

| Workflow | Input | Output shown | Interpretation to include |
|---|---|---|---|
| Sequence prediction | Matching FASTA records | Task scores and profiles | Scores are model outputs for the selected target. |
| Variant comparison | Reference/alternate pair | Per-track deltas | Delta is alternate minus reference under the selected model. |
| QC | Valid and invalid examples | Length, GC, unknowns, status | Validation behavior, not biological certification. |
| Attribution | One model-compatible sequence | Position/base contributions | Model sensitivity, not proof of mechanism. |
| Training | Small labeled CSV | Loss history and checkpoint | Pipeline execution; synthetic labels require careful qualification. |
| Motif/PWM | Pattern or matrix plus sequence | Hits and scores | Computational matches; not binding evidence. |

## 5.3 Discussion

The principal achievement is workflow integration. A user can move from a model-aware input form to a documented result without writing a separate script for each operation. Centralized preprocessing reduces inconsistent behavior between pages, while experiment persistence improves traceability.

The project also demonstrates why software correctness and biological validity must be separated. A workflow may parse inputs correctly, match an independent numerical calculation, and produce a valid checkpoint while still requiring biological benchmarking before its predictions can support a research conclusion.

The bounded CPU design is appropriate for a prototype and classroom demonstration, but it limits the size of datasets, mutation scans, model architectures, and concurrent jobs. The next stage should prioritize reproducible dependency setup and biological evaluation before adding many more interface features.

[A results dashboard showing a completed analysis, its score table, visual output, model metadata, runtime information, and export controls.] 

---

# 6. Testing

## 6.1 Unit testing

Unit tests target small deterministic components independently of the browser. Suitable targets include:

- DNA validation and normalization.
- FASTA/CSV parsing.
- Reverse complementation and one-hot encoding.
- GC and unknown-base calculations.
- Score aggregation and variant-delta formulas.
- PWM parsing and scoring.
- Metric calculations.
- Model metadata and registry validation.

The objective is to verify that a small input produces the expected small output and that invalid inputs fail at the correct boundary.

[A terminal screenshot showing the unit-test command, discovered test count, and passing status.] 

## 6.2 Integration testing

Integration tests exercise multiple components together through Flask handlers or isolated application requests. Examples include:

- Uploading a FASTA file and receiving a QC result.
- Loading an example and running a prediction.
- Running a reference/alternate comparison through the model adapter.
- Starting a training job and checking its persisted checkpoint metadata.
- Saving an experiment and reopening its report.
- Verifying that invalid input is rejected before model execution.

Integration evidence should identify whether a real checkpoint, a demo model, synthetic data, or a mocked dependency was used.

[A test-output screenshot showing an integration workflow from HTTP request through validation, computation, persistence, and response verification.] 

## 6.3 User-acceptance testing

User-acceptance testing verifies that a user can complete representative workflows through the browser. A useful acceptance case includes:

1. Open a specified page.
2. Select a specified model.
3. Load or upload a named fixture.
4. Perform the requested action.
5. Verify visible output, warning text, and controls.
6. Confirm that the exported or saved artifact contains expected metadata.

The repository retains phase-based acceptance evidence under [Testing/testing-phase-2/input-output/](Testing/testing-phase-2/input-output/). Historical results are partial; they should be reported with their date, fixture, environment, and known skipped or unfinished cases.

[A browser screenshot showing a user completing one representative workflow and viewing the expected result page.] 

## 6.4 Performance testing

Performance testing should measure runtime and peak memory for representative workflows on a named machine. Results should distinguish model execution time from input preparation, report generation, and browser overhead.

Recommended measurements include:

- 200-base demo prediction.
- 2,114-base pretrained prediction, if the checkpoint is installed.
- A small mutagenesis or attribution run.
- One short training job.
- One fine-tuning job with a documented batch size.

Performance numbers are environment-specific. They must not be presented as universal hardware requirements without repeated measurements.

[A performance chart comparing runtime and peak memory for selected workflows, with the hardware and model configuration written in the figure caption.] 

## 6.5 Test commands

```bash
# Lightweight example-loading checks
OMP_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_example_loading.py -v

# Broader regression suite
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
.venv/bin/python -m unittest discover -s tests -v

# Optional cached-checkpoint workflow
.venv/bin/python tests/smoke_trained.py --fine-tuning
```

## 6.6 Testing limitations

The test evidence does not certify every model, operating system, browser size, dataset, or deployment configuration. Synthetic fixtures verify software behavior and should not be described as proof of biological accuracy. Measured-data benchmarks require their own provenance, exclusion, and split documentation.

---

# 7. Conclusion and Future Scope

## 7.1 Conclusion

gReLU Studio demonstrates a practical way to organize selected regulatory-sequence analysis tasks in a local web workbench. It integrates model-aware input validation, sequence prediction, variant comparisons, interpretation utilities, motif analysis, bounded training, experiment persistence, and report/export functions.

The project contribution is primarily integration and usability. It reduces repeated scripting and bookkeeping for selected workflows while keeping the model, input, and output assumptions visible. The implementation also shows how a scientific prototype can combine a web interface, numerical methods, deep-learning execution, background jobs, persistence, and layered testing.

The results should be interpreted within the prototype boundary. The default demonstration model is untrained, many fixtures are synthetic, workloads are limited, and biological conclusions require independent evaluation. These limitations are part of the project's honest scope rather than evidence that the software workflow is complete.

## 7.2 Future scope

Future development can proceed in the following order:

1. Create a smaller portable dependency specification and complete fresh-machine setup validation.
2. Finish pending browser acceptance scenarios and improve mobile behavior.
3. Add chromosome-aware biological benchmarks, baselines, and held-out evaluation.
4. Replace local-only worker threads with durable jobs, cancellation, timeouts, and resumability.
5. Add explicit GPU support and measured batching/memory controls.
6. Introduce genome-aware BED/VCF inputs, assembly checks, and clearer indel policies.
7. Expand model compatibility reporting and portable checkpoint bundles.
8. Add stronger attribution, motif-discovery, uncertainty, and calibration methods.
9. Add production-oriented authentication, email delivery, roles, auditing, and deployment documentation.

The most valuable immediate improvement is not simply adding more menu items. It is completing reproducible setup and evaluation so that each supported workflow has clear evidence, known boundaries, and an appropriately qualified scientific interpretation.

---

# References

Use the specific source that supports each scientific or technical claim in the final report.

1. [gReLU documentation](https://genentech.github.io/gReLU/)
2. [gReLU source repository](https://github.com/Genentech/gReLU)
3. [GM12878 DNase model card](https://huggingface.co/Genentech/GM12878_dnase-model)
4. [gReLU Model Zoo collection](https://huggingface.co/collections/Genentech/grelu-model-zoo)
5. [PyTorch documentation](https://pytorch.org/docs/stable/)
6. [Flask documentation](https://flask.palletsprojects.com/)
7. [Hugging Face Hub documentation](https://huggingface.co/docs/huggingface_hub/)
8. [JASPAR documentation](https://jaspar.elixir.no/docs/)
9. [MEME motif-file specification](https://meme-suite.org/meme/doc/meme-format.html)
10. [Project example inputs](test-inputs/README.md)
11. [Project demo guide](Md_files/DEMO_GUIDE.md)
12. [Project testing-phase evidence](Testing/testing-phase-2/input-output/README.md)

Before submission, add the project authors, institution, supervisor, software versions, dataset citations, and applicable third-party licenses required by the department or publisher.
