## What this changes

Fixes #

## How it was tested

- [ ] `pytest -q` and `ruff check .` pass
- [ ] `dotnet test dotnet/PHIZero.slnx -c Release` passes (needed when `spec/` or `dotnet/` changes)
- [ ] A leak fix starts with a test that fails before the fix
- [ ] A change that masks more has a clean-text test showing everyday words are kept

## Checks

- [ ] Fake data only: no real patient data, names, numbers or recordings anywhere in this PR
- [ ] Both implementations pass every `spec/` case (or I said which side still needs a port)
- [ ] CHANGELOG.md has a line under "Unreleased"
- [ ] AI tools helped with this PR (say which, and what you checked yourself):
