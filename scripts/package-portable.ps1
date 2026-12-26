param([Parameter(Mandatory)][string]$Folder, [Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$dir = (Resolve-Path -LiteralPath $Folder).Path
$archive = Join-Path $dir "UAP-$Version-Portable.zip"
$members = [ordered]@{
    'UAP.exe' = 'UAP.exe'
    'Models/UAP-T3.blend' = 'UAP-T3.blend'
    'README.txt' = 'README.txt'
    'LICENSE' = 'LICENSE'
}
$file = [IO.File]::Open($archive, [IO.FileMode]::Create, [IO.FileAccess]::ReadWrite)
try {
    $zip = [IO.Compression.ZipArchive]::new($file,[IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($entry in $members.GetEnumerator()) {
            $path = Join-Path $dir $entry.Value
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $path, $entry.Key, [IO.Compression.CompressionLevel]::Fastest) | Out-Null
        }
    } finally { $zip.Dispose() }
} finally { $file.Dispose() }
$zip = [IO.Compression.ZipFile]::OpenRead($archive)
try {
    foreach ($entry in $members.GetEnumerator()) {
        $stream = $zip.GetEntry($entry.Key).Open()
        try { $actual = (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash }
        finally { $stream.Dispose() }
        if ($actual -ne (Get-FileHash -LiteralPath (Join-Path $dir $entry.Value)).Hash) {
            throw "Portable ZIP mismatch for $($entry.Key)"
        }
    }
} finally { $zip.Dispose() }
Write-Output "Verified portable ZIP for UAP $Version"
