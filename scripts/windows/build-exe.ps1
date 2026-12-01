# ---------------------------------------------------------------------------
# Gateway'i tek dosya EXE'ye çevirir (PyInstaller).
#
#   powershell -ExecutionPolicy Bypass -File scripts\windows\build-exe.ps1
#
# Çıktı: dist\furnace-gateway.exe  (yanına config.yaml kopyalanır)
# ---------------------------------------------------------------------------
param(
    [string]$Python = "python",
    [string]$OutputDir = "$PSScriptRoot\..\..\dist"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path "$PSScriptRoot\..\.."
$GatewayDir = Join-Path $RepoRoot "gateway"

Write-Host "→ Bağımlılıklar kuruluyor"
& $Python -m pip install --upgrade pip
& $Python -m pip install (Join-Path $GatewayDir ".") pyinstaller

Write-Host "→ EXE üretiliyor"
Push-Location $GatewayDir
try {
    & $Python -m PyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --name furnace-gateway `
        --collect-all aiomqtt `
        --collect-submodules gateway `
        --distpath $OutputDir `
        gateway\__main__.py
}
finally {
    Pop-Location
}

Copy-Item (Join-Path $GatewayDir "config.example.yaml") (Join-Path $OutputDir "config.yaml") -Force

Write-Host ""
Write-Host "Tamamlandı: $(Join-Path $OutputDir 'furnace-gateway.exe')"
Write-Host "Sonraki adım: config.yaml içindeki PLC/MQTT ayarlarını düzenleyip servis olarak kurun."
Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\windows\install-service.ps1"
