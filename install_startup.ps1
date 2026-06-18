$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BatchPath = Join-Path $ProjectDir "run_backup.bat"

if (-not (Test-Path $BatchPath)) {
    throw "run_backup.bat bulunamadi: $BatchPath"
}

$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "MySQL Degisiklik Yedegi.lnk"

$WScriptShell = New-Object -ComObject WScript.Shell
$Shortcut = $WScriptShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $BatchPath
$Shortcut.WorkingDirectory = $ProjectDir
$Shortcut.WindowStyle = 7
$Shortcut.Description = "MySQL veritabani yedegini sadece degisiklik varsa alir."
$Shortcut.Save()

Write-Host "Startup kisayolu olusturuldu:"
Write-Host $ShortcutPath
