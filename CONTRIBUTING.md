# Contributing to PHIZero

Thanks for helping. A few rules keep this project safe to work on in public.
Everyone here follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Fake data only

* Never put real patient data in an issue, a pull request, a test, a fixture,
  a log or a recording. That includes your own name and phone number.
* Use `phizero.evals.fake_patients()`, the patients in
  [`spec/fake-patients.yaml`](spec/fake-patients.yaml), or invent clearly fake
  values (phone numbers in the 555 range).
* Security bugs and PHI leaks go through [SECURITY.md](SECURITY.md), not public issues.

## Set up: Python

```bash
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]" ruff
pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_lg-3.8.0/en_core_web_lg-3.8.0-py3-none-any.whl
pytest -q
ruff check .
```

CI runs the same checks with the smaller `en_core_web_md`
(`PHIZERO_TEST_SPACY_MODEL=en_core_web_md`). Both must pass.

## Set up: .NET

Needs the .NET 10 SDK and the local NER model (MIT, about 104 MiB). The
download commands are in the [README quick start](README.md#net) and in
[`dotnet/README.md`](dotnet/README.md). Then:

```bash
export PHIZERO_NER_MODEL=$PWD/dotnet/models/bert-base-NER   # PowerShell: $env:PHIZERO_NER_MODEL = ...
dotnet build dotnet/PHIZero.slnx -c Release
dotnet test dotnet/PHIZero.slnx -c Release
```

## The shared spec rule

[`spec/rules.yaml`](spec/rules.yaml) and [`spec/cases/`](spec/cases/) are read by
both packages. **Both implementations must pass every `spec/` case.** A pull
request that changes a rule or a case runs `pytest` and `dotnet test`, and CI
runs both jobs. If you only work in one language, say so in the PR; a
maintainer can port the other side before it merges.

Regexes in `spec/rules.yaml` must use the subset that Python `re` and .NET
`System.Text.RegularExpressions` read the same way.

## Changes

* One change per pull request. Say which issue it fixes (`Fixes #N`).
* A fix for a leak starts with a test that shows the leak (it fails before the
  fix) and passes after it.
* Keep false masks low: if a change masks more, add a clean-text test that
  shows everyday words are kept.
* No new network calls in tests. Tests run on CPU, offline after install.
* New dependencies need a reason in the PR: maintained, recent release,
  licence compatible with Apache-2.0.
* Add a line to [CHANGELOG.md](CHANGELOG.md) under "Unreleased".

## AI-assisted contributions

You may use AI tools. Say so in the pull request (the template has a box for
it), and check every line yourself: you are responsible for the change, its
tests and its facts. Do not paste real patient data into an AI tool.

## Sign-off (optional)

You may add a [Developer Certificate of Origin](https://developercertificate.org/)
sign-off to your commits with `git commit -s`. It is welcome, not required.

## The demo

`demo/run.ps1` runs the full voice demo in Docker on a network with no route
out. It is optional for a PR; CI does not run it.

## Licence

By contributing you agree your work is released under the Apache-2.0 licence
of this project.
