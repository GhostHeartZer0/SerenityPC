# setup_muse_glimmer.ps1 - Side-by-side llama.cpp b13525 + Muse Glimmer 1.5 (LES 004)
# Leaves the existing v1.2.0 (b13368) binary untouched. Run from the Environment M root
# (or any dir; outputs land next to this script's parent repo root).
#
# After setup, to run Glimmer 1.5 (text-only, DFlash2 speculative decoding):
#   .\llama-b13525-win-cuda\llama-server.exe `
#     -m .\Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf `
#     -md .\dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf `
#     --spec-type draft-dflash --jinja --no-chat-input-special `
#     -fa on -np 1 -c 8192 -ngl 10 --temp 1.0 --top-p 0.95
#
# Tune -ngl up/down until the RTX 3050 sits comfortably under 6 GB VRAM.
# For image/video input (needs b13489+), add:
#   --mmproj .\mmproj-Muse-Glimmer-1.5-30B-BF16.gguf --image-max-tokens 4096
# SerenityPC / EnvM integration: point runtimes.llama_server in
# Training Station\station_config.json at .\llama-b13525-win-cuda\llama-server.exe
# when you want Glimmer 1.5; leave the v1.2.0 binary as default otherwise.

$ErrorActionPreference = 'Stop'
$tag = 'b13525'
$repoRoot = Split-Path -Parent $PSScriptRoot
$outDir = Join-Path $repoRoot 'llama-b13525-win-cuda'

New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$rel = Invoke-RestMethod "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$tag"
$cudaAssets = $rel.assets | Where-Object { $_.name -match 'win-cuda.*x64\.zip$' }
$binAsset = $cudaAssets | Where-Object { $_.name -match '^llama-.*win-cuda' } | Sort-Object name -Descending | Select-Object -First 1
$rtAsset  = $cudaAssets | Where-Object { $_.name -match '^cudart-.*win-cuda' } | Sort-Object name -Descending | Select-Object -First 1
if (-not $binAsset) { throw "No win-cuda x64 llama binary asset found for tag $tag" }

Invoke-WebRequest -Uri $binAsset.browser_download_url -OutFile (Join-Path $outDir $binAsset.name)
Expand-Archive (Join-Path $outDir $binAsset.name) -DestinationPath $outDir -Force
if ($rtAsset) {
    Invoke-WebRequest -Uri $rtAsset.browser_download_url -OutFile (Join-Path $outDir $rtAsset.name)
    Expand-Archive (Join-Path $outDir $rtAsset.name) -DestinationPath $outDir -Force
}
& (Join-Path $outDir 'llama-server.exe') --version
Write-Host "Done. Side-by-side b13525 CUDA build ready at: $outDir"