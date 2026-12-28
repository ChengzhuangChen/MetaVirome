# Changelog

## 0.1.1 · 28 Dec 2026

- Replaced vConTACT2 with [vConTACT3 3.1.6](environments/Virome-vConTACT3.yml) for integrated taxonomy. The default installation includes the [v230 reference database](https://doi.org/10.5281/zenodo.15598380). The geNomad-only mode remains independent.
- The network step reads nucleotide FASTA and retains `final_assignments.csv`. Integration uses named query predictions. Reference rows, ambiguous alternatives and provisional cluster labels cannot supply named assignments.
- Retired the ClusterONE JAR, old network options and IMG/VR protein downloads. Existing Tax_db installations can be reused after validation.
- Updated the workflow figure, installation checks and software citations.

### Upgrading an existing installation

Reinstall the core package from this checkout. Review the environment names below before running setup. On Linux these names are case-sensitive. Use a fresh environment root for a clean installation, or recreate only the renamed environments using the [installation guide](docs/INSTALL.md). Keep existing prefixes intact. Create the new vConTACT3 environment from its own YAML and install the separate `vcontact3` database. Start a new taxonomy output directory, since earlier checkpoints use a different results format.

| Previous environment | Current environment |
|---|---|
| `Virome-vContact2` | `Virome-vConTACT3` |
| `Virome-mmseq2` | `Virome-MMseqs2` |
| `Virome-gtdb-tk` | `Virome-GTDB-Tk` |
| `Virome-dramv` | `Virome-DRAM-v` |
| `Virome-metapop` | `Virome-MetaPop` |
| `Virome-phabox2` | `Virome-PhaBOX2` |
| `Virome-cherry` | `Virome-CHERRY` |
| `Virome-host_prediction` | `Virome-iPHoP` |
| `Virome-antidefense` | `Virome-AntiDefenseFinder` |

## 0.1.0 · Dec 2026

- Both public setup commands now default to the main-run profile. Pass `--profile all` for the previous full scope, including checks.
- New environments resolve exported mirror URLs through Conda channel names while retaining version and build constraints.
- Added path environment variables, command aliases, preview aliases and a resource-only check.
- Resource checks now precede workflow record writes. Execution metadata follows host selection.
- Added English and Chinese entry points, license notices and release checks.
