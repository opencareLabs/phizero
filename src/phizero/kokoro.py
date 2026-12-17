"""Local Kokoro TTS (the ``local-kokoro`` engine): speaks the sentences that carry PHI on this machine.

Kokoro-82M (hexgrad, Apache-2.0) as ONNX, run with onnxruntime on CPU. Text -> phonemes uses
misaki's English lexicon (Apache-2.0) with no espeak-ng: words it does not know (most patient
names) go to a small Apache-2.0 BART model (PeterReid/graphemes_to_phonemes_en_us, as ONNX).
Nothing here is GPL, and nothing leaves the process.

    pip install "phizero[kokoro]"
    voice = KokoroVoice.load("models/kokoro")   # files: see MODEL_FILES and docs/local-tts.md
    with wave.open("out.wav", "wb") as w:
        voice.synthesize_wav("Thanks Marisol, see you Tuesday.", w)

Same shape as Piper's ``PiperVoice.synthesize_wav``, so ``local-piper`` stays a drop-in fallback.
"""

from __future__ import annotations

import json
import re
import wave
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SAMPLE_RATE = 24000
# Files expected in the model folder. Sources and SHA-256 are in docs/local-tts.md.
MODEL_FILES = {
    "model": "kokoro-v1.0.onnx",           # onnx-community/Kokoro-82M-v1.0-ONNX onnx/model.onnx
    "vocab": "tokenizer.json",             # same repo, phoneme -> id
    "g2p": "misaki-en_us-g2p.onnx",        # nekwo/misaki-en-us-g2p-onnx (BART fallback)
    "g2p_tables": "misaki-en_us-g2p.json",
}
_MAX_TOKENS = 510  # Kokoro's context; the voice pack has one style row per length
_SENTENCE = re.compile(r"(?<=[.!?;:])\s+")
_CLAUSE = re.compile(r"(?<=,)\s+")
_CLAUSE_MIN = 24  # characters; shorter clauses stay with the next one
_PHONE = re.compile(r"\(?\b\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}\b")
_LONG_DIGITS = re.compile(r"\d{5,}")


def spell_digits(text: str) -> str:
    """Phone numbers and digit runs of 5+ (MRNs, member IDs) are read digit by digit.

    Without this, "01815908" is read as "one million eight hundred ..." Years and times keep
    their normal reading (4 digits or fewer)."""
    text = _PHONE.sub(lambda m: " ".join(re.sub(r"\D", "", m.group())), text)
    return _LONG_DIGITS.sub(lambda m: " ".join(m.group()), text)


def split_sentences(text: str) -> list[str]:
    """Sentences, and long sentences at their commas, so the first audio is ready sooner."""
    out = []
    for s in (p.strip() for p in _SENTENCE.split(text)):
        buf = ""
        for clause in _CLAUSE.split(s):
            buf = f"{buf} {clause}".strip()
            if len(buf) >= _CLAUSE_MIN:
                out.append(buf)
                buf = ""
        if buf:
            if out and len(buf) < _CLAUSE_MIN and out[-1].endswith(","):
                out[-1] = f"{out[-1]} {buf}"
            else:
                out.append(buf)
    return out


def split_phonemes(ps: str, limit: int = _MAX_TOKENS - 2) -> list[str]:
    """Cut a phoneme string into pieces Kokoro can take, at a space when possible."""
    out = []
    while len(ps) > limit:
        cut = ps.rfind(" ", 0, limit)
        cut = cut if cut > 0 else limit
        out.append(ps[:cut].strip())
        ps = ps[cut:].strip()
    if ps:
        out.append(ps)
    return out


class BartFallback:
    """misaki fallback for words not in its lexicon: graphemes -> phonemes with a small BART (ONNX)."""

    def __init__(self, onnx_path: str | Path, tables_path: str | Path):
        import onnxruntime as ort

        t = json.loads(Path(tables_path).read_text(encoding="utf-8"))
        self.graphemes, self.phonemes = t["graphemes"], t["phonemes"]
        self.bos, self.eos, self.start, self.unk = t["bos_id"], t["eos_id"], t["start_id"], t["unknown_id"]
        self.max_steps = int(t.get("max_steps", 64))
        self.session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])

    def word(self, text: str) -> str:
        ids = [self.bos] + [self.graphemes.index(c) if c in self.graphemes else self.unk for c in text] + [self.eos]
        enc = np.array([ids], np.int64)
        dec = [self.start]
        for _ in range(self.max_steps):
            logits = self.session.run(None, {"input_ids": enc, "decoder_input_ids": np.array([dec], np.int64)})[0]
            nxt = int(logits[0, -1].argmax())
            if nxt == self.eos:
                break
            dec.append(nxt)
        return "".join(self.phonemes[i] for i in dec[1:] if i > 3)

    def __call__(self, token) -> tuple[str | None, int | None]:
        ps = self.word(token.text)
        return (ps, 1) if ps else (None, None)


def _english_g2p(nlp, fallback):
    """misaki's English G2P with our spaCy pipeline (no download at run time) and our fallback."""
    from misaki import en

    g = en.G2P.__new__(en.G2P)  # shortcut: skips __init__, which downloads en_core_web_sm; pinned misaki <0.10
    g.version, g.british, g.unk, g.fallback = None, False, "", fallback
    g.nlp, g.lexicon = nlp, en.Lexicon(False)
    return g


@dataclass
class KokoroVoice:
    session: object
    vocab: dict[str, int]
    style: np.ndarray       # (510, 256) float32, one row per token count
    g2p: object             # text -> (phonemes, tokens)
    speed: float = 1.0
    sample_rate: int = SAMPLE_RATE

    @classmethod
    def load(cls, model_dir: str | Path, voice: str = "af_heart", *, spacy_model: str = "en_core_web_lg",
             nlp=None, speed: float = 1.0, threads: int | None = None) -> KokoroVoice:
        import onnxruntime as ort

        d = Path(model_dir)
        missing = [f for f in [*MODEL_FILES.values(), f"{voice}.bin"] if not (d / f).is_file()]
        if missing:
            raise FileNotFoundError(f"Kokoro files missing in {d}: {missing} (see docs/local-tts.md)")
        if nlp is None:
            import spacy

            nlp = spacy.load(spacy_model, enable=["tok2vec", "tagger"])
        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
        session = ort.InferenceSession(str(d / MODEL_FILES["model"]), opts, providers=["CPUExecutionProvider"])
        vocab = json.loads((d / MODEL_FILES["vocab"]).read_text(encoding="utf-8"))["model"]["vocab"]
        style = np.fromfile(d / f"{voice}.bin", dtype=np.float32).reshape(-1, 256)
        fallback = BartFallback(d / MODEL_FILES["g2p"], d / MODEL_FILES["g2p_tables"])
        return cls(session, vocab, style, _english_g2p(nlp, fallback), speed)

    def phonemize(self, text: str) -> str:
        ps, _ = self.g2p(spell_digits(text))
        return ps or ""

    def _speak(self, ps: str) -> np.ndarray:
        ids = [self.vocab[c] for c in ps if c in self.vocab][: _MAX_TOKENS - 2]
        if not ids:
            return np.zeros(0, np.float32)
        ref = self.style[min(len(ids), len(self.style) - 1)][None, :]
        out = self.session.run(None, {"input_ids": np.array([[0, *ids, 0]], np.int64), "style": ref,
                                      "speed": np.array([self.speed], np.float32)})[0]
        return np.asarray(out, np.float32).reshape(-1)

    def stream(self, text: str) -> Iterator[np.ndarray]:
        """Audio one sentence at a time (float32, 24 kHz mono), so playback can start early."""
        for sentence in split_sentences(text or ""):
            for piece in split_phonemes(self.phonemize(sentence)):
                audio = self._speak(piece)
                if audio.size:
                    yield audio

    def synthesize(self, text: str) -> np.ndarray:
        parts = list(self.stream(text))
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)

    def synthesize_wav(self, text: str, wav_file: wave.Wave_write) -> None:
        """Write 16-bit mono PCM to an open wave file (same call as Piper's PiperVoice)."""
        pcm = (np.clip(self.synthesize(text), -1.0, 1.0) * 32767).astype("<i2").tobytes()
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(self.sample_rate)
        wav_file.writeframes(pcm)
