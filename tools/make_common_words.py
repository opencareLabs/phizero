"""Build src/phizero/data/common_en.txt: lower-case English words (4+ letters) from the
Whisper base.en / GPT-2 BPE vocabulary (MIT). Names are capitalised there, so they stay out."""
import glob
import json
import os
import re
from pathlib import Path

p = glob.glob(os.path.expanduser(r"~\.cache\huggingface\hub\models--Systran--faster-whisper-base.en\snapshots\*\tokenizer.json"))[0]
vocab = json.load(open(p, encoding="utf-8"))["model"]["vocab"]
words = sorted({t[1:] for t in vocab if t.startswith("\u0120") and re.fullmatch(r"[a-z]{4,}", t[1:])})
out = Path(__file__).resolve().parents[1] / "src" / "phizero" / "data" / "common_en.txt"
out.parent.mkdir(exist_ok=True)
out.write_text("\n".join(words) + "\n", encoding="utf-8", newline="\n")
print(len(words), out)
