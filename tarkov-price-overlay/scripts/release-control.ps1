# 나간 릴리즈를 다루는 두 가지(1.4.3~) — 앱이 원래 받는 latest.json 의 칸만 바꾼다. 앱 쪽 규칙은 src/updatePolicy.ts · src-tauri/src/update_cache.rs
#
#   나눠서 배포: 새 버전을 일부 설치에만 먼저. 비율을 올리면 먼저 받은 사람은 그대로 두고 더해진다. 서명 비밀번호 필요 없음
#     powershell -ExecutionPolicy Bypass -File scripts\release-control.ps1 -Rollout 10 -Version 1.4.4
#   되돌리기: -From 을 미리 보기로 내리고, 그 버전을 쓰는 사람에게 -To 로 되돌리기를 권한다. 서명 비밀번호 필요
#     powershell -ExecutionPolicy Bypass -File scripts\release-control.ps1 -From 1.4.4 -To 1.4.3
#   -DryRun = 바꿀 latest.json 만 만들어 보여 주고 올리지 않는다
#
# 두 기능 모두 1.4.3 이상을 쓰는 설치에서만 통한다. 그 아래는 rollout 을 모르고(바로 받음) 되돌리기 안내도 안 뜬다.
param(
    [int]$Rollout = -1,
    [string]$Version,
    [string]$From,
    [string]$To,
    [switch]$DryRun,
    [string]$KeyPath = (Join-Path $HOME ".tauri\tarkov-overlay.key"),
    [string]$Repo = "pado8/tarkov-price-overlay-releases"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$gh = "C:\Program Files\GitHub CLI\gh.exe"
$semver = '^\d+\.\d+\.\d+$'
$isRollback = [bool]($From -or $To)
if ($isRollback) {
    if ($From -notmatch $semver -or $To -notmatch $semver) { throw "-From 과 -To 를 1.4.4 처럼 적을 것" }
    if ([version]$To -ge [version]$From) { throw "-To($To) 는 -From($From) 보다 낮아야 함" }
    if ([version]$From -lt [version]"1.4.3") { throw "$From 에는 되돌리기 기능이 없음 — 고친 새 버전을 낼 것" }
    $target = $To
} else {
    if ($Version -notmatch $semver -or $Rollout -lt 0 -or $Rollout -gt 100) { throw "-Rollout 0~100 과 -Version 을 적을 것" }
    $target = $Version
}

$tmp = Join-Path $env:TEMP ("tpo-relctl-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $tmp | Out-Null
try {
    & $gh release download "v$target" --repo $Repo --pattern latest.json --dir $tmp
    if ($LASTEXITCODE -ne 0) { throw "v$target 의 latest.json 을 못 받음" }
    $file = "$tmp\latest.json"
    $old = [IO.File]::ReadAllText($file, [Text.Encoding]::UTF8) | ConvertFrom-Json
    if ($old.version -ne "v$target") { throw "latest.json 버전이 $($old.version) — v$target 이 아님" }
    $new = [ordered]@{}
    foreach ($p in $old.PSObject.Properties) { $new[$p.Name] = $p.Value }

    if ($isRollback) {
        # update_cache.rs rollback_text 와 한 글자도 다르면 안 된다(줄바꿈 LF, 끝에도 LF)
        $txt = "$tmp\rollback.txt"
        [IO.File]::WriteAllText($txt, "tpo-rollback`nfrom=$From`nto=$To`n", [Text.UTF8Encoding]::new($false))
        $asked = -not $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD
        if ($asked) {
            $sec = Read-Host "서명 키 비밀번호" -AsSecureString
            $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
            $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto($b)
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b)
        }
        Push-Location $root
        try { cmd /c "npx tauri signer sign -f `"$KeyPath`" `"$txt`" >nul 2>nul" } finally {
            Pop-Location
            if ($asked) { Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD -ErrorAction SilentlyContinue }
        }
        if (-not (Test-Path "$txt.sig")) { throw "서명 실패 — 비밀번호를 확인할 것. 아무것도 바꾸지 않음" }
        $keep = @($old.rollback | Where-Object { $_ -and $_.from -ne $From })
        $new["rollback"] = @($keep) + @([ordered]@{ from = $From; to = $To; sig = (Get-Content -Raw "$txt.sig").Trim() })
        $new.Remove("rollout") # 되돌아갈 버전은 모두에게
    } else {
        $new["rollout"] = $Rollout
    }

    [IO.File]::WriteAllText($file, ($new | ConvertTo-Json -Depth 6), [Text.UTF8Encoding]::new($false))
    if ($DryRun) { Get-Content -Raw -Encoding UTF8 $file; Write-Host "[release-control] DryRun — 올리지 않음"; return }

    # 되돌리기는 허가를 먼저 올리고 나서 내린다 — 거꾸로면 그 사이 확인한 앱이 '새 버전 없음'만 본다
    & $gh release upload "v$target" $file --repo $Repo --clobber
    if ($LASTEXITCODE -ne 0) { throw "latest.json 올리기 실패" }
    if ($isRollback) {
        & $gh release edit "v$From" --repo $Repo --prerelease
        if ($LASTEXITCODE -ne 0) { throw "v$From 을 미리 보기로 내리지 못함 — 새로 받는 것이 아직 안 멈췄다" }
        & $gh release edit "v$To" --repo $Repo --latest
        if ($LASTEXITCODE -ne 0) { throw "v$To 를 최신으로 못 바꿈" }
    }
    Start-Sleep -Seconds 5
    $live = [Text.Encoding]::UTF8.GetString((Invoke-WebRequest "https://github.com/$Repo/releases/latest/download/latest.json" -UseBasicParsing).RawContentStream.ToArray()) | ConvertFrom-Json
    Write-Host "[release-control] 공개 latest.json: $($live.version) · rollout=$($live.rollout) · rollback=$(@($live.rollback | ForEach-Object { "$($_.from)->$($_.to)" }) -join ',')"
    if ($live.version -ne "v$target") { throw "공개 latest.json 이 v$target 이 아님($($live.version)) — 직접 확인할 것" }
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
