# Create a double-clickable "HireOps" desktop shortcut with a custom icon.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$launcher = Join-Path $root "scripts\launch_app.pyw"
$iconPath = Join-Path $root "assets\hireops.ico"

# Ensure the custom icon exists
& (Join-Path $root ".venv\Scripts\python.exe") (Join-Path $root "scripts\generate_icon.py")

$desktopDir = [Environment]::GetFolderPath("Desktop")
$wsh = New-Object -ComObject WScript.Shell

foreach ($targetDir in @($desktopDir, $root)) {
    $lnkPath = Join-Path $targetDir "HireOps.lnk"
    $shortcut = $wsh.CreateShortcut($lnkPath)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = "`"$launcher`""
    $shortcut.WorkingDirectory = $root
    $shortcut.IconLocation = "$iconPath,0"
    $shortcut.Description = "HireOps - Local-First AI Job Agent"
    $shortcut.Save()
    Write-Host "Created shortcut: $lnkPath" -ForegroundColor Green
}
