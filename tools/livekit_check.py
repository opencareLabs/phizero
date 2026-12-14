"""In-process check of the LiveKit add-on over the fake-patient call scripts.

A real livekit-agents AgentSession runs in text mode (no room, no network). The LLM and
the cloud TTS are fakes that record everything they get; each reply is then spoken
through PHIZeroAgent.tts_node. Caller turns are the scripts' turns, plus the names as
Whisper really garbled them in the demo. Prints counts only.

Usage: python tools/livekit_check.py [out.json]
"""
import asyncio
import json
import re
import sys

from livekit.agents import AgentSession, llm, tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

from phizero import PHIGuard, Policy
from phizero.adapters.livekit import PHIZeroAgent
from phizero.evals import SCRIPTS, fake_patients
from phizero.leakscan import scan_text_detail

POLICY = Policy.model_validate({
    "engines": [
        {"name": "local-whisper", "kind": "stt", "phi_allowed": True},
        {"name": "cloud-llm", "kind": "llm", "endpoint": "https://llm.example.com/v1"},
        {"name": "cloud-tts", "kind": "tts", "endpoint": "wss://tts.example.com/v1"},
        {"name": "local-piper", "kind": "tts", "phi_allowed": True},
    ],
    "tts_on_phi": "route_local", "local_tts": "local-piper",
})
GARBLED = {"Ilsabet Duvernoy": ["Il-Sabot, Duvernoy", "Il- Adouvernuy"]}


class RecLLM(llm.LLM):
    def __init__(self):
        super().__init__()
        self.seen, self.next = [], None

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **kw):
        self.seen.append(json.dumps(chat_ctx.to_dict(exclude_timestamp=True)))
        users = " ".join(m.text_content or "" for m in chat_ctx.items if isinstance(m, llm.ChatMessage) and m.role == "user")
        name = re.search(r"\[NAME_\d+\]", users)
        reply = (f"Thank you {name.group(0)}. " if name else "") + (self.next or "Goodbye.")
        return _S(self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options, reply=reply)


class _S(llm.LLMStream):
    def __init__(self, l, *, reply, **kw):
        super().__init__(l, **kw)
        self.reply = reply

    async def _run(self):
        for i in range(0, len(self.reply), 6):
            self._event_ch.send_nowait(llm.ChatChunk(id="c", delta=llm.ChoiceDelta(role="assistant", content=self.reply[i:i + 6])))


class RecTTS(tts.TTS):
    def __init__(self):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=16000, num_channels=1)
        self.texts = []

    def synthesize(self, text, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        self.texts.append(text)
        return _C(tts=self, input_text=text, conn_options=conn_options)


class _C(tts.ChunkedStream):
    async def _run(self, out):
        out.initialize(request_id="r", sample_rate=16000, num_channels=1, mime_type="audio/pcm")
        out.push(b"\x00\x00" * 160)


async def main():
    guard = PHIGuard(POLICY)
    rec_llm, cloud, local = RecLLM(), RecTTS(), RecTTS()
    pats = fake_patients(3)
    secrets = [s for p in pats for s in p.secrets()]
    calls = turns = 0
    for pi, p in enumerate(pats):
        for kind in SCRIPTS:
            for variant in [p.name] + GARBLED.get(p.name, []):
                sid = f"{kind}-{pi}-{calls}"
                script = p.script(kind)
                first = llm.ChatContext()
                first.add_message(role="assistant", content=script[0][0])
                agent = PHIZeroAgent(guard=guard, session_id=sid, llm_engine="cloud-llm", stt_engine="local-whisper",
                                     tts_engine="cloud-tts", tts_by_engine={"cloud-tts": cloud, "local-piper": local},
                                     instructions="You are a clinic phone agent.", chat_ctx=first)
                async with AgentSession(llm=rec_llm) as session:
                    await session.start(agent)
                    for i, (_, caller) in enumerate(script):
                        rec_llm.next = script[i + 1][0] if i + 1 < len(script) else None
                        res = await session.run(user_input=caller.replace(p.name, variant))
                        said = " ".join(e.item.text_content or "" for e in res.events
                                        if getattr(e, "type", "") == "message" and e.item.role == "assistant")

                        async def one(t=said):
                            yield t
                        async for _ in agent.tts_node(one(), None):
                            pass
                        turns += 1
                calls += 1
    hits = {
        "llm": scan_text_detail("\n".join(rec_llm.seen), secrets),
        "cloud_tts": scan_text_detail("\n".join(cloud.texts), secrets),
    }
    out = {
        "calls": calls, "turns": turns, "llm_requests": len(rec_llm.seen), "phi_values_planted": len(secrets),
        "phi_found_in_llm_requests": {"exact": sum(v == "exact" for v in hits["llm"].values()),
                                      "fuzzy": sum(v == "fuzzy" for v in hits["llm"].values())},
        "phi_found_in_cloud_tts": {"exact": sum(v == "exact" for v in hits["cloud_tts"].values()),
                                   "fuzzy": sum(v == "fuzzy" for v in hits["cloud_tts"].values())},
        "tts_sentences": {"cloud-tts": len(cloud.texts), "local-piper": len(local.texts)},
        "blocked_llm_calls": sum(1 for e in guard.ledger.events if e.hop == "llm" and e.action == "blocked"),
        "masked_before_llm": guard.ledger.labels("llm", "masked"),
    }
    if "--debug" in sys.argv:  # which request leaked (fake values only)
        for req in rec_llm.seen:
            if scan_text_detail(req, secrets):
                print(scan_text_detail(req, secrets), [m["content"] for m in json.loads(req)["items"] if m.get("role") == "user"])
                break
    print(json.dumps(out, indent=1))
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        open(args[0], "w", encoding="utf-8").write(json.dumps(out, indent=1))


asyncio.run(main())
