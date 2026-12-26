param([string]$Compiler = 'iscc.exe')
$ErrorActionPreference = 'Stop'
Push-Location (Resolve-Path "$PSScriptRoot/../..")
try {
    python -X utf8 -m unittest discover -s tests
    if ($LASTEXITCODE) {throw 'Core tests failed'}
    python -m PyInstaller --noconfirm GCodeUltra.spec
    if ($LASTEXITCODE) {throw 'PyInstaller failed'}
    & .\dist\GCodeUltra\gcu.exe --version
    if ($LASTEXITCODE) {throw 'CLI failed'}
    $test = Start-Process -FilePath (Resolve-Path 'dist/GCodeUltra/GCodeUltra.exe') -WindowStyle Hidden -Wait -PassThru -ArgumentList '--self-test'
    if ($test.ExitCode) {throw 'Desktop smoke test failed'}
    & $Compiler 'packaging/windows/setup.iss'
    if ($LASTEXITCODE) {throw 'Inno Setup failed'}
    python packaging/windows/source_zip.py
    if ($LASTEXITCODE) {throw 'Source package failed'}
    Get-FileHash 'release/GCodeUltra-Setup.exe','release/GCodeUltra-source.zip' |
        ForEach-Object { "$($_.Hash)  $(Split-Path $_.Path -Leaf)" } |
        Set-Content 'release/SHA256SUMS.txt' -Encoding ascii
} finally { Pop-Location }
