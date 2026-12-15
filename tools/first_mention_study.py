"""v0.3 study: names said for the first time, with no name question before them.

Each fake sentence is spoken by local Piper and heard by local Whisper base.en (real STT
noise, word confidence kept). Then each heard turn is masked four ways, each in a fresh
session with nothing remembered:

  baseline  the v0.2 behaviour (name finder + rules only)
  unsure    + Whisper's unsure words (word probability under UNSURE) that look like a name
  list      + today's appointment list (guard.watch), matched by spelling and sound
  both      unsure + list

Counted: name words of the true caller still in the masked text (exact or sound-alike,
phizero.leakscan), and extra masks on clean turns (same audio path, no names).

Runs inside the demo image, no network:
  docker run --rm --network none -v <models>:/models:ro -v <repo>:/w -w /w phizero-demo:0.3 \
      python tools/first_mention_study.py docs/first-mention-study.json
"""
import io
import json
import re
import sys
import time
import wave

from faster_whisper import WhisperModel
from piper import PiperVoice, SynthesisConfig

sys.path.insert(0, "/app")  # the demo image's audio helper
from audio16 import load16k  # noqa: E402

from phizero import PHIGuard, Policy  # noqa: E402
from phizero.evals import fake_patients  # noqa: E402
from phizero.leakscan import Secret, scan_text_detail  # noqa: E402

UNSURE = 0.5
POLICY = Policy.model_validate({"detection": {"spacy_model": "en_core_web_lg"}, "engines": []})
TEMPLATES = ["Hi, this is {name}, I'd like to book a checkup.",
             "Hello, {name} here, calling about my refill.",
             "Good morning. {name}. I missed a call from the clinic.",
             "Yes hi, it's {first}, can I move my visit to Friday?"]
CLEAN = ["Hi, I'd like to book a checkup.", "Hello, calling about my refill.", "I missed a call from the clinic.",
         "Can I move my visit to Friday?", "Thanks for calling Riverside Family Clinic.", "I need a refill of my lisinopril.",
         "Can you read me my lab results?", "The one on Main Street, same as last time.", "I've had headaches for two weeks.",
         "Is the doctor in on Monday?", "My blood pressure was high last week.", "Please call me back after lunch."]
SPEEDS = [1.0, 1.25]

voice = PiperVoice.load("/models/en_US-lessac-medium.onnx")
stt = WhisperModel("/models/whisper-base.en", device="cpu", compute_type="int8")


def hear(text: str, speed: float) -> tuple[str, list[str]]:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        voice.synthesize_wav(text, w, syn_config=SynthesisConfig(length_scale=speed))
    segs = list(stt.transcribe(load16k(buf.getvalue()), language="en", beam_size=1, word_timestamps=True)[0])
    heard = " ".join(s.text.strip() for s in segs)
    unsure = [w.word.strip() for s in segs for w in (s.words or []) if w.probability < UNSURE]
    return heard, unsure


def mask(mode: str, heard: str, unsure: list[str], names: list[str], n: int) -> str:
    g = PHIGuard(POLICY)
    if mode in ("list", "both"):
        g.watch("NAME", names)
    s = g.session(f"s{n}")
    if mode in ("unsure", "both"):
        s.note_unsure(unsure)
    return s.mask(heard, previous_turn="")


def main(out_path: str) -> None:
    t0 = time.time()
    pats = fake_patients(10)
    names = [p.name for p in pats]
    modes = ["baseline", "unsure", "list", "both"]
    res = {m: {"name_words": 0, "left": 0, "left_exact": 0, "left_sound_alike": 0, "turns_with_a_leak": 0} for m in modes}
    rows, n = [], 0
    for p in pats:
        secrets = [Secret(p.first, "NAME"), Secret(p.last, "NAME")]
        for tpl in TEMPLATES:
            said = tpl.format(name=p.name, first=p.first)
            want = [s for s in secrets if s.value in said]
            for sp in SPEEDS:
                heard, unsure = hear(said, sp)
                row = {"said": said, "speed": sp, "heard": heard, "unsure_words": unsure}
                for m in modes:
                    n += 1
                    out = mask(m, heard, unsure, names, n)
                    det = scan_text_detail(out, want)
                    r = res[m]
                    r["name_words"] += len(want)
                    r["left"] += len(det)
                    r["left_exact"] += sum(1 for v in det.values() if v == "exact")
                    r["left_sound_alike"] += sum(1 for v in det.values() if v == "fuzzy")
                    r["turns_with_a_leak"] += bool(det)
                    row[m] = out
                rows.append(row)
    clean = {m: {"turns": 0, "turns_changed_vs_baseline": 0, "extra_masks": 0} for m in modes}
    clean_rows = []
    for c in CLEAN:
        for sp in SPEEDS:
            heard, unsure = hear(c, sp)
            base = mask("baseline", heard, unsure, names, 0)
            row = {"said": c, "speed": sp, "heard": heard, "unsure_words": unsure, "baseline": base}
            for m in modes:
                n += 1
                out = base if m == "baseline" else mask(m, heard, unsure, names, n)
                k = clean[m]
                k["turns"] += 1
                extra = len(re.findall(r"\[[A-Z_]+_\d+\]", out)) - len(re.findall(r"\[[A-Z_]+_\d+\]", base))
                k["extra_masks"] += max(0, extra)
                k["turns_changed_vs_baseline"] += out != base
                row[m] = out
            clean_rows.append(row)
    out = {"note": "fake names only; Piper en_US-lessac-medium -> Whisper base.en int8, CPU; unsure = word probability < "
                   f"{UNSURE}; appointment list = the 10 fake callers", "name_turns": len(rows),
           "first_mention": res, "clean_turns": clean, "seconds": round(time.time() - t0), "rows": rows, "clean_rows": clean_rows}
    json.dump(out, open(out_path, "w"), indent=1)
    print(json.dumps({"first_mention": res, "clean_turns": clean, "seconds": out["seconds"]}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "first-mention-study.json")
