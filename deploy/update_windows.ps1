param(
    [switch]$SkipGit,
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppDir = (Resolve-Path (Join-Path $ScriptDir "..")).Path
$BackendDir = Join-Path $AppDir "backend"
$FrontendDir = Join-Path $AppDir "frontend"
$VenvPython = Join-Path $BackendDir "venv\Scripts\python.exe"
$PortablePy = Join-Path $AppDir "python_runtime\python.exe"
$InstallScript = Join-Path $ScriptDir "install_windows.ps1"

$PyExe = if (Test-Path $VenvPython) { $VenvPython } elseif (Test-Path $PortablePy) { $PortablePy } else { $null }

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "   ОБНОВЛЕНИЕ ПРОГРАММЫ НА WINDOWS (LocalLogistic)" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

# 1. Pre-update DB backup
$dbPath = Join-Path $BackendDir "data\transport.db"
if ($PyExe -and (Test-Path $dbPath)) {
    Write-Host "==> [1/4] Создание резервной копии базы данных перед обновлением..." -ForegroundColor Cyan
    Push-Location $BackendDir
    try {
        & $PyExe -c "from app.services.backup_service import create_database_backup; print(create_database_backup(upload_to_gdrive=False, filename_prefix='pre_update_transport_'))"
    } finally {
        Pop-Location
    }
}

# 2. Git pull
if (-not $SkipGit -and (Test-Path (Join-Path $AppDir ".git"))) {
    $gitCmd = Get-Command git -ErrorAction SilentlyContinue
    if ($gitCmd) {
        Write-Host "==> [2/4] Обновление кода из Git (git pull --ff-only)..." -ForegroundColor Cyan
        & $gitCmd.Source -C $AppDir pull --ff-only
        if ($LASTEXITCODE -ne 0) { throw "Не удалось выполнить git pull --ff-only" }
    } else {
        Write-Host "==> [2/4] Git не установлен в PATH, шаг git pull пропущен." -ForegroundColor Yellow
    }
} else {
    Write-Host "==> [2/4] Шаг git pull пропущен."
}

# 3. Rebuild frontend if needed (remove old dist\index.html when not skipped so installer rebuilds cleanly)
if (-not $SkipFrontend) {
    $distIndex = Join-Path $FrontendDir "dist\index.html"
    if (Test-Path $distIndex) { Remove-Item $distIndex -Force }
}

# 4. Run Windows installer to sync Python requirements and rebuild frontend
Write-Host "==> [3/4] Синхронизация зависимостей и пересборка..." -ForegroundColor Cyan
if ($SkipFrontend) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $InstallScript -SkipFrontend
} else {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $InstallScript
}
if ($LASTEXITCODE -ne 0) { throw "Ошибка при обновлении окружения" }

Write-Host ""
Write-Host "==> [4/4] Обновление завершено! Запустите приложение через Запустить_Транспорт.bat" -ForegroundColor Green
