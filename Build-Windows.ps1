param([switch]$BuildOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed ($LASTEXITCODE)." }
}
if ($env:pythonLocation -and (Test-Path (Join-Path $env:pythonLocation 'python.exe'))) {
    Invoke-Checked (Join-Path $env:pythonLocation 'python.exe') @('-m','venv','build\windows-x64\env')
} else {
    Invoke-Checked 'py' @('-3.12','-m','venv','build\windows-x64\env')
}
$python = Join-Path $PSScriptRoot 'build\windows-x64\env\Scripts\python.exe'
Invoke-Checked $python @('-m','pip','--disable-pip-version-check','install','--no-index','--find-links','wheels','--only-binary=:all:','-r','requirements.txt')
Invoke-Checked $python @('-m','unittest','discover','-s','tests','-v')
& (Join-Path $PSScriptRoot 'packaging\Build-CameraWatch.cmd')
if ($LASTEXITCODE -ne 0) { throw 'The camera observer requires the x64 Visual C++ Build Tools and Windows SDK.' }
Invoke-Checked $python @('-m','PyInstaller','--noconfirm','--clean','--distpath','dist/windows-x64','--workpath','build/windows-x64/pyinstaller','--onedir','--windowed','--name','Hourglass','--exclude-module','mac_host','--collect-submodules','winrt','--add-binary','build/camera/camera_watch.dll:.','main.py')
$package = Join-Path $PSScriptRoot 'dist\windows-x64\Hourglass'
Copy-Item 'packaging\AppxManifest.xml' $package -Force
Copy-Item 'packaging\Assets' $package -Recurse -Force
Copy-Item 'packaging\Install-Windows.ps1' $package -Force
if (-not $BuildOnly) { & (Join-Path $package 'Install-Windows.ps1') }
