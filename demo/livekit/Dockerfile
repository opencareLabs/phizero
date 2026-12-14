# LiveKit local audio test image: the demo image plus livekit-agents and the Silero VAD plugin.
# The network is used only at build time (pip). Run on a --internal network.
FROM phizero-demo:0.3
RUN pip install --no-cache-dir livekit-agents==1.9.2 livekit-plugins-silero==1.9.2
COPY demo/app/ /app/
COPY demo/livekit/ /app/lk/
COPY src /src/src
RUN pip install --no-cache-dir --no-deps --force-reinstall /src
ENV VG_INTERNAL_NAMES=agent,llm,cloudtts,livekit,llama VG_SUBNET=172.32.0.0/24 PYTHONPATH=/app
WORKDIR /app/lk
