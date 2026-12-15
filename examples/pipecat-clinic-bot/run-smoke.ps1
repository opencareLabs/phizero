# Pipecat clinic bot smoke test. $0, fake data only, no route out.
#   powershell -File examples\pipecat-clinic-bot\run-smoke.ps1 [-Llm stub|local] [-Patients 1] [-Off]
# Uses the demo image (phizero-demo:0.3: Pipecat 1.18, faster-whisper, Piper) with this checkout's
# src/ on PYTHONPATH, and the models from demo/run.ps1 (demo\models: whisper-base.en, Piper voice, GGUF).
# -Llm stub : the bot container has no network at all (--network none).
# -Llm local: llama.cpp (Qwen3-4B-Instruct-2507, CPU) and the bot share a Docker --internal network.
param([ValidateSet('stub', 'local')][string]$Llm = 'stub', [int]$Patients = 1, [switch]$Off, [string]$Out = '')
$ErrorActionPreference = 'Continue'  # docker writes progress to stderr; exit codes are checked
$here = $PSScriptRoot
$root = Resolve-Path "$here\..\.."
$models = "$root\demo\models"
$img = 'phizero-demo:0.3'
$gguf = 'qwen3-4b-instruct-2507-q4_k_m.gguf'
if (-not $Out) { $Out = "$here\runs\$Llm-$(if ($Off) { 'off' } else { 'guarded' })" }
New-Item -ItemType Directory -Force $Out | Out-Null
foreach ($f in "$models\whisper-base.en", "$models\en_US-lessac-medium.onnx") { if (-not (Test-Path $f)) { throw "missing $f (run demo\run.ps1 once)" } }
$common = @('--rm', '-e', 'PYTHONPATH=/repo/src:/repo/examples/pipecat-clinic-bot', '-e', 'HF_HUB_OFFLINE=1',
            '-v', "${root}:/repo:ro", '-v', "${models}:/models:ro", '-v', "${Out}:/out", '-w', '/repo/examples/pipecat-clinic-bot')
$args2 = @('python', 'smoke.py', '--models', '/models', '--out', '/out', '--patients', "$Patients") + $(if ($Off) { @('--off') } else { @() })
if ($Llm -eq 'stub') {
  docker run --network none @common $img @args2
  $code = $LASTEXITCODE
} else {
  $net = 'phz-pipecat'
  docker rm -f phz-pc-llama 2>$null | Out-Null
  docker network rm $net 2>$null | Out-Null
  docker network create --internal $net | Out-Null
  try {
    docker run -d --name phz-pc-llama --network $net --network-alias llama -v "${models}:/models:ro" ghcr.io/ggml-org/llama.cpp:server `
      -m "/models/$gguf" --host 0.0.0.0 --port 8080 -c 8192 -t 6 --parallel 1 --no-webui | Out-Null
    docker run --network $net -e LLM_BASE_URL=http://llama:8080/v1 -e LLM_MODEL=qwen3-4b @common $img @args2
    $code = $LASTEXITCODE
  } finally {
    docker rm -f phz-pc-llama 2>$null | Out-Null
    docker network rm $net 2>$null | Out-Null
  }
}
"summary: $Out\summary.json"
exit $code
