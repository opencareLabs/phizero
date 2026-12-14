# PHIZero demo image. The network is used only at build time (pip).
# Models are mounted read-only at run time; containers run on a --internal network.
FROM python:3.12-slim
RUN pip install --no-cache-dir \
      faster-whisper==1.2.1 piper-tts==1.9.1 presidio-analyzer==2.2.366 pipecat-ai==1.18.0 \
      opentelemetry-sdk==1.46.1 cryptography==51.0.1 pyyaml==6.0.4 pydantic==2.14.4 \
      rapidfuzz==3.14.7 jellyfish==1.3.0 \
      https://github.com/explosion/spacy-models/releases/download/en_core_web_lg-3.8.0/en_core_web_lg-3.8.0-py3-none-any.whl \
      https://github.com/explosion/spacy-models/releases/download/en_core_web_md-3.8.0/en_core_web_md-3.8.0-py3-none-any.whl
COPY pyproject.toml README.md LICENSE NOTICE /src/
COPY src /src/src
COPY spec /src/spec
RUN pip install --no-cache-dir --no-deps /src
ENV HF_HUB_OFFLINE=1 PYTHONUNBUFFERED=1 VG_SUBNET=172.31.0.0/24 VG_INTERNAL_NAMES=agent,llm,cloudtts \
    MALLOC_ARENA_MAX=2 OMP_NUM_THREADS=2
WORKDIR /app
COPY demo/app/ /app/
COPY demo/policy.yaml /app/policy.yaml
