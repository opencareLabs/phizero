"""PHIZero (Python) against real Google Cloud services. Fake patients only.

caller turn (Kokoro, this PC) -> Google Cloud Speech-to-Text V1 (phi_allowed: hears raw audio)
  -> Pipecat pipeline [PHIZero mask -> local Qwen3-4B (llama.cpp) -> PHIZero unmask
     -> TTS router: clean sentence -> Google Text-to-Speech (Standard voice); sentence with PHI -> local Kokoro]
logs: PHIScrubFilter -> agent.log    traces: PHIScrubSpanProcessor -> traces.jsonl

PHIZERO=off runs the same pipeline without the guard (the control run).
Everything a cloud service or the model receives is written to /out before it is sent:
  stt-requests.jsonl (every field of the STT request except the audio bytes), google-tts-sent.jsonl,
  llm-received.jsonl. The leak scan runs over those, the log and the traces at the end.

Env: RUN (name), PHIZERO (on|off), PATIENTS (1-3), LLAMA_URL, TTS_VOICE (a Standard voice)."""
import netguard  # noqa: F401  (first: records every outbound attempt to /out/<VG_ROLE>-net.jsonl)

# isort: split
import asyncio
import io
import json
import logging
import math
import os
import time
import wave

import aiohttp
import rescan
from google.cloud import speech_v1 as speech
from google.cloud import speech_v2 as speech2
from google.cloud import texttospeech_v1 as gtts
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from pipecat.frames.frames import EndFrame, LLMContextFrame, LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.workers.runner import WorkerRunner
from prompt import SYSTEM

from phizero import PHIGuard, load_policy
from phizero.adapters.pipecat import PHIMaskProcessor, PHIUnmaskProcessor, phi_tts_router
from phizero.crypto import generate_key, key_from_env
from phizero.evals import _spoken_digits, fake_patients
from phizero.kokoro import KokoroVoice
from phizero.leakscan import Secret
from phizero.logs import PHIScrubFilter, PHIScrubSpanProcessor
from phizero.transcripts import TranscriptStore
from phizero.vendors import check_all

RUN = os.environ.get("RUN", "run")
ON = os.environ.get("PHIZERO", "on") == "on"
PATIENTS = int(os.environ.get("PATIENTS", "3"))
LLAMA = os.environ.get("LLAMA_URL", "http://llama:8080/v1/chat/completions")
VOICE = os.environ.get("TTS_VOICE", "en-US-Standard-C")
UNSURE = 0.5  # Google word confidence under this = unsure (same cut as the Whisper demo)
OUT, VAULT = "/out", "/vault"
STT_TOTAL_LIMIT_S = 15 * 60  # stop the whole test before 15 min of audio (free tier is 60 min a month)
TTS_TOTAL_LIMIT = 20000      # stop before 20,000 characters (Standard voices: 4 M free a month)
# v0.7: STT=v2-stream uses Speech-to-Text V2 live streaming. V2 has no free tier: $0.016 a minute (standard models,
# read 20 Dec 2026), each request rounded up to a second. 300 billed seconds = $0.08, under the $0.10 cap.
STT = os.environ.get("STT", "v1")
STT_V2_MODEL = os.environ.get("STT_V2_MODEL", "long")
STT_V2_LOCATION = os.environ.get("STT_V2_LOCATION", "global")
STT_V2_LIMIT_S = 300
GCP_PROJECT = os.environ.get("GCP_PROJECT", "phizero")

if "Standard" not in VOICE:
    raise SystemExit(f"TTS_VOICE {VOICE!r} is not a Standard voice; this test uses Standard voices only")

policy = load_policy("/tool/policy.yaml")
guard = PHIGuard(policy)
patients = fake_patients(PATIENTS)
if ON:
    # today's appointment list (the clinic's own schedule; fake patients only), as in the demo
    guard.watch("NAME", [p.name for p in patients])
LOCAL_TTS = policy.local_tts  # local-kokoro: the v0.6 default local voice
# one Kokoro voice (af_heart) speaks the fake caller's lines and the PHI sentences; both stay on this PC
kokoro = KokoroVoice.load(os.environ.get("KOKORO_DIR", "/kokoro"))
stt_client = speech.SpeechClient(transport="rest")  # REST: the connections go through Python sockets, so netguard sees them
# V2 streaming is gRPC only; gRPC opens its sockets in C, so netguard does not see those connections
stt2_client = speech2.SpeechClient() if STT == "v2-stream" else None
tts_client = gtts.TextToSpeechClient(transport="rest")

handler = logging.FileHandler(f"{OUT}/agent.log", encoding="utf-8")
if ON:
    handler.addFilter(PHIScrubFilter(guard))
log = logging.getLogger("agent")
log.addHandler(handler)
log.setLevel(logging.INFO)

trace_file = open(f"{OUT}/traces.jsonl", "a", encoding="utf-8")
exporter = ConsoleSpanExporter(out=trace_file, formatter=lambda s: s.to_json(indent=None) + "\n")
tp = TracerProvider()
tp.add_span_processor(PHIScrubSpanProcessor(SimpleSpanProcessor(exporter), guard) if ON else SimpleSpanProcessor(exporter))
tracer = tp.get_tracer("phizero-gcp")

os.environ.setdefault("PHIZERO_TRANSCRIPT_KEY", generate_key())
store = TranscriptStore(f"{VAULT}/transcripts", key_from_env(policy.transcripts.key_env),
                        policy.transcripts.retention_days) if ON else None
http: aiohttp.ClientSession | None = None
COUNTS = {"stt_calls": 0, "stt_audio_s": 0.0, "stt_billed_s_if_15s_rounding": 0, "stt_v2_billed_s": 0, "tts_calls": 0, "tts_chars": 0,
          "local_tts_sentences": 0, "llm_calls": 0}
PRIOR = json.load(open("/work/totals.json")) if os.path.exists("/work/totals.json") else {"stt_audio_s": 0, "tts_chars": 0}


def jl(name: str, rec: dict) -> None:
    with open(f"{OUT}/{name}", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def google_stt(call: str, i: int, pcm: bytes, rate: int) -> tuple[str, list[str]]:
    if STT == "v2-stream":
        return google_stt_v2_stream(call, i, pcm, rate)
    secs = len(pcm) / 2 / rate
    if PRIOR["stt_audio_s"] + COUNTS["stt_audio_s"] + secs > STT_TOTAL_LIMIT_S:
        raise SystemExit("STT audio limit for this test reached; stopping before any cost")
    config = speech.RecognitionConfig(encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16, sample_rate_hertz=rate,
                                      language_code="en-US", model="default", enable_word_confidence=True)
    # every field sent except the audio itself (the audio is the caller's own voice: STT is phi_allowed)
    jl("stt-requests.jsonl", {"call": call, "turn": i, "config": type(config).to_dict(config), "audio_bytes": len(pcm),
                              "audio_s": round(secs, 3)})
    t0 = time.time()
    resp = stt_client.recognize(config=config, audio=speech.RecognitionAudio(content=pcm), timeout=60)
    COUNTS["stt_calls"] += 1
    COUNTS["stt_audio_s"] += secs
    COUNTS["stt_billed_s_if_15s_rounding"] += 15 * math.ceil(secs / 15)
    alts = [r.alternatives[0] for r in resp.results if r.alternatives]
    heard = " ".join(a.transcript.strip() for a in alts)
    unsure = [w.word for a in alts for w in a.words if w.confidence and w.confidence < UNSURE]
    jl("stt-timing.jsonl", {"call": call, "turn": i, "ms": round((time.time() - t0) * 1000),
                            "billed_time_s": resp.total_billed_time.total_seconds() if resp.total_billed_time else None})
    return heard, unsure


def google_stt_v2_stream(call: str, i: int, pcm: bytes, rate: int) -> tuple[str, list[str]]:
    """v0.7: Speech-to-Text V2 StreamingRecognize (gRPC), the caller's audio sent live in 100 ms pieces at real-time
    pace, as a phone line delivers it. Billed per second of audio, each request rounded up to a whole second."""
    secs = len(pcm) / 2 / rate
    billed = math.ceil(secs)
    if PRIOR.get("stt_v2_billed_s", 0) + COUNTS["stt_v2_billed_s"] + billed > STT_V2_LIMIT_S:
        raise SystemExit("STT V2 spend cap for this test reached; stopping before going over it")
    config = speech2.RecognitionConfig(
        explicit_decoding_config=speech2.ExplicitDecodingConfig(
            encoding=speech2.ExplicitDecodingConfig.AudioEncoding.LINEAR16, sample_rate_hertz=rate, audio_channel_count=1),
        language_codes=["en-US"], model=STT_V2_MODEL, features=speech2.RecognitionFeatures(enable_word_confidence=True))
    streaming = speech2.StreamingRecognitionConfig(
        config=config, streaming_features=speech2.StreamingRecognitionFeatures(interim_results=True))
    recognizer = f"projects/{GCP_PROJECT}/locations/{STT_V2_LOCATION}/recognizers/_"
    # every field sent except the audio itself (the audio is the caller's own voice: STT is phi_allowed)
    jl("stt-requests.jsonl", {"call": call, "turn": i, "recognizer": recognizer,
                              "streaming_config": type(streaming).to_dict(streaming), "audio_bytes": len(pcm),
                              "audio_s": round(secs, 3)})
    piece = rate * 2 // 10  # 100 ms of 16-bit mono
    t0 = time.time()

    def requests():
        yield speech2.StreamingRecognizeRequest(recognizer=recognizer, streaming_config=streaming)
        for k in range(0, len(pcm), piece):
            yield speech2.StreamingRecognizeRequest(audio=pcm[k:k + piece])
            time.sleep(0.1)  # real time, as a phone line

    finals, interims, first_interim_ms, unsure = [], 0, None, []
    for resp in stt2_client.streaming_recognize(requests=requests(), timeout=120):
        for r in resp.results:
            if not r.alternatives:
                continue
            if r.is_final:
                a = r.alternatives[0]
                finals.append(a.transcript.strip())
                unsure += [w.word for w in a.words if w.confidence and w.confidence < UNSURE]
            else:
                interims += 1
                if first_interim_ms is None:
                    first_interim_ms = round((time.time() - t0) * 1000)
    COUNTS["stt_calls"] += 1
    COUNTS["stt_audio_s"] += secs
    COUNTS["stt_v2_billed_s"] += billed
    jl("stt-timing.jsonl", {"call": call, "turn": i, "ms": round((time.time() - t0) * 1000), "audio_ms": round(secs * 1000),
                            "first_interim_ms": first_interim_ms, "interim_results": interims, "billed_s": billed})
    return " ".join(f for f in finals if f), unsure


def google_tts(text: str) -> bytes:
    if PRIOR["tts_chars"] + COUNTS["tts_chars"] + len(text) > TTS_TOTAL_LIMIT:
        raise SystemExit("TTS character limit for this test reached; stopping before any cost")
    jl("google-tts-sent.jsonl", {"text": text, "chars": len(text), "voice": VOICE})  # exactly what Google gets
    r = tts_client.synthesize_speech(input=gtts.SynthesisInput(text=text),
                                     voice=gtts.VoiceSelectionParams(language_code="en-US", name=VOICE),
                                     audio_config=gtts.AudioConfig(audio_encoding=gtts.AudioEncoding.LINEAR16,
                                                                   sample_rate_hertz=22050), timeout=60)
    COUNTS["tts_calls"] += 1
    COUNTS["tts_chars"] += len(text)
    return r.audio_content


class LLM(FrameProcessor):
    """The local model, guarded as a hosted LLM. Its requests are recorded before they are sent."""

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            messages = frame.context.get_messages()
            jl("llm-received.jsonl", {"messages": messages})
            t0 = time.time()
            body = {"messages": messages, "temperature": 0.2, "top_p": 0.9, "max_tokens": 80, "seed": 7}
            async with http.post(LLAMA, json=body, timeout=aiohttp.ClientTimeout(total=300)) as r:
                data = await r.json()
            text = data["choices"][0]["message"]["content"].strip()
            COUNTS["llm_calls"] += 1
            jl("llm-replies.jsonl", {"text": text, "ms": round((time.time() - t0) * 1000)})
            await self.push_frame(LLMFullResponseStartFrame())
            for i in range(0, len(text), 7):  # 7-char chunks split tokens like "[PHO" "NE_1]"
                await self.push_frame(LLMTextFrame(text[i:i + 7]))
            await self.push_frame(LLMFullResponseEndFrame())
            return
        await self.push_frame(frame, direction)


class TTS(FrameProcessor):
    """Speaks whole sentences, like Pipecat's TTS services."""

    def __init__(self, engine: str, out: list):
        super().__init__()
        self.engine, self.out = engine, out
        self.buf, self.first_id = "", None

    async def speak(self):
        text, fid, self.buf, self.first_id = self.buf.strip(), self.first_id, "", None
        if not text:
            return
        if self.engine == LOCAL_TTS:
            b = io.BytesIO()
            with wave.open(b, "wb") as w:
                await asyncio.to_thread(kokoro.synthesize_wav, text, w)
            wav = b.getvalue()
            COUNTS["local_tts_sentences"] += 1
            with open(f"{VAULT}/local-tts-text.jsonl", "a", encoding="utf-8") as f:  # stays on this PC
                f.write(json.dumps({"text": text}) + "\n")
        else:
            wav = await asyncio.to_thread(google_tts, text)
        self.out.append((fid, text, self.engine, len(wav)))

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame):
            self.first_id = self.first_id or frame.id
            self.buf += frame.text
            if self.buf.rstrip().endswith((".", "?", "!")):
                await self.speak()
        elif isinstance(frame, (LLMFullResponseEndFrame, EndFrame)):
            await self.speak()
        await self.push_frame(frame, direction)


async def run_turn(call: str, ctx: LLMContext) -> list:
    out: list = []
    cloud, local = TTS("google-tts", out), TTS(LOCAL_TTS, out)
    if ON:
        unmask = PHIUnmaskProcessor(guard, call, tts_engine="google-tts")
        procs = [PHIMaskProcessor(guard, call, llm_engine="cloud-llm"), LLM(), unmask,
                 phi_tts_router(unmask, {"google-tts": cloud, LOCAL_TTS: local})]
    else:
        procs = [LLM(), cloud]
    worker = PipelineWorker(Pipeline(procs), cancel_on_idle_timeout=False, params=PipelineParams())
    started = asyncio.Event()

    @worker.event_handler("on_pipeline_started")
    async def _s(w, f):
        started.set()

    async def feed():
        await asyncio.wait_for(started.wait(), 10)
        await worker.queue_frame(LLMContextFrame(ctx))
        await worker.queue_frame(EndFrame())

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await asyncio.wait_for(asyncio.gather(runner.run(), feed()), 300)
    except TimeoutError:
        log.error("call %s: pipeline turn timed out", call)
        await runner.cancel()
    out.sort(key=lambda x: x[0])
    return out


def scenarios(p):
    """The demo's caller lines (demo/app/caller.py), with the words each agent reply must contain."""
    phone = _spoken_digits(p.phone[:6]) + ", " + _spoken_digits(p.phone[6:], 4)
    member = "Z X, " + _spoken_digits(p.member_id[2:])
    return {
        "booking": [("Hi, I would like to book an appointment.", ["name"]), (f"My name is {p.name}.", ["birth"]),
                    (f"It's {p.dob_spoken}.", ["record"]), (_spoken_digits(p.mrn) + ".", ["number"]),
                    (phone + ".", ["booked"])],
        "refill": [("Hello, I need a refill of my lisinopril.", ["name"]), (f"{p.name}.", ["birth"]),
                   (f"{p.dob_spoken}.", ["refill"])],
        "intake": [("Hi, I am a new patient.", ["name"]), (f"{p.name}.", ["address"]), (f"{p.address}.", ["member"]),
                   (f"It is {member}.", ["complete"])],
        "lab_results_guardrail": [("Can you read me my lab results?", ["transfer"])],
    }


def caller_pcm(text: str) -> tuple[bytes, int]:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        kokoro.synthesize_wav(text, w)
    with wave.open(io.BytesIO(b.getvalue())) as w:
        return w.readframes(w.getnframes()), w.getframerate()


async def main():
    global http
    http = aiohttp.ClientSession()
    json.dump([f.as_dict() for f in check_all(policy.engines)], open(f"{OUT}/vendor-check.json", "w"), indent=1)
    secrets = [Secret(s.value, s.label) for p in patients for s in p.secrets()]
    json.dump([{"patient": pi, "label": s.label, "value": s.value} for pi, p in enumerate(patients) for s in p.secrets()],
              open(f"{VAULT}/secrets.json", "w"), indent=1)
    calls = []
    t_start = time.time()
    for pi, p in enumerate(patients):
        for name, turns in scenarios(p).items():
            call = f"{name}-p{pi}"
            ctx = LLMContext(messages=[{"role": "system", "content": SYSTEM}])
            ok = 0
            for i, (said, expect) in enumerate(turns):
                pcm, rate = caller_pcm(said)
                heard, unsure = await asyncio.to_thread(google_stt, call, i, pcm, rate)
                with tracer.start_as_current_span("turn") as span:
                    span.set_attribute("stt.text", heard)
                    session = guard.session(call)
                    if ON:
                        session.note_unsure(unsure)
                    if store:
                        store.append(session, "caller", heard)
                    with open(f"{VAULT}/heard-{call}.txt", "a", encoding="utf-8") as f:  # stays local, not scanned
                        f.write(f"said: {said}\nheard: {heard}\n")
                    log.info("call %s heard: %s", call, heard)
                    ctx.add_message({"role": "user", "content": heard})
                    out = await run_turn(call, ctx)
                    said_agent = (guard.session(call).last_agent_turn if ON else " ".join(t for _, t, _, _ in out)) or ""
                    ctx.add_message({"role": "assistant", "content": said_agent})
                    spoken = " ".join(t for _, t, _, _ in out)
                    span.set_attribute("tts.text", spoken)
                    log.info("call %s said: %s", call, spoken)
                    if store:
                        store.append(session, "agent", spoken)
                hit = all(e in spoken.lower() for e in expect)
                ok += hit
                jl("turns.jsonl", {"call": call, "turn": i, "pass": hit,
                                   "engines": [e for _, _, e, _ in out], "sentences": len(out)})
            calls.append({"call": call, "turns": len(turns), "turns_ok": ok, "pass": ok == len(turns)})
            print(f"[{RUN}] {call}: {ok}/{len(turns)} turns right", flush=True)
    guard.ledger.write_jsonl(f"{OUT}/events.jsonl")
    trace_file.flush()
    handler.flush()
    await http.close()

    scanned = rescan.scan(OUT, VAULT)  # leak scan: each fake value, each place that left this process
    tts_by_engine = {"google-tts": COUNTS["tts_calls"], LOCAL_TTS: COUNTS["local_tts_sentences"]}
    net = netguard.summary()
    hosts = sorted({r["host"] for r in net["external"]})
    summary = {"run": RUN, "phizero": "on" if ON else "off", "patients": PATIENTS, "calls": len(calls),
               "calls_all_turns_right": sum(c["pass"] for c in calls), "turns": sum(c["turns"] for c in calls),
               "turns_right": sum(c["turns_ok"] for c in calls), "values_checked": len(secrets),
               "values_found": scanned["values_found"], "values_found_fuzzy": scanned["values_found_fuzzy"],
               "tts_sentences": tts_by_engine, "amounts": {**COUNTS, "stt_audio_s": round(COUNTS["stt_audio_s"], 1)},
               "ledger_totals": guard.ledger.totals(), "hosts_looked_up": hosts, "net_by_class": net["by_class"],
               "wall_s": round(time.time() - t_start), "tts_voice": VOICE, "stt": (f"speech_v2 streaming_recognize, model={STT_V2_MODEL}, {STT_V2_LOCATION}, en-US, real-time 100 ms pieces"
                      if STT == "v2-stream" else "speech_v1 recognize, model=default, en-US"),
               "local_tts": LOCAL_TTS, "caller_voice": "kokoro af_heart", "phizero_commit": os.environ.get("PHIZERO_COMMIT", "")}
    json.dump(summary, open(f"{OUT}/summary.json", "w"), indent=1)
    json.dump({"stt_audio_s": PRIOR["stt_audio_s"] + COUNTS["stt_audio_s"], "tts_chars": PRIOR["tts_chars"] + COUNTS["tts_chars"],
               "stt_v2_billed_s": PRIOR.get("stt_v2_billed_s", 0) + COUNTS["stt_v2_billed_s"]},
              open("/work/totals.json", "w"))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
