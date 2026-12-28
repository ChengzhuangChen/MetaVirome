# MetaVirome Changelog

## v0.1.1 — vConTACT3 update (28 December 2026)

Integrated taxonomy now uses **vConTACT3 3.1.6** with the [v230 reference database](https://doi.org/10.5281/zenodo.15598380).

- vConTACT3 takes vOTU nucleotide sequences as input. MetaVirome keeps the original `final_assignments.csv` and uses only unambiguous, named predictions for input vOTUs.
- To upgrade, install the [vConTACT3 environment](environments/Virome-vConTACT3.yml) and [reference database](docs/INSTALL.md#vcontact3). Start with a new taxonomy output directory because earlier checkpoints use a different format.

## v0.1.0 — Initial development preview (25 December 2026)

MetaVirome entered public development with a command-line workflow and standalone analysis modules.

- The initial setup included Conda environments, database preparation and resource checks for the default workflow.
- English and Chinese guides covered installation, command usage and expected outputs.
