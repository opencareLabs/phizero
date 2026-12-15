"""Count over-masking: words that are not PHI but get masked anyway.

Two kinds, from the v0.2 limits:
* call ids in log lines ("call intake-p2-t0-1765723499999 heard: ...") masked as [ID_NUMBER];
* a name span that takes in the word next to it ("Booked Marisol Quentaro on Tuesday"
  -> "[NAME_2] Tuesday") in tool results and other text.

Prints and writes counts. Also counts PHI left (must stay 0). Fake data only.
Run once per code version, e.g. with PYTHONPATH pointing at a v0.2 checkout:
  python tools/overmask_count.py v0.3 docs/overmask-v03.json
"""
import json
import re
import sys
from collections import Counter

import phizero
from phizero import PHIGuard, Policy
from phizero.evals import fake_patients
from phizero.leakscan import Secret, scan_text

POLICY = Policy.model_validate({"detection": {"spacy_model": "en_core_web_lg"}, "engines": []})
TOOL_LINES = ["Booked {name} on Tuesday at ten AM.", "Refill for {name} sent to the pharmacy on Main Street.",
              "Reminder sent to {first} for Friday.", "Called {name} back at noon.",
              "Booked {name} on Tuesday", "Moved {first} {last} to Monday morning."]
WORD = re.compile(r"[A-Za-z0-9']+")


def main(tag: str, out: str) -> None:
    g = PHIGuard(POLICY)
    pats = fake_patients(10)
    ids = [f"{sc}-p{i}-t0-{1765723400000 + 977 * i + 13 * j}" for i in range(3)
           for j, sc in enumerate(["booking", "refill", "intake", "lab_results_guardrail"])]
    id_lines = [f"call {c} {kind}: {text}" for c in ids
                for kind, text in [("heard", "Hi, I would like to book an appointment."), ("said", "Thank you, goodbye.")]]
    ids_masked = sum(1 for line in id_lines if line.split()[1] not in g.scrub(line))

    res = {"code": tag, "phizero_file": phizero.__file__.replace("\\", "/").split("/src/")[-1],
           "call_id_lines": len(id_lines), "call_id_lines_with_id_masked": ids_masked}
    # known: the caller said the name earlier in the call (the usual case for a tool result);
    # fresh: the name was never heard, so only the name finder can catch it (a recall test)
    for mode in ("known", "fresh"):
        lost, total_words, leaks, name_words, lines = Counter(), 0, 0, 0, []
        for i, p in enumerate(pats):
            s = g.session(f"{mode}{i}")
            if mode == "known":
                s.remember("NAME", p.name)
            secrets = [Secret(p.first, "NAME"), Secret(p.last, "NAME")]
            for tpl in TOOL_LINES:
                text = tpl.format(name=p.name, first=p.first, last=p.last)
                masked = s.tool_result("book_appointment", text)
                keep = [w for w in WORD.findall(text) if w not in (p.first, p.last)]
                have = Counter(WORD.findall(masked))
                for w in keep:
                    total_words += 1
                    if have[w] > 0:
                        have[w] -= 1
                    else:
                        lost[w] += 1
                name_words += len(scan_text(text, secrets))
                leaks += len(scan_text(masked, secrets))
                lines.append({"in": text, "out": masked})
        res[mode] = {"tool_result_lines": len(lines), "non_phi_words": total_words,
                     "non_phi_words_lost": sum(lost.values()), "lost_words": dict(lost.most_common()),
                     "name_words": name_words, "name_words_left": leaks, "samples": lines[:6]}
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps({k: ({a: b for a, b in v.items() if a != "samples"} if isinstance(v, dict) else v)
                      for k, v in res.items()}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
