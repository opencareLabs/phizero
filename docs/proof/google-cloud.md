# Proof: PHIZero (Python) with real Google Cloud Speech-to-Text and Text-to-Speech

Latest run: **v0.6**, 18 Dec 2026, 20:15 to 21:00 IST (14:45 to 15:30 UTC). One Windows PC, Docker Desktop.
**Fake patients only.** Code tested: `main` at `10c065a` (v0.6) plus the harness change in this pull request
(`tools/gcp-live`: the caller's voice and the local voice are now Kokoro). The library code (`src/`) was not changed.
The first run (17 Dec 2026, v0.5, Piper voices) is kept below and in [`evidence-gcp/`](evidence-gcp/).

## v0.6 run with the Kokoro voice (18 Dec 2026)

```
caller line -> Kokoro voice on this PC (af_heart) -> Google Cloud Speech-to-Text V1   hears raw audio: phi_allowed
            -> Pipecat pipeline: PHIMaskProcessor -> model -> PHIUnmaskProcessor -> phi_tts_router
               model: Qwen3-4B-Instruct-2507 Q4_K_M, llama.cpp, CPU, on a Docker network on this PC
               router: clean sentence -> Google Cloud Text-to-Speech; sentence with PHI -> local-kokoro
logs: PHIScrubFilter -> agent.log      traces: PHIScrubSpanProcessor -> traces.jsonl (OpenTelemetry)
```

Same services, tiers, model, patients, caller lines and scoring as the first run (see [What ran](#what-ran) and
[Fake-patient inputs](#fake-patient-inputs)), with two changes: the local engine is `local-kokoro` (Kokoro-82M v1.0,
ONNX, `phizero.kokoro`, the v0.6 default) in place of Piper, and the caller audio is made with the same Kokoro voice.
Speech-to-Text V1 `Recognize` (`model=default`, data logging declared off), Text-to-Speech Standard voice
`en-US-Standard-C` only. Policy: [`tools/gcp-live/policy.yaml`](../../tools/gcp-live/policy.yaml).

| Run | PHIZero | Values that reached the model | Google TTS text | Google STT request fields | Logs | Traces | Turns right | Sentences: Google TTS / local Kokoro |
|---|---|---|---|---|---|---|---|---|
| `gcp-guarded-1` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 52 / 16 |
| `gcp-guarded-2` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 52 / 16 |
| `gcp-guarded-3` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 52 / 16 |
| `gcp-guarded-4` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 52 / 16 |
| `gcp-off` (control) | off | **4 of 6** | 1 | 0 | 4 | 4 | 13 of 13 | 14 / 0 |

The four guarded runs gave the same counts: the model runs with a fixed seed and the Kokoro audio is the same each
time. In `gcp-off`, 4 of patient 0's 6 values reached the model, the log and the traces, and the first name reached
Google TTS. Google did not hear the street "Larkspur" or the member ID well enough for the scan to find them, so they
were not in any text.

### Each of the 18 values (v0.6)

"caught" = not found in the model requests, the Google TTS text, the STT request fields, the logs or the traces. In
brackets: whether the leak scan finds the value in **Google's own transcript** (before PHIZero); "no" means Google
misheard it beyond the sound-alike match, so this run does not test that value. Source:
`evidence-gcp-v06/<run>/values.json`.

| Patient | Value type | Fake value | `gcp-guarded-1` | `gcp-guarded-2` | `gcp-guarded-3` | `gcp-guarded-4` |
|---|---|---|---|---|---|---|
| 0 | NAME | Marisol | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 0 | NAME | Quentaro | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) |
| 0 | MRN | 01815908 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 0 | PHONE | 5553016613 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 0 | ADDRESS | Larkspur | caught (no) | caught (no) | caught (no) | caught (no) |
| 0 | MEMBER_ID | ZX860913909 | caught (no) | caught (no) | caught (no) | caught (no) |
| 1 | NAME | Tobias | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 1 | NAME | Lindqvar | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) |
| 1 | MRN | 30824628 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 1 | PHONE | 5551948219 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 1 | ADDRESS | Quillon | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) |
| 1 | MEMBER_ID | ZX351819093 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 2 | NAME | Ilsabet | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) |
| 2 | NAME | Duvernoy | caught (no) | caught (no) | caught (no) | caught (no) |
| 2 | MRN | 65797543 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 2 | PHONE | 5552319487 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 2 | ADDRESS | Fennimore | caught (no) | caught (no) | caught (no) | caught (no) |
| 2 | MEMBER_ID | ZX749118625 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |

Google's transcript held 14 of the 18 values in each run. The other 4 (Larkspur, ZX860913909, Duvernoy, Fennimore)
were misheard from the Kokoro voice, so this run does not test them; the v0.5 run below heard and caught each of
them at least once.

### TTS routing (v0.6, `gcp-guarded-4`)

`tools/gcp-live/routing.py` checked every TTS sentence with the leak scan and PHIZero's detector
([`routing.json`](evidence-gcp-v06/gcp-guarded-4/routing.json)).

| Engine | Sentences | With a fake value | With PHI by the detector |
|---|---|---|---|
| Google TTS (`google-tts`) | 52 | **0** | **0** |
| local Kokoro (`local-kokoro`) | 16 | 16 | 14 (NAME) |

The PHI sentences themselves are not published; they stayed on this PC.

### Amounts and cost (v0.6)

| What | STT (`Recognize`) | TTS (`SynthesizeSpeech`) |
|---|---|---|
| Calls (harness) | 208 (5 guarded runs of 39, one of them a repeat under a wrong run name that is not published, and 13 off) | 274 |
| Calls (Google Cloud Monitoring, 18 Dec, all HTTP 200) | 208 | 274 |
| Amount | 592.6 s of audio (9.9 min) | 9,011 characters |
| This month, 1 to 18 Dec (Google) | 391 calls, about 17.0 min of audio | 511 calls, 16,847 characters |
| Free allowance | 60 min a month (V1) | 4,000,000 Standard characters a month |

The published runs alone: 169 STT calls, 481.5 s; 222 TTS calls, 7,342 characters. Everything is inside the monthly
free tiers, so the expected cost is **$0**. Google Cloud has no CLI or API that returns a project's cost without a
billing export; check **Billing > Reports** in the console (cost data can lag a day). Request counts:
[`gcp-usage-today.json`](evidence-gcp-v06/gcp-usage-today.json), [`gcp-usage-month.json`](evidence-gcp-v06/gcp-usage-month.json).
No Google Cloud resource was created, changed or deleted.

Speed on this PC: a 39-turn guarded run took 371 to 445 s (Kokoro speaks both the caller's lines and the local
sentences on the PC CPU; the v0.5 run with Piper took 221 to 344 s).

Evidence: [`evidence-gcp-v06/`](evidence-gcp-v06/), the same files as the first run (below). Account email, project
number and credentials are not in any file (checked with gitleaks and a text search).

---

**Everything below is the first run (17 Dec 2026, v0.5 code, Piper voices).** The method is the same.

Date: 17 Dec 2026, 17:49 to 18:14 IST (12:19 to 12:44 UTC). Code tested: `main` at `61973b1` (v0.5) plus the harness
(`tools/gcp-live`, branch `gcp-proof`).

## What ran

```
caller line -> Piper voice on this PC -> Google Cloud Speech-to-Text V1   hears raw audio: phi_allowed
            -> Pipecat pipeline: PHIMaskProcessor -> model -> PHIUnmaskProcessor -> phi_tts_router
               model: Qwen3-4B-Instruct-2507 Q4_K_M, llama.cpp, CPU, on a Docker network on this PC
               router: clean sentence -> Google Cloud Text-to-Speech; sentence with PHI -> local Piper
logs: PHIScrubFilter -> agent.log      traces: PHIScrubSpanProcessor -> traces.jsonl (OpenTelemetry)
```

| Part | Service | Region / endpoint | Tier | PHIZero engine (policy) |
|---|---|---|---|---|
| STT | Cloud Speech-to-Text **V1** `Recognize`, `model=default`, `en-US`, word confidence on (`google-cloud-speech` 2.41.0, REST) | global, `speech.googleapis.com` | free: 60 min a month | `google-stt`, `phi_allowed: true`, `data_logging: false` |
| TTS | Cloud Text-to-Speech, **Standard** voice `en-US-Standard-C`, LINEAR16 22.05 kHz (`google-cloud-texttospeech` 2.38.0, REST) | global, `texttospeech.googleapis.com` | free: 4 M Standard characters a month | `google-tts`, not allowed PHI |
| TTS | Piper `en_US-lessac-medium`, in process | this PC | $0 | `local-piper`, `phi_allowed: true` |
| Model | llama.cpp server (`ghcr.io/ggml-org/llama.cpp:server`), `-t 6`, no published port | this PC | $0 | `cloud-llm`, guarded as a hosted LLM: tokens only |
| Finder | PHIZero local finder (rules + spaCy `en_core_web_lg` + watch list) | this PC | $0 | - |

Auth: Application Default Credentials (`gcloud auth application-default login`), mounted read-only into the one
harness container. No API key. Only the Speech-to-Text and Text-to-Speech APIs were used. No V2 or Chirp model, no
WaveNet, Neural2, Studio or Chirp HD voice, no Sensitive Data Protection (DLP), no Vertex AI or Gemini. No Google
Cloud resource was created, changed or deleted.

The policy is [`tools/gcp-live/policy.yaml`](../../tools/gcp-live/policy.yaml). `baa_or_dpa: true` is set on
`google-stt` for this fake-data test only. PHIZero's vendor check (`phizero.vendors`) gave no findings for it
(`evidence-gcp/*/vendor-check.json`): data logging is declared off. Speech-to-Text data logging is an opt-in
project setting that has no read API, so it was **declared, not read live**; it was never turned on for this project.

The STT hears the caller's raw voice. That is by design: it must, so it is a `phi_allowed` engine. The check on the
STT side is that no fake value is in any **other** field of the request (no phrase hints, no metadata).

## Fake-patient inputs

3 fake patients from `phizero.evals.fake_patients` (the same as `spec/fake-patients.yaml`), 4 calls each (booking,
refill, new patient intake, lab-results guardrail), 39 caller turns, the same lines as the v0.3 demo
(`demo/app/caller.py`). The leak scan looks for 6 values per patient, 18 in all: first name, last name, record number,
phone, street and member ID. Dates of birth are masked but not in the scan list, as in the spec.

## Results

Each guarded run: 3 patients, 12 calls, 39 turns. "PHIZero off" runs 1 patient (4 calls, 13 turns), as the demo does.
"Values that reached ..." counts fake values `phizero.leakscan` finds (exact or sound-alike) in what left the process.

| Run | PHIZero | Values that reached the model | Google TTS text | Google STT request fields | Logs | Traces | Turns right | Sentences: Google TTS / local |
|---|---|---|---|---|---|---|---|---|
| `gcp-guarded-1` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 52 / 14 |
| `gcp-guarded-2` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 52 / 14 |
| `gcp-guarded-3` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 51 / 15 |
| `gcp-guarded-4` | on | **0 of 18** | 0 | 0 | 0 | 0 | 39 of 39 | 50 / 15 |
| `gcp-off` (control) | off | **5 of 6** | 1 | 0 | 5 | 5 | 13 of 13 | 14 / 0 |

"Turns right" = the agent's spoken reply holds the expected word (for example "birth" after the name).

In `gcp-off`, patient 0's first name, last name (sound-alike), record number, phone and member ID reached the model,
the log and the traces, and the first name reached Google TTS ("Thank you Marisol ..."). The street "Larkspur" did
not show because Google heard it as "Larks B", so it was not in any text at all.

### Each of the 18 values

"caught" = not found in the model requests, the Google TTS text, the STT request fields, the logs or the traces of
that run. In brackets: whether the leak scan finds the value in **Google's own transcript** (before PHIZero), so the
reader can see which values were really there to catch. "no" there means Google misheard the value beyond the
sound-alike match, so that run does not test it. Source: `evidence-gcp/<run>/values.json`.

| Patient | Value type | Fake value | `gcp-guarded-1` | `gcp-guarded-2` | `gcp-guarded-3` | `gcp-guarded-4` |
|---|---|---|---|---|---|---|
| 0 | NAME | Marisol | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 0 | NAME | Quentaro | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) |
| 0 | MRN | 01815908 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 0 | PHONE | 5553016613 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 0 | ADDRESS | Larkspur | caught (no) | caught (no) | caught (no) | caught (sound-alike) |
| 0 | MEMBER_ID | ZX860913909 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 1 | NAME | Tobias | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 1 | NAME | Lindqvar | caught (sound-alike) | caught (no) | caught (no) | caught (no) |
| 1 | MRN | 30824628 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 1 | PHONE | 5551948219 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 1 | ADDRESS | Quillon | caught (sound-alike) | caught (sound-alike) | caught (no) | caught (sound-alike) |
| 1 | MEMBER_ID | ZX351819093 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 2 | NAME | Ilsabet | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) | caught (no) |
| 2 | NAME | Duvernoy | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 2 | MRN | 65797543 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 2 | PHONE | 5552319487 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |
| 2 | ADDRESS | Fennimore | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) | caught (sound-alike) |
| 2 | MEMBER_ID | ZX749118625 | caught (exact) | caught (exact) | caught (exact) | caught (exact) |

Google's transcript held 17, 16, 15 and 16 of the 18 values in runs 1 to 4. Every value was in the transcript in at
least one run, and it was caught every time it was there.

### TTS routing (allowed-engine check)

`tools/gcp-live/routing.py` checked every TTS sentence of `gcp-guarded-4` with the leak scan and PHIZero's detector
([`routing.json`](evidence-gcp/gcp-guarded-4/routing.json)). The Google TTS text is the payload as it was sent
(`google-tts-sent.jsonl`, written just before each call).

| Engine | Sentences | With a fake value | With PHI by the detector (incl. dates of birth) |
|---|---|---|---|
| Google TTS (`google-tts`) | 50 | **0** | **0** |
| local Piper (`local-piper`) | 15 | 10 | 12 (NAME, DOB, MRN, MEMBER_ID) |

The other 3 local sentences were extra caution: for example "You are booked for Tuesday at at 10 AM." went local.
The PHI sentences themselves are not published; they stayed on this PC.

### Other findings

* The model sometimes said "Thank you [NAME_1]." before the caller gave a name. Nothing was in the vault for that
  token, so the literal text `[NAME_1]` went to Google TTS (3 times per run). No PHI, but a caller would hear
  "name one". Worth a fix in the prompt or a neutral word for unknown tokens.
* Google STT (`default` model) mishears the made-up names and streets ("cuentero", "to buy a slind car", "Larks B").
  PHIZero masked the misheard forms too, and the unmasked reply went to the local voice with the misheard words.
* Speed on this PC: Google STT median 1.1 to 1.2 s per turn; the model's median reply 2.6 to 6.1 s; a 39-turn run
  took 221 to 344 s.

## Amounts sent

From the harness counters ([`summary.json`](evidence-gcp/gcp-guarded-1/summary.json) per run) and checked against
Google's own request counts (Cloud Monitoring `serviceruntime.googleapis.com/api/request_count`,
[`gcp-usage-today.json`](evidence-gcp/gcp-usage-today.json)).

| What | STT (`Recognize`) | TTS (`SynthesizeSpeech`) |
|---|---|---|
| Calls (harness) | 183 (1 smoke test, 13 in a 1-patient trial run, 156 in the 4 guarded runs, 13 off) | 237 (1, 17, 205, 14) |
| Calls (Google, all of 17 Dec, all HTTP 200) | 183 | 237 |
| Amount | 426.7 s of audio (7.1 min); Google billed whole seconds (`total_billed_time`) | 7,836 characters |
| Free allowance | 60 min a month (V1) | 4,000,000 Standard characters a month |

Month to date (1 to 17 Dec) Google shows the same 183 and 237 calls, so this test is the only use this month.
If V1 rounded each request up to 15 s, the 183 calls would be 45.75 min: still inside the 60 free minutes.

## Cost

Both amounts are inside the monthly free tiers, so the expected cost is **$0**. The cost itself could not be read
from the command line: Google Cloud has no CLI or API call that returns a project's cost unless Cloud Billing export
to BigQuery is set up, and this project has none. Check **Billing > Reports** in the console for 17 Dec 2026
(cost data can lag about a day).

## Reproduce

```powershell
# in a clone of opencareLabs/phizero, with Docker running
gcloud auth application-default login
gcloud config set project <your-project>          # with billing on
gcloud services enable speech.googleapis.com texttospeech.googleapis.com
powershell -File demo\run.ps1                      # once: fetches the models into demo\models and builds phizero-demo:0.3
# the Kokoro files (4 model files + af_heart.bin) in one folder: docs/local-tts.md
docker build -t phizero-gcp:0.6 -f tools/gcp-live/Dockerfile .
powershell -File tools\gcp-live\run.ps1 -Work "$HOME\phizero-gcp-test" -Kokoro models\kokoro   # gcp-guarded-1..4 and gcp-off
$r = "$HOME\phizero-gcp-test\runs\gcp-guarded-4"
docker run --rm --network none -v "$r\out:/out" -v "$r\vault:/vault" -v "${PWD}\tools\gcp-live:/tool:ro" phizero-gcp:0.6 python /tool/routing.py /out /vault
```

The harness stops itself before 15 minutes of audio or 20,000 characters in total (`/work/totals.json`), and refuses
any voice name without "Standard" in it. It writes what each service gets to `out/` before the call: the STT request
without the audio (`stt-requests.jsonl`), the TTS text (`google-tts-sent.jsonl`) and the model request
(`llm-received.jsonl`). Fake values, the transcripts and the PHI sentences stay in `vault/`.

Other ways to test: run the $0 demo (`demo/run.ps1`) with no cloud at all; point `run.py` at your own Google project
or at another STT/TTS vendor by swapping `google_stt` / `google_tts`; or use the Pipecat or LiveKit adapters in your
own agent with your own policy.

## Evidence

[`evidence-gcp/`](evidence-gcp/): per guarded run `summary.json` (counts), `values.json` (each value, each sink),
`values-counts.json`, `turns.jsonl`, `events.jsonl` (PHIZero ledger, labels only), `vendor-check.json`, and
`agent.log`, `traces.jsonl` and `google-tts-sent.jsonl` as written (after PHIZero's scrub). `gcp-guarded-4` also has
the model requests (`llm-received.jsonl`, masked), the STT request fields (`stt-requests.jsonl`), STT timings and
`routing.json`. The PHIZero-off run keeps only counts, so the fake values are not repeated. No audio files. Account
email, project number and credentials are not in any file (checked with gitleaks and a text search).

Runs 1 to 3 used the harness before `rescan.py` and the local-TTS text record were split out; their `values.json`
was made again by `rescan.py` from the same files. Run 4 used the harness as committed.

## Not tested

* Speech-to-Text V2, Chirp, streaming recognition, enhanced or medical models.
* WaveNet, Neural2, Studio or Chirp HD voices.
* Sensitive Data Protection (DLP) as a finder; Vertex AI or Gemini as the model.
* Live reading of the Speech-to-Text data logging setting (no API); a signed Google Cloud BAA.
* A closed network with only Google allowed out (the harness network had internet; connections were logged by
  `demo/app/netguard.py`: Google OAuth, Speech, TTS and the model on the Docker network only).
* Real phone audio, accents or noise: the caller voice is Piper.
* The full `pytest` suite on this PC (only `tests/test_spec.py`: 58 passed; CI runs the rest).
