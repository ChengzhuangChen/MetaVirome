# Contributing

**English** · [繁體中文](CONTRIBUTING.zh-TW.md)

Report the exact version, installation profile, OS, failing command and the first relevant error. Replace private paths and identifiers. Do not attach credentials, samples or reference databases.

For development, use a separate environment with Python 3.10 or later. From the source root run:

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
```

Keep existing command names compatible. Include regression tests and update the English, Simplified Chinese and Traditional Chinese guides when behavior changes. The offline checks do not establish that a fresh Linux deployment works.

Before a release, verify the package contents and third-party permissions. Test default and full installations on clean Linux hosts and record disk use, duration, checks and failure recovery. Publish only the verified scope.
