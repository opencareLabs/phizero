"""Pipecat adapter: the LLM context is masked, streamed tokens are rejoined, TTS is routed."""

from pipecat.frames.frames import LLMContextFrame, LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.services.llm_service import FunctionCallParams
from pipecat.tests.utils import run_test

from phizero.adapters.pipecat import PHIMaskProcessor, PHIUnmaskProcessor, guard_tool, phi_tts_router
from phizero.leakscan import Secret, scan_text

SECRETS = [Secret("Quentaro", "NAME"), Secret("44729183", "MRN")]
MESSAGES = [
    {"role": "system", "content": "You are a clinic scheduling agent."},
    {"role": "assistant", "content": "Who am I speaking with?"},
    {"role": "user", "content": "Hi, this is Marisol Quentaro."},
    {"role": "assistant", "content": "And your medical record number, please?"},
    {"role": "user", "content": [{"type": "text", "text": "Four four seven, two nine one, eight three."}]},
]


class Recorder(FrameProcessor):
    def __init__(self):
        super().__init__()
        self.texts: list[str] = []
        self.contexts: list[str] = []

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame):
            self.texts.append(frame.text)
        if isinstance(frame, LLMContextFrame):
            self.contexts.append(str(frame.context.get_messages()))
        await self.push_frame(frame, direction)


async def test_llm_context_masked(guard):
    fake_llm = Recorder()
    raw = str(MESSAGES)
    assert len(scan_text(raw, SECRETS)) == 2  # without the guard the LLM gets both
    await run_test(Pipeline([PHIMaskProcessor(guard, "p1", llm_engine="cloud-llm"), fake_llm]),
                   frames_to_send=[LLMContextFrame(LLMContext(messages=[dict(m) for m in MESSAGES]))])
    assert fake_llm.contexts and scan_text(fake_llm.contexts[0], SECRETS) == []
    assert "[NAME_1]" in fake_llm.contexts[0] and "[MRN_1]" in fake_llm.contexts[0]
    # system and agent text are never read as an answer to a stale question
    assert "You are a clinic scheduling agent." in fake_llm.contexts[0]
    assert "And your medical record number, please?" in fake_llm.contexts[0]


async def test_stale_question_does_not_mask_agent_text(guard):
    s = guard.session("p1b")
    s.note_agent_turn("Can you confirm your date of birth?")
    msgs = [{"role": "system", "content": "You are a clinic phone agent."},
            {"role": "assistant", "content": "Sure. Can I have your full name?"}]
    out = PHIMaskProcessor(guard, "p1b", llm_engine="cloud-llm").mask_messages(msgs)
    assert out == msgs


async def test_unmask_rejoins_split_tokens_and_routes(guard):
    s = guard.session("p2")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("Hi, this is Marisol Quentaro.")
    cloud, local = Recorder(), Recorder()
    unmask = PHIUnmaskProcessor(guard, "p2", tts_engine="cloud-tts")
    pipe = Pipeline([unmask, phi_tts_router(unmask, {"cloud-tts": cloud, "local-kokoro": local})])
    chunks = ["Thanks [NAM", "E_1], you", " are booked. ", "Tuesday at ten", " works."]
    await run_test(pipe, frames_to_send=[LLMFullResponseStartFrame(), *[LLMTextFrame(c) for c in chunks],
                                         LLMFullResponseEndFrame()])
    assert "".join(local.texts).strip() == "Thanks Marisol Quentaro, you are booked."
    assert "".join(cloud.texts).strip() == "Tuesday at ten works."
    assert scan_text(" ".join(cloud.texts), SECRETS) == []
    assert s.last_agent_turn and "[NAME_1]" in s.last_agent_turn  # next turn's context stays masked


async def test_guard_tool(guard):
    s = guard.session("p3")
    s.note_agent_turn("Who am I speaking with?")
    s.mask("Hi, this is Marisol Quentaro.")
    seen, results = {}, []

    async def book(params):
        seen.update(params.arguments)
        await params.result_callback({"confirmed_for": params.arguments["patient"]})

    async def cb(result, *a, **kw):
        results.append(result)

    params = FunctionCallParams(function_name="book_appointment", tool_call_id="t1",
                                arguments={"patient": "[NAME_1]"}, llm=None, pipeline_worker=None,
                                context=None, result_callback=cb)
    await guard_tool(guard, "p3", "book_appointment", book)(params)
    assert seen == {"patient": "Marisol Quentaro"}  # the tool gets the real name (allowed)
    assert results == [{"confirmed_for": "[NAME_1]"}]  # the LLM gets the token back


async def test_keypad_digits_from_the_dtmf_aggregator_are_masked(guard):
    """v0.8 (N5): Pipecat's DTMFAggregator turns key presses into a user turn "DTMF: 482"; three
    digits are too short for the detector, so the keypad rule masks them in any turn."""
    msgs = [{"role": "assistant", "content": "Please key in your PIN, then press pound."},
            {"role": "user", "content": "DTMF: 4990"},
            {"role": "user", "content": "DTMF: 482"}]
    out = PHIMaskProcessor(guard, "p-dtmf", llm_engine="cloud-llm").mask_messages(msgs)
    text = str(out)
    assert "4990" not in text and "482" not in text
    assert out[1]["content"] == "DTMF: [SECRET_1]"
