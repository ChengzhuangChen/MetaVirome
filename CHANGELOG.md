# MetaVirome Changelog

**English** · [繁體中文](CHANGELOG.zh-TW.md)

## v0.1.2 — MetaQUAST assembly assessment (29 December 2026)

- `MetaVirome run qc-assembly -r` runs MetaQUAST automatically after all samples finish assembly. Use `--no-metaquast` to skip assessment or `-i` to assess existing FASTA files directly.
- View the reference-free HTML and TSV reports in `00_qc_assembly/metaquast/`. The existing `Virome-qc_assembly` environment includes MetaQUAST.
- [Traditional Chinese documentation](README.zh-TW.md) is now available.

## v0.1.1 — vConTACT3 update (28 December 2026)

Integrated taxonomy now uses [vConTACT3 3.1.6](environments/Virome-vConTACT3.yml) with the [v230 reference database](https://doi.org/10.5281/zenodo.15598380). The default installation includes both.

MetaVirome keeps the original `final_assignments.csv` for review. Only unambiguous, named predictions for input vOTUs contribute to the integrated taxonomy.

### Reanalyzing v0.1.0 results

You can reuse your existing `vOTUs.fasta`. Follow the [vConTACT3 setup guide](docs/INSTALL.md#vcontact3) if the environment or database is missing. Run taxonomy classification in a new output directory to preserve the original results. The `--resume` option requires the same configuration as the original run, and the integrated taxonomy configuration changed in v0.1.1.

## v0.1.0 — Initial development preview (25 December 2026)

MetaVirome entered public development with a command-line workflow and standalone analysis modules.

- The initial setup included Conda environments, database preparation and resource checks for the default workflow.
- English and Chinese guides covered installation, command usage and expected outputs.
