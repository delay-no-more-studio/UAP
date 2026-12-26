# Offline only. Does not invoke the MSFS Package Tool or install any scenery.
param(
    [string]$Blender = $env:UAP_BLENDER,
    [string]$Sdk = $env:UAP_MSFS_SDK,
    [string]$Target = $env:UAP_ZGSZ_SIMOBJECT,
    [string]$Portable,
    [string]$Output = ("release/t3-check-" + [guid]::NewGuid().ToString("N"))
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
function Resolve-T3Input([string]$file, [string]$name) {
    if (!$file -or !(Test-Path -LiteralPath $file)) { throw "Missing $name. See docs/windows.md." }
    (Resolve-Path -LiteralPath $file).Path
}
$Blender = Resolve-T3Input $Blender 'UAP_BLENDER'
$Sdk = Resolve-T3Input $Sdk 'UAP_MSFS_SDK'
$Target = Resolve-T3Input $Target 'UAP_ZGSZ_SIMOBJECT'
if (!(Test-Path -LiteralPath (Join-Path $Target 'sim.cfg'))) { throw 'Target needs sim.cfg.' }
if ($Portable) { $Portable = Resolve-T3Input $Portable 'Portable' }
if (Test-Path -LiteralPath $Output) { throw 'Select a new output directory.' }
$work = (New-Item -ItemType Directory -Path $Output).FullName
$saved = @{}
foreach ($name in 'PATH','PSModulePath','UAP_BLENDER','UAP_MSFS_SDK','UAP_ZGSZ_SIMOBJECT','UAP_OUTPUT',
    'UAP_BLEND_SOURCE','UAP_PREPARED_BLEND','UAP_ASSET_DIR','UAP_ZGSZ_ASSET_DIR') {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name)
}
Push-Location $projectRoot
try {
    $env:PSModulePath = (Join-Path $PSHOME 'Modules') + ';' + $env:PSModulePath
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
    $env:UAP_BLENDER = $Blender
    $env:UAP_MSFS_SDK = $Sdk
    $env:UAP_ZGSZ_SIMOBJECT = $Target
    $env:UAP_ZGSZ_ASSET_DIR = $Target
    $env:UAP_OUTPUT = $work
    $opts = @('-b','--factory-startup','--disable-autoexec','--python-exit-code','1')
    if (!$Portable) {
        $meta = Get-Content 'blender_release/model-baseline.json' -Raw | ConvertFrom-Json
        $source = Resolve-T3Input (Join-Path 'blender_release' (Split-Path $meta.source -Leaf)) 'T3 baseline'
        if ((Get-FileHash -LiteralPath $source).Hash -ne $meta.sha256) { throw 'Unexpected T3 baseline.' }
        $Portable = "$work/UAP-T3.blend"
        & $Blender @opts $source -P src-tauri/resources/prepare_universal.py -- "$work/preview" $Sdk $Target
        if ($LASTEXITCODE) { throw 'T3 preview conversion failed.' }
        & $Blender @opts $source -P tools/package_t3_blend.py -- "$work/preview/universal_aerobridge_uap.blend" $Portable
        if ($LASTEXITCODE) { throw 'Portable model generation failed.' }
    }
    & $Blender @opts $Portable -P tools/verify_t3.py
    if ($LASTEXITCODE) { throw 'T3 mechanical checks failed.' }
    $env:UAP_BLEND_SOURCE = $Portable
    $rust = @('test','--manifest-path','src-tauri/Cargo.toml','--no-default-features','--locked')
    & cargo @rust real_universal_conversion -- --ignored --nocapture
    if ($LASTEXITCODE) { throw 'Desktop conversion failed.' }
    $prepared = @(Get-Item -Path "$work/UAP-Universal-*/prepared")
    if ($prepared.Count -ne 1) { throw 'Expected one newly converted model.' }
    $env:UAP_PREPARED_BLEND = Join-Path $prepared[0].FullName 'universal_aerobridge_uap.blend'
    $env:UAP_ASSET_DIR = Join-Path $prepared[0].FullName 'SimObject'
    & cargo @rust real_renamed_prepared_conversion -- --ignored --nocapture
    if ($LASTEXITCODE) { throw 'Re-export failed.' }
    & pnpm.cmd exec vitest run src/core/universal.integration.test.ts
    if ($LASTEXITCODE) { throw 'Override draft failed.' }
    & $Blender @opts $env:UAP_PREPARED_BLEND -P tools/check_canopy.py
    if ($LASTEXITCODE) { throw 'Canopy verification failed.' }
    & $Blender @opts $env:UAP_PREPARED_BLEND -P tools/check_grille_textures.py
    if ($LASTEXITCODE) { throw 'Grille texture verification failed.' }
    $report = Get-Content -LiteralPath "$($prepared[0].FullName)/conversion-report.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    if (!$report.hidden_detail_textures.applied -or $report.hidden_detail_textures.triangles_saved -le 0) {
        throw 'Missing grille texture optimization.'
    }
    [xml]$model = Get-Content -LiteralPath "$env:UAP_ASSET_DIR/model/jetway.xml" -Raw -Encoding UTF8
    if (($model.ModelInfo.LODS.LOD | ForEach-Object { [int][double]$_.MinSize }) -join ',' -ne '100,40,10,5,1,0') {
        throw 'Unexpected LOD thresholds.'
    }
    if ($model.ModelInfo.IKChain.Count -ne 3 -or $model.ModelInfo.Animation.Count -ne 9) {
        throw 'Unexpected number of chains or native clips.'
    }
    Write-Output "Verified T3 model: $Portable"
    Get-FileHash -LiteralPath $Portable
} finally {
    foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name]) }
    Pop-Location
}
