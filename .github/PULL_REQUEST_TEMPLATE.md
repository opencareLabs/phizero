## What this changes

Fixes #

## How it was tested

- [ ] `pytest -q` and `ruff check .` pass
- [ ] A leak fix starts with a test that fails before the fix
- [ ] A change that masks more has a clean-text test showing everyday words are kept

## Checks

- [ ] Fake data only: no real patient data, names, numbers or recordings anywhere in this PR
- [ ] Every `spec/` case passes here; a `spec/` change says whether [phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet) still needs a port
- [ ] CHANGELOG.md has a line under "Unreleased"
- [ ] Every commit is signed off (`git commit -s`, see CONTRIBUTING.md)
- [ ] AI tools helped with this PR (say which, and what you checked yourself):
