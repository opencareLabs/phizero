# Harness image for the real Google Cloud test: the v0.3 demo image + Google client libraries
# + this checkout's phizero package with the Kokoro extra's parts. Build from the repo root:
#   docker build -t phizero-gcp:0.6 -f tools/gcp-live/Dockerfile .
FROM phizero-demo:0.3
# misaki without its "en" extra (that extra pulls GPL code), as in the phizero[kokoro] extra
RUN pip install --no-cache-dir google-cloud-speech==2.41.0 google-cloud-texttospeech==2.38.0 \
    "misaki>=0.9.4,<0.10" "num2words>=0.5.13,<0.6"
COPY pyproject.toml README.md LICENSE NOTICE /src/
COPY src /src/src
COPY spec /src/spec
RUN pip install --no-cache-dir --no-deps --force-reinstall /src
ENV VG_ROLE=harness VG_INTERNAL_NAMES=llama VG_SUBNET=172.32.0.0/24 KOKORO_DIR=/kokoro
COPY demo/app/prompt.py demo/app/netguard.py demo/app/wait_llama.py /app/
COPY tools/gcp-live/run.py tools/gcp-live/rescan.py /app/
