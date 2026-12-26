$ErrorActionPreference = 'Stop'
# Use the Windows PowerShell modules even when pnpm inherited a pwsh session.
$env:PSModulePath = Join-Path $PSHOME 'Modules'

function Save-VerifiedInstaller($url, $destination, $verify) {
    if ((Test-Path -LiteralPath $destination -PathType Leaf) -and (& $verify $destination)) {
        return
    }
    $folder = Split-Path $destination -Parent
    New-Item -ItemType Directory -Path $folder -Force | Out-Null
    $download = Join-Path $folder ([guid]::NewGuid().ToString() + '.exe')
    try {
        & curl.exe --disable --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 15 --max-time 1800 --output $download $url
        if ($LASTEXITCODE -ne 0) { throw "Could not download $url" }
        if (-not (& $verify $download)) { throw "Could not verify $url" }
        Move-Item -LiteralPath $download -Destination $destination -Force
    }
    finally {
        if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download }
    }
}

function Test-MicrosoftInstaller($file) {
    $signature = Get-AuthenticodeSignature -LiteralPath $file
    $signature.Status -eq 'Valid' -and $signature.SignerCertificate.Subject -match '(^|,\s*)O=Microsoft Corporation(,|$)'
}

$version = '8.0.34'
# SHA-512 from https://builds.dotnet.microsoft.com/dotnet/release-metadata/8.0/releases.json
$sha512 = 'E5D9049668425FDF88029005B33B563CD4793D5AFC6841C9B9E1622119A06466536A60CB09708E0B6D58457C1C0C49AC415DECBA47EC7A06EBDF828AFF903F62'
$dotnetUrl = "https://dotnetcli.blob.core.windows.net/dotnet/WindowsDesktop/$version/windowsdesktop-runtime-$version-win-x64.exe"
$dotnetFolder = Join-Path (Split-Path $PSScriptRoot -Parent) 'src-tauri\windows\.prerequisites'
Save-VerifiedInstaller $dotnetUrl (Join-Path $dotnetFolder 'windowsdesktop-runtime-win-x64.exe') {
    param($file)
    (Get-FileHash -LiteralPath $file -Algorithm SHA512).Hash -eq $sha512
}

$vcFile = Join-Path $dotnetFolder 'vc_redist.x64.exe'
Save-VerifiedInstaller 'https://aka.ms/vc14/vc_redist.x64.exe' $vcFile ${function:Test-MicrosoftInstaller}
$vcVersion = (Get-Item -LiteralPath $vcFile).VersionInfo.ProductVersion
if ($vcVersion -notmatch '^14\.\d+\.\d+\.\d+$') { throw 'Unrecognized Visual C++ runtime version.' }
Set-Content -LiteralPath (Join-Path $dotnetFolder 'vc-version.nsh') -Encoding ASCII -Value ('!define UAP_VC_RUNTIME_VERSION "' + $vcVersion + '"')

# Tauri uses this cache for its offline installer. Fetching separately gives the
# full WebView2 download more time than the bundler's short HTTP timeout.
$webviewLink = 'https://go.microsoft.com/fwlink/?linkid=2124701'
$webviewUrl = & curl.exe --disable --fail --silent --show-error --head --proto '=https' --retry 2 --connect-timeout 10 --max-time 20 --output NUL --write-out '%{redirect_url}' $webviewLink
if ($LASTEXITCODE -ne 0 -or $webviewUrl -notmatch '^https://msedge\.sf\.dl\.delivery\.mp\.microsoft\.com/filestreamingservice/files/([0-9a-f-]{36})/(MicrosoftEdgeWebView2RuntimeInstallerX64\.exe)$') {
    throw 'Could not resolve the official WebView2 offline installer.'
}
$webviewFile = Join-Path $env:LOCALAPPDATA ('tauri\x64\' + $Matches[1] + '\' + $Matches[2])
Save-VerifiedInstaller $webviewUrl $webviewFile ${function:Test-MicrosoftInstaller}
