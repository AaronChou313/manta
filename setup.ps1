$ErrorActionPreference = "Stop"
$base = "https://github.com/AaronChou313/manta/releases/download/v0.3.0"
$asset = "manta-windows-amd64.exe"
if (-not [Environment]::Is64BitOperatingSystem) { throw "64-bit Windows required" }
$dir = Join-Path $env:LOCALAPPDATA Manta
New-Item -ItemType Directory -Path $dir -Force | Out-Null
$tmp = Join-Path $dir ([guid]::NewGuid().ToString())
$exe = Join-Path $dir manta.exe
try {
    $sums = (Invoke-WebRequest -UseBasicParsing "$base/SHA256SUMS").Content
    if ($sums -is [byte[]]) { $sums = [Text.Encoding]::UTF8.GetString($sums) }
    Invoke-WebRequest -UseBasicParsing "$base/$asset" -OutFile $tmp
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $tmp).Hash
    if (($sums -split "\r?\n") -notcontains "$hash  $asset") { throw "SHA256 mismatch" }
    Move-Item -Force -LiteralPath $tmp -Destination $exe
} finally {
    if (Test-Path $tmp) { Remove-Item -LiteralPath $tmp }
}
Write-Output "Installed $exe"
if ($args.Count) { & $exe @args; exit $LASTEXITCODE }
