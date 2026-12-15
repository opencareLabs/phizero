"""Stands in for a cloud LLM vendor. It is NOT allowed PHI. It writes every request it gets to
/out/llm-received.jsonl, so the leak scan can check what really reached the "vendor".

LLM_MODE=local (default): the reply comes from a real open model (Qwen3-4B-Instruct-2507, GGUF,
CPU only) served by llama.cpp in the `phz-llama` container on the same internal network.
LLM_MODE=stub: the v0.1/v0.2 rule-based clinic agent (no model needed)."""
import netguard  # noqa: F401
import json
import os
import re
import time

import aiohttp
from aiohttp import web

from common import server_ctx

MODE = os.environ.get("LLM_MODE", "local")
LLAMA = os.environ.get("LLAMA_URL", "http://llama:8080/v1/chat/completions")
http: aiohttp.ClientSession | None = None


def _tok(history: str, label: str, fallback: str) -> str:
    m = re.search(rf"\[{label}_\d+\]", history)
    return m.group(0) if m else fallback


def rule_reply(messages: list[dict]) -> str:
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


async def model_reply(messages: list[dict]) -> tuple[str, dict]:
    t0 = time.time()
    body = {"messages": messages, "temperature": 0.2, "top_p": 0.9, "max_tokens": 80, "seed": 7}
    async with http.post(LLAMA, json=body, timeout=aiohttp.ClientTimeout(total=240)) as r:
        data = await r.json()
    text = data["choices"][0]["message"]["content"].strip()
    use = data.get("usage", {})
    return text, {"ms": round((time.time() - t0) * 1000), "prompt_tokens": use.get("prompt_tokens"),
                  "completion_tokens": use.get("completion_tokens")}


async def chat(req: web.Request) -> web.Response:
    body = await req.json()
    with open("/out/llm-received.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(body) + "\n")
    if MODE == "stub":
        return web.json_response({"text": rule_reply(body["messages"])})
    text, stats = await model_reply(body["messages"])
    # what the vendor sent back (the model's own words: it may echo or invent PHI-like text)
    with open("/out/llm-replies.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"text": text, **stats}) + "\n")
    return web.json_response({"text": text})


async def on_start(app):
    global http
    http = aiohttp.ClientSession()


app = web.Application()
app.on_startup.append(on_start)
app.router.add_post("/v1/chat", chat)
web.run_app(app, host="0.0.0.0", port=8443, ssl_context=server_ctx("llm"), print=None)
