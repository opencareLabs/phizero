# Security policy

## Report a problem privately

Please do not open a public issue for a security bug or for a way PHI can get
past PHIZero. Use GitHub's private report instead:
**Security** tab -> **Report a vulnerability**
([link](https://github.com/opencareLabs/phizero/security/advisories/new)).

Say what you ran, what leaked or what broke, and the smallest input that shows
it. Use fake data only. Never send real patient data, real names, real phone
numbers or real recordings, not even in a private report.

We aim to answer within 7 days and to ship a fix or a clear workaround within
30 days for a confirmed leak.

## What counts

* A PHI value that reaches a hop the policy says must not get it (LLM, cloud
  TTS, tool, log, trace, export) while PHIZero is on.
* A way to read the sealed vault or transcripts without the key.
* The transit check passing a hop it should refuse.
* A secret or key written to a log or report by PHIZero itself.

A name the detector misses in plain text is a recall gap, not a security bug.
Please open a normal issue for it, with fake data.

## Supported versions

Only the latest release line (0.3.x) gets fixes. PHIZero is alpha software.

## Not a guarantee

PHIZero lowers what leaks and reports what it saw. It is not a compliance
guarantee and not legal advice. You stay responsible for your BAA/DPA, your
vendors' settings and your own risk review.
