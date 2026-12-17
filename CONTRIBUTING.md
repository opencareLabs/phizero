# Contributing to PHIZero

Thanks for helping. A few rules keep this project safe to work on in public.
Everyone here follows the [Code of Conduct](CODE_OF_CONDUCT.md). Who decides
and how changes merge is in [GOVERNANCE.md](GOVERNANCE.md).

## Fake data only

* Never put real patient data in an issue, a pull request, a test, a fixture,
  a log or a recording. That includes your own name and phone number.
* Use `phizero.evals.fake_patients()`, the patients in
  [`spec/fake-patients.yaml`](spec/fake-patients.yaml), or invent clearly fake
  values (phone numbers in the 555 range).
* Real patient data found in an issue, pull request, comment or discussion is
  deleted by a maintainer as soon as it is seen, and the thread may be locked.
* Security bugs and PHI leaks go through [SECURITY.md](SECURITY.md), not public issues.

## Issue first

* Bug and leak fixes: open an issue, or say in the pull request what fails.
* Features: open an issue first and wait for a maintainer to agree before you
  build. A new finder, a new hop or a policy change needs a design issue (see
  [GOVERNANCE.md](GOVERNANCE.md#how-decisions-are-made)). A pull request for a
  feature with no agreed issue may be closed.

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

The .NET package lives in
[opencareLabs/phizero-dotnet](https://github.com/opencareLabs/phizero-dotnet)
and has its own CONTRIBUTING.md.

## The shared spec rule

[`spec/rules.yaml`](spec/rules.yaml) and [`spec/cases/`](spec/cases/) are the
source of truth for both packages. This repository owns them; phizero-dotnet
fetches them at a pinned commit (`PHIZeroSpecRef`). **Both implementations must
pass every `spec/` case.**

* A pull request that changes a rule or a case runs `pytest` here (CI runs it).
* After it merges, a pull request in phizero-dotnet bumps `PHIZeroSpecRef` to the
  new commit and makes `dotnet test` pass. If you only work in Python, say so in
  the PR; a maintainer can port the .NET side.

Regexes in `spec/rules.yaml` must use the subset that Python `re` and .NET
`System.Text.RegularExpressions` read the same way.

## Changes

* One change per pull request. Keep it small and focused: no drive-by
  refactors or formatting of code you did not change. Say which issue it fixes
  (`Fixes #N`).
* Name your branch `<type>/<short-name>`, for example `fix/phone-in-tts`,
  `feat/spelled-dates`, `docs/governance`. Types: `fix`, `feat`, `docs`,
  `test`, `chore`.
* Tests first for leak fixes: the first commit adds a test that shows the leak
  (it fails before the fix), and the fix makes it pass.
* Keep false masks low: if a change masks more, add a clean-text test that
  shows everyday words are kept.
* No new network calls in tests. Tests run on CPU, offline after install.
* New dependencies need a reason in the PR: maintained, recent release,
  licence compatible with Apache-2.0.
* Add a line to [CHANGELOG.md](CHANGELOG.md) under "Unreleased".

## AI-assisted contributions

You may use AI tools. A pull request that AI tools helped write must say so
(the template has a box for it: name the tool and what you checked yourself).
Check every line yourself: you are responsible for the change, its tests and
its facts. Do not paste real patient data into an AI tool.

## Sign-off (DCO)

Every commit needs a [Developer Certificate of Origin](https://developercertificate.org/)
sign-off. It says you wrote the change, or have the right to submit it, under
this project's licence. There is no CLA.

```bash
git commit -s -m "Fix: mask a phone number read digit by digit"
# adds: Signed-off-by: Your Name <you@example.com>
```

The sign-off email must match the commit author email. The `DCO` check fails a
pull request with a commit that has no matching sign-off. To fix the commits
on your branch: `git rebase --signoff origin/main`, then push your branch again.

## Reviews

* A maintainer aims to give a first response to a pull request or issue
  within 7 days. Leak reports follow the times in [SECURITY.md](SECURITY.md).
* Please answer review comments within 14 days. A pull request with no reply
  for 30 days may be closed; you can reopen it later.
* A pull request merges when all required checks are green and every review
  conversation is resolved (see [GOVERNANCE.md](GOVERNANCE.md#how-changes-are-merged)).

## The demo

`demo/run.ps1` runs the full voice demo in Docker on a network with no route
out. It is optional for a PR; CI does not run it.

## Licence

By contributing you agree your work is released under the Apache-2.0 licence
of this project.
