# Contributing to PHIZero

Thanks for helping. A few rules keep this project safe to work on in public.

## Fake data only

* Never put real patient data in an issue, a pull request, a test, a fixture,
  a log or a recording. That includes your own name and phone number.
* Use `phizero.evals.fake_patients()` or invent clearly fake values.
* Security bugs and PHI leaks go through [SECURITY.md](SECURITY.md), not public issues.

## Set up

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

## Changes

* One change per pull request. Say which issue it fixes (`Fixes #N`).
* A fix for a leak starts with a test that shows the leak (it fails before the
  fix) and passes after it. Tests show the leak without the guard and no leak
  with it.
* Keep false masks low: if a change masks more, add a clean-text test that
  shows everyday words are kept.
* No new network calls in tests. Tests run on CPU, offline after install.
* New dependencies need a reason in the PR: maintained, recent release,
  licence compatible with Apache-2.0.

## The demo

`demo/run.ps1` runs the full voice demo in Docker on a network with no route
out. It is optional for a PR; CI does not run it.

## Licence

By contributing you agree your work is released under the Apache-2.0 licence
of this project.
