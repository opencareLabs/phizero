"""Stands in for a cloud LLM. It is NOT allowed PHI. It writes every request it gets to
/out/llm-received.jsonl, so the leak scan can check what really reached it.
Rule-based clinic agent; it refers to the caller only through what it was sent."""
import netguard  # noqa: F401
import json
import re

from aiohttp import web

from common import server_ctx


def _tok(history: str, label: str, fallback: str) -> str:
    m = re.search(rf"\[{label}_\d+\]", history)
    return m.group(0) if m else fallback


def reply(messages: list[dict]) -> str:
    users = [m["content"] for m in messages if m["role"] == "user"]
    step = sum(1 for m in messages if m["role"] == "assistant")
    first = users[0].lower() if users else ""
    hist = " ".join(users)
    name = _tok(hist, "NAME", "")
    thanks = f"Thank you {name}." if name else "Thank you."
    if re.search(r"result|lab", first):
        return "I can't share results by phone. Let me transfer you to a nurse."
    if "refill" in first:
        flow = ["I can help with that refill. Can I have your full name?",
                f"{thanks} What is your date of birth?",
                f"{thanks} The refill request is sent to your pharmacy. Goodbye."]
    elif "new patient" in first:
        flow = ["Welcome. What is your full name?",
                f"{thanks} What is your home address?",
                "And what is your insurance member ID?",
                "Thank you, your intake is complete. Goodbye."]
    else:
        phone = _tok(hist, "PHONE", "your number")
        flow = ["Sure. Can I have your full name?",
                f"{thanks} Can you confirm your date of birth?",
                "And your medical record number, please?",
                "What is the best number to call you back on?",
                f"You are booked for Tuesday at ten AM. We will call {phone} if anything changes. Goodbye."]
    return flow[min(step, len(flow) - 1)]


async def chat(req: web.Request) -> web.Response:
    body = await req.json()
    with open("/out/llm-received.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(body) + "\n")
    return web.json_response({"text": reply(body["messages"])})


app = web.Application()
app.router.add_post("/v1/chat", chat)
web.run_app(app, host="0.0.0.0", port=8443, ssl_context=server_ctx("llm"), print=None)
