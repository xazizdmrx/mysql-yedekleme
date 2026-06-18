$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "MySQL Degisiklik Yedegi.lnk"

if (Test-Path $ShortcutPath) {
    Remove-Item $ShortcutPath
    Write-Host "Startup kisayolu silindi:"
    Write-Host $ShortcutPath
} else {
    Write-Host "Startup kisayolu zaten yok:"
    Write-Host $ShortcutPath
}
