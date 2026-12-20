# Real Google Cloud test for PHIZero (Python). Fake patients only.
# Needs: Docker, `gcloud auth application-default login` done, Speech-to-Text and Text-to-Speech APIs on,
# the demo models in demo\models (run demo\run.ps1 once), the Kokoro files (docs/local-tts.md) and the image:
#   docker build -t phizero-gcp:0.7 -f tools/gcp-live/Dockerfile .
# Usage: powershell -File tools\gcp-live\run.ps1 -Work <folder> -Kokoro <dir> [-Runs gcp-guarded-1,gcp-off] [-Patients 3] [-Models <dir>] [-Stt v1|v2-stream]
# A run name containing "off" runs with PHIZero off (1 patient, as in the demo).
param([Parameter(Mandatory)][string]$Work, [Parameter(Mandatory)][string]$Kokoro,
      [string[]]$Runs = @('gcp-guarded-1', 'gcp-guarded-2', 'gcp-guarded-3', 'gcp-guarded-4', 'gcp-off'),
      [int]$Patients = 3, [string]$Models = '', [ValidateSet('v1', 'v2-stream')][string]$Stt = 'v1',
      [string]$Adc = "$env:APPDATA\gcloud\application_default_credentials.json")
$ErrorActionPreference = 'Continue'
$img = 'phizero-gcp:0.7'
$llamaImg = 'ghcr.io/ggml-org/llama.cpp:server'
$gguf = 'qwen3-4b-instruct-2507-q4_k_m.gguf'
$net = 'phz-gcp'
if (-not $Models) { $Models = Join-Path (Split-Path (Split-Path $PSScriptRoot)) 'demo\models' }
$Models = (Resolve-Path $Models).Path
$Kokoro = (Resolve-Path $Kokoro).Path
$commit = (git -C (Split-Path (Split-Path $PSScriptRoot)) rev-parse --short HEAD 2>$null)
if (-not (Test-Path $Adc)) { throw "no Application Default Credentials; run: gcloud auth application-default login" }
New-Item -ItemType Directory -Force $Work | Out-Null

docker rm -f phz-gcp-llama phz-gcp-harness 2>$null | Out-Null
docker network rm $net 2>$null | Out-Null
docker network create --subnet 172.32.0.0/24 $net | Out-Null
# the model: CPU only, model file read-only, reachable only on this Docker network (no published port)
docker run -d --name phz-gcp-llama --network $net --network-alias llama -v "${Models}:/models:ro" $llamaImg `
  -m "/models/$gguf" --host 0.0.0.0 --port 8080 -c 8192 -t 6 --parallel 1 --no-webui | Out-Null
try {
  foreach ($run in $Runs) {
    $d = Join-Path $Work "runs\$run"
    Remove-Item -Recurse -Force $d -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force "$d\out", "$d\vault" | Out-Null
    $on = if ($run -match 'off') { 'off' } else { 'on' }
    $p = if ($on -eq 'off') { 1 } else { $Patients }
    # the ADC file is mounted read-only into this one container; nothing prints or copies it
    docker run --rm --name phz-gcp-harness --network $net -e RUN=$run -e PHIZERO=$on -e PATIENTS=$p -e PHIZERO_COMMIT=$commit -e STT=$Stt `
      -e GOOGLE_APPLICATION_CREDENTIALS=/gcp/adc.json -v "${Adc}:/gcp/adc.json:ro" -v "${Kokoro}:/kokoro:ro" `
      -v "$d\out:/out" -v "$d\vault:/vault" -v "${Work}:/work" -v "${Models}:/models:ro" -v "${PSScriptRoot}:/tool:ro" `
      $img sh -c "python wait_llama.py && python run.py" 2>&1 | Tee-Object "$d\out\harness-stdout.log"
    docker logs phz-gcp-llama > "$d\out\llama-stdout.log" 2>&1
  }
} finally {
  docker rm -f phz-gcp-llama phz-gcp-harness 2>$null | Out-Null
  docker network rm $net 2>$null | Out-Null
}
