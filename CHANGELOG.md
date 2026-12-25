# Changelog

## 0.1.0 · Dec 2026

- Both public setup commands now default to the main-run profile. Pass `--profile all` for the previous full scope, including checks.
- New environments resolve exported mirror URLs through Conda channel names while retaining version and build constraints.
- Added path environment variables, command aliases, preview aliases and a resource-only check.
- Resource checks now precede workflow record writes. Execution metadata follows host selection.
- Added English and Chinese entry points, license notices and release checks.
