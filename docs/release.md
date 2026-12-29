# Release checklist

- [ ] Confirm stewardship and intended public repository `Someblueman/flicker`.
  Verify [provenance](../ORIGIN.md), MIT attribution, metadata and version.
- [ ] Recheck the exact normalized distribution name and registry policy.
  `https://pypi.org/pypi/flicker-tui/json` returned HTTP 404 on 2026-12-29.
  This is neither reservation nor proof of publishability. PyPI's `flicker`
  belongs to an unrelated project. Resolve any collision before release.
- [ ] Require green Linux and macOS jobs. Run the quick start, both exit
  cases, profile/replay parity and optional [Unix trials](unix.md).
- [ ] From a clean tree with an empty dist directory run the commands below.
  Inspect both archives for license, intended contents and absence of private
  data. Install the wheel outside the checkout in a fresh environment.
- [ ] Review synthetic HTML at wide and narrow widths, update changelog,
  record final checksums and obtain explicit publication approval. Remote
  creation, push, tag and registry upload are separate release operations.

```sh
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
python -m zipfile -l dist/*.whl
python -m tarfile -l dist/*.tar.gz
```

## Later

Expand VT conformance fixtures for complex graphemes and private modes,
investigate synchronized-update annotations and compare observer overhead
on busy PTYs. Keep UI navigation and layout lint in downstream projects.
