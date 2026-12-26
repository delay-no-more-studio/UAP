param([string]$T3Model=$env:UAP_T3_MODEL)
$ErrorActionPreference = 'Stop'
if ($T3Model) { $T3Model = (Resolve-Path -LiteralPath $T3Model).Path }
$projectRoot = Split-Path $PSScriptRoot -Parent
$originalPath = $env:PATH
$originalModel = $env:UAP_T3_MODEL
$included = Join-Path $projectRoot 'assets/blender/UAP-T3.blend'
if (!$T3Model -and (Test-Path -LiteralPath $included -PathType Leaf)) {
    $T3Model = $included
}

Push-Location $projectRoot
try {
    # Rust installed with --no-modify-path is also supported.
    $cargoBin = Join-Path $env:USERPROFILE '.cargo\bin'
    if (Test-Path (Join-Path $cargoBin 'cargo.exe')) {
        $env:PATH = "$cargoBin;$env:PATH"
    }
    if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
        throw 'Rust MSVC toolchain is required. See docs/windows.md.'
    }

    & pnpm.cmd test
    if ($LASTEXITCODE -ne 0) { throw 'Frontend tests failed.' }
    & cargo test --manifest-path src-tauri/Cargo.toml --no-default-features --locked
    if ($LASTEXITCODE -ne 0) { throw 'Native export tests failed.' }
    if (!$T3Model -or [IO.Path]::GetExtension($T3Model) -ne '.blend' -or
        !(Test-Path -LiteralPath $T3Model -PathType Leaf)) {
        throw 'Provide a verified .blend via -T3Model or assets/blender/UAP-T3.blend.'
    }
    $env:UAP_T3_MODEL = $T3Model
    $modelHash = (Get-FileHash -LiteralPath $T3Model).Hash
    & pnpm.cmd desktop:build -- --locked
    if ($LASTEXITCODE -ne 0) { throw 'Windows desktop build failed.' }

    $config = Get-Content 'src-tauri/tauri.conf.json' -Raw | ConvertFrom-Json
    $buildRoot = Join-Path $projectRoot 'src-tauri\target\x86_64-pc-windows-msvc\release'
    $installer = Join-Path $buildRoot "bundle\nsis\UAP_$($config.version)_x64-setup.exe"
    $exe = Join-Path $buildRoot 'UAP.exe'
    if (-not (Test-Path $exe) -or -not (Test-Path $installer)) {
        throw 'The expected executable or installer was not produced.'
    }

    $output = Join-Path $projectRoot "release\UAP-$($config.version)-windows-x64"
    New-Item -ItemType Directory -Path $output -Force | Out-Null
    $portable = Join-Path $output 'UAP-T3.blend'
    # Validate the actual NSIS payload. A previous Cargo output directory
    # is not evidence of what will be installed on a clean PC.
    $seven = (Get-Command 7z.exe -ErrorAction SilentlyContinue).Source
    if (!$seven) { $seven = Join-Path $env:ProgramFiles '7-Zip/7z.exe' }
    if (!(Test-Path -LiteralPath $seven -PathType Leaf)) { throw 'Install 7-Zip to verify the Windows installer.' }
    $check = Join-Path $buildRoot ('verify-' + [guid]::NewGuid().ToString('N'))
    & $seven x $installer "-o$check" 'Models\UAP-T3.blend' 'UAP.exe' -y
    if ($LASTEXITCODE -ne 0) { throw 'Unable to inspect the NSIS payload.' }
    $resource = Join-Path $check 'Models/UAP-T3.blend'
    if (!(Test-Path -LiteralPath "$check/UAP.exe") -or
        !(Test-Path -LiteralPath $resource) -or
        (Get-FileHash -LiteralPath $resource).Hash -ne $modelHash) {
        throw 'The NSIS installer must include the application and the verified T3 model.'
    }
    if ($T3Model -ne $portable) { Copy-Item -LiteralPath $resource -Destination $portable -Force }
    Remove-Item -LiteralPath $resource, "$check/UAP.exe"
    Remove-Item -LiteralPath "$check/Models"
    Remove-Item -LiteralPath $check
    Copy-Item -LiteralPath $exe -Destination (Join-Path $output 'UAP.exe') -Force
    Copy-Item -LiteralPath $installer -Destination $output -Force
    Copy-Item -LiteralPath 'LICENSE' -Destination $output -Force
    Copy-Item -LiteralPath 'docs\desktop-readme.txt' -Destination (Join-Path $output 'README.txt') -Force
    & (Join-Path $PSScriptRoot 'package-portable.ps1') -Folder $output -Version $config.version
    Get-ChildItem -LiteralPath $output -File |
        Where-Object { $_.Name -ne 'SHA256SUMS.txt' } |
        Get-FileHash -Algorithm SHA256 |
        ForEach-Object { "$($_.Hash)  $(Split-Path $_.Path -Leaf)" } |
        Set-Content -LiteralPath (Join-Path $output 'SHA256SUMS.txt') -Encoding utf8
    Write-Output "Desktop tools are ready: $output"
}
finally {
    $env:PATH = $originalPath
    $env:UAP_T3_MODEL = $originalModel
    Pop-Location
}
