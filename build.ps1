$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Could not create Python environment' }
& .\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& .\.venv\Scripts\python.exe scripts\create_icon.py
if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed' }
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onedir --icon assets\linkdrop.ico --add-data 'assets;assets' --name LinkDrop main.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Copy-Item -LiteralPath README.md,LICENSE,THIRD_PARTY.md -Destination dist\LinkDrop
Copy-Item -LiteralPath third_party_notices -Destination dist\LinkDrop\_internal\licenses -Recurse
Write-Host 'Built dist\LinkDrop\LinkDrop.exe'
