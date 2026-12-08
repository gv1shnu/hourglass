$ErrorActionPreference = 'Stop'
if ([int](Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion").CurrentBuildNumber -lt 26100) { throw 'Windows 11 24H2 or newer is required.' }
Add-AppxPackage -Register (Join-Path $PSScriptRoot 'AppxManifest.xml')
$identity = Get-AppxPackage -Name 'HourglassLocal.Journal'
if (-not $identity) { throw 'Hourglass package registration could not be verified.' }
$startup = [Environment]::GetFolderPath('Startup')
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $startup 'Hourglass.lnk'))
$link.TargetPath = Join-Path $env:WINDIR 'explorer.exe'
$link.Arguments = 'shell:AppsFolder\' + $identity.PackageFamilyName + '!Journal'
$link.Description = 'Open the Hourglass journal after signing in'
$link.Save()
Write-Host 'Registered Hourglass. Open Hourglass from Start. Keep this folder in place.'
