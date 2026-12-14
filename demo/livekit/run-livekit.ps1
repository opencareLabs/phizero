# LiveKit local audio test. Fake data only, $0, CPU only, no route out.
# A local LiveKit server (--internal Docker network), a LiveKit Agents worker with PHIZeroAgent,
# local Whisper STT + Silero VAD, the local model (llama.cpp) behind the logging LLM proxy,
# the cloud-TTS stub and local Piper, and a fake caller that joins the room over WebRTC.
# Needs the images and models from demo\run.ps1 first.
param([switch]$Rebuild)
$ErrorActionPreference = 'Continue'
$here = $PSScriptRoot
$demo = Split-Path $here -Parent
$root = Split-Path $demo -Parent
$img = 'phizero-lk:0.3'
$base = 'phizero-demo:0.3'
$lkImg = 'livekit/livekit-server:v1.14.0'
$llamaImg = 'ghcr.io/ggml-org/llama.cpp:server'
$gguf = 'qwen3-4b-instruct-2507-q4_k_m.gguf'
$net = 'phz-lk'
$models = "$demo\models"
if ($Rebuild -or -not (docker images -q $img)) { docker build -t $img -f "$here\Dockerfile" $root }
if (-not (docker images -q $lkImg)) { docker pull $lkImg }

$d = "$demo\runs\v03-livekit"; Remove-Item -Recurse -Force $d -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$d\out", "$d\vault", "$d\lkcfg" | Out-Null
New-Item -ItemType File -Force "$d\out\llm-replies.jsonl" | Out-Null
$certs = "$demo\certs-lk"; Remove-Item -Recurse -Force $certs -ErrorAction SilentlyContinue; New-Item -ItemType Directory $certs | Out-Null
docker run --rm --network none -v "${certs}:/certs" $base python gen_certs.py
# throwaway API key for this run only (never stored in git)
$key = 'phz' + -join ((48..57) + (97..122) | Get-Random -Count 9 | ForEach-Object { [char]$_ })
$secret = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 48 | ForEach-Object { [char]$_ })
@"
port: 7880
bind_addresses: ["0.0.0.0"]
rtc:
  tcp_port: 7881
  port_range_start: 50000
  port_range_end: 50200
  use_external_ip: false
  node_ip: 172.32.0.10
keys:
  ${key}: ${secret}
logging:
  level: info
"@ | Set-Content -Encoding ascii "$d\lkcfg\livekit.yaml"

function Cleanup { docker rm -f phz-lk-server phz-lk-agent phz-lk-llm phz-lk-llama phz-lk-cloudtts phz-lk-caller 2>$null | Out-Null }
Cleanup
docker network rm $net 2>$null | Out-Null
docker network create --internal --subnet 172.32.0.0/24 $net | Out-Null
docker network inspect $net --format 'network={{.Name}} internal={{.Internal}}'
$mounts = @('-v', "${d}\out:/out", '-v', "${d}\vault:/vault", '-v', "${certs}:/certs:ro", '-v', "${models}:/models:ro")
docker run -d --name phz-lk-server --network $net --ip 172.32.0.10 --network-alias livekit -v "${d}\lkcfg:/cfg:ro" $lkImg --config /cfg/livekit.yaml | Out-Null
docker run -d --name phz-lk-llama --network $net --network-alias llama -v "${models}:/models:ro" $llamaImg `
  -m "/models/$gguf" --host 0.0.0.0 --port 8080 -c 8192 -t 6 --parallel 1 --no-webui | Out-Null
docker run -d --name phz-lk-llm --network $net --network-alias llm -e VG_ROLE=llm -e LLM_MODE=local @mounts -w /app $img python llm_stub.py | Out-Null
docker run -d --name phz-lk-cloudtts --network $net --network-alias cloudtts -e VG_ROLE=cloudtts @mounts -w /app $img python cloudtts_stub.py | Out-Null
docker exec phz-lk-llm python wait_llama.py
$lkEnv = @('-e', 'LIVEKIT_URL=ws://livekit:7880', '-e', "LIVEKIT_API_KEY=$key", '-e', "LIVEKIT_API_SECRET=$secret")
docker run -d --name phz-lk-agent --network $net --network-alias agent -e VG_ROLE=agent -e PATIENTS=1 @lkEnv @mounts $img python lk_agent.py start | Out-Null
Start-Sleep 25
$sw = [Diagnostics.Stopwatch]::StartNew()
docker run --rm --name phz-lk-caller --network $net -e VG_ROLE=caller @lkEnv @mounts $img python lk_caller.py
"$([int]$sw.Elapsed.TotalSeconds)" | Out-File -Encoding ascii "$d\out\wall.txt"
Start-Sleep 5
docker logs phz-lk-agent > "$d\out\lk-agent-stdout.log" 2>&1
docker logs phz-lk-server > "$d\out\livekit-server.log" 2>&1
docker exec phz-lk-agent sh -c "cat /proc/net/route" > "$d\out\agent-routes.txt"
docker stop -t 20 phz-lk-agent | Out-Null
docker run --rm --network none @mounts -v "${d}:/rundir" $img python lk_summary.py /rundir
Cleanup
docker network rm $net | Out-Null
Remove-Item -Recurse -Force $certs, "$d\lkcfg"
"livekit test done: $d\out\lk-numbers.json"
