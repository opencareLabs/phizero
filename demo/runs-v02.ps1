# v0.2 proof: N guarded runs (large name finder) + 1 unguarded control. Each run is kept in
# demo\runs\v02-guarded-<i> and demo\runs\v02-unguarded. Fake data only, no internet in the calls.
param([int]$N = 5, [switch]$Rebuild)
$here = $PSScriptRoot
$first = $true
for ($i = 1; $i -le $N; $i++) {
  $args2 = @('-Runs', 'guarded')
  if ($first -and $Rebuild) { $args2 += '-Rebuild' }
  $first = $false
  & powershell -NoProfile -ExecutionPolicy Bypass -File "$here\run.ps1" @args2
  $dst = "$here\runs\v02-guarded-$i"
  Remove-Item -Recurse -Force $dst -ErrorAction SilentlyContinue
  Copy-Item -Recurse "$here\runs\guarded" $dst
  "run $i done"
}
& powershell -NoProfile -ExecutionPolicy Bypass -File "$here\run.ps1" -Runs unguarded
$dst = "$here\runs\v02-unguarded"
Remove-Item -Recurse -Force $dst -ErrorAction SilentlyContinue
Copy-Item -Recurse "$here\runs\unguarded" $dst
"all done"
