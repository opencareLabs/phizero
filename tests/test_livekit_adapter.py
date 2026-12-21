"""LiveKit Agents add-on: masked LLM context, routed TTS, guarded tools, scrubbed log extras.

Runs a real livekit-agents AgentSession in text mode with a fake LLM and fake TTS
engines that record what they were given. No room, no network, no cloud.
"""

import io
import json
import logging

import pytest

lk = pytest.importorskip("livekit.agents")
from livekit.agents import AgentSession, ToolError, function_tool, llm, tts  # noqa: E402
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS  # noqa: E402

from phizero.adapters.livekit import PHIZeroAgent, phi_tool  # noqa: E402
from phizero.leakscan import Secret, scan_text  # noqa: E402
from phizero.logs import PHIScrubFilter  # noqa: E402

SECRETS = [Secret("Marisol", "NAME"), Secret("Quentaro", "NAME"), Secret("44729183", "MRN"),
           Secret("Ilsabet", "NAME"), Secret("Duvernoy", "NAME")]


class FakeLLM(llm.LLM):
    """Answers from a script. Records every chat context it is sent."""

    def __init__(self, replies):
        super().__init__()
        self.replies, self.seen = list(replies), []

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **kw):
        self.seen.append(json.dumps(chat_ctx.to_dict(exclude_timestamp=True)))
        reply = self.replies.pop(0) if self.replies else "Okay."
        return _FakeLLMStream(self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options, reply=reply)


class _FakeLLMStream(llm.LLMStream):
    def __init__(self, llm_, *, reply, **kw):
        super().__init__(llm_, **kw)
        self.reply = reply

    async def _run(self):
        for i in range(0, len(self.reply), 5):  # 5-char chunks split tokens like "[NAM" "E_1]"
            self._event_ch.send_nowait(llm.ChatChunk(id="c", delta=llm.ChoiceDelta(role="assistant", content=self.reply[i:i + 5])))


class FakeTTS(tts.TTS):
    def __init__(self):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=16000, num_channels=1)
        self.texts = []

    def synthesize(self, text, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        self.texts.append(text)
        return _FakeChunked(tts=self, input_text=text, conn_options=conn_options)


class _FakeChunked(tts.ChunkedStream):
    async def _run(self, output_emitter):
        output_emitter.initialize(request_id="r", sample_rate=16000, num_channels=1, mime_type="audio/pcm")
        output_emitter.push(b"\x00\x00" * 1600)


def _agent(guard, sid, **kw):
    cloud, local = FakeTTS(), FakeTTS()
    a = PHIZeroAgent(guard=guard, session_id=sid, llm_engine="cloud-llm", stt_engine="local-whisper",
                     tts_engine="cloud-tts", tts_by_engine={"cloud-tts": cloud, "local-kokoro": local},
                     instructions="You are a clinic phone agent.", **kw)
    return a, cloud, local


async def test_llm_sees_tokens_only(guard):
    fake = FakeLLM(["Who am I speaking with?", "Thanks [NAME_1]. And your medical record number, please?", "Done."])
    agent, _, _ = _agent(guard, "lk1")
    turns = ["Hi, I need to book.", "This is Marisol Quentaro.", "Four four seven, two nine one, eight three."]
    async with AgentSession(llm=fake) as session:
        await session.start(agent)
        for t in turns:
            await session.run(user_input=t)
    raw = " ".join(turns)
    assert len(scan_text(raw, SECRETS)) == 3  # without the guard all three would reach the LLM
    sent = "\n".join(fake.seen)
    assert scan_text(sent, SECRETS) == []
    assert "[NAME_1]" in sent and "[MRN_1]" in sent
    # the history LiveKit keeps in memory stays masked too
    hist = json.dumps(agent.chat_ctx.to_dict(exclude_timestamp=True))
    assert scan_text(hist, SECRETS) == []


async def test_garbled_name_known_from_record(guard):
    fake = FakeLLM(["Okay."])
    agent, _, _ = _agent(guard, "lk2")
    agent.phz_session.remember("NAME", "Ilsabet Duvernoy")  # from the clinic's own lookup
    async with AgentSession(llm=fake) as session:
        await session.start(agent)
        await session.run(user_input="Hi, Il-Sabot here, it's Il- Adouvernuy about my refill.")
    assert scan_text("\n".join(fake.seen), SECRETS) == []


async def test_final_check_blocks_and_asks_again(guard, monkeypatch):
    fake = FakeLLM(["never sent"])
    agent, _, _ = _agent(guard, "lk3")
    s = agent.phz_session
    monkeypatch.setattr(s, "mask_known", lambda text, hop="llm", engine=None: text)  # simulate a value mask cannot remove
    monkeypatch.setattr(s, "mask", lambda text, previous_turn=None, hop="llm", engine=None: text)
    async with AgentSession(llm=fake) as session:
        await session.start(agent)
        result = await session.run(user_input="This is Marisol Quentaro.")
    assert fake.seen == []  # the LLM was not called
    said = " ".join(e.item.text_content or "" for e in result.events if getattr(e, "type", "") == "message")
    assert "say that again" in said
    assert any(e.action == "blocked" and e.hop == "llm" for e in guard.ledger.events)


async def _speak(agent, chunks):
    async def gen():
        for c in chunks:
            yield c
    return [f async for f in agent.tts_node(gen(), None)]


async def test_tts_routes_phi_sentences_to_the_allowed_engine(guard):
    agent, cloud, local = _agent(guard, "lk4")
    s = agent.phz_session
    s.note_agent_turn("Who am I speaking with?")
    s.mask("Hi, this is Marisol Quentaro.")
    frames = await _speak(agent, ["Thanks [NAM", "E_1], you", " are booked. ", "Tuesday at ten", " works."])
    assert frames
    assert local.texts == ["Thanks Marisol Quentaro, you are booked."]
    assert cloud.texts == ["Tuesday at ten works."]
    assert scan_text(" ".join(cloud.texts), SECRETS) == []
    assert agent.phz_routes == ["local-kokoro", "cloud-tts"]


async def test_tts_splits_a_whole_reply_into_sentences(guard):
    agent, cloud, local = _agent(guard, "lk4b")
    s = agent.phz_session
    s.note_agent_turn("Who am I speaking with?")
    s.mask("Hi, this is Marisol Quentaro.")
    await _speak(agent, ["Thank you [NAME_1]. What is your date of birth?"])  # one chunk, two sentences
    assert local.texts == ["Thank you Marisol Quentaro."] and cloud.texts == ["What is your date of birth?"]


async def test_tts_block_mode_speaks_neutral_words(guard, policy):
    from phizero import PHIGuard
    from tests.conftest import make_policy
    g = PHIGuard(make_policy(tts_on_phi="block", local_tts=None), detector=guard.detector)
    agent, cloud, local = _agent(g, "lk5")
    s = agent.phz_session
    s.note_agent_turn("Who am I speaking with?")
    s.mask("Hi, this is Marisol Quentaro.")
    await _speak(agent, ["Thanks [NAME_1], you are booked."])
    assert cloud.texts == ["Thanks you, you are booked."] and local.texts == []


def test_stt_must_be_allowed(guard):
    with pytest.raises(ValueError, match="raw audio"):
        PHIZeroAgent(guard=guard, session_id="x", llm_engine="cloud-llm", stt_engine="cloud-tts",
                     tts_engine="cloud-tts", tts_by_engine={"cloud-tts": FakeTTS(), "local-kokoro": FakeTTS()},
                     instructions="x")
    with pytest.raises(ValueError, match="local-kokoro"):
        PHIZeroAgent(guard=guard, session_id="x", llm_engine="cloud-llm", tts_engine="cloud-tts",
                     tts_by_engine={"cloud-tts": FakeTTS()}, instructions="x")


async def test_phi_tool(guard):
    s = guard.session("lk6")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("Hi, this is Marisol Quentaro.")
    seen = {}

    @function_tool
    @phi_tool(guard, "lk6", "book_appointment")
    async def book_appointment(patient: str, day: str) -> str:
        """Book a visit."""
        seen.update(patient=patient, day=day)
        return f"Booked {patient} on {day}."

    @function_tool
    @phi_tool(guard, "lk6", "send_sms")
    async def send_sms(to: str) -> str:
        """Send a text."""
        return "sent"

    assert book_appointment.info.name == "book_appointment"
    out = await book_appointment(patient="[NAME_1]", day="Tuesday")
    assert seen == {"patient": "Marisol Quentaro", "day": "Tuesday"}  # allowed label comes back
    assert scan_text(out, SECRETS) == [] and "[NAME_" in out  # the LLM gets a token back
    with pytest.raises(ToolError):
        await send_sms(to="Marisol Quentaro")  # raw PHI to a tool without NAME


def test_log_extras_are_scrubbed(guard):
    s = guard.session("lk7")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("Hi, this is Marisol Quentaro.")

    class JsonFmt(logging.Formatter):
        def format(self, r):
            return json.dumps({"msg": r.getMessage(), "user_input": getattr(r, "lk.pii.user_input", None)})

    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(JsonFmt())
    lg = logging.getLogger("livekit.agents.test")
    lg.handlers, lg.propagate = [h], False
    lg.warning("user turn", extra={"lk.pii.user_input": "This is Marisol Quentaro."})
    assert len(scan_text(buf.getvalue(), SECRETS)) == 2  # LiveKit's own extra field leaks without the filter
    buf.truncate(0)
    buf.seek(0)
    h.addFilter(PHIScrubFilter(guard))
    lg.warning("user turn", extra={"lk.pii.user_input": "This is Marisol Quentaro."})
    assert scan_text(buf.getvalue(), SECRETS) == [] and "[NAME]" in buf.getvalue()


def test_cloud_recording_refused_or_warned(guard, caplog):
    """v0.3: LiveKit Cloud recording (record=True) uploads audio and transcripts. Refuse by default."""
    from livekit.agents.voice.agent_session import _resolve_recording_options

    from phizero.adapters.livekit import recording_uploads
    from phizero.guard import PHIBlocked

    cloud_url, self_hosted = "wss://clinic-abc.livekit.cloud", "wss://livekit.clinic.internal"
    on, off = _resolve_recording_options(True), _resolve_recording_options(False)
    assert recording_uploads(on, cloud_url) == ["audio", "transcript", "traces", "logs"]
    assert recording_uploads(off, cloud_url) == []
    assert recording_uploads(on, self_hosted) == []  # a self-hosted server uploads nothing to LiveKit Cloud
    assert recording_uploads(_resolve_recording_options({"audio": False, "traces": False}), cloud_url) == ["transcript", "logs"]

    a, _, _ = _agent(guard, "rec-1")
    with pytest.raises(PHIBlocked, match="record=False"):
        a.phz_check_recording(on, cloud_url)
    assert a.phz_check_recording(off, cloud_url) == []
    w, _, _ = _agent(guard, "rec-2", cloud_recording="warn")
    with caplog.at_level(logging.WARNING, logger="phizero.livekit"):
        assert w.phz_check_recording(on, cloud_url)
    assert "LiveKit Cloud recording on" in caplog.text
    assert guard.ledger.totals().get("livekit:recording/blocked") == 1
    with pytest.raises(ValueError):
        _agent(guard, "rec-3", cloud_recording="maybe")


async def test_text_session_without_cloud_starts(guard):
    """on_enter runs the recording check; a local text session has no LiveKit Cloud URL and starts."""
    a, _, _ = _agent(guard, "rec-4")
    fake = FakeLLM(["Hello."])
    async with AgentSession(llm=fake) as sess:
        await sess.start(a)
        await sess.run(user_input="Hi.")
    assert len(fake.seen) == 1
    assert "livekit:recording/blocked" not in guard.ledger.totals()


async def test_keypad_digits_never_reach_the_llm(guard):
    """v0.8 (N5): LiveKit's GetDtmfTask sends keyed digits as <dtmf_inputs>...</dtmf_inputs>; three
    digits are too short for the detector, and the PIN asked for is a SECRET."""
    fake = FakeLLM(["Please key in your PIN, then press pound.", "Thanks.", "Done."])
    agent, _, _ = _agent(guard, "lk-dtmf")
    async with AgentSession(llm=fake) as session:
        await session.start(agent)
        await session.run(user_input="I want to check my account.")
        await session.run(user_input="<dtmf_inputs>4 9 9 0</dtmf_inputs>")
        await session.run(user_input="<dtmf_inputs>7 3 1</dtmf_inputs>")
    sent = "\n".join(fake.seen)
    assert "4 9 9 0" not in sent and "7 3 1" not in sent
    assert "[SECRET_1]" in sent and "<dtmf_inputs>" in sent
