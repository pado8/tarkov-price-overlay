# Integrated build for tarkov-price-overlay (PyInstaller -> Tauri NSIS).
#
# Run from the repository root in PowerShell:
#   pwsh -File scripts\build.ps1
# or:
#   powershell -ExecutionPolicy Bypass -File scripts\build.ps1
#
# Flags (for faster iteration on the parts you actually changed):
#   -SkipPython   reuse the already-staged sidecar in src-tauri\binaries\
#                 (3-5 min saved; safe ONLY when no python-core/* changed)
#   -SkipBundle   pass --no-bundle to tauri so NSIS isn't built
#                 (~1 min saved; the local-test loop runs target\release\exe
#                  directly anyway, so NSIS is only needed for release builds)
#   -SkipDeps     skip `pip install` step (no-op if requirements.txt unchanged
#                 since last build — kept as an opt-in escape hatch)
#
# Typical loops:
#   UI / Rust tweak only ......... build.ps1 -SkipPython -SkipBundle   (~1 min)
#   backend edit ................. build.ps1 -SkipBundle               (~4 min)
#   full release prep ............ build.ps1                           (~5-8 min)
#
# Prereqs (one-time):
#   - python-core/.venv exists (python -m venv python-core/.venv)
#   - npm install run at repo root
#   - rust + tauri CLI (cargo install tauri-cli OR npm-installed via @tauri-apps/cli)

param(
    [switch]$SkipPython,
    [switch]$SkipBundle,
    [switch]$SkipDeps,
    # Force the PyInstaller step even when the content-hash cache says the
    # python inputs are unchanged (e.g. after swapping OCR model files,
    # which the hash deliberately doesn't cover).
    [switch]$ForcePython
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Remove-Item with retries. Freshly written PyInstaller trees get transiently
# locked (AV scan, just-killed process still releasing DLL handles) and a
# single failed delete used to abort the whole build mid-way — leaving a
# stale .pybuild-hash so the NEXT build needlessly re-ran PyInstaller too.
function Remove-DirWithRetry([string]$path, [int]$tries = 3) {
    for ($i = 1; $i -le $tries; $i++) {
        try {
            if (Test-Path $path) { Remove-Item -Recurse -Force $path -ErrorAction Stop }
            return
        } catch {
            if ($i -eq $tries) { throw }
            Write-Host "[build] delete of $path blocked ($($_.Exception.Message.Split("`n")[0])) - retry $i/$($tries-1) in 3s"
            Start-Sleep -Seconds 3
        }
    }
}
Write-Host "[build] working dir: $root"
Write-Host ("[build] flags: SkipPython=$SkipPython SkipBundle=$SkipBundle SkipDeps=$SkipDeps")

$staged = "$root\src-tauri\binaries"
$platform = "x86_64-pc-windows-msvc"
$stagedSidecar = "$staged\tarkov-server-$platform.exe"

# ── PyInstaller content-hash cache ──────────────────────────────────────
# The PyInstaller step is the slowest part of a full build (~3-4 min) and
# most releases don't touch python-core at all. Hash every python input
# (sources, spec, requirements, runtime hook); when the hash matches the
# one recorded by the previous build AND a staged sidecar exists, skip
# PyInstaller automatically. Model files are intentionally NOT hashed
# (110MB, change ~never) — use -ForcePython after swapping them.
$pyHashFile = "$staged\.pybuild-hash"
# -Exclude bench_*: benchmark scripts aren't bundled (PyInstaller follows
# main.py imports only) so editing them must not bust the cache.
# python-core/data/ 도 묶음에 그대로 들어가므로(spec datas) 해시에 넣는다 — 안 넣으면 자료만 바뀐 빌드가
# 옛 묶음을 재사용한다.
$pyInputs = @(Get-ChildItem "$root\python-core\*.py" -Exclude "bench_*.py" -ErrorAction SilentlyContinue) +
            @(Get-ChildItem "$root\python-core\data" -Recurse -File -ErrorAction SilentlyContinue) +
            @(Get-Item "$root\tarkov-server.spec",
                       "$root\python-core\requirements.txt" -ErrorAction SilentlyContinue)
$pyHash = (($pyInputs | Sort-Object FullName | ForEach-Object {
    (Get-FileHash $_.FullName -Algorithm SHA256).Hash
}) -join "|")
$pyHash = (Get-FileHash -InputStream ([IO.MemoryStream]::new([Text.Encoding]::UTF8.GetBytes($pyHash))) -Algorithm SHA256).Hash

if (-not $SkipPython -and -not $ForcePython -and
    (Test-Path $stagedSidecar) -and (Test-Path $pyHashFile) -and
    (([string](Get-Content $pyHashFile -Raw -ErrorAction SilentlyContinue)).Trim() -eq $pyHash)) {
    Write-Host "[build] python inputs unchanged (hash match) → skipping PyInstaller (use -ForcePython to override)"
    $SkipPython = $true
}

if ($SkipPython) {
    # Need a staged sidecar from a previous full build. Without it Tauri
    # bundle would silently skip the externalBin and produce a broken app.
    if (-not (Test-Path $stagedSidecar)) {
        throw "[-SkipPython] no staged sidecar at $stagedSidecar — run a full build.ps1 once first."
    }
    Write-Host "[build] -SkipPython → reusing existing sidecar at $stagedSidecar"
} else {
    # 1) Python deps + PyInstaller
    $venvPython = "$root\python-core\.venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        throw "venv python not found at $venvPython. Create it: python -m venv python-core\.venv"
    }
    if ($SkipDeps) {
        Write-Host "[build] -SkipDeps → skipping pip install (assuming requirements unchanged)"
    } else {
        # Another process running this venv's python locks PIL\_imaging*.pyd;
        # pip then fails half-way and leaves Pillow broken -> the bundle would ship without it. Stop first.
        $venvFull = (Resolve-Path $venvPython).Path
        $busy = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.ExecutablePath -and ($_.ExecutablePath -ieq $venvFull) }
        if ($busy) {
            $list = ($busy | ForEach-Object { "  PID $($_.ProcessId): $($_.CommandLine)" }) -join "`n"
            throw "[build] venv python is in use by other processes (pip would break locked packages). Close them, or pass -SkipDeps:`n$list"
        }
        Write-Host "[build] installing python deps + pyinstaller"
        & $venvPython -m pip install --upgrade pip
        & $venvPython -m pip install -r "$root\python-core\requirements.txt"
        if ($LASTEXITCODE -ne 0) { throw "[build] pip install -r requirements.txt failed (exit $LASTEXITCODE)" }
        & $venvPython -m pip install pyinstaller
        & $venvPython -c "import PIL.Image, requests, rapidocr_onnxruntime"
        if ($LASTEXITCODE -ne 0) { throw "[build] python deps import check failed after pip install" }
    }

    & $venvPython "$root\python-core\ocr_models.py"
    if ($LASTEXITCODE -ne 0) { throw "OCR model staging failed" }

    # 2) PyInstaller bundle
    Write-Host "[build] running PyInstaller..."
    # Smart App Control: pin the build timestamp so tarkov-server.exe (bootloader only, spec append_pkg=False)
    # keeps the SAME hash across releases and keeps its reputation. Do not change this value.
    $env:SOURCE_DATE_EPOCH = "1767225600"
    $distPython = "$root\dist-python"
    Remove-DirWithRetry $distPython
    & $venvPython -m PyInstaller "$root\tarkov-server.spec" `
        --distpath $distPython `
        --workpath "$root\build-python" `
        --noconfirm

    $serverExe = "$distPython\tarkov-server\tarkov-server.exe"
    if (-not (Test-Path $serverExe)) {
        throw "PyInstaller did not produce $serverExe. Check the build log above."
    }

    # 3) Copy PyInstaller --onedir output into src-tauri\binaries\
    Write-Host "[build] staging sidecar files into src-tauri\binaries"
    Remove-DirWithRetry $staged
    New-Item -ItemType Directory -Force -Path $staged | Out-Null
    Copy-Item -Recurse -Force "$distPython\tarkov-server\*" $staged

    # Tauri requires a platform suffix on externalBin entries.
    Rename-Item "$staged\tarkov-server.exe" "tarkov-server-$platform.exe"
    # The python code lives beside the exe (spec append_pkg=False) - tauri.conf.json ships it as a resource next to tarkov-server.exe.
    if (-not (Test-Path "$staged\tarkov-server.pkg")) {
        throw "PyInstaller did not produce tarkov-server.pkg (spec append_pkg=False). Check the build log above."
    }

    # Record the input hash so the next build can skip PyInstaller when
    # nothing python-side changed.
    Set-Content -Path $pyHashFile -Value $pyHash -Encoding ascii
    Write-Host "[build] recorded python input hash for the skip cache"
}

# 4) Tauri build. --no-bundle skips NSIS (we run target\release\*.exe directly
# during local testing). Full bundle is only needed for release builds / signed
# updater artifacts.
if ($SkipBundle) {
    Write-Host "[build] running tauri build (--no-bundle)"
    & npm run tauri -- build --no-bundle
} else {
    Write-Host "[build] running tauri build (NSIS only)"
    & npm run tauri -- build --bundles nsis
}

Write-Host ""
Write-Host "[build] ✅ done."
if ($SkipBundle) {
    Write-Host "  exe at: src-tauri\target\release\tarkov-price-overlay.exe"
    Write-Host "  (launch via scripts\run-local.ps1)"
} else {
    Write-Host "  installer at: src-tauri\target\release\bundle\nsis\*.exe"
}
