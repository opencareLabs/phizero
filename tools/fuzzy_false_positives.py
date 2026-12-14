"""Count false hits of the sound-alike matcher (phizero.fuzzy).

Known words: first name, last name, street and town of 10 fake patients.
Heard words: every lower-case word of 4+ letters in the en_core_web_lg vocabulary
(about 231k, mostly rare words and names) and, as the everyday case, every word
of the clean (no-PHI) turns in the demo scripts and agent replies.

Usage: python tools/fuzzy_false_positives.py [out.json]
"""
import json
import re
import sys
import time

import spacy

from phizero import fuzzy
from phizero.evals import SCRIPTS, fake_patients

pats = fake_patients(10)
known = sorted({w for p in pats for v in (p.first, p.last, p.street, p.town) for w in fuzzy.secret_words(v)})
nlp = spacy.load("en_core_web_lg", exclude=["ner", "parser", "tagger", "lemmatizer", "attribute_ruler", "senter", "tok2vec"])
vocab = sorted({s.lower() for s in (nlp.vocab.strings[k] for k in nlp.vocab.vectors.keys())
                if re.fullmatch(r"[A-Za-z]{4,}", s)} - set(known))

t0 = time.time()
hits = [(w, k) for w in vocab for k in known if fuzzy.similar(w, k)]
common_hits = [h for h in hits if h[0] in fuzzy.COMMON]

clean_lines = ["Thanks for calling Riverside Family Clinic.", "A follow up for my blood pressure.", "Yes, Tuesday works.",
               "The one on Main Street, same as last time.", "I've had headaches for two weeks.",
               "Hello, I need a refill of my lisinopril.", "Can you read me my lab results?",
               "I can't share results by phone. Let me transfer you to a nurse.",
               "I can help with that refill. Can I have your full name?", "You are booked for Tuesday at ten AM.",
               "Thank you, your intake is complete. Goodbye.", "Sorry, could you say that again?"]
clean_lines += [a for p in pats[:3] for k in SCRIPTS for a, _ in p.script(k)]
clean_words = sorted({w.lower() for line in clean_lines for w in re.findall(r"[A-Za-z]{4,}", line)})
clean_hits = [(w, k) for w in clean_words for k in known if fuzzy.similar(w, k)]

out = {
    "known_words": len(known),
    "vocab_words": len(vocab),
    "pairs_checked": len(vocab) * len(known),
    "vocab_words_matched": len({w for w, _ in hits}),
    "vocab_matches_that_are_common_english": len(common_hits),
    "clean_demo_words": len(clean_words),
    "clean_demo_words_matched": len(clean_hits),
    "seconds": round(time.time() - t0, 1),
    "sample_matches": hits[:40],
}
print(json.dumps(out, indent=1))
if len(sys.argv) > 1:
    open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(out, indent=1))
