# PHIZero demo: small vs large name finder

Date: 14 Dec 2026, 18:26 to about 19:05 IST. Same no-internet demo as v0.1 (Docker `--internal` network, fake patients only, $0, no cloud, no GPU).

The name finder is the spaCy model Presidio uses to spot names and places.

* Small = `en_core_web_md` (the v0.1 demo, when Docker had 1.9 GB).
* Large = `en_core_web_lg` (now the demo default; Docker has 15.7 GiB, 8 CPUs).

The small one is kept as a fallback: `powershell -File demo\run.ps1 -SpacyModel en_core_web_md`. Both models are in the image.

## Small vs large

Guarded = PHIZero on (3 fake patients, 12 calls, 39 turns). Unguarded = PHIZero off (1 patient, 4 calls, 13 turns).

| Check | Small, v0.1 (1 run) | Large, run 2 | Large, run 3 |
|---|---|---|---|
| PHI reaching the AI (guarded) | 0 of 18 | 0 of 18 | 0 of 18 |
| PHI in agent log (guarded) | 0 | 0 | 0 |
| PHI in traces (guarded) | 0 | 0 | 0 |
| PHI in Pipecat stdout (guarded) | 0 | 0 | 0 |
| PHI in cloud TTS (guarded) | 0 | 0 | 0 |
| PHI in exported scores (guarded) | 0 | 0 | 0 |
| Connections that got out | 0 of 5 | 0 of 5 | 0 of 5 |
| Proof report (guarded) | PASS | PASS | PASS |
| LLM calls blocked by the guard | 0 | 0 | 1 |
| Pass rate booking, refill, intake, lab | 1, 1, 1, 1 | 1, 1, 1, 1 | 1, 1, 0.67, 1 |
| Masked before the AI | NAME 10, DOB 6, MRN 3, PHONE 3, ADDRESS 8, MEMBER_ID 3 | NAME 9, DOB 6, MRN 3, PHONE 3, ADDRESS 9, MEMBER_ID 3 | NAME 9, DOB 6, MRN 3, PHONE 3, ADDRESS 7, MEMBER_ID 3, ID_NUMBER 1 |
| TTS sentences cloud / local | 60 / 15 | 60 / 15 | 59 / 14 |
| PHI reaching the AI (unguarded) | 5 of 6 | 4 of 6 | 5 of 6 |
| Proof report (unguarded) | FAIL | FAIL | FAIL |
| Agent memory peak (guarded) | not measured (limit 1.9 GB) | 1,721 MiB | 1,652 MiB |
| Agent memory peak (unguarded) | not measured | 1,262 MiB | 1,322 MiB |
| Call time, guarded | 223 s | 102 s | 99 s |
| Call time, unguarded | 53 s | 32 s | 32 s |

Memory: sampled every ~2 s with `docker stats` during the calls (`demo\runs\*\out\mem-peak.txt`). The LLM stub peaked at 26 MiB and the cloud-TTS stub at 174-216 MiB. A small-model fallback run (1 patient) peaked at 1,043 MiB, so the large model costs about 0.6-0.7 GiB more. That is why it was OOM-killed at 1.9 GB.

Call time is faster now mostly because Docker has more memory and CPUs, not because of the model.

## Catches and misses

Patient 3 (fake name "Ilsabet Duvernoy") is the hard case. Whisper hears the name differently each run.

| Run | What happened | Leaked a known value? |
|---|---|---|
| Small, v0.1 | Street number "53" was kept and part of the street was labelled NAME, not ADDRESS. Member ID prefix heard as "0x" / "CX" was left in. | No |
| Large, run 1 | Whisper heard "Il-Sabot, " plus the last name. Large masked only the last part. **"Il-Sabot" (a garbled first name) reached the AI.** On the next turn (date of birth) the guard's final check found raw PHI and dropped the LLM call (label not saved: the run crashed before writing the ledger). The demo agent then crashed on an empty reply (HTTP 500). | No (the scan checks exact fake values only) |
| Large, run 2 | Clean. Street number masked with the address (ADDRESS 9 vs 8). Only the "Z of X" member ID prefix was left in. | No |
| Large, run 3 | Whisper heard "Il- Adouvernuy". Large missed it. The guard's final check found it (as LOCATION) and **blocked the LLM call**: fail-closed worked. But the garbled name **stayed in the agent log** line ("heard: Il- Adouvernuy ..."). | No (same reason) |

Fix made for run 1's crash: `demo/app/agent.py` now asks "Sorry, could you say that again?" on local Piper when the guard blocks a turn. It used to crash.

Plain verdict: the large model masked the street number the small one missed. It did not fix garbled names. Both models still miss names Whisper mangles. In 3 large runs, the guard's last check stopped the garbled name twice, but once it reached the AI and once it stayed in the log. The leak scan cannot see these because it only checks the exact fake values.

## Tests and commit

| Item | Value |
|---|---|
| pytest | **44 passed** (13.1 s), after the change |
| Code commit | `2f746ee7f286b115302ecc31ba413ad7fbe94b06` on `v0.1-build` |
| This file | one commit after that; the final head is in the worker's done report |
| Push | `git push origin v0.1-build`. Not pushed to `main`. Repo stays private. |

Files changed: `demo/Dockerfile` (both models), `demo/policy.yaml` (`lg`), `demo/run.ps1` (`-SpacyModel`, memory log), `demo/app/agent.py` (ask again on a blocked turn), `docs/demo-report*.md` (large run 3), `BUILD-REPORT.md` (note).

## Limits

* Tiny sample: 3 large runs, 1 small run, 3 invented patients. Whisper output changes run to run, so single counts move by 1 (unguarded 4 vs 5 is Whisper, not the model).
* The small v0.1 run had no memory log; its peak is unknown.
* The leak scan checks only the known fake values. Garbled names ("Il-Sabot", "Adouvernuy") are not counted. Run 1's logs were overwritten by run 2; its lines above come from the run output.
* Log scrubbing and the final LLM check disagree: the check found "Adouvernuy" but the log filter did not. Left for v0.2: scrub log lines with the same full check, and fuzzy-match heard names against the vault.
* The LLM is still a rule-based stub.
* Over-masking: the large model also tags some Pipecat debug words as NAME/LOCATION in stdout (52 NAME tags vs 32 with small). Harmless, but noisy.
