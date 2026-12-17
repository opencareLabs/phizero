# Harness image for the real Google Cloud test: the v0.3 demo image + Google client libraries
# + this checkout's phizero package. Build from the repo root:
#   docker build -t phizero-gcp:0.5 -f tools/gcp-live/Dockerfile .
FROM phizero-demo:0.3
RUN pip install --no-cache-dir google-cloud-speech==2.41.0 google-cloud-texttospeech==2.38.0
COPY pyproject.toml README.md LICENSE NOTICE /src/
COPY src /src/src
COPY spec /src/spec
RUN pip install --no-cache-dir --no-deps --force-reinstall /src
ENV VG_ROLE=harness VG_INTERNAL_NAMES=llama VG_SUBNET=172.32.0.0/24
COPY demo/app/prompt.py demo/app/netguard.py demo/app/wait_llama.py /app/
COPY tools/gcp-live/run.py tools/gcp-live/rescan.py /app/
