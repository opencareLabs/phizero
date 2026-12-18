# Pipecat clinic voice bot

A clinic phone bot in [Pipecat](https://github.com/pipecat-ai/pipecat) 1.18 with PHIZero on the
model hop and the TTS hop. Local engines only: Whisper (faster-whisper) for STT, Piper for the
local TTS, and a local model (llama.cpp or Ollama) or a rule-based stub for the LLM.

```text
audio -> WhisperSTTService -> context -> PHIMaskProcessor -> LLM -> PHIUnmaskProcessor
      -> phi_tts_router: clean sentences -> "cloud" TTS, sentences with PHI -> PiperTTSService
```

The policy is [`../policy.yaml`](../policy.yaml). It treats the LLM as a cloud model that may not
get PHI, so the model only sees tokens such as `[NAME_1]`. The "cloud" TTS is a stand-in that
records the text it is sent; in a real bot put a hosted TTS service there.

Fake patients only. Not a compliance guarantee.

## Files

| File | What |
|---|---|
| `bot.py` | The pipeline (`build`) and Pipecat's own local services (`make_services`). |
| `smoke.py` | Fake callers speak with Piper; the bot hears them with Whisper; a leak scan checks what reached the LLM and the cloud TTS. Exit code 0 = pass. |
| `run-smoke.ps1` | Runs `smoke.py` in Docker with no route out. |

## Run the smoke test

Needs Docker, the demo image and models: run `demo\run.ps1 -Rebuild` once. It builds
`phizero-demo:0.3` and sets up Whisper base.en, the Piper voice and the GGUF model in `demo\models`.

```powershell
powershell -File examples\pipecat-clinic-bot\run-smoke.ps1               # stub LLM, --network none
powershell -File examples\pipecat-clinic-bot\run-smoke.ps1 -Llm local    # real local model (Qwen3-4B, CPU)
powershell -File examples\pipecat-clinic-bot\run-smoke.ps1 -Off          # PHIZero off: the scan must see the leak
```

Each run writes `runs\<mode>\summary.json` and the files the scan reads (`llm-received.jsonl`,
`cloudtts-received.jsonl`, `localtts-received.jsonl`). A pass needs 0 PHI values in what the LLM
got, 0 in what the cloud TTS got, every turn answered, and no connection to any host but the model.

## Use it in your bot

Swap the stand-ins for your transport and services; keep the PHIZero processors where they are.
`make_services` reads `LLM_BASE_URL` (any OpenAI-compatible server, for example
`http://localhost:11434/v1` for Ollama) and `LLM_MODEL`.

## Limits

* One booking call script per fake patient; the caller's answers do not adapt to what the model says.
* The STT sees audio frames from the test, not a phone or WebRTC transport, and turn ends are given (no VAD).
* `TurnToContext` is a minimal user aggregator, not Pipecat's `LLMContextAggregatorPair`.

## Phone-style test with Ollama (v0.6)

[`phone_test.py`](phone_test.py) runs the bot behind Pipecat's WebSocket server transport with the Twilio serializer.
A fake caller streams 8 kHz mu-law in Twilio Media Streams JSON, in real time, over `ws://127.0.0.1`; Silero VAD,
Whisper, a local model in Ollama (OpenAI API on 127.0.0.1:11434) and local Kokoro answer. It checks the model input,
the cloud TTS input, Pipecat's DEBUG logs and its OpenTelemetry traces for the 18 fake details. Set-up, results and
limits: [docs/proof/pipecat-phone-ollama.md](../../docs/proof/pipecat-phone-ollama.md).

```powershell
ollama create phizero-qwen3-4b -f Modelfile     # FROM the local Qwen3 GGUF in demo\models; no download
python phone_test.py --models ..\..\demo\models --kokoro <kokoro dir> --out runs\phone --patients 3
```
