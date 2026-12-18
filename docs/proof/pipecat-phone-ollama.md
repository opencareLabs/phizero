# Proof: a phone-style Pipecat call with a local model in Ollama

Date: 18 Dec 2026. One Windows PC, CPU only (labelled **PC CPU**). **Fake patients only.** $0: nothing left the PC.
Script: [`examples/pipecat-clinic-bot/phone_test.py`](../../examples/pipecat-clinic-bot/phone_test.py).

## Set-up

| Part | What ran |
|---|---|
| Caller | A fake Twilio caller: each line spoken by Piper, cut to 8 kHz G.711 mu-law, sent as Twilio Media Streams JSON (`connected`, `start`, `media` every 20 ms in real time, `stop`) over `ws://127.0.0.1` |
| Transport | Pipecat 1.18 `WebsocketServerTransport` with `TwilioFrameSerializer` (auto hang-up off; no Twilio account) |
| Turns | Silero VAD (`VADProcessor`) |
| STT | Whisper base.en (faster-whisper 1.2.1, int8, CPU) |
| Model | Qwen3-4B-Instruct-2507 Q4_K_M in Ollama 0.40.22 (`phizero-qwen3-4b`, made from the local GGUF), OpenAI API on 127.0.0.1:11434 |
| PHIZero | `examples/policy.yaml`: the model is treated as a cloud model that may not get PHI; mask before the model, unmask after, TTS router; loguru scrub; `PHIScrubSpanProcessor` on Pipecat's OpenTelemetry spans |
| Voices | Clean sentences to a "cloud" TTS stand-in that records its text; sentences with PHI to local Kokoro (`phizero.kokoro`, streamed) |
| Calls | 3 fake patients x 2 scripts (booking, intake) = 6 calls, 30 caller turns, 18 details (first name, last name, MRN, phone, street, member ID) |

The caller's number is put in the vault at the start of each call, as an app does from Twilio's `From`.
Logs: everything Pipecat logs at DEBUG (it logs transcripts and the model context). Traces: every span Pipecat
exports with tracing on (79 spans).

## Results

| Hop | PHIZero on | PHIZero off (1 patient) |
|---|---|---|
| What the model received | **0 of 18** | 4 of 6 |
| What the cloud TTS received | **0 of 18** | 0 of 6 (the model did not repeat a detail) |
| Logs | **0 of 18** | 4 of 6 |
| Traces | **0 of 18** | 6 of 6 |
| Caller turns answered | 30 of 30 | 10 of 10 |
| Media frames back to the caller | valid Twilio `media` JSON, right `streamSid`, every call | |

Kokoro first audio inside the pipeline (from the sentence reaching the local voice to its first audio, PC CPU, with
Whisper and Ollama on the same CPU): median 1.77 s over 6 sentences. Whisper heard "Quentaro" as "Quintero"; the
sound-alike match still routed that sentence to the local voice.

Evidence: [`evidence-v06/pipecat-phone/guarded/`](evidence-v06/pipecat-phone/guarded/) (`summary.json`, and the
model input, cloud TTS input, logs and traces as written, after PHIZero's scrub) and
[`evidence-v06/pipecat-phone/off/summary.json`](evidence-v06/pipecat-phone/off/summary.json) (which values leaked
with PHIZero off; the raw files are not kept).

## Reproduce

```powershell
# models: demo\models (whisper-base.en, en_US-lessac-medium.onnx, the Qwen3 GGUF; demo/run.ps1 fetches them)
# Kokoro: docs/local-tts.md.  Ollama: make the local model from the GGUF (no download)
"FROM <path>\qwen3-4b-instruct-2507-q4_k_m.gguf`nPARAMETER temperature 0.2`nPARAMETER num_ctx 4096" | Set-Content Modelfile
ollama create phizero-qwen3-4b -f Modelfile
pip install -e ".[dev,kokoro]" faster-whisper piper-tts
cd examples/pipecat-clinic-bot
python phone_test.py --models ..\..\demo\models --kokoro <kokoro dir> --out runs\phone --patients 3
python phone_test.py --models ..\..\demo\models --kokoro <kokoro dir> --out runs\phone-off --patients 1 --off
```

## Limits

* Not a real phone call: no Twilio account, no carrier audio, no accents or line noise. The caller voice is Piper.
* The outbound-connection audit hook is weak on Windows: asyncio's Proactor connects are not seen by
  `socket.connect` audit events (it saw 1). The model and the WebSocket were set to 127.0.0.1 only, and no cloud
  model was named.
* One local model at temperature 0.2. A model that repeats more of what it hears tests the TTS router harder; the
  .NET phone tests use a worst-case model that repeats every token.
