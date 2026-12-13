# Local genomic references

**Current interface:** use **Genome Workspace** (`/genome-workspace`), with My Genomes, Extract Regions and Preview & Analyze sections. `/genomic-input` and `/my-genomes` remain compatible entry points. The workspace now accepts manual coordinates and variable-length BED intervals when the optional required length is empty; supplying a length still enforces exact BED lengths. VCF always requires a window length. Existing per-analysis model-length validation is unchanged. See the [consolidation report](CUSTOM_GENOMES.md#genome-workspace-consolidation).

The Genomic Input preview includes a synthetic `chrTest` reference for demonstration only. It is not human genome data.

To configure an existing local reference, set `GRELU_GENOMIC_REFERENCES` before starting the application to a JSON object keyed by a stable identifier. Each entry requires a trusted local `path` to an uncompressed FASTA and its matching `.fai` index at `path + .fai`; `name`, `assembly`, `source`, and optional `sha256` are display/provenance metadata supplied by the administrator. For example:

```json
{"local-hg38":{"name":"Local hg38","assembly":"hg38","source":"Locally maintained reference","path":"/absolute/path/to/reference.fa","sha256":"administrator-verified-checksum"}}
```

An assembly label or supplied checksum is not verified automatically. Verify the FASTA, index and assembly independently before use. The app does not download a reference or accept paths from the browser. Chromosome names must match the index exactly. VCF windows place the variant at zero-based offset `floor(length/2)` and reject windows that cross contig boundaries. BED intervals are zero-based, half-open and must exactly match the requested length when one is supplied; otherwise each interval keeps its own length. Preview is limited to 10 BED intervals or expanded VCF alleles, 100,000 input bytes, 20,000 bases per window, and 200,000 total output bases.

After preview, BED sequences can be transferred to Sequence QC; VCF variants can be transferred to Predicted Regulatory Effects or Batch Variant Analysis. Transfers prefill equivalent BED/VCF coordinate input and the selected reference without running analysis. Transfer links are bound to the current browser session and expire after 15 minutes. The destination re-extracts and validates coordinates on submission, then saves the genomic input and provenance for replay. Select a model with the matching input length at the destination; existing model validation remains authoritative.

### Built-in local chr11 reference

When `references/hg38/chr11.fa` and `references/hg38/chr11.fa.fai` exist in the Studio folder, Studio automatically offers **Human hg38 — chr11 only (assembly unverified)** after a restart. It uses indexed random access and contains only chr11, not the full human genome. The directory name is not proof of assembly: verify the file against its source before relying on the hg38 label. The FASTA is ignored by Git and must be supplied separately on other machines. Remove or rename the files to remove this local choice. An entry with the same ID in `GENOMIC_REFERENCES` or `GRELU_GENOMIC_REFERENCES` overrides it.

### WSL configuration example

Place a previously obtained, verified, uncompressed hg38 FASTA and its matching index on the WSL filesystem, for example `/home/your-user/references/hg38.fa` and `/home/your-user/references/hg38.fa.fai`. In the same WSL shell used to start Studio, set:

```bash
export GRELU_GENOMIC_REFERENCES='{"hg38":{"name":"Human hg38","assembly":"hg38","source":"Administrator-provided FASTA","path":"/home/your-user/references/hg38.fa"}}'
./run_studio.sh
```

Replace the example path with the actual WSL path; no browser path is accepted. The administrator must verify that the file really is hg38 and the index matches it. Contig names must match the input exactly. No genome is downloaded. Restart Studio after changing the configuration.

Direct input is available for Predicted Regulatory Effects, Batch Variant Analysis, Sequence QC, Variant Prioritization, Allele-Specific Regulation, Multi-Allelic manual comparison, Gradient Attribution, Uploaded Mutagenesis, Sequence Design, PWM Motif Scanning, Variant Motif Comparison, Motif Discovery, and Dataset Overview. BED intervals for the three advanced single-sequence model workflows must be exactly the model length and provide one interval. QC, motif scanning, motif discovery and dataset overview accept intervals of different lengths within the extraction limits. A BED minus strand is reverse complemented; a missing strand is treated as +, while an explicit `.` remains unspecified. VCF batch records are independently extracted, not phased or combined. Predicted Regulatory Effects, Allele-Specific Regulation and Variant Motif Comparison accept exactly one SNV allele because they display one pair comparison. Variant Prioritization accepts up to 10 independent SNV alleles with separate reference windows and ranks absolute effects while retaining signed deltas. Multi-Allelic manual comparison accepts up to 10 alternative SNV alleles at one genomic position (comma-separated ALT or separate records); these are independent alternatives, never simultaneous mutations. The multi-allelic Combination Builder requires explicit A and B mutations against one supplied DNA/FASTA reference; it does not accept VCF. Batch accepts up to 10 expanded SNV alleles, subject to its existing CPU evaluation budget. Variant Motif Comparison uses the explicitly selected VCF window length. The existing Genomic Input preview and transfer workflows remain available.

### VCF identities and validation

VCF requires tab-delimited columns and the standard `#CHROM` header. Only single-base A/C/G/T substitutions are supported. Indels, MNVs, symbolic alleles, `*`, missing alleles, ALT equal to REF and duplicate entries within one ALT list are rejected. Each ALT is validated against the same selected genomic reference. Exact duplicate records remain separate candidates; repeated IDs and expanded ALT lists receive distinct analysis IDs, with original IDs, source line and ALT index retained in provenance. Unique IDs up to 100 characters keep their existing analysis ID. Results never infer phase or haplotypes.

Validation is atomic: an invalid allele or out-of-range window rejects the submission before inference and saving. No partial success is reported. Limits count expanded alleles (two extracted sequences per allele), with at most 100,000 input bytes, 20,000 bases per window and 200,000 extracted bases. BED/VCF windows are never silently resized. The browser batch CSV adds genomic columns when provenance exists; sequence/CSV-only output formats stay unchanged.

See [BED_VCF_AUDIT.md](BED_VCF_AUDIT.md) for the workflow matrix, verification results and manual checks.


### Uploaded reference genomes

Open **Genome Workspace → My Genomes** to upload an owned `.fa`, `.fasta` or `.fna` reference, inspect contigs and select manual/BED regions. Uploaded genomes appear under **Uploaded genomes** in existing genomic reference selectors. BED-capable pages also offer explicit contig/start/end/strand preparation; VCF pages still require user-specified alleles. Model lengths and existing extraction budgets remain authoritative.

Guest uploads remain tied to that browser session and are claimed by the account at sign-in. Deleting a genome preserves historical snapshots but prevents genomic reruns; no preset reference is substituted. Default limits are 64 MiB per upload, 60 million bases, 1,000 contigs, five genomes/256 MiB per owner and 100 genomes/1 GiB globally. Configure `GENOME_*` Flask settings or equivalent `GRELU_GENOME_*` environment variables. The default private storage root is `instance/genomes`.

See [CUSTOM_GENOMES.md](CUSTOM_GENOMES.md) for the complete implementation, format restrictions, configuration, tests and manual browser checks.
