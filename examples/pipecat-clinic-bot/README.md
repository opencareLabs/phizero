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
