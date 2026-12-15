"""Stands in for a cloud TTS vendor. It is NOT allowed PHI. It logs every text it gets to
/out/cloudtts-received.jsonl and speaks it with its own Piper copy."""
import netguard  # noqa: F401
import io
import json
import wave

from aiohttp import web
from piper import PiperVoice

from common import server_ctx

voice = PiperVoice.load("/models/en_US-lessac-medium.onnx")


async def tts(req: web.Request) -> web.Response:
    text = (await req.json())["text"]
    with open("/out/cloudtts-received.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"text": text}) + "\n")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        voice.synthesize_wav(text, w)
    return web.Response(body=buf.getvalue(), content_type="audio/wav")


app = web.Application()
app.router.add_post("/tts", tts)
web.run_app(app, host="0.0.0.0", port=8443, ssl_context=server_ctx("cloudtts"), print=None)
