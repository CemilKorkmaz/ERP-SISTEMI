# ---------------------------------------------------------------------------
# Gateway'i Windows servisi olarak kurar (bilgisayar açılınca otomatik başlar).
#
# NSSM varsa onu kullanır (önerilir, log yönetimi ve otomatik yeniden başlatma).
# NSSM yoksa yerleşik sc.exe ile servis oluşturur.
#
#   powershell -ExecutionPolicy Bypass -File scripts\windows\install-service.ps1 `
#       -Executable "C:\FurnaceGateway\furnace-gateway.exe" `
#       -ConfigPath "C:\FurnaceGateway\config.yaml"
# ---------------------------------------------------------------------------
param(
    [string]$ServiceName = "FurnaceGateway",
    [Parameter(Mandatory = $true)][string]$Executable,
    [Parameter(Mandatory = $true)][string]$ConfigPath,
    [string]$DisplayName = "Fırın ERP Gateway"
)

$ErrorActionPreference = "Stop"
$WorkDir = Split-Path $Executable -Parent
$Arguments = "run --config `"$ConfigPath`""

if (-not (Test-Path $Executable)) { throw "Çalıştırılabilir dosya bulunamadı: $Executable" }
if (-not (Test-Path $ConfigPath)) { throw "Yapılandırma bulunamadı: $ConfigPath" }

$nssm = Get-Command nssm -ErrorAction SilentlyContinue

if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
    Write-Host "→ Mevcut servis kaldırılıyor: $ServiceName"
    if ($nssm) { & nssm stop $ServiceName | Out-Null; & nssm remove $ServiceName confirm | Out-Null }
    else { & sc.exe stop $ServiceName | Out-Null; & sc.exe delete $ServiceName | Out-Null }
    Start-Sleep -Seconds 2
}

if ($nssm) {
    Write-Host "→ NSSM ile servis kuruluyor"
    & nssm install $ServiceName $Executable run --config $ConfigPath
    & nssm set $ServiceName AppDirectory $WorkDir
    & nssm set $ServiceName DisplayName $DisplayName
    & nssm set $ServiceName Start SERVICE_AUTO_START
    & nssm set $ServiceName AppStdout (Join-Path $WorkDir "gateway.log")
    & nssm set $ServiceName AppStderr (Join-Path $WorkDir "gateway-error.log")
    & nssm set $ServiceName AppRotateFiles 1
    & nssm set $ServiceName AppRotateBytes 10485760
    & nssm set $ServiceName AppExit Default Restart
    & nssm set $ServiceName AppRestartDelay 5000
    & nssm start $ServiceName
}
else {
    Write-Host "→ NSSM bulunamadı, sc.exe ile servis kuruluyor (önerilen: https://nssm.cc)"
    $binary = "`"$Executable`" $Arguments"
    & sc.exe create $ServiceName binPath= $binary start= auto DisplayName= $DisplayName
    & sc.exe description $ServiceName "Fabrika PLC verilerini MQTT üzerinden ERP bulutuna gönderir."
    & sc.exe failure $ServiceName reset= 86400 actions= restart/5000/restart/10000/restart/30000
    & sc.exe start $ServiceName
}

Write-Host ""
Write-Host "Servis durumu:"
Get-Service -Name $ServiceName | Format-Table -AutoSize
Write-Host "Durum dosyası: $((Split-Path $ConfigPath) -replace '\\$','')\data\status.json"
