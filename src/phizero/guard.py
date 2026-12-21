"""PHIGuard: the one object every adapter talks to.

    guard = PHIGuard(load_policy("phizero.yaml"))
    s = guard.session("call-42")
    masked = s.mask(transcript, previous_turn=agent_question)   # -> LLM
    out = s.for_tts(llm_reply, "cloud-tts")                     # -> TTS
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any

from . import fuzzy, spelled
from .detect import Detector, Span, expected_label, medicine_slot
from .ledger import Ledger
from .policy import Policy
from .rules import RULES, regex
from .vault import _NUMRUN, TOKEN, InMemoryVaultStore, Vault, VaultStore, spoken_to_digits

NEUTRAL: dict[str, str] = RULES["neutral"]

# v0.8 (A3): token-shaped text, for label names from the shared rules only ("[STEP_2]" is prompt text).
TOKEN_LABELS = sorted(set(RULES["priority"]) | set(NEUTRAL) | {"PHI"}, key=lambda s: (-len(s), s))
_L = "|".join(TOKEN_LABELS)
SPOKEN_TOKEN = re.compile(rf"\[({_L})(?:_\d+)?\]|\b({_L})_\d+\b")
UNKNOWN_TOKEN_WORDS: str = RULES["unknown_token"]
# v0.8 (N5): keypad entries sent as text, and secret-named fields in logs and traces.
KEYPAD = regex(RULES["keypad"])
SECRET_FIELDS = regex(RULES["secret_fields"])
SECRET_FIELD_TEXT = regex(RULES["secret_field_text"])
_KEYPAD_LABELS = {"SECRET", "CARD", "EXPIRY", "PHONE", "MRN", "MEMBER_ID", "DOB"}


class PHIBlocked(Exception):
    """Text with PHI was headed somewhere the policy does not allow. Carries labels, never values."""

    def __init__(self, hop: str, labels: list[str], reason: str):
        super().__init__(f"{hop}: blocked {sorted(set(labels))} ({reason})")
        self.hop, self.labels, self.reason = hop, labels, reason


@dataclass
class TTSRoute:
    text: str
    engine: str
    action: str  # allowed | routed | blocked | clean
    labels: list[str]


class PHIGuard:
    def __init__(self, policy: Policy, detector: Detector | None = None, ledger: Ledger | None = None,
                 vault_store: VaultStore | None = None):
        """vault_store: where the sessions' tokens live. Default: this process. Give every copy of
        an app the same shared store (phizero.redis_store.RedisVaultStore) when several copies
        serve the same calls."""
        self.policy = policy
        self.detector = detector or Detector(policy.detection)
        self.ledger = ledger or Ledger()
        self.vault_store: VaultStore = vault_store if vault_store is not None else InMemoryVaultStore()
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self.watched: list[tuple[str, str]] = []

    def watch(self, label: str, values: list[str]) -> None:
        """Values that may be said on any call today, e.g. the appointment list. They are not
        PHI the LLM sees; a heard word that equals or sounds like one is masked, even on its
        first mention and when STT garbles it ("Il-Sabot" for Ilsabet)."""
        with self._lock:
            self.watched += [(label, v) for v in values if v and v.strip()]

    def session(self, session_id: str) -> Session:
        with self._lock:
            s = self._sessions.get(session_id)
            if s is None:
                s = self._sessions[session_id] = Session(self, session_id)
            return s

    def end_session(self, session_id: str) -> None:
        """Drop the session and its vault, in the store too (memory mode keeps tokens only for the call)."""
        with self._lock:
            self._sessions.pop(session_id, None)
        self.vault_store.purge(session_id)

    def all_vault_values(self) -> list[str]:
        with self._lock:
            return [v for s in self._sessions.values() for v in s.vault.values()]

    def for_memory(self, text: str, session_id: str | None = None, engine: str | None = None) -> str:
        """v0.8 (N3): text about to be written to agent memory or a vector store. With a session id,
        PHI becomes that session's tokens (labels in policy.memory.allow_labels stay real) and the
        tokens stop resolving when the session ends. Without one, a one-way scrub ([NAME])."""
        if session_id is not None:
            return self.session(session_id).for_memory(text, engine=engine)
        out = self.scrub(text)
        self.ledger.add("memory", "scrubbed", engine=engine)
        return out

    def scrub_field(self, key: Any, value: Any) -> Any:
        """One log or trace field. A field named like a keypad entry or a secret (spec/rules.yaml
        secret_fields: Digits, dtmf*, password, pin, otp, api_key) is replaced whole by [SECRET]."""
        if value is not None and isinstance(key, str) and SECRET_FIELDS.search(key) and not isinstance(value, bool):
            return "[SECRET]"
        if isinstance(value, str):
            return self.scrub(value)
        if isinstance(value, dict):
            return {k: self.scrub_field(k, x) for k, x in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(self.scrub_field(key, x) for x in value)
        return value

    def scrub(self, text: str) -> str:
        """One-way scrub for logs and traces: every known or detected value -> [LABEL].

        Runs the same full check as the last check before the LLM (known values,
        sound-alike names, the detector on the text with placeholders taken out),
        again on its own output, until that check finds nothing (at most 3 passes).
        """
        with self._lock:
            sessions = list(self._sessions.values())
        # v0.8 (N5): "Digits=1234", "pin: 4990", '"password": "x"' lose the value
        text = SECRET_FIELD_TEXT.sub(lambda m: m.group(1) + m.group(2) + "[SECRET]", text)
        for _ in range(3):
            spans: list[tuple[int, int, str]] = []
            bare = _blank(text)
            spans += [(a, b, "ID_NUMBER") for a, b in keypad_spans(bare)]
            for s in sessions:
                spans += [(a, b, s.vault.label_of(t) or "PHI") for a, b, t in s.vault.find_known(bare)]
                spans += [(a, b, lab) for a, b, (lab, _v) in s._watch_hits(bare)]
                if s.number_context:  # logs and traces get the same digit masking as the model
                    spans += [(a, b, lab) for a, b, lab in digit_run_spans(bare)]
            if not sessions:
                spans += [(a, b, lab) for a, b, (lab, _v) in _watch_find(bare, self.watched)]
            spans += [(sp.start, sp.end, sp.label) for sp in _bare_find(self.detector, text)]
            text, labels = _replace(text, spans, lambda lab, _v: f"[{lab}]")
            if not labels:
                break
        return text


class Session:
    def __init__(self, guard: PHIGuard, session_id: str):
        self.guard = guard
        self.id = session_id
        self.vault = Vault(guard.vault_store, session_id)
        self.last_agent_turn: str | None = None
        self._since_number_ask = 99  # agent turns since the agent last asked for a number, an ID or a date
        self.watched: list[tuple[str, str]] = []
        self.unsure: set[str] = set()
        # v0.8 (N1, N7): where each token came from, and what the tools returned, in this call
        self.verified = False
        self._from_record: set[str] = set()
        self._caller_said: set[str] = set()
        self._tool_values: set[str] = set()

    def set_verified(self, verified: bool = True) -> None:
        """v0.8 (N1): the app matched the caller to the record (its own check). With policy
        read_back.enabled, record values of the gated labels may then be spoken in part."""
        self.verified = verified
        self.guard.ledger.add("tts", "verified" if verified else "unverified", session=self.id)

    def watch(self, label: str, values: list[str]) -> None:
        """Like PHIGuard.watch, for this session only (e.g. the record found by caller ID)."""
        self.watched += [(label, v) for v in values if v and v.strip()]

    def note_unsure(self, words) -> None:
        """Words the STT was unsure of (low word confidence). A capitalised one that is not an
        everyday word is masked as a NAME by the next masks: a garbled name is often unsure."""
        self.unsure |= {w.strip(" ,.;:!?\"'") for w in words if w}

    def _watch_hits(self, bare: str) -> list[tuple[int, int, tuple[str, str]]]:
        return _watch_find(bare, self.guard.watched + self.watched)

    def _unsure_spans(self, bare: str) -> list[tuple[int, int, str]]:
        out = []
        for w in self.unsure:
            lw = w.lower().replace("'", "")  # "I'm" -> "im", a stop word
            head = w.lower().split("'")[0]   # "That's" -> "that"
            if len(w) < 3 or not w[0].isupper() or not re.fullmatch(r"[A-Za-z][A-Za-z'\-]*", w) \
                    or lw in fuzzy.COMMON or lw in fuzzy.STOP or fuzzy.drug_like(lw) \
                    or ("'" in w and (head in fuzzy.COMMON or head in fuzzy.STOP)):
                continue
            for m in re.finditer(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", bare):
                if not medicine_slot(bare, m.start()):
                    out.append((m.start(), m.end(), "NAME"))
        return out

    @property
    def policy(self) -> Policy:
        return self.guard.policy

    # ---- LLM hop ----
    def mask(self, text: str, previous_turn: str | None = None, hop: str = "llm", engine: str | None = None) -> str:
        """Replace PHI with stable tokens.

        previous_turn is what the other speaker said just before. None means
        "use the last agent turn seen"; "" means "no context" (system text,
        agent text, tool output). engine: the policy engine the masked text goes to,
        kept on the ledger event so a report can count per vendor.
        """
        prev = previous_turn if previous_turn is not None else self.last_agent_turn
        bare = _blank(text)  # tokens already in the text are never re-masked
        spans = [(s.start, s.end, s.label) for s in self.guard.detector.find(bare, prev)]
        # the caller's own flow (no explicit context, or the last agent turn): the number-ask window applies
        caller_turn = previous_turn is None or previous_turn == self.last_agent_turn
        if (caller_turn and self.number_context) or (prev and NUMBER_ASK.search(prev)):
            digits = digit_run_spans(bare)
            spans += digits
            if digits and caller_turn:  # a piece was said: the next caller turn may hold the next piece
                self._since_number_ask = 0
        spans += [(a, b, self.vault.label_of(t) or "PHI", t) for a, b, t in self.vault.find_known(bare)]
        spans += [(a, b, lab, self.vault.token_for(lab, v)) for a, b, (lab, v) in self._watch_hits(bare)]
        spans += self._unsure_spans(bare)
        # v0.8 (N5): keypad entries are masked in every turn, whatever the window
        if keypad := keypad_spans(bare):
            exp = expected_label(prev) or expected_label(self.last_agent_turn)
            spans += [(a, b, exp if exp in _KEYPAD_LABELS else "ID_NUMBER") for a, b in keypad]
        out, labels = _replace(text, spans, self.vault.token_for)
        if labels:
            self.guard.ledger.add(hop, "masked", engine=engine, labels=labels, session=self.id)
            new = _tokens(out) - _tokens(text)
            if hop.endswith(":result"):
                self._from_record |= new
            elif hop == "llm" and previous_turn != "":
                self._caller_said |= new
        return out

    def mask_known(self, text: str, hop: str = "llm", engine: str | None = None) -> str:
        """Mask only values the vault already knows (exact and sound-alike). Tokens already
        in the text are left alone. Used after learn() found something the first mask missed."""
        spans = [(a, b, self.vault.label_of(t) or "PHI", t) for a, b, t in self.vault.find_known(_blank(text))]
        out, labels = _replace(text, spans, self.vault.token_for)
        if labels:
            self.guard.ledger.add(hop, "masked", engine=engine, labels=labels, session=self.id,
                                  reason="found by the final check")
        return out

    def note_agent_turn(self, text: str) -> None:
        """Remember what the agent said, so the next caller answer has context."""
        self.last_agent_turn = text
        self._since_number_ask = 0 if NUMBER_ASK.search(text or "") else self._since_number_ask + 1

    @property
    def number_context(self) -> bool:
        """True for the caller turn that answers an ask for a number, an ID or a date, and the turn after it:
        a caller often says a record number in pieces, so every 3+ digit run there is masked."""
        return self._since_number_ask <= 1

    def assert_clean(self, text: str, engine: str, hop: str = "llm") -> None:
        """Raise PHIBlocked if text still holds PHI and the engine may not have it."""
        if self.policy.engine(engine).phi_allowed:
            return
        labels = self.learn(text)
        if labels:
            self.guard.ledger.add(hop, "blocked", engine=engine, labels=labels, reason="raw PHI to engine without phi_allowed", session=self.id)
            raise PHIBlocked(hop, labels, f"engine {engine!r} is not allowed PHI")
        self.guard.ledger.add(hop, "allowed", engine=engine, session=self.id)

    def remember(self, label: str, value: str) -> str:
        """Add a value this session should treat as known PHI, before anyone says it
        (e.g. the record your own system looked up for this caller). Returns its token.
        Known names then also match when STT garbles them."""
        tok = self.vault.token_for(label, value)
        self._from_record.add(tok)
        return tok

    def _raw_spans(self, text: str) -> list[tuple[int, int, str]]:
        """The full check: known values (exact and sound-alike) and the detector,
        on the text with tokens and placeholders blanked out."""
        bare = _blank(text)
        spans = [(a, b, self.vault.label_of(t) or "PHI") for a, b, t in self.vault.find_known(bare)]
        spans += [(a, b, lab) for a, b, (lab, _v) in self._watch_hits(bare)]
        spans += [(s.start, s.end, s.label) for s in self.guard.detector.find(bare)]
        return spans

    def _raw_labels(self, text: str) -> list[str]:
        return [lab for _, _, lab in self._raw_spans(text)]

    def learn(self, text: str) -> list[str]:
        """Run the full check and keep every value it finds in the vault, so later
        masks, logs and traces catch it too. Returns the labels found."""
        bare = _blank(text)
        labels = [self.vault.label_of(t) or "PHI" for _, _, t in self.vault.find_known(bare)]
        for _a, _b, (lab, v) in self._watch_hits(bare):
            labels.append(lab)
            self.vault.token_for(lab, v)
        for s in self.guard.detector.find(bare):
            labels.append(s.label)
            # keep only real text: a span may run over a blanked token ("Thank you [NAME_1]")
            for part in re.split(r"\s{3,}", bare[s.start:s.end]):
                part = part.strip(" ,.;:-\t\n")
                if re.search(r"[A-Za-z0-9]", part):
                    self.vault.token_for(s.label, part)
        return labels

    def unmask(self, text: str) -> str:
        return self.vault.rehydrate(text)

    # ---- TTS hop ----
    def for_tts(self, text: str, engine: str) -> TTSRoute:
        """Decide what a TTS engine gets for this LLM reply (which may hold tokens)."""
        pol = self.policy
        text = self._speakable(text, engine)
        tokens = [m.group(0) for m in TOKEN.finditer(text) if self.vault.value_of(m.group(0))]
        labels = [self.vault.label_of(t) for t in tokens]
        raw = self._raw_labels(text)
        e = pol.engine(engine)
        if not tokens and not raw:
            self.guard.ledger.add("tts", "allowed", engine=engine, session=self.id)
            return TTSRoute(text, engine, "clean", [])
        if e.phi_allowed:
            self.guard.ledger.add("tts", "rehydrated", engine=engine, labels=labels + raw, session=self.id)
            return TTSRoute(self.vault.rehydrate(text), engine, "allowed", labels + raw)
        if pol.tts_on_phi == "route_local" and pol.local_tts:
            self.guard.ledger.add("tts", "routed", engine=pol.local_tts, labels=labels + raw,
                                  reason=f"{engine} not allowed PHI", session=self.id)
            return TTSRoute(self.vault.rehydrate(text), pol.local_tts, "routed", labels + raw)
        if raw:
            text = self.mask(text, previous_turn="", hop="tts", engine=engine)
        neutral = TOKEN.sub(lambda m: NEUTRAL.get(self.vault.label_of(m.group(0)) or "", "that detail"), text)
        self.guard.ledger.add("tts", "blocked", engine=engine, labels=labels + raw,
                              reason="PHI spoken as neutral words", session=self.id)
        return TTSRoute(neutral, engine, "blocked", labels + raw)

    def _speakable(self, text: str, engine: str) -> str:
        """What may be said at all, before routing (v0.8). Token-shaped text this call did not issue
        becomes neutral words (A3; never a guessed value). A SECRET is never spoken. With the read-back
        gate on (N1), a record value of a gated label the caller did not say is held until verified,
        then spoken in part only."""
        unknown: list[str] = []

        def drop_unknown(m: re.Match) -> str:
            whole = m.group(0)
            if whole.startswith("[") and self.vault.value_of(whole):
                return whole
            unknown.append(m.group(1) or m.group(2))
            return UNKNOWN_TOKEN_WORDS

        text = SPOKEN_TOKEN.sub(drop_unknown, text)
        if unknown:
            self.guard.ledger.add("tts", "unknown_token", engine=engine, labels=unknown, session=self.id,
                                  reason="token not issued in this call, spoken as neutral words")
        rb = self.policy.read_back
        secret: list[str] = []
        held: list[str] = []
        part: list[str] = []

        def gate(m: re.Match) -> str:
            t = m.group(0)
            lab = self.vault.label_of(t)
            if lab == "SECRET":
                secret.append(lab)
                return NEUTRAL["SECRET"]
            if rb.enabled and lab in rb.labels and t in self._from_record and t not in self._caller_said:
                if self.verified and rb.partial_after_verified:
                    tail = re.sub(r"[^A-Za-z0-9]", "", self.vault.value_of(t) or "")[-rb.partial_chars:]
                    part.append(lab)
                    return "the one ending in " + " ".join(tail)
                held.append(lab)
                return NEUTRAL.get(lab or "", UNKNOWN_TOKEN_WORDS)
            return t

        text = TOKEN.sub(gate, text)
        for action, labs, why in (("blocked", secret, "a secret is never spoken"),
                                  ("held", held, "read-back gate: record value, caller not verified"
                                   if not self.verified else "read-back gate: never read back in full"),
                                  ("partial", part, "read-back gate: last characters only")):
            if labs:
                self.guard.ledger.add("tts", action, engine=engine, labels=labs, reason=why, session=self.id)
        return text

    def tts_stream(self, engine: str) -> TTSStream:
        """For a streamed LLM reply: push() each chunk, end() at the end; each returns the TTS routes
        for the whole sentences it could release (see sentence_cut)."""
        return TTSStream(self, engine)

    # ---- tools ----
    def tool_args(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Real values back only for labels this tool may get; raw PHI of other labels is blocked."""
        cfg = self.policy.tools.get(tool)
        allow = set(cfg.allow_phi) if cfg else set()
        hop = f"tool:{tool}"
        bad: list[str] = []
        given: list[str] = []

        def walk(v: Any) -> Any:
            if isinstance(v, str):
                bad.extend(lab for lab in self._raw_labels(v) if lab not in allow)
                given.extend(self.vault.label_of(m.group(0)) for m in TOKEN.finditer(v)
                             if self.vault.label_of(m.group(0)) in allow)
                return self.vault.rehydrate(v, allow)
            if isinstance(v, dict):
                return {k: walk(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [walk(x) for x in v]
            return v

        out = walk(args)
        bad_ids = [k for k in (cfg.id_args if cfg else []) if isinstance(args, dict) and k in args
                   and not self._issued(args[k])]
        if bad_ids:
            self.guard.ledger.add(hop, "blocked", labels=["ID_NUMBER"] * len(bad_ids),
                                  reason=f"id argument(s) {bad_ids} not issued in this call", session=self.id)
            raise PHIBlocked(hop, ["ID_NUMBER"] * len(bad_ids),
                             f"tool {tool!r}: {bad_ids} must be a token or a tool result from this call")
        if bad:
            self.guard.ledger.add(hop, "blocked", labels=bad, reason="PHI label not in tool allowlist", session=self.id)
            raise PHIBlocked(hop, bad, f"tool {tool!r} may not receive {sorted(set(bad))}")
        self.guard.ledger.add(hop, "rehydrated" if given else "allowed", labels=given, session=self.id)
        return out

    def _issued(self, v: Any) -> bool:
        """v0.8 (N7): a token this call issued, or a value a tool returned in this call."""
        if not isinstance(v, (str, int)) or isinstance(v, bool):
            return False
        s = str(v).strip()
        return bool(TOKEN.fullmatch(s) and self.vault.value_of(s)) or s in self._tool_values

    def tool_result(self, tool: str, result: Any) -> Any:
        """Mask what a tool returns before it goes back into the LLM context."""
        if isinstance(result, str):
            out = self.mask(result, previous_turn="", hop=f"tool:{tool}:result")
            for v in (result.strip(), out.strip()):
                if len(v) <= 64:
                    self._tool_values.add(v)  # an ID the model may pass to the next tool
            return out
        if isinstance(result, dict):
            return {k: self.tool_result(tool, v) for k, v in result.items()}
        if isinstance(result, (list, tuple)):
            return [self.tool_result(tool, v) for v in result]
        if isinstance(result, int) and not isinstance(result, bool):
            self._tool_values.add(str(result))
        return result

    # ---- memory hop ----
    def for_memory(self, text: str, engine: str | None = None) -> str:
        """v0.8 (N3): mask text before an agent-memory or vector-store write. Every find becomes this
        session's token, so it stops resolving when the session ends (PHIGuard.end_session purges the
        vault). Labels in policy.memory.allow_labels are written as real values. Never a SECRET."""
        out = self.mask(text, previous_turn="", hop="memory", engine=engine)
        if self.learn(out):  # the full check found more (a value the first mask missed)
            out = self.mask_known(out, hop="memory", engine=engine)
        allow = set(self.policy.memory.allow_labels) - {"SECRET"}
        return self.vault.rehydrate(out, allow) if allow else out


_SENTENCE_END = re.compile(r"[.!?](?:\s|$)|\n")
# A sentence that ends in a lone letter, a NATO word or a digit may be one piece of a value spelled
# or read out over several sentences ("M. A. R.", "555. Then 301."): hold it for the next one.
_HOLD = re.compile(r"(?:(?<![A-Za-z])[A-Za-z]|\b(?:" + "|".join(re.escape(w) for w in spelled.NATO)
                   + r"|zero|oh|one|two|three|four|five|six|seven|eight|nine)|\d)[.!?]?\s*\Z", re.I)
MAX_HOLD = 400  # characters; past this a held sentence is released anyway


def sentence_cut(buf: str) -> int:
    """Where a streamed buffer can be cut for one TTS route, or 0: after a sentence end with no
    token cut in half ("[PHO" "NE_1]"), and not after a sentence that may hold one piece of a
    spelled or split value (_HOLD), unless the buffer is longer than MAX_HOLD."""
    cut = 0
    for m in _SENTENCE_END.finditer(buf):
        head = buf[: m.end()]
        if head.count("[") != head.count("]"):
            continue
        cut = m.end()
        if not _HOLD.search(head) or len(head) > MAX_HOLD:
            return cut
    return 0


class TTSStream:
    """Streamed LLM text -> TTS routes, one per releasable piece (Session.tts_stream)."""

    def __init__(self, session: Session, engine: str):
        self.session, self.engine, self._buf = session, engine, ""

    def push(self, chunk: str) -> list[TTSRoute]:
        self._buf += chunk
        out = []
        while cut := sentence_cut(self._buf):
            piece, self._buf = self._buf[:cut], self._buf[cut:]
            if piece.strip():
                out.append(self.session.for_tts(piece, self.engine))
        return out

    def end(self) -> list[TTSRoute]:
        piece, self._buf = self._buf, ""
        return [self.session.for_tts(piece, self.engine)] if piece.strip() else []


def _replace(text: str, spans: list[tuple], make) -> tuple[str, list[str]]:
    """Replace non-overlapping spans using make(label, value).

    A span is (start, end, label) or (start, end, label, known_token). Longest
    span wins; on a tie a value the vault already knows wins, so "Marisol"
    said alone gets the same token as before.
    """
    norm = [(s[0], s[1], s[2], s[3] if len(s) > 3 else None) for s in spans]
    norm.sort(key=lambda s: (s[0], -(s[1] - s[0]), s[3] is None))
    keep: list[tuple[int, int, str, str | None]] = []
    for s in norm:
        if keep and s[0] < keep[-1][1]:
            if s[1] > keep[-1][1]:
                p = keep[-1]
                keep[-1] = (p[0], s[1], p[2], None)
            continue
        keep.append(s)
    out, last, labels = [], 0, []
    for a, b, lab, tok in keep:
        piece = text[a:b]
        if TOKEN.fullmatch(piece.strip()):
            continue
        out.append(text[last:a])
        out.append(tok if tok else make(lab, piece))
        labels.append(lab)
        last = b
    out.append(text[last:])
    return "".join(out), labels


_PLACEHOLDER = re.compile(r"\[[A-Z][A-Z_]*(?:_\d+)?\]")

# v0.7: an agent turn that asks for a number, an ID or a date. The caller's answer, and the turn after it, may
# hold the value in pieces ("0 1 8." then "1 5 9 0 8."); each piece is too short for the detector on its own.
NUMBER_ASK = re.compile(r"\b(?:numbers?|digits?|id|dob|date of birth|birth\s?date|born|phone|mrn|record|member|"
                        r"account|policy|ssn|social security|zip|postal code|code)\b", re.I)


def digit_run_spans(bare: str) -> list[tuple[int, int, str]]:
    """Inside the number-ask window: every run of 2 or more digits, written or spoken ("zero eight"), as an
    ID_NUMBER span (the last piece of a split number is often two digits)."""
    return [(m.start(), m.start() + len(m.group(0).rstrip(" ,.-/()+")), "ID_NUMBER")
            for m in _NUMRUN.finditer(bare) if len(spoken_to_digits(m.group(0))) >= 2]


def _blank(text: str) -> str:
    """Tokens ([NAME_1]) and scrub placeholders ([NAME]) -> spaces of the same length."""
    return _PLACEHOLDER.sub(lambda m: " " * len(m.group(0)), text)


def _tokens(text: str) -> set[str]:
    return {m.group(0) for m in TOKEN.finditer(text)}


def keypad_spans(bare: str) -> list[tuple[int, int]]:
    """v0.8 (N5): the keypad digits in text (spec/rules.yaml `keypad`): the first group that matched."""
    out = []
    for m in KEYPAD.finditer(bare):
        g = next(i for i in range(1, (m.lastindex or 0) + 1) if m.group(i) is not None)
        a, b = m.span(g)
        while b > a and bare[b - 1] in " ,":
            b -= 1
        while a < b and bare[a] in " ,":
            a += 1
        if b > a:
            out.append((a, b))
    return out


def _watch_find(text: str, watched: list[tuple[str, str]]) -> list[tuple[int, int, tuple[str, str]]]:
    """Spans of text that equal or sound like a word of a watched value: (start, end, (label, value))."""
    if not watched:
        return []
    words: dict[str, tuple[str, str]] = {}
    for lab, v in watched:
        for w in fuzzy.secret_words(v):
            if w not in fuzzy.COMMON:
                words.setdefault(w, (lab, v))
    return fuzzy.find(text, words)


def _bare_find(detector: Detector, text: str) -> list[Span]:
    return detector.find(_blank(text))


def contains_token(text: str) -> bool:
    return bool(TOKEN.search(text))


__all__ = ["PHIGuard", "Session", "PHIBlocked", "TTSRoute", "TTSStream", "NEUTRAL", "Span", "contains_token",
           "sentence_cut"]
