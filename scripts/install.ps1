<#
  VoxPilot installer for Windows 10/11.

  Run in PowerShell from the project folder:
      powershell -ExecutionPolicy Bypass -File scripts\install.ps1
  Add a pause/resume icon to the taskbar:
      powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Tray
  Skip start-at-login:
      powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -NoAutostart
  Uninstall:
      powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Uninstall
#>
param([switch]$Uninstall, [switch]$NoAutostart, [switch]$Tray)

$ErrorActionPreference = "Stop"
$AppHome = Join-Path $env:LOCALAPPDATA "VoxPilot"
$Venv = Join-Path $AppHome "venv"
$StartMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$Shortcut = Join-Path $StartMenu "VoxPilot.lnk"
$StartupVbs = Join-Path $StartMenu "Startup\VoxPilot.vbs"
$ProjectDir = Split-Path -Parent $PSScriptRoot
$RepoUrl = "https://github.com/Hassan-Abouelgoud/voxpilot"

function Ok($m)   { Write-Host "  [ok] $m" -ForegroundColor Green }
function Info($m) { Write-Host "  ...  $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host "  [x]  $m" -ForegroundColor Red; exit 1 }

if ($Uninstall) {
    Remove-Item -Force -ErrorAction SilentlyContinue $Shortcut, $StartupVbs
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Venv, (Join-Path $AppHome "models")
    Ok "VoxPilot removed. Your settings remain in $env:APPDATA\VoxPilot"
    exit 0
}

Write-Host "`n  VoxPilot installer`n" -ForegroundColor White

# Find Python 3.9+ (the 'py' launcher is preferred; the Microsoft Store stub is skipped).
$Python = $null
foreach ($candidate in @(@("py", "-3"), @("python"), @("python3"))) {
    try {
        $exe = $candidate[0]; $extra = @($candidate | Select-Object -Skip 1)
        & $exe @extra -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) { $Python = $candidate; break }
    } catch { }
}
if (-not $Python) {
    Fail "Python 3.9+ was not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this again."
}
$pyExe = $Python[0]; $pyArgs = @($Python | Select-Object -Skip 1)
Ok ("Using " + (& $pyExe @pyArgs --version))

Info "Creating a private Python environment in $Venv"
New-Item -ItemType Directory -Force -Path $AppHome | Out-Null
& $pyExe @pyArgs -m venv $Venv
if ($LASTEXITCODE -ne 0) { Fail "Could not create the virtual environment." }
$VenvPy = Join-Path $Venv "Scripts\python.exe"
& $VenvPy -m pip install --quiet --upgrade pip

Info "Installing VoxPilot"
if (Test-Path (Join-Path $ProjectDir "pyproject.toml")) {
    & $VenvPy -m pip install --quiet --upgrade $ProjectDir
} else {
    & $VenvPy -m pip install --quiet --upgrade "git+$RepoUrl"
}
if ($LASTEXITCODE -ne 0) { Fail "pip install failed." }
Ok "VoxPilot installed"

if ($Tray) {
    Info "Installing the taskbar icon"
    & $VenvPy -m pip install --quiet pystray Pillow
    & $VenvPy -c "from voxpilot.config import Config; Config.load().persist('ui', 'tray', True)"
    Ok "Taskbar pause/resume icon enabled"
}

# Start Menu shortcut
$VoxExe = Join-Path $Venv "Scripts\voxpilot.exe"
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($Shortcut)
$lnk.TargetPath = $VoxExe
$lnk.WorkingDirectory = $env:USERPROFILE
$lnk.Description = "VoxPilot voice assistant"
$lnk.Save()
Ok "Added VoxPilot to the Start Menu"

# Make 'voxpilot' available in new terminals
$scripts = Join-Path $Venv "Scripts"
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not ($userPath -split ";" | Where-Object { $_ -eq $scripts })) {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$scripts", "User")
    Ok "Added VoxPilot to your PATH (open a new terminal to use 'voxpilot')"
}

if (-not $NoAutostart) {
    & $VoxExe autostart on | Out-Null
    Ok "VoxPilot will start automatically when you sign in"
}

Write-Host "`n  Let's set it up now.`n" -ForegroundColor White
& $VoxExe setup
