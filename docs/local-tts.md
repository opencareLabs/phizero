# Local voice for sentences with PHI

When a reply sentence carries PHI and the cloud TTS may not have it, PHIZero sends that
sentence to a local engine (`tts_on_phi: route_local`). The default local engine is
**`local-kokoro`**. **`local-piper`** still works as a fallback.

| Engine | Model | Licence of what you install | Notes |
|---|---|---|---|
| `local-kokoro` (default) | [Kokoro-82M v1.0](https://huggingface.co/hexgrad/Kokoro-82M), ONNX | Apache-2.0 / MIT / LGPL-2.1 (num2words); no GPL | More natural voice; slower on CPU |
| `local-piper` | Piper voices, ONNX | `piper-tts` 1.3+ is GPL-3.0 | Fast on CPU; more robotic |

PHIZero does not depend on Piper. If you choose Piper, you install it yourself.

## Set up Kokoro

```bash
pip install -e ".[kokoro]"
```

The `kokoro` extra installs onnxruntime, misaki (without its `en` extra) and num2words.
It does not install `kokoro`, `kokoro-onnx` or `misaki[en]`: those pull `phonemizer`
(GPL-3.0) and espeak-ng (GPL-3.0). The licence gate (`tools/sbom.sh`) checks the extra on
every PR.

Words that misaki's lexicon does not know (most patient names) go to a small BART model
(Apache-2.0) instead of espeak-ng. Put these files in one folder:

| File | Source | SHA-256 |
|---|---|---|
| `kokoro-v1.0.onnx` | [onnx-community/Kokoro-82M-v1.0-ONNX](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX) `onnx/model.onnx` @ `1939ad2` | `8fbea51ea711f2af382e88c833d9e288c6dc82ce5e98421ea61c058ce21a34cb` |
| `tokenizer.json` | same repo, `tokenizer.json` @ `1939ad2` | (small text file) |
| `af_heart.bin` | same repo, `voices/af_heart.bin` @ `1939ad2` (any voice works) | `d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b` |
| `misaki-en_us-g2p.onnx` | [nekwo/misaki-en-us-g2p-onnx](https://huggingface.co/nekwo/misaki-en-us-g2p-onnx) (from PeterReid/graphemes_to_phonemes_en_us) | `757759c3e3ccb0bf59c379b1671c9834a27543ceaefd6846850823633b9665a1` |
| `misaki-en_us-g2p.json` | same repo | `8a8e3350713b0a00102425a5d5bd6b58b34854c74a3e8d837589f55212c51658` |

```bash
b=https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/1939ad2a8e416c0acfeecc08a694d14ef25f2231
g=https://huggingface.co/nekwo/misaki-en-us-g2p-onnx/resolve/main
mkdir -p models/kokoro && cd models/kokoro
curl -sSfL -o kokoro-v1.0.onnx $b/onnx/model.onnx
curl -sSfL -o tokenizer.json $b/tokenizer.json
curl -sSfL -o af_heart.bin $b/voices/af_heart.bin
curl -sSfL -O $g/misaki-en_us-g2p.onnx
curl -sSfL -O $g/misaki-en_us-g2p.json
sha256sum *        # compare with the table
```

Download once. At call time nothing leaves the process.

```python
import wave
from phizero.kokoro import KokoroVoice

voice = KokoroVoice.load("models/kokoro", voice="af_heart")   # spaCy model: en_core_web_lg by default
with wave.open("reply.wav", "wb") as w:
    voice.synthesize_wav("Thanks Marisol, we will call you on 555 301 6613.", w)

for chunk in voice.stream(text):   # float32, 24 kHz mono; the first chunk is a word or two
    play(chunk)
```

Load the voice once at start-up and keep it: `KokoroVoice.load` takes seconds, and it also speaks two short
lines once (`warm=True`, the default) so the first caller does not pay for the first run. `stream` cuts the
first sentence into growing pieces (about 8, 20 and 40 characters, digits spelled out), then whole clauses, and
renders the next pieces on a thread while the caller plays the first. `synthesize` and `synthesize_wav` keep
whole sentences (nothing plays early there).

What the text step does:

* Phone numbers and digit runs of 5 or more (MRNs, member IDs) are read digit by digit.
  Years and times keep their normal reading.
* Long sentences are cut at commas, so the first audio is ready sooner.
* Text longer than Kokoro's 510-token window is cut into pieces and joined.
* Empty text gives no audio and no error.

## Use Piper instead

```yaml
engines:
  - {name: local-piper, kind: tts, phi_allowed: true, endpoint: inproc}
local_tts: local-piper
```

`PiperVoice.synthesize_wav(text, wav_file)` and `KokoroVoice.synthesize_wav(text, wav_file)`
take the same arguments, so the swap is one line in your app.

If `local_tts` is not set and the policy lists an engine named `local-kokoro`, PHIZero uses it.

## Speed on a PC CPU

5 fake sentences, same text for both engines. PC CPU: Intel Xeon E5-1620 v3 (4 cores, 2014),
onnxruntime 1.32 CPU, no GPU. Real-time factor = synthesis time / audio length (lower is faster).

| Engine | Real-time factor (mean) | Time to first audio (median) | Model load |
|---|---|---|---|
| `local-piper` (en_US-lessac-medium) | 0.065 | 0.30 s | 0.9 s |
| `local-kokoro` (fp32, af_heart), v0.5 | 0.68 | 3.2 s (1.3 s with a comma early in the sentence) | 4.2 s |
| `local-kokoro`, v0.6 (`stream`: short first piece, render-ahead, warm-up, no thread spinning) | about the same | **0.91 s** (15 runs: 0.76 to 1.15 s) | 4 to 8 s with the warm-up |

v0.6 numbers: 5 sentences x 3 rounds, 18 Dec 2026, on the same PC while other programs used about half of its
CPU. In the same run the v0.5 way (a whole sentence or long clause first) took 2.8 s (median). Kokoro's time
grows with the audio it makes, so the gain comes from making less audio before the first play; the total time for
a reply is about the same. Inside the phone-style Pipecat test, with Whisper and the model on the same CPU, the
median was 1.8 s ([proof](proof/pipecat-phone-ollama.md)). Raw numbers:
[`proof/evidence-v06/kokoro-speed-python.json`](proof/evidence-v06/kokoro-speed-python.json).

Kokoro is faster than real time on this CPU but about 10 times slower than Piper. The int8
model (`onnx/model_quantized.onnx`) was not faster here. On a newer CPU or a GPU it is
faster; if first-audio time matters more than voice quality, choose Piper.
