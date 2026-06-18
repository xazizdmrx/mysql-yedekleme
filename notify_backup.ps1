param(
    [string]$ResultFile,
    [int]$ExitCode = 0
)

function Escape-XmlText {
    param([string]$Text)
    return [System.Security.SecurityElement]::Escape($Text)
}

$title = "MySQL Yedekleme"
$message = "Yedekleme analizi tamamlandi."
$icon = "Info"

if ($ResultFile -and (Test-Path $ResultFile)) {
    try {
        $result = Get-Content $ResultFile -Raw -Encoding UTF8 | ConvertFrom-Json
        switch ($result.status) {
            "created" {
                $message = "Yeni degisiklik bulundu ve yedek klasoru olusturuldu."
                if ($result.backup_path) {
                    $message = "$message`n$result.backup_path"
                }
            }
            "unchanged" {
                $message = "Yeni bir sey yok. Analiz tamamlandi, yedek klasoru olusturulmadi."
            }
            "partial" {
                $message = "Yedek kismen olustu. Detay icin backup_manifest.json dosyasini kontrol edin."
                $icon = "Warning"
            }
            "error" {
                $message = $result.message
                $icon = "Error"
            }
            default {
                if ($result.message) {
                    $message = $result.message
                }
            }
        }
    } catch {
        $message = "Yedek sonucu okunamadi: $($_.Exception.Message)"
        $icon = "Warning"
    }
}

if ($ExitCode -ne 0 -and $icon -eq "Info") {
    $icon = "Warning"
}

try {
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null

    $xmlText = @"
<toast silent="true">
  <visual>
    <binding template="ToastGeneric">
      <text>$(Escape-XmlText $title)</text>
      <text>$(Escape-XmlText $message)</text>
    </binding>
  </visual>
</toast>
"@

    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml($xmlText)
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("MySQL Yedekleme")
    $notifier.Show($toast)
} catch {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing

    $notifyIcon = New-Object System.Windows.Forms.NotifyIcon
    $notifyIcon.Icon = [System.Drawing.SystemIcons]::Information
    if ($icon -eq "Warning") {
        $notifyIcon.Icon = [System.Drawing.SystemIcons]::Warning
    } elseif ($icon -eq "Error") {
        $notifyIcon.Icon = [System.Drawing.SystemIcons]::Error
    }
    $notifyIcon.Visible = $true
    $notifyIcon.BalloonTipTitle = $title
    $notifyIcon.BalloonTipText = $message
    $notifyIcon.BalloonTipIcon = [System.Windows.Forms.ToolTipIcon]::$icon
    $notifyIcon.ShowBalloonTip(5000)
    Start-Sleep -Seconds 6
    $notifyIcon.Dispose()
}
