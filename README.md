# gReLU Studio

A local web application for regulatory DNA sequence analysis and small-scale model development, built with [gReLU](https://github.com/Genentech/gReLU), PyTorch, and Flask.

Prepare sequences, compare genetic variants, explore model predictions, and train small regression models through a browser interface. Saved experiments retain results, settings, and available model and input provenance for review and export.

The built-in model has untrained weights and is intended for demonstrating the application. Use a compatible pretrained checkpoint for analyses that require learned regulatory signals.

## Contents

- [Features](#features)
- [Getting started](#getting-started)
- [Using the application](#using-the-application)
- [Models and configuration](#models-and-configuration)
- [Inputs and local storage](#inputs-and-local-storage)
- [Project structure](#project-structure)
- [Limitations](#limitations)
- [Contributing](#contributing)
- [License and acknowledgements](#license-and-acknowledgements)

## Features

| Area | Capabilities |
| --- | --- |
| Sequence analysis | Prediction, sequence quality checks, and model inspection |
| Variant analysis | Reference/alternate comparisons, allele-specific analysis, multi-allelic comparisons, and variant prioritization |
| Model interpretation | Gradient × input attribution, saturation mutagenesis, and bounded sequence design |
| Motifs | Exact matching on both strands, exploratory k-mer enrichment, JASPAR/MEME PWM scanning, and motif simulation |
| Genomic inputs | FASTA and labeled CSV inputs, supported BED/VCF workflows, reference genome uploads, and coordinate-based sequence extraction |
| Dataset preparation | Dataset summaries, prepared train/validation/test splits, and exact-sequence, reverse-complement, and compatible genomic-overlap checks |
| Model development | Small regression training, bounded fine-tuning, local model registration, and background job progress |
| Evaluation and exports | Regression/classification metrics, model comparison, experiment history, CSV/JSON/FASTA exports, checkpoints, and HTML reports where supported |

Biological Evaluation is disabled by default. Standard Benchmark Evaluation remains available; the optional workflow is controlled in [feature_flags.py](feature_flags.py).

## Getting started

### Requirements

- Linux or WSL, matching the current development environment.
- Python 3.14, matching the repository's package metadata.
- PyTorch, gReLU, Flask, and their supporting dependencies in a local `.venv`.
- A compatible checkpoint for pretrained-model workflows. The built-in demonstration model needs no downloaded weights.

Memory and compute requirements depend on the model, sequence length, and workflow. The web application places limits on local workloads.

### Set up the environment

From the repository root:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Install a compatible PyTorch build for your machine, then gReLU and the web application's supporting packages:

```bash
python -m pip install grelu flask numpy pandas matplotlib huggingface-hub requests pillow
```

[requirements-lock.txt](requirements-lock.txt) records the development environment. It includes a machine-specific editable-install path and accelerator-specific packages, so it needs adjustment before use on another machine. A fresh installation using the commands above has not been verified across platforms. The package metadata currently has no runtime dependency list; installing this repository alone does not install the application's dependencies.

### Start the application

```bash
bash run_studio.sh
```

Open **http://127.0.0.1:5000/**. To select another port:

```bash
PORT=5008 bash run_studio.sh
```

The launcher binds to the local machine. It looks for a pinned GM12878 checkpoint already present in the Hugging Face cache and does not download model weights during startup.

## Using the application

1. Open a workflow and select an available model.
2. Load an example or supply your own sequences, labels, or supported genomic inputs.
3. Check the displayed input length, target, and validation messages.
4. Run the analysis and review its results, warnings, and model identity.
5. Open the saved experiment to download supported data exports or an HTML report.

Start with a bundled 200-base example to explore the interface. The demonstration model's scores illustrate the software workflow and do not establish biological activity.

For training, use either a single labeled dataset or explicitly prepared training and validation subsets, with an optional held-out test subset. Prepared inputs are checked for supported leakage relationships before submission. Held-out test records are excluded from training and validation and are not evaluated by the trainer.

A lower-level CLI is also available for selected workflows:

```bash
.venv/bin/python engine.py --workflow predict --params path/to/params.json
```

Replace the parameter path with your own JSON file. Accepted parameters depend on the workflow; see [engine.py](engine.py) and [workflows/](workflows/).

## Models and configuration

### Built-in demonstration model

The default compact CNN accepts a 200-base window and starts with deterministic, untrained weights. It supports interface exploration and bounded training experiments; it is not a pretrained biological model.

### Pretrained models

Model Zoo provides a fixed catalog of published models. A catalog entry must be installed and compatible with the selected workflow before use. Input lengths are checked against the model's verified contract.

To configure a trusted local checkpoint explicitly:

```bash
GRELU_HUMAN_CHECKPOINT=/absolute/path/to/model.ckpt \
GRELU_HUMAN_INPUT_LENGTH=2114 \
GRELU_HUMAN_MODEL_ID='Genentech GM12878 DNase' \
bash run_studio.sh
```

This example is for a compatible 2,114-base GM12878 checkpoint. Use settings appropriate to the actual checkpoint. Publisher-provided model results do not establish the accuracy of a new analysis or dataset.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `PORT` | Local server port; defaults to `5000` in the launcher |
| `GRELU_HUMAN_CHECKPOINT` | Path to a trusted local pretrained checkpoint |
| `GRELU_HUMAN_INPUT_LENGTH` | Declared checkpoint input length, subject to model checks |
| `GRELU_HUMAN_MODEL_ID` | Displayed identity of the configured checkpoint |
| `GRELU_SECRET_KEY` | Flask session secret |
| `GRELU_TRAIN_BATCH_SIZE` | Training batch size; defaults to `8` |
| `GRELU_DISPLAY_TIMEZONE` | Display timezone; defaults to `Asia/Kolkata` |
| `GRELU_GENOMIC_REFERENCES` | JSON configuration for installed reference genomes |
| `GRELU_GENOME_STORAGE_ROOT` | Optional location for uploaded reference genomes |
| `GRELU_HTTPS` | Set to `1` to require secure session cookies when serving over HTTPS |

See [run_studio.sh](run_studio.sh), [studio_web.py](studio_web.py), and [genome_store.py](genome_store.py) for implementation details and additional limits.

## Inputs and local storage

| Location | Contents |
| --- | --- |
| `inputs/examples/` | Bundled examples for sequence, motif, training, and evaluation workflows |
| `inputs/datasets/` | Dataset fixtures and locally prepared evaluation inputs |
| `inputs/references/` | The bundled synthetic reference and locally installed reference genomes |
| `instance/` | Local account databases, saved experiments, uploaded genomes, and training jobs |
| `runs/` | Outputs from CLI workflows when configured |

Large reference genomes, downloaded checkpoints, and private application state are excluded from version control. A fresh clone does not include all locally installed assets. Upload a reference through My Genomes or configure an installed reference for genomic workflows that need one.

Input format and length checks establish compatibility with the application, not biological validity. Keep private sequences, credentials, and account databases out of shared commits.

## Project structure

```text
.
├── studio_web.py          # Flask application and model configuration
├── core/                  # Input validation, models, statistics, and analysis
├── workflows/             # Computational workflow handlers
├── templates/             # Browser interface templates
├── static/                # Styles, JavaScript, and bundled genome example
├── inputs/                # Examples, datasets, and reference genomes
├── scripts/               # Supporting dataset and benchmark utilities
├── engine.py              # CLI workflow router
├── run_studio.sh           # Local web launcher
├── requirements-lock.txt  # Development environment snapshot
└── pyproject.toml         # Python package metadata
```

Route modules such as `workbench.py`, `lab_views.py`, and `genomic_views.py` connect browser forms to validation, computation, local storage, and exports.

## Limitations

- Predictions, variant effects, attribution scores, and designed sequences depend on the selected model and its training context. They are not causal or clinical conclusions.
- Training and fine-tuning are bounded local workflows. The trainer does not report independent held-out test performance.
- Leakage checks cover exact sequences, reverse complements, and compatible supplied genomic intervals. Approximate similarity and biological relationships absent from the metadata remain unassessed.
- Supported BED/VCF workflows do not provide unrestricted genome-wide variant processing or comprehensive indel handling.
- Catalog availability does not guarantee that every architecture supports every workflow.
- Background work uses local worker threads and does not resume durably after a server restart.
- The included launcher uses Flask's development server. Public deployment requires a separate deployment and security setup.
- Dependency portability and comprehensive browser/device coverage remain incomplete.

## Contributing

Use [GitHub Issues](https://github.com/xxArcandisxx/grelu-studio/issues) to report problems or discuss changes. For a reproducible report, include the workflow, model identity, input format and length, expected behavior, and relevant error output. Use a small synthetic example instead of private sequence data or credentials.

Keep proposed changes focused and describe how you verified the affected behavior.

## License and acknowledgements

No project license file is currently included in this repository. Third-party code, models, and datasets retain their respective licenses and usage terms.

Built on the work of the gReLU and PyTorch communities:

- [gReLU repository](https://github.com/Genentech/gReLU) and [documentation](https://genentech.github.io/gReLU/)
- [GM12878 DNase model card](https://huggingface.co/Genentech/GM12878_dnase-model)
- [PyTorch documentation](https://pytorch.org/docs/stable/)
- [Flask documentation](https://flask.palletsprojects.com/)
- [Hugging Face Hub documentation](https://huggingface.co/docs/huggingface_hub/)
- [JASPAR](https://jaspar.elixir.no/) and [MEME motif format](https://meme-suite.org/meme/doc/meme-format.html)
