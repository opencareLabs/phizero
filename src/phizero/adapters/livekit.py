"""LiveKit Agents adapter (livekit-agents 1.9).

Uses the public pipeline nodes of ``livekit.agents.Agent`` (llm_node, tts_node,
on_user_turn_completed), so it needs no change in LiveKit itself.

    guard = PHIGuard(load_policy("phizero.yaml"))
    agent = PHIZeroAgent(
        guard=guard, session_id=ctx.room.name,
        llm_engine="cloud-llm", stt_engine="local-whisper",
        tts_engine="cloud-tts", tts_by_engine={"cloud-tts": cloud_tts, "local-piper": piper_tts},
        instructions="You are a clinic phone agent.",
    )
    await AgentSession(stt=..., llm=..., vad=...).start(agent=agent, room=ctx.room)
    install_log_filter(guard)   # LiveKit logs transcripts in extra={"lk.pii.*": ...}

What each hop gets:

* LLM: every text in the chat context is masked (``[NAME_1]``); images and raw
  audio parts are dropped. The whole context then goes through the final check;
  what it finds is masked too, and if PHI is still there the LLM is not called.
* Chat history: the user's new message is masked in place, and the agent's
  reply keeps its tokens, so the history held in memory and in LiveKit's own
  spans stays masked.
* TTS: the reply is cut into sentences once tokens are whole. A sentence with
  PHI is spoken by a ``phi_allowed`` engine (route_local) or with neutral
  words (block); a clean one goes to the main engine.
* Tools: wrap the function with ``phi_tool`` before ``@function_tool``.
* STT: the STT engine must be ``phi_allowed`` in the policy (it hears raw audio).
"""

from __future__ import annotations

import functools
import inspect
import logging
import re
from collections.abc import AsyncIterable
from typing import Any

from livekit import rtc
from livekit.agents import Agent, ModelSettings, ToolError, get_job_context, llm, tts
from livekit.agents.utils.misc import is_cloud

from ..guard import PHIBlocked, PHIGuard, Session

_SENTENCE_END = re.compile(r"[.!?](?:\s|$)")
_log = logging.getLogger("phizero.livekit")


class PHIZeroAgent(Agent):
    def __init__(self, *, guard: PHIGuard, session_id: str, llm_engine: str, tts_engine: str,
                 tts_by_engine: dict[str, tts.TTS], stt_engine: str | None = None,
                 blocked_reply: str | None = "Sorry, could you say that again?",
                 cloud_recording: str = "refuse", **agent_kwargs: Any):
        if cloud_recording not in ("refuse", "warn", "allow"):
            raise ValueError("cloud_recording must be 'refuse', 'warn' or 'allow'")
        pol = guard.policy
        if stt_engine is not None and not pol.engine(stt_engine).phi_allowed:
            raise ValueError(f"stt engine {stt_engine!r} hears raw audio, so it must have phi_allowed: true")
        pol.engine(llm_engine)
        for name in tts_by_engine:
            if pol.engine(name).kind != "tts":
                raise ValueError(f"{name!r} is not a tts engine in the policy")
        if tts_engine not in tts_by_engine:
            raise ValueError(f"tts_by_engine has no TTS for the main engine {tts_engine!r}")
        local = pol.local_tts if pol.tts_on_phi == "route_local" else None
        if local and local not in tts_by_engine:
            raise ValueError(f"tts_on_phi is route_local, so tts_by_engine needs {local!r}")
        super().__init__(**agent_kwargs)
        self.phz_guard, self.phz_session_id = guard, session_id
        self.phz_llm_engine, self.phz_tts_engine = llm_engine, tts_engine
        self.phz_tts = dict(tts_by_engine)
        self.phz_blocked_reply = blocked_reply
        self.phz_cloud_recording = cloud_recording
        self.phz_routes: list[str] = []  # engine per spoken sentence, for tests and reports

    @property
    def phz_session(self) -> Session:
        return self.phz_guard.session(self.phz_session_id)

    # ---- chat history ----
    async def on_enter(self) -> None:
        """Mask each user message as it is added to the history, on every path (voice turns,
        typed input, generate_reply(user_input=...)). Call super().on_enter() if you override.
        Also refuses (or warns about) LiveKit Cloud recording, see phz_check_recording."""
        self.session.on("conversation_item_added", self._phz_item_added)
        job = get_job_context(required=False)
        url = job._info.url if job is not None else None  # no public getter in livekit-agents 1.9
        opts = getattr(getattr(self.session, "_opts", None), "recording_options", None)
        try:
            self.phz_check_recording(opts, url)
        except PHIBlocked:
            self.session.shutdown(drain=False)
            raise

    def phz_check_recording(self, options: dict | None, url: str | None) -> list[str]:
        """LiveKit uploads session audio, transcript, traces and logs to LiveKit Cloud when
        recording is on and the server is LiveKit Cloud (``record=True``, or ``record`` not given
        and recording on for the project). Those hold raw audio and transcripts. Returns the
        features that would upload; raises PHIBlocked when cloud_recording is 'refuse'."""
        on = recording_uploads(options, url)
        if not on or self.phz_cloud_recording == "allow":
            return on
        s = self.phz_session
        reason = f"LiveKit Cloud recording on: {', '.join(on)}; start the session with record=False or cover LiveKit with a BAA"
        if self.phz_cloud_recording == "refuse":
            s.guard.ledger.add("livekit:recording", "blocked", engine="livekit-cloud", reason=reason, session=s.id)
            raise PHIBlocked("livekit:recording", [], reason)
        s.guard.ledger.add("livekit:recording", "warned", engine="livekit-cloud", reason=reason, session=s.id)
        _log.warning("PHIZero: %s", reason)
        return on

    async def on_exit(self) -> None:
        self.session.off("conversation_item_added", self._phz_item_added)

    def _phz_item_added(self, ev) -> None:
        msg = ev.item
        if isinstance(msg, llm.ChatMessage) and msg.role == "user":
            prev = _last_assistant_text(self.chat_ctx.items, before=msg)
            msg.content = [self.phz_session.mask(c, previous_turn=prev) if isinstance(c, str) else c
                           for c in msg.content]

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        """Mask the caller's words in place, with the agent's last question as context."""
        prev = _last_assistant_text(turn_ctx.items, before=new_message)
        new_message.content = [self.phz_session.mask(c, previous_turn=prev) if isinstance(c, str) else c
                               for c in new_message.content]

    # ---- LLM hop ----
    def phz_mask_chat_ctx(self, chat_ctx: llm.ChatContext) -> llm.ChatContext | None:
        """A masked copy of chat_ctx, or None when PHI would still reach the LLM."""
        s = self.phz_session
        if s.policy.engine(self.phz_llm_engine).phi_allowed:
            return chat_ctx
        items, previous, dropped = [], "", 0
        for it in chat_ctx.items:
            if isinstance(it, llm.ChatMessage):
                ctx = previous if it.role == "user" else ""
                content = []
                for c in it.content:
                    if isinstance(c, str):
                        content.append(s.mask(c, previous_turn=ctx))
                    elif isinstance(c, (llm.ImageContent, llm.AudioContent)):
                        dropped += 1  # an insurance card photo or raw audio is PHI too
                    else:
                        content.append(c)
                it = it.model_copy(update={"content": content})
                if it.role == "assistant":
                    previous = it.text_content or ""
            elif isinstance(it, llm.FunctionCallOutput):
                it = it.model_copy(update={"output": s.mask(it.output, previous_turn="", hop=f"tool:{it.name}:result")})
            elif isinstance(it, llm.FunctionCall):
                it = it.model_copy(update={"arguments": s.mask(it.arguments, previous_turn="")})
            items.append(it)
        if dropped:
            s.guard.ledger.add("llm", "blocked", engine=self.phz_llm_engine, labels=["MEDIA"] * dropped,
                               reason="image or audio part dropped", session=s.id)
        flat = "\n".join(_texts(items))
        if s.learn(flat):  # the final check found more: mask it and check again
            items = [_mask_known_item(s, it) for it in items]
            try:
                s.assert_clean("\n".join(_texts(items)), self.phz_llm_engine)
            except PHIBlocked:
                return None
        else:
            s.guard.ledger.add("llm", "allowed", engine=self.phz_llm_engine, session=s.id)
        return llm.ChatContext(items)

    async def llm_node(self, chat_ctx: llm.ChatContext, tools: list[llm.Tool], model_settings: ModelSettings):
        masked = self.phz_mask_chat_ctx(chat_ctx)
        if masked is None:
            if self.phz_blocked_reply:
                yield self.phz_blocked_reply
            return
        async for chunk in self.phz_llm(masked, tools, model_settings):
            yield chunk

    def phz_llm(self, chat_ctx: llm.ChatContext, tools: list[llm.Tool], model_settings: ModelSettings):
        """The LLM call itself. Override to wrap another llm_node."""
        return Agent.default.llm_node(self, chat_ctx, tools, model_settings)

    # ---- TTS hop ----
    async def tts_node(self, text: AsyncIterable[str], model_settings: ModelSettings) -> AsyncIterable[rtc.AudioFrame]:
        buf = ""
        async for delta in text:
            buf += delta
            while cut := _ready(buf):  # one sentence at a time, so each gets its own route
                sentence, buf = buf[:cut], buf[cut:]
                async for f in self._phz_speak(sentence):
                    yield f
        async for f in self._phz_speak(buf):
            yield f

    async def _phz_speak(self, sentence: str) -> AsyncIterable[rtc.AudioFrame]:
        if not sentence.strip():
            return
        route = self.phz_session.for_tts(sentence, self.phz_tts_engine)
        self.phz_routes.append(route.engine)
        async with self.phz_tts[route.engine].synthesize(route.text.strip()) as stream:
            async for ev in stream:
                yield ev.frame


def phi_tool(guard: PHIGuard, session_id: str, tool: str):
    """Decorator for a LiveKit tool function, placed under @function_tool:

        @function_tool
        @phi_tool(guard, "call-1", "book_appointment")
        async def book_appointment(ctx: RunContext, patient: str, dob: str) -> str: ...

    Tokens in string arguments become real values only for labels the policy lets
    this tool have; other raw PHI raises ToolError. The result is masked before
    the LLM sees it."""

    def deco(fn):
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        async def wrapped(*args, **kwargs):
            s = guard.session(session_id)
            bound = sig.bind(*args, **kwargs)
            strs = {k: v for k, v in bound.arguments.items() if isinstance(v, (str, dict, list))}
            try:
                bound.arguments.update(s.tool_args(tool, strs))
            except PHIBlocked as e:
                raise ToolError(f"blocked by PHIZero policy: {sorted(set(e.labels))}") from None
            return s.tool_result(tool, await fn(*bound.args, **bound.kwargs))

        return wrapped

    return deco


def recording_uploads(options: dict | None, url: str | None) -> list[str]:
    """Recording features that LiveKit would upload to LiveKit Cloud for this session."""
    if not options or not url or not is_cloud(url):
        return []
    return [k for k in ("audio", "transcript", "traces", "logs") if options.get(k)]


def _ready(buf: str) -> int:
    """End of the first whole sentence (no token cut in half), or 0."""
    for m in _SENTENCE_END.finditer(buf):
        head = buf[: m.end()]
        if head.count("[") == head.count("]"):
            return m.end()
    return 0


def _texts(items: list) -> list[str]:
    out = []
    for it in items:
        if isinstance(it, llm.ChatMessage):
            out += [c for c in it.content if isinstance(c, str)]
        elif isinstance(it, llm.FunctionCallOutput):
            out.append(it.output)
        elif isinstance(it, llm.FunctionCall):
            out.append(it.arguments)
    return out


def _mask_known_item(s: Session, it):
    if isinstance(it, llm.ChatMessage):
        return it.model_copy(update={"content": [s.mask_known(c) if isinstance(c, str) else c for c in it.content]})
    if isinstance(it, llm.FunctionCallOutput):
        return it.model_copy(update={"output": s.mask_known(it.output)})
    if isinstance(it, llm.FunctionCall):
        return it.model_copy(update={"arguments": s.mask_known(it.arguments)})
    return it


def _last_assistant_text(items: list, before) -> str:
    prev = ""
    for it in items:
        if it is before:
            break
        if isinstance(it, llm.ChatMessage) and it.role == "assistant":
            prev = it.text_content or ""
    return prev


__all__ = ["PHIZeroAgent", "phi_tool", "recording_uploads"]
