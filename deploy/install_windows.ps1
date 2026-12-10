param(
    [switch]$Launch,
    [switch]$Force,
    [switch]$SkipFrontend,
    [switch]$CreateShortcut
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppDir = (Resolve-Path (Join-Path $ScriptDir "..")).Path
$BackendDir = Join-Path $AppDir "backend"
$FrontendDir = Join-Path $AppDir "frontend"
$ToolsDir = Join-Path $AppDir ".tools"
$VenvDir = Join-Path $BackendDir "venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$ReqFile = Join-Path $BackendDir "requirements.txt"
$ReqHashFile = Join-Path $VenvDir ".requirements.sha256"
$PortablePy = Join-Path $AppDir "python_runtime\python.exe"

function Write-Step([string]$Msg) {
    Write-Host ""
    Write-Host "==> $Msg" -ForegroundColor Cyan
}

function Test-RealPython([string]$ExePath) {
    if ([string]::IsNullOrWhiteSpace($ExePath)) { return $false }
    if ($ExePath -like "*\Microsoft\WindowsApps\*") { return $false }
    if (-not (Test-Path $ExePath)) { return $false }
    try {
        $ver = & $ExePath -c "import sys, venv, ensurepip; print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $ver) { return $false }
        $parts = $ver.Trim().Split(".")
        $maj = [int]$parts[0]
        $min = [int]$parts[1]
        return ($maj -eq 3 -and $min -ge 10 -and $min -le 13)
    } catch {
        return $false
    }
}

function Find-SystemPython {
    # 1. PATH commands
    foreach ($cmdName in @("python", "python3")) {
        $cmd = Get-Command $cmdName -ErrorAction SilentlyContinue
        if ($cmd -and (Test-RealPython $cmd.Source)) {
            return $cmd.Source
        }
    }

    # 2. Windows py launcher
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        foreach ($tag in @("-3.12", "-3.13", "-3.11", "-3.10", "-3")) {
            try {
                $p = & $pyLauncher.Source $tag -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $p -and (Test-RealPython $p.Trim())) {
                    return $p.Trim()
                }
            } catch {}
        }
    }

    # 3. Common Windows Python installation directories
    $searchRoots = @(
        "$env:LOCALAPPDATA\Programs\Python",
        "$env:ProgramFiles",
        "C:\Python313",
        "C:\Python312",
        "C:\Python311",
        "C:\Python310"
    )
    foreach ($root in $searchRoots) {
        if (-not (Test-Path $root)) { continue }
        $dirs = @()
        if ((Split-Path -Leaf $root) -like "Python3*") {
            $dirs += (Get-Item $root)
        } else {
            $dirs += Get-ChildItem -Path $root -Directory -Filter "Python3*" -ErrorAction SilentlyContinue | Sort-Object Name -Descending
        }
        foreach ($d in $dirs) {
            $cand = Join-Path $d.FullName "python.exe"
            if (Test-RealPython $cand) {
                return $cand
            }
        }
    }

    return $null
}

function Install-PythonAuto {
    Write-Host "    Подходящий Python (3.10-3.13) не найден. Запускается автоматическая установка..." -ForegroundColor Yellow

    $isArm64 = $env:PROCESSOR_ARCHITECTURE -eq "ARM64"
    $archSuffix = if ($isArm64) { "arm64" } else { "amd64" }

    # Attempt 1: Official python.org silent per-user installer (prefers 3.12, then 3.13)
    $installerUrl = $null
    $installerVer = $null
    try {
        $ftpHtml = (Invoke-WebRequest -Uri "https://www.python.org/ftp/python/" -UseBasicParsing -TimeoutSec 20).Content
        $matches = [regex]::Matches($ftpHtml, 'href="(3\.(?:12|13)\.\d+)/"')
        $versions = $matches | ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique | Sort-Object { [version]$_ } -Descending
        $preferred = @($versions | Where-Object { $_ -like "3.12.*" }) + @($versions | Where-Object { $_ -like "3.13.*" })

        foreach ($ver in ($preferred | Select-Object -First 12)) {
            $candUrl = "https://www.python.org/ftp/python/$ver/python-$ver-$archSuffix.exe"
            try {
                $head = Invoke-WebRequest -Uri $candUrl -Method Head -UseBasicParsing -TimeoutSec 10
                if ($head.StatusCode -eq 200) {
                    $installerUrl = $candUrl
                    $installerVer = $ver
                    break
                }
            } catch {}
        }
    } catch {}

    if ($installerUrl) {
        $tmpExe = Join-Path $env:TEMP "python-$installerVer-$archSuffix.exe"
        Write-Host "    Скачивание официального Python $installerVer ($archSuffix)..."
        Invoke-WebRequest -Uri $installerUrl -OutFile $tmpExe -UseBasicParsing -TimeoutSec 120
        Write-Host "    Тихая установка Python $installerVer в профиль пользователя (права администратора не требуются)..."
        $proc = Start-Process -FilePath $tmpExe -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_pip=1" -Wait -PassThru
        Remove-Item $tmpExe -Force -ErrorAction SilentlyContinue
        if ($proc.ExitCode -eq 0) {
            $found = Find-SystemPython
            if ($found) { return $found }
        } else {
            Write-Host "    Установщик python.org завершился с кодом $($proc.ExitCode), пробую winget..." -ForegroundColor Yellow
        }
    }

    # Attempt 2: winget fallback
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget) {
        Write-Host "    Установка Python 3.12 через winget..."
        & $winget.Source install -e --id Python.Python.3.12 --scope user --silent --accept-source-agreements --accept-package-agreements
        $found = Find-SystemPython
        if ($found) { return $found }
    }

    throw "Не удалось автоматически установить Python 3.12/3.13. Проверьте интернет-соединение или установите Python с https://www.python.org/downloads/."
}

function Test-ValidNode([string]$NodeExe) {
    if ([string]::IsNullOrWhiteSpace($NodeExe) -or -not (Test-Path $NodeExe)) { return $false }
    try {
        $v = (& $NodeExe -v 2>$null).Trim()
        if ($v -match '^v(\d+)\.(\d+)\.') {
            $maj = [int]$Matches[1]
            $min = [int]$Matches[2]
            return ($maj -ge 22 -or ($maj -eq 20 -and $min -ge 19))
        }
    } catch {}
    return $false
}

function Ensure-Node22 {
    # 1. Local portable node in .tools\node
    $localNode = Join-Path $ToolsDir "node\node.exe"
    $localNpm = Join-Path $ToolsDir "node\npm.cmd"
    if ((Test-ValidNode $localNode) -and (Test-Path $localNpm)) {
        $env:PATH = "$(Join-Path $ToolsDir 'node');$env:PATH"
        return @{ Node = $localNode; Npm = $localNpm }
    }

    # 2. System node >= 20.19 / 22+
    $sysNode = Get-Command node -ErrorAction SilentlyContinue
    $sysNpm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $sysNpm) { $sysNpm = Get-Command npm -ErrorAction SilentlyContinue }
    if ($sysNode -and $sysNpm -and (Test-ValidNode $sysNode.Source)) {
        return @{ Node = $sysNode.Source; Npm = $sysNpm.Source }
    }

    # 3. Auto-download official portable Node.js 22 LTS zip into .tools\node (no Admin required)
    Write-Host "    Node.js 22 LTS не найден. Скачивание портативного Node.js..." -ForegroundColor Yellow
    $isArm64 = $env:PROCESSOR_ARCHITECTURE -eq "ARM64"
    $nodeArch = if ($isArm64) { "win-arm64" } else { "win-x64" }

    $idxJson = Invoke-RestMethod -Uri "https://nodejs.org/dist/index.json" -TimeoutSec 20
    $lts = $idxJson | Where-Object { $_.version -like "v22.*" -and $_.lts -and ($_.files -contains "$nodeArch-zip") } | Select-Object -First 1
    if (-not $lts) {
        $lts = $idxJson | Where-Object { $_.version -like "v22.*" -and ($_.files -contains "$nodeArch-zip") } | Select-Object -First 1
    }
    if (-not $lts) {
        throw "Не удалось найти сборку Node.js 22 ($nodeArch-zip) на nodejs.org."
    }

    $ver = $lts.version
    $zipName = "node-$ver-$nodeArch.zip"
    $zipUrl = "https://nodejs.org/dist/$ver/$zipName"
    $tmpZip = Join-Path $env:TEMP $zipName
    $tmpExtract = Join-Path $env:TEMP "node_extract_$([guid]::NewGuid().ToString('N'))"

    Write-Host "    Загрузка $zipUrl..."
    Invoke-WebRequest -Uri $zipUrl -OutFile $tmpZip -UseBasicParsing -TimeoutSec 180

    New-Item -ItemType Directory -Path $ToolsDir -Force | Out-Null
    $nodeTarget = Join-Path $ToolsDir "node"
    if (Test-Path $nodeTarget) { Remove-Item $nodeTarget -Recurse -Force }

    Expand-Archive -Path $tmpZip -DestinationPath $tmpExtract -Force
    $inner = Get-ChildItem -Path $tmpExtract -Directory | Select-Object -First 1
    Move-Item -Path $inner.FullName -Destination $nodeTarget -Force

    Remove-Item $tmpZip -Force -ErrorAction SilentlyContinue
    Remove-Item $tmpExtract -Recurse -Force -ErrorAction SilentlyContinue

    $env:PATH = "$nodeTarget;$env:PATH"
    $nodeExe = Join-Path $nodeTarget "node.exe"
    $npmCmd = Join-Path $nodeTarget "npm.cmd"
    if (-not (Test-ValidNode $nodeExe) -or -not (Test-Path $npmCmd)) {
        throw "Не удалось развернуть портативный Node.js в $nodeTarget"
    }
    Write-Host "    Установлен локальный Node.js $ver" -ForegroundColor Green
    return @{ Node = $nodeExe; Npm = $npmCmd }
}

function Initialize-EnvAndDirs([string]$PythonExe) {
    Write-Step "[3/4] Подготовка рабочих папок и конфигурации .env..."
    New-Item -ItemType Directory -Path (Join-Path $AppDir "Backups") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $BackendDir "data") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $BackendDir "data\uploads") -Force | Out-Null

    $envFile = Join-Path $AppDir ".env"
    $envExample = Join-Path $AppDir ".env.example"
    if (-not (Test-Path $envFile)) {
        if (Test-Path $envExample) {
            Copy-Item $envExample $envFile
        } else {
            Set-Content -Path $envFile -Value "SECRET_KEY=" -Encoding UTF8
        }
    }

    $secret = & $PythonExe -c "import secrets; print(secrets.token_hex(32))"
    $lines = Get-Content -Path $envFile -Encoding UTF8
    $hasSecret = $false
    $updated = @()
    foreach ($line in $lines) {
        if ($line -match '^\s*SECRET_KEY\s*=\s*(.*)$') {
            $hasSecret = $true
            if ([string]::IsNullOrWhiteSpace($Matches[1])) {
                $updated += "SECRET_KEY=$secret"
                continue
            }
        }
        $updated += $line
    }
    if (-not $hasSecret) {
        $updated += "SECRET_KEY=$secret"
    }
    Set-Content -Path $envFile -Value $updated -Encoding UTF8
}

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "   АВТОМАТИЧЕСКАЯ ПОДГОТОВКА И УСТАНОВКА НА WINDOWS (LocalLogistic)" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

# Step 1: Python + virtualenv + pip requirements
Write-Step "[1/4] Проверка Python и установка серверных зависимостей..."
$pythonToUse = $null
if ($Force -and (Test-Path $VenvDir)) {
    Remove-Item $VenvDir -Recurse -Force
}

if (Test-Path $VenvPython) {
    $pythonToUse = $VenvPython
    Write-Host "    Найдено существующее окружение backend\venv."
} elseif (Test-Path $PortablePy) {
    $pythonToUse = $PortablePy
    Write-Host "    Найден портативный python_runtime."
} else {
    $sysPy = Find-SystemPython
    if (-not $sysPy) {
        $sysPy = Install-PythonAuto
    }
    Write-Host "    Используется Python: $sysPy"
    Write-Host "    Создание виртуального окружения backend\venv..."
    & $sysPy -m venv $VenvDir
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
        throw "Не удалось создать виртуальное окружение в $VenvDir"
    }
    $pythonToUse = $VenvPython
}

if ($pythonToUse -eq $VenvPython) {
    $curReqHash = (Get-FileHash -Path $ReqFile -Algorithm SHA256).Hash
    $savedReqHash = if (Test-Path $ReqHashFile) { (Get-Content $ReqHashFile -Raw).Trim() } else { "" }
    if ($Force -or ($curReqHash -ne $savedReqHash)) {
        Write-Host "    Установка пакетов Python (requirements.txt)..."
        & $VenvPython -m pip install --upgrade pip --disable-pip-version-check
        if ($LASTEXITCODE -ne 0) { throw "Ошибка обновления pip" }
        & $VenvPython -m pip install --prefer-binary --no-cache-dir --disable-pip-version-check -r $ReqFile
        if ($LASTEXITCODE -ne 0) { throw "Ошибка установки Python-зависимостей из $ReqFile" }
        Set-Content -Path $ReqHashFile -Value $curReqHash -NoNewline -Encoding ASCII
    } else {
        Write-Host "    Зависимости Python уже актуальны." -ForegroundColor Green
    }
}

# Step 2: Node.js + Frontend build
$distIndex = Join-Path $FrontendDir "dist\index.html"
if (-not $SkipFrontend) {
    if ($Force -or -not (Test-Path $distIndex)) {
        Write-Step "[2/4] Проверка Node.js и сборка веб-интерфейса (frontend)..."
        $nodeInfo = Ensure-Node22
        Write-Host "    Node.js: $($nodeInfo.Node)"
        Push-Location $FrontendDir
        try {
            if (Test-Path (Join-Path $FrontendDir "package-lock.json")) {
                & $nodeInfo.Npm ci --no-audit --no-fund
                if ($LASTEXITCODE -ne 0) {
                    Write-Host "    npm ci не удался, пробую npm install..." -ForegroundColor Yellow
                    & $nodeInfo.Npm install --no-audit --no-fund
                }
            } else {
                & $nodeInfo.Npm install --no-audit --no-fund
            }
            if ($LASTEXITCODE -ne 0) { throw "Ошибка установки npm-зависимостей" }

            & $nodeInfo.Npm run build
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path $distIndex)) {
                throw "Ошибка сборки frontend (npm run build)"
            }
        } finally {
            Pop-Location
        }
    } else {
        Write-Step "[2/4] Веб-интерфейс (frontend\dist) уже собран."
    }
}

# Step 3: Dirs & .env
Initialize-EnvAndDirs -PythonExe $pythonToUse

# Step 4: Optional Desktop shortcut + Launch
Write-Step "[4/4] Завершение подготовки..."
if ($CreateShortcut) {
    try {
        $desktop = [Environment]::GetFolderPath("Desktop")
        $lnkPath = Join-Path $desktop "Транспортный отдел.lnk"
        $wsh = New-Object -ComObject WScript.Shell
        $sc = $wsh.CreateShortcut($lnkPath)
        $sc.TargetPath = Join-Path $AppDir "Запустить_Транспорт.bat"
        $sc.WorkingDirectory = $AppDir
        $sc.IconLocation = "shell32.dll,44"
        $sc.Save()
        Write-Host "    Создан ярлык на Рабочем столе: $lnkPath" -ForegroundColor Green
    } catch {
        Write-Host "    Предупреждение: не удалось создать ярлык ($($_.Exception.Message))" -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "======================================================================" -ForegroundColor Green
Write-Host "  Все зависимости установлены! Программа готова к запуску." -ForegroundColor Green
Write-Host "  Для запуска откройте: Запустить_Транспорт.bat" -ForegroundColor Green
Write-Host "======================================================================" -ForegroundColor Green

if ($Launch) {
    Push-Location $AppDir
    try {
        & $pythonToUse (Join-Path $AppDir "run.py")
        exit $LASTEXITCODE
    } finally {
        Pop-Location
    }
}
