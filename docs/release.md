# Release checklist

- [ ] Verify [provenance](../ORIGIN.md), MIT attribution, package metadata and
  version against the commit intended for release in
  [Someblueman/flicker](https://github.com/Someblueman/flicker).
- [ ] Recheck the exact normalized distribution name and registry policy.
  `https://pypi.org/pypi/flicker-tui/json` returned HTTP 404 on 2026-12-30.
  This is neither reservation nor proof of publishability. PyPI's `flicker`
  belongs to an unrelated project. Resolve any collision before release.
- [ ] Require green Linux and macOS jobs. Run the quick start, both exit
  cases, profile/replay parity and optional [Unix trials](unix.md).
- [ ] From a clean tree with an empty dist directory run the commands below.
  Inspect both archives for license, intended contents and absence of private
  data. Install the wheel outside the checkout in a fresh environment.
- [ ] Review synthetic HTML at wide and narrow widths. Update the changelog,
  save SHA-256 checksums alongside the exact artifacts, and verify the
  [GitHub Actions run](https://github.com/Someblueman/flicker/actions/workflows/ci.yml)
  matches the candidate commit.
- [ ] Obtain explicit approval for the version tag, GitHub release and
  registry upload. Publish only the checked artifacts. Exclude all traces.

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
