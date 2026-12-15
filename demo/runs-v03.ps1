# v0.3: 5 guarded runs + 1 unguarded run with the real local model (Qwen3-4B-Instruct-2507, llama.cpp, CPU).
# Each run's folder: demo\runs\v03-guarded-N, demo\runs\v03-unguarded. Fake data only, no route out.
$here = $PSScriptRoot
& "$here\run.ps1" -Rebuild -Runs guarded -RunTag 'v03-1-'
foreach ($n in 2..5) { & "$here\run.ps1" -Runs guarded -RunTag "v03-$n-" }
& "$here\run.ps1" -Runs unguarded -RunTag 'v03-'
"v03 runs done"
