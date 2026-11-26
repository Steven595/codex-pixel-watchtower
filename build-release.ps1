$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command python.exe).Source
$release = Join-Path $project "release"
$staging = Join-Path $release "artifacts"

Push-Location $project
try {
    & $python -m PyInstaller --clean --noconfirm --distpath $staging `
        --workpath (Join-Path $project "build/pyinstaller") `
        (Join-Path $project "CodexPixelWatchtower.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller exited with $LASTEXITCODE" }

    $exe = Join-Path $staging "CodexPixelWatchtower.exe"
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Build output missing: $exe" }
    Copy-Item -LiteralPath (Join-Path $project "assets/codex-pixel-bridge-0.1.1.vsix") `
        -Destination (Join-Path $staging "CodexPixelWatchtower-Bridge-0.1.1.vsix") -Force
    $hash = Get-FileHash -LiteralPath $exe -Algorithm SHA256
    "SHA256  $($hash.Hash)  CodexPixelWatchtower.exe" |
        Set-Content -LiteralPath (Join-Path $staging "SHA256SUMS.txt") -Encoding ascii
    Write-Output "EXE: $exe"
    Write-Output "SHA256: $($hash.Hash)"
    Write-Output "Bridge: $(Join-Path $staging 'CodexPixelWatchtower-Bridge-0.1.1.vsix')"
}
finally {
    Pop-Location
}
