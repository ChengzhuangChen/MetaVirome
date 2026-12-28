# Changelog

## 0.1.1 · 28 Dec 2026

- Integrated taxonomy now uses [vConTACT3 3.1.6](environments/Virome-vConTACT3.yml) with the [v230 reference database](https://doi.org/10.5281/zenodo.15598380).
- MetaVirome reads vOTU nucleotide sequences and retains the original `final_assignments.csv`. Only unambiguous, named predictions for input vOTUs contribute to the integrated taxonomy.
- For existing installations, follow the [vConTACT3 setup instructions](docs/INSTALL.md#vcontact3) and use a new taxonomy output directory. Earlier checkpoints use a different result format.

## 0.1.0 · Dec 2026

- Both public setup commands now default to the main-run profile. Pass `--profile all` for the previous full scope, including checks.
- New environments resolve exported mirror URLs through Conda channel names while retaining version and build constraints.
- Added path environment variables, command aliases, preview aliases and a resource-only check.
- Resource checks now precede workflow record writes. Execution metadata follows host selection.
- Added English and Chinese entry points, license notices and release checks.
