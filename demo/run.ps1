# PHIZero $0 demo. Fake data only. One command:  powershell -File demo\run.ps1  [-Rebuild]
# 1) control: egress probes on a normal Docker network (proves the probes can see the internet)
# 2) guarded: agent + LLM stub + cloud-TTS stub + caller on an --internal network, PHIZero on
# 3) unguarded: same, PHIZero off (shows the leak scan is not blind)
# -SpacyModel en_core_web_md is the fallback for a Docker with ~2 GB (lg needs more; see DEMO-LARGE-MODEL.md)
# -Llm local (default) runs a real open model (Qwen3-4B-Instruct-2507 Q4_K_M, llama.cpp, CPU) on the
# internal network; -Llm stub uses the old rule-based reply. -RunTag names the run folders.
param([switch]$Rebuild, [string[]]$Runs = @('guarded', 'unguarded'), [int]$Patients = 3,
      [ValidateSet('en_core_web_lg', 'en_core_web_md')][string]$SpacyModel = 'en_core_web_lg',
      [ValidateSet('local', 'stub')][string]$Llm = 'local', [string]$RunTag = '')
$ErrorActionPreference = 'Continue'
$here = $PSScriptRoot
$root = Split-Path $here -Parent
$img = 'phizero-demo:0.3'
$llamaImg = 'ghcr.io/ggml-org/llama.cpp:server'
$gguf = 'qwen3-4b-instruct-2507-q4_k_m.gguf'
$net = 'phz-int'
$models = "$here\models"

# models (local copies, mounted read-only)
New-Item -ItemType Directory -Force $models | Out-Null
if (-not (Test-Path "$models\whisper-base.en\model.bin")) {
  $snap = Get-ChildItem "$env:USERPROFILE\.cache\huggingface\hub\models--Systran--faster-whisper-base.en\snapshots" -Directory | Select-Object -First 1
  if (-not $snap) { throw "faster-whisper base.en not in the Hugging Face cache; run once: python -c ""from faster_whisper import WhisperModel; WhisperModel('base.en')""" }
  Copy-Item -Recurse $snap.FullName "$models\whisper-base.en"
}
if (-not (Test-Path "$models\en_US-lessac-medium.onnx")) {
  $pv = $env:PHIZERO_PIPER_VOICE_DIR
  if (-not $pv) { $pv = "$env:USERPROFILE\Downloads\phi-voice-research\floor" }
  Copy-Item "$pv\en_US-lessac-medium.onnx", "$pv\en_US-lessac-medium.onnx.json" $models
}

if ($Llm -eq 'local' -and -not (Test-Path "$models\$gguf")) {
  # one-time download at setup (internet), never at call time
  curl.exe -L -o "$models\$gguf" "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
}
if ($Llm -eq 'local' -and -not (docker images -q $llamaImg)) { docker pull $llamaImg }

if ($Rebuild -or -not (docker images -q $img)) { docker build -t $img -f "$here\Dockerfile" $root }

function Fresh($name) {
  $d = "$here\runs\$RunTag$name"; Remove-Item -Recurse -Force $d -ErrorAction SilentlyContinue
  New-Item -ItemType Directory -Force "$d\out", "$d\vault", "$d\export" | Out-Null; return $d
}
function Cleanup { docker rm -f phz-agent phz-llm phz-llama phz-cloudtts phz-caller 2>$null | Out-Null }

# certs + a fresh transcript key (both throwaway, demo only)
$certs = "$here\certs"; Remove-Item -Recurse -Force $certs -ErrorAction SilentlyContinue; New-Item -ItemType Directory $certs | Out-Null
docker run --rm --network none -v "${certs}:/certs" $img python gen_certs.py
$tkey = (docker run --rm --network none $img phizero keygen).Trim()

# policy with the chosen name-finder model, mounted over /app/policy.yaml
New-Item -ItemType Directory -Force "$here\runs" | Out-Null
$pol = "$here\runs\policy-run.yaml"
(Get-Content "$here\policy.yaml") -replace 'spacy_model: \S+', "spacy_model: $SpacyModel" | Set-Content -Encoding utf8 $pol
"name finder: $SpacyModel"

Cleanup
docker network rm $net 2>$null | Out-Null
docker network create --internal --subnet 172.31.0.0/24 $net | Out-Null
docker network inspect $net --format 'network={{.Name}} internal={{.Internal}}'

# 1) control
$c = Fresh 'control'
docker run --rm --name phz-caller -e MODE=probe -v "${c}\out:/out" -v "${certs}:/certs:ro" $img python caller.py

foreach ($run in $Runs) {
  $d = Fresh $run
  Copy-Item "$c\out\probe.json" "$d\out\control-probe.json"
  New-Item -ItemType File -Force "$d\out\llm-replies.jsonl" | Out-Null
  $mode = if ($Llm -eq 'local') { "local:$gguf" } else { 'stub' }
  "{""mode"": ""$mode""}" | Out-File -Encoding ascii "$d\out\llm-mode.json"
  $on = if ($run -eq 'guarded') { 'on' } else { 'off' }
  $patients = if ($run -eq 'guarded') { "$Patients" } else { '1' }
  $mounts = @('-v', "${d}\out:/out", '-v', "${d}\vault:/vault", '-v', "${d}\export:/export", '-v', "${d}:/rundir",
              '-v', "${certs}:/certs:ro", '-v', "${models}:/models:ro", '-v', "${pol}:/app/policy.yaml:ro")
  Cleanup
  if ($Llm -eq 'local') {
    # the model server: CPU only, no GPU flags, model file mounted read-only, no route out
    docker run -d --name phz-llama --network $net --network-alias llama -v "${models}:/models:ro" $llamaImg `
      -m "/models/$gguf" --host 0.0.0.0 --port 8080 -c 8192 -t 6 --parallel 1 --no-webui | Out-Null
  }
  docker run -d --name phz-llm --network $net --network-alias llm -e VG_ROLE=llm -e LLM_MODE=$Llm @mounts $img python llm_stub.py | Out-Null
  if ($Llm -eq 'local') {
    docker exec phz-llm python wait_llama.py
  }
  docker run -d --name phz-cloudtts --network $net --network-alias cloudtts -e VG_ROLE=cloudtts @mounts $img python cloudtts_stub.py | Out-Null
  docker run -d --name phz-agent --network $net --network-alias agent -e VG_ROLE=agent -e PHIZERO=$on `
    -e PATIENTS=$patients -e PHIZERO_TRANSCRIPT_KEY=$tkey @mounts $img python agent.py | Out-Null
  # sample container memory every ~2 s while the calls run
  $memLog = "$d\out\mem.csv"
  $mem = Start-Job -ArgumentList $memLog {
    param($f)
    while ($true) {
      docker stats --no-stream --format '{{.Name}},{{.MemUsage}}' phz-agent phz-llm phz-llama phz-cloudtts 2>$null | Add-Content $f
      Start-Sleep 1
    }
  }
  $sw = [Diagnostics.Stopwatch]::StartNew()
  docker run --rm --name phz-caller --network $net -e VG_ROLE=caller -e PATIENTS=$patients @mounts $img python caller.py
  "$([int]$sw.Elapsed.TotalSeconds)" | Out-File -Encoding ascii "$d\out\wall.txt"
  Stop-Job $mem; Remove-Job $mem
  # peak MiB per container
  $peak = @{}
  foreach ($l in (Get-Content $memLog -ErrorAction SilentlyContinue)) {
    $n, $u = $l -split ',', 2
    if ($u -match '^([\d.]+)\s*([KMG]i?B)') {
      $mib = [double]$Matches[1] * @{ 'KiB' = 1 / 1024; 'MiB' = 1; 'GiB' = 1024; 'kB' = 1 / 1024; 'MB' = 1; 'GB' = 1024 }[$Matches[2]]
      if ($mib -gt $peak[$n]) { $peak[$n] = $mib }
    }
  }
  $peak.GetEnumerator() | ForEach-Object { "$($_.Key) peak_mib=$([math]::Round($_.Value))" } | Tee-Object "$d\out\mem-peak.txt"
  docker inspect phz-agent --format 'status={{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}}' | Tee-Object "$d\out\agent-state.txt"
  docker logs phz-agent > "$d\out\agent-stdout.log" 2>&1
  docker exec phz-agent sh -c "cat /proc/net/route" > "$d\out\agent-routes.txt"
  if ($Llm -eq 'local') {
    docker logs phz-llama > "$d\out\llama-stdout.log" 2>&1
    docker exec phz-llm sh -c "cat /proc/net/route" > "$d\out\llm-routes.txt"
  }
  # real TLS handshakes to each hop, from inside the network
  docker exec phz-agent phizero check /app/policy.yaml --probe --json /out/check.json | Tee-Object "$d\out\check.txt"
  Cleanup   # Docker Desktop has ~2 GB here: stop the services before the export step loads its own detector
  $off = @('--rm', '--network', 'none') + $mounts
  docker run @off -e MODE=export $img python caller.py
  docker run @off $img python summarize.py /rundir $run
  docker run @off $img phizero report --policy /app/policy.yaml --hops /out/check.json --ledger /out/events.jsonl `
    --scan /out/llm-received.jsonl /out/llm-replies.jsonl /out/cloudtts-received.jsonl /out/agent.log /out/agent-stdout.log /out/traces.jsonl /export /vault/transcripts `
    --secrets /vault/secrets.json --extra /out/demo-numbers.json --out /rundir/report
}
docker network rm $net | Out-Null
Remove-Item -Recurse -Force $certs
"demo done: reports in $here\runs\guarded\report and $here\runs\unguarded\report"
