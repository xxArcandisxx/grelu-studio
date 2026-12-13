# gReLU Studio

> A local, browser-based workbench for regulatory DNA sequence analysis and small-scale model development.

**Phase 4:** Dataset Overview now includes Dataset Splitting & Leakage Detection. See [supported inputs, algorithms, exports and test results](PHASE4_DATASET_SPLITTING.md). The [prepared-training extension](PHASE4_TRAINING_INTEGRATION.md) connects saved splits to training while preserving held-out boundaries and requiring explicit FASTA labels.

**Phase 5:** Benchmark Evaluation includes Biological Evaluation with saved prediction matching, regression/raw-score ranking metrics, bounded confidence intervals and reproducible reports. See [input contracts, provenance, tests and limitations](PHASE5_BIOLOGICAL_EVALUATION.md).

**Temporary website availability:** Biological Evaluation is disabled by default through `ENABLE_BIOLOGICAL_EVALUATION = False` in [feature_flags.py](feature_flags.py). `/research/benchmark` displays Standard Benchmark Evaluation directly; the mode selector, biological inputs and biological examples are omitted. Biological submissions, prediction-source APIs, held-out prediction requests, biological CSV exports and saved biological experiment detail/JSON/report/replay access return 404. Biological records are excluded from history searches, counts, pagination and workflow choices; their stored data is retained. Rename/delete/name-prompt requests for those records also return 404. Standard Benchmark and other workflows remain available.

To restore the existing workflow, set that constant to `True` and restart the application. An explicit Flask configuration value `app.config['ENABLE_BIOLOGICAL_EVALUATION'] = True` can also enable it; configuration overrides the module default. No database migration or feature rewrite is needed. The backend, JavaScript, templates, fixtures, tests and Phase 5 documentation remain in place.

Feature-gate verification uses temporary databases and Flask test clients, with no browser, model inference or training. The selected lightweight regression run passed **138 tests, with 0 failures/errors and 0 skipped**, including both flag states, unchanged saved rows, biological access rejection, Standard Benchmark regression/binary examples, metrics and exports, history, dataset splitting and prepared training. Model-library imports were forbidden and neither `torch` nor `grelu` was loaded.

gReLU Studio brings selected gReLU and PyTorch workflows into one Flask application. It helps users prepare and validate DNA sequences, run supported models, compare variants, inspect model explanations, explore motifs, train small models, and export reproducible results.

This repository contains a **college-project prototype**. It is intended for learning, demonstrations, and bounded exploratory analysis—not as a replacement for the gReLU package, a genome-scale production platform, or a clinically validated system.

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Using the application](#using-the-application)
- [Models and data](#models-and-data)
- [Repository structure](#repository-structure)
- [Testing](#testing)
- [Limitations](#limitations)
- [Roadmap](#roadmap)
- [Documentation](#documentation)
- [References](#references)

## Features

### Sequence analysis

- Sequence prediction and model inspection
- Reference/alternate variant effects
- Allele-specific and multi-allelic comparisons
- Variant prioritization
- Sequence quality control (length, GC content, and unknown bases)
- Saturation mutagenesis and local in-silico mutagenesis
- Gradient × input attribution
- Bounded greedy sequence design

### Motifs and numerical utilities

- Exact motif matching on both strands
- Exploratory k-mer enrichment
- JASPAR/MEME-style PWM scanning
- Motif replacement and simulation
- Dataset summaries and regression/classification metrics
- Model comparison and shuffled-input controls

### Model development and reproducibility

- Small regression training and bounded fine-tuning
- Local model registration and inspection
- Background jobs with progress tracking
- SQLite experiment history
- JSON/CSV/FASTA/checkpoint exports and standalone HTML reports
- Bundled examples for demo and pretrained-model workflows

## Architecture

```text
Browser (HTML/Jinja/JavaScript)
            |
         Flask routes
            |
  validation + workflow handlers
       /              \
Numerical utilities   Model adapter
                         |
                 gReLU / PyTorch
                         |
              results, reports, exports
```

| Layer | Technology | Responsibility |
|---|---|---|
| Web UI | Flask, Jinja, HTML, CSS, vanilla JavaScript | Forms, navigation, feedback, plots, downloads |
| Model execution | gReLU and PyTorch | Checkpoint loading, inference, gradients, optimization |
| Numerical processing | Python and NumPy | Encoding, statistics, ranking, motif/PWM calculations |
| Persistence | SQLite and local files | Accounts, experiments, jobs, checkpoints, reports |
| Distribution | Hugging Face Hub | Revision-pinned model downloads and cache discovery |

## Requirements

- Linux or WSL is the tested environment.
- Python **3.14** is used by the current environment.
- A local virtual environment with project dependencies installed.
- Optional: a cached `Genentech/GM12878_dnase-model` checkpoint for pretrained demonstrations.
- Optional: Chromium/Playwright for browser acceptance checks.

`requirements-lock.txt` is an environment snapshot, not a portable minimal lockfile. It contains hardware- and checkout-specific entries; review it before using it on another machine.

## Quick start

If the repository's existing environment is available:

```bash
bash run_studio.sh
```

Then open <http://127.0.0.1:5000/>. To use another local port:

```bash
PORT=5008 bash run_studio.sh
```

Open <http://127.0.0.1:5008/>.

### Creating an environment

For a comparable Python 3.14 environment:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
```

Install dependencies appropriate for the target operating system and CPU/GPU from the [official PyTorch selector](https://pytorch.org/get-started/locally/), then install the compatible gReLU and project dependencies. Fresh-machine portability is not yet exhaustively verified.

### Optional pretrained-model configuration

The launcher can use the pinned local checkpoint discovered in the cache. It does not download weights during startup. A trusted checkpoint can also be configured explicitly:

```bash
GRELU_HUMAN_CHECKPOINT=/absolute/path/to/model.ckpt \
GRELU_HUMAN_INPUT_LENGTH=2114 \
GRELU_HUMAN_MODEL_ID='Genentech GM12878 DNase' \
PORT=5008 bash run_studio.sh
```

Other useful settings include `GRELU_SECRET_KEY`, `GRELU_TRAIN_BATCH_SIZE`, `GRELU_DISPLAY_TIMEZONE`, and `GRELU_HTTPS`. See [run_studio.sh](/home/akshadha/Desktop/GRELU-Studio/run_studio.sh) and the application configuration for the complete list.

## Using the application

1. Start the server and open its local URL.
2. Select a model or load a bundled example.
3. Check the displayed input length and task requirements.
4. Run a workflow such as **Sequence Prediction**, **Predicted Regulatory Effects**, **Sequence QC**, or **Motifs**.
5. Review tables, plots, diagnostics, and model identity.
6. Save the completed experiment and export JSON/CSV/FASTA or an HTML report when needed.

For a short demonstration, use the 200-base demo model first, then repeat a prediction or variant comparison with the 2,114-base GM12878 model if its checkpoint is installed. The demo model starts with random weights; its outputs demonstrate software execution and are not biological predictions.

### Example inputs

The [inputs/examples README](/home/akshadha/Desktop/GRELU-Studio/inputs/examples/README.md) describes the supplied examples and expected behavior.

- `inputs/examples/quick-demo-200bp/` contains synthetic inputs for the demo CNN.
- `inputs/examples/trained-model-2114bp/` contains inputs matching the pretrained model window.
- `inputs/examples/new-workflows/` contains additional motif, training, and research fixtures.

Passing format checks does not establish biological validity.

### Lower-level CLI

The lower-level router supports selected workflows such as `info`, `zoo`, `predict`, `vep`, `design`, `scan`, and `attribution`:

```bash
.venv/bin/python engine.py --workflow predict --params path/to/params.json
```

The web application launched by `run_studio.sh` is the primary entry point; CLI parameter schemas vary by workflow.

## Models and data

### Built-in demonstration model

The default model is a compact PyTorch CNN that accepts 200 bases encoded as four DNA channels. Its initial weights are deterministic but untrained. A small training workflow can optimize a one-target version against a supplied CSV, demonstrating the pipeline rather than biological model quality.

### GM12878 DNase model

The supported pretrained example is `Genentech/GM12878_dnase-model`. It uses 2,114-base hg38 sequence windows and predicts a DNase-related target over the central region. The application uses a revision-pinned cache entry and records model identity where possible. Refer to the [official model card](https://huggingface.co/Genentech/GM12878_dnase-model) for the publisher's architecture, training data, and benchmark context.

Published benchmark results belong to the original model and dataset. Running this project on synthetic fixtures verifies integration, not biological accuracy.

The [GM12878 dataset guide](/home/akshadha/Desktop/GRELU-Studio/inputs/datasets/gm12878/README.md) documents the ten-sequence hg38 execution fixture. The separate [biological benchmark guide](/home/akshadha/Desktop/GRELU-Studio/inputs/datasets/gm12878/biological/README.md) documents measured ENCODE DNase and dsQTL evaluation.

## Repository structure

```text
GRELU-Studio/
├── studio_web.py              # Flask application and startup configuration
├── workbench.py               # Prediction, QC, and core workspace routes
├── variant_views.py           # Variant comparison presentation
├── advanced_views.py          # Design, batch, mutagenesis, attribution
├── exploration_views.py       # PWM, simulation, and model comparison
├── research_views.py          # Dataset overview and benchmark utilities
├── lab_views.py               # Training, fine-tuning, motifs, jobs, model zoo
├── core/                      # Models, sequences, statistics, PWM, I/O
├── workflows/                 # Reusable computational handlers
├── templates/                 # Jinja templates
├── static/                    # CSS, JavaScript, and examples
├── tests/                     # Unit, integration, and optional browser checks
├── scripts/                   # Benchmark and audit helpers
├── inputs/
│   ├── datasets/              # GM12878 samples and evaluation inputs
│   ├── examples/              # Synthetic examples and acceptance fixtures
│   └── references/            # Local genomes and synthetic reference
├── Testing/                   # Phase-based verification evidence
├── Md_files/                  # Supporting project guides and inventories
├── run_studio.sh              # Local launcher
├── engine.py                  # Lower-level workflow CLI
├── pyproject.toml             # Packaging metadata
└── README.md                  # Project overview and usage guide
```

For implementation-specific guidance, start with [the feature inventory](/home/akshadha/Desktop/GRELU-Studio/Md_files/CODEBASE_FEATURE_INVENTORY.md) and [the demo guide](/home/akshadha/Desktop/GRELU-Studio/Md_files/DEMO_GUIDE.md).

## Testing

Run the lightweight example-loading checks:

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_example_loading.py -v
```

Run the broader regression suite when sufficient memory is available:

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
.venv/bin/python -m unittest discover -s tests -v
```

Optional cached-checkpoint check:

```bash
.venv/bin/python tests/smoke_trained.py --fine-tuning
```

Phase-based verification evidence is under [Testing/testing-phase-2/input-output/](/home/akshadha/Desktop/GRELU-Studio/Testing/testing-phase-2/input-output/). Historical evidence is partial and should not be presented as complete certification of every page, model, device, or browser size.

## Limitations

- Workloads are deliberately bounded for local CPU execution.
- The default CNN is untrained; pretrained outputs depend on the selected checkpoint and its training context.
- Synthetic fixtures demonstrate software behavior, not biological accuracy.
- Variant effects, gradients, mutagenesis, and designed sequences are model-dependent signals, not causal or clinical conclusions.
- The application does not provide genome-wide VCF processing, comprehensive indel handling, or arbitrary checkpoint uploads.
- Background jobs use local worker threads; active work is not durably resumed after a restart.
- Model Zoo entries are a fixed catalogue, and broad architecture compatibility is not guaranteed.
- Full mobile, production deployment, email delivery, security hardening, and cross-machine dependency reproducibility remain incomplete.

Do not commit private sequences, passwords, account databases, session keys, or downloaded model assets unless their licensing and handling requirements are understood.

## Roadmap

1. Provide a smaller, portable dependency specification and complete fresh-machine setup checks.
2. Finish the remaining browser acceptance scenarios and improve mobile coverage.
3. Add reproducible biological benchmarks with chromosome-aware splits and baselines.
4. Introduce durable workers, cancellation, resumable jobs, and explicit device selection.
5. Expand genome-aware inputs, model compatibility reporting, and portable checkpoints.
6. Add stronger interpretation and motif-discovery methods with numerical sanity checks.

## Documentation

- [Demo guide](/home/akshadha/Desktop/GRELU-Studio/Md_files/DEMO_GUIDE.md) — presentation walkthrough and interpretation notes.
- [Feature inventory](/home/akshadha/Desktop/GRELU-Studio/Md_files/CODEBASE_FEATURE_INVENTORY.md) — implemented routes and capabilities.
- [Existing test coverage](/home/akshadha/Desktop/GRELU-Studio/Md_files/EXISTING_TEST_COVERAGE.md) — current evidence and verification limits.
- [Manual browser test plan](/home/akshadha/Desktop/GRELU-Studio/Md_files/MANUAL_BROWSER_TEST_PLAN.md) — planned UI checks.
- [Training status](/home/akshadha/Desktop/GRELU-Studio/Md_files/TRAINING_FINETUNING_STATUS.md) — training and fine-tuning behavior.
- [Testing phase overview](/home/akshadha/Desktop/GRELU-Studio/Testing/testing-phase-2/input-output/README.md) — gate reports and evidence.

## References

- [gReLU documentation](https://genentech.github.io/gReLU/)
- [gReLU repository](https://github.com/Genentech/gReLU)
- [GM12878 checkpoint model card](https://huggingface.co/Genentech/GM12878_dnase-model)
- [gReLU Model Zoo](https://huggingface.co/collections/Genentech/grelu-model-zoo)
- [PyTorch documentation](https://pytorch.org/docs/stable/)
- [Flask documentation](https://flask.palletsprojects.com/)
- [Hugging Face Hub documentation](https://huggingface.co/docs/huggingface_hub/)
- [JASPAR documentation](https://jaspar.elixir.no/docs/)
- [MEME motif format](https://meme-suite.org/meme/doc/meme-format.html)

Check upstream licenses before redistributing third-party code, checkpoints, datasets, or generated artifacts. Add project authorship, institutional details, and required acknowledgements before submission or publication.
