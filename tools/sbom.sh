#!/usr/bin/env bash
# CycloneDX SBOMs for the Python package and the .NET solution, then the licence gate.
# Used by .github/workflows/supply-chain.yml (every PR and push to main) and release.yml (tags).
#   bash tools/sbom.sh [out-dir]      # needs python3 and the .NET 10 SDK on PATH
set -euo pipefail

out=${1:-out/sbom}
work=.sbom
mkdir -p "$out" "$work"
py_version=$(python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")
dn_version=$(sed -n 's:.*<Version>\(.*\)</Version>.*:\1:p' dotnet/Directory.Build.props)

# Python: the runtime set a user gets with every extra, in its own venv, so the tools are not counted.
python3 -m venv "$work/rt"
"$work/rt/bin/python" -m pip install -q --upgrade pip
"$work/rt/bin/python" -m pip install -q ".[pipecat,livekit,otel]"
python3 -m venv "$work/tools"
"$work/tools/bin/python" -m pip install -q "cyclonedx-bom==9.0.2" "pip-licenses==6.0.2"
"$work/tools/bin/cyclonedx-py" environment --pyproject pyproject.toml --of JSON \
  -o "$out/phizero-python-$py_version.cdx.json" "$work/rt/bin/python"
"$work/tools/bin/pip-licenses" --python "$work/rt/bin/python" --from=mixed --format=json \
  --output-file "$out/python-licenses.json"

# .NET: every package of the solution except the test project.
dotnet tool install CycloneDX --version 6.3.2 --tool-path "$work/dntools" > /dev/null
"$work/dntools/dotnet-CycloneDX" dotnet/PHIZero.slnx -t -F Json -o "$out" \
  -fn "phizero-dotnet-$dn_version.cdx.json" -sn PHIZero -sv "$dn_version"

python3 tools/license_check.py --pip-licenses "$out/python-licenses.json" \
  --cyclonedx "$out/phizero-dotnet-$dn_version.cdx.json"
