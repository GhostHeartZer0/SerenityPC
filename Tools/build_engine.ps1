$rootDir = (Resolve-Path "$PSScriptRoot\..").Path
Set-Location $rootDir

# --- CUDA toolkit detection (env override, else newest installed) ---
$cudaDir = ""
if ($env:CUDA_PATH) { $cudaDir = $env:CUDA_PATH }
if (-not $cudaDir) {
    $cudaBase = "C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA"
    if (Test-Path $cudaBase) {
        $anyCuda = Get-ChildItem -Path $cudaBase -Directory -Filter "v*" | Sort-Object Name -Descending | Select-Object -First 1
        if ($anyCuda) { $cudaDir = $anyCuda.FullName }
    }
}

# --- Dynamic GPU compute-capability detection (no hardcoded arch list) ---
$archs = ""
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    try {
        $caps = & nvidia-smi --query-gpu=compute_cap --format=csv,noheader |
            ForEach-Object { "$_".Trim() } | Where-Object { $_ }
        if ($caps) {
            $cap = ($caps | ForEach-Object { [int]($_.Replace('.', '')) } | Measure-Object -Maximum).Maximum
            $archs = "$cap"
        }
    } catch { }
}
if (-not $archs) {
    # CUDA-version-aware defaults (sm_50/sm_61 are dropped in CUDA 13+)
    $major = 0
    if ($cudaDir -match 'v(\d+)') { $major = [int]$Matches[1] }
    if ($major -ge 13) { $archs = "80;86;100;120" } else { $archs = "70;75;86" }
}

# --- MSVC via vswhere (no hardcoded VS edition/path) ---
$vcvars = ""
$vswhere = "C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
if (Test-Path $vswhere) {
    $installPath = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if ($installPath) {
        $cand = Join-Path $installPath "VC\Auxiliary\Build\vcvars64.bat"
        if (Test-Path $cand) { $vcvars = $cand }
    }
}
if (-not $vcvars) {
    Write-Error "Could not locate vcvars64.bat via vswhere. Install the 'Desktop development with C++' workload."
    exit 1
}

$cmakeArgs = "-DGGML_CUDA=on -DGGML_CUDA_FA=ON -DGGML_CUDA_FA_ALL_QUANTS=ON -DCMAKE_CUDA_ARCHITECTURES=$archs"
if ($cudaDir) {
    $cmakeArgs += " -T ``"cuda=$cudaDir``""
    $env:CUDA_PATH = $cudaDir
    $env:CUDA_HOME = $cudaDir
}
$env:CMAKE_ARGS = $cmakeArgs
$env:FORCE_CMAKE = "1"

$venvPath = Join-Path $rootDir ".venv"
if (-not (Test-Path $venvPath)) {
    Write-Host "Creating virtual environment in $venvPath..." -ForegroundColor Yellow
    & python -m venv $venvPath
}
$activateScript = Join-Path $venvPath "Scripts\Activate.ps1"
if (Test-Path $activateScript) {
    Write-Host "Activating virtual environment..." -ForegroundColor Cyan
    . $activateScript
}
$python = Join-Path $venvPath "Scripts\python.exe"

# --- Engine source tree: flat or doubly-nested llama-cpp-python-src layout ---
$src = Join-Path $rootDir "llama-cpp-python-src"
$nested = Join-Path $src "llama-cpp-python-src"
if ((Test-Path (Join-Path $nested "pyproject.toml")) -and (Test-Path (Join-Path $nested "llama_cpp"))) {
    $src = $nested
}

& cmd /c "call `"$vcvars`" && `"$python`" -m pip install `"$src`" --no-cache-dir --force-reinstall --upgrade --ignore-installed"