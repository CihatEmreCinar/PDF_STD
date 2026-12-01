$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    $python = Join-Path $projectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) {
        throw "Project virtual environment missing. Create .venv and install requirements.txt first."
    }

    $isccCommand = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($isccCommand) {
        $iscc = $isccCommand.Source
    } else {
        $knownInnoPaths = @(
            (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
            (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
            (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
        )
        $iscc = $knownInnoPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (-not $iscc) {
        throw "Inno Setup 6 not found. Install it, then rerun scripts\build_windows.ps1."
    }

    & $python -m pip install -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { throw "Installing build dependencies failed." }

    & $python -m PyInstaller --noconfirm --clean --windowed --onedir `
        --name PDFStudio `
        --icon assets\pdf-studio.ico `
        --add-data "assets;assets" `
        --collect-all fluent_blue `
        --collect-all pypdfium2 `
        --hidden-import PySide6.QtSvg `
        main.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

    if (-not (Test-Path "dist\PDFStudio\PDFStudio.exe")) {
        throw "PyInstaller did not produce dist\PDFStudio\PDFStudio.exe."
    }

    & $iscc "/DAppVersion=1.0.0" "packaging\pdf-studio.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed." }

    $installer = Join-Path $projectRoot "build\installer\PDFStudio-Setup.exe"
    if (-not (Test-Path $installer)) { throw "Installer output was not created." }
    Write-Output "Installer created: $installer"
} finally {
    Pop-Location
}
