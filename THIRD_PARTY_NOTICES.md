# Third-party components

**English** · [繁體中文](THIRD_PARTY_NOTICES.zh-TW.md)

The root MIT license covers original MetaVirome code. Third-party components retain their own terms.

## DeePhage

[Upstream repository](https://github.com/shufangwu/DeePhage)

The upstream repository identifies LGPL version 3. MetaVirome includes a Python adapter in `MetaVirome/lifestyle_prediction/deephage.py` and four original HDF5 weights under `deephage_models/`. The source tree and wheel contain the adapter, attribution, model list and SHA-256 manifest. The MetaVirome MIT grant does not cover the derived implementation or the weights. See [LGPL v3](LICENSE-LGPL-3.0.txt) and [GPL v3](LICENSE-GPL-3.0.txt).

Before redistribution, verify the upstream revision, file provenance and any separate weight terms. Checksums establish file identity against the bundled manifest only.

## External software and data

Conda specifications identify software to install. The tool environments and reference databases are separate downloads. Consult upstream conditions and citations before redistributing any third-party binaries, reference archives or derived database bundles. See the sources in docs/INSTALL.md.
