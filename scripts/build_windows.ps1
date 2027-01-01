# Build with the current Python installation and its architecture.
[CmdletBinding()]
param([string]$Python = "python")

$ErrorActionPreference = "Stop"
$Project = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $Project
try {
    $Platform = & $Python -c "import sysconfig; print(sysconfig.get_platform())"
    if ($LASTEXITCODE -ne 0) { throw "Could not identify the Python build." }
    $Architecture = switch ($Platform) {
        "win-arm64" { "arm64" }
        "win-amd64" { "x64" }
        "win32" { "x86" }
        default { throw "Use a Windows Python interpreter." }
    }
    $Name = "IP-Details-$Architecture"
    & $Python -m PyInstaller --noconfirm --onefile --windowed --noupx `
        --name $Name --icon "$Project\assets\app.ico" --specpath build --workpath build\packaging `
        --add-data "$Project\assets:assets" --add-data "$Project\LICENSE:." `
        "$Project\app.py"
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE." }
    Get-FileHash -Algorithm SHA256 -LiteralPath "$Project\dist\$Name.exe"
} finally {
    Pop-Location
}
