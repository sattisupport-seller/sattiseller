# Стенд для ИИ-тестировщиков (docs/qa/PROTOCOL.md): эмулятор satti_small, сервер :8010 на копии базы,
# Metro :8090, Expo Go в эмуляторе. Только локально; demo_phone.db и kaspi_test.db не трогает.
#   scripts\qa-stand.ps1            — поднять всё
#   scripts\qa-stand.ps1 -FreshDb   — заново скопировать demo_phone.db → qa_test.db
#   scripts\qa-stand.ps1 -Web       — дополнительно Expo web :8091 (для iPhone-размеров в Playwright)
#   scripts\qa-stand.ps1 -Clear     — Metro с очисткой кэша (expo start -c), после больших правок
param([switch]$FreshDb, [switch]$Web, [switch]$Clear)
$ErrorActionPreference = 'Stop'

$Root = Split-Path $PSScriptRoot
$sdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
$adb = Join-Path $sdk 'platform-tools\adb.exe'
$env:JAVA_HOME = 'C:\Users\user\tools\jdk-17'
$env:ANDROID_HOME = $sdk

function Wait-Url($url, $sec) {
    for ($i = 0; $i -lt $sec; $i += 2) {
        try { if ((Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200) { return $true } } catch {}
        Start-Sleep 2
    }
    return $false
}

# 1. Эмулятор
if (-not ((& $adb devices) -match 'emulator-\d+\s+device')) {
    Start-Process (Join-Path $sdk 'emulator\emulator.exe') -ArgumentList '-avd','satti_small','-no-audio','-no-boot-anim' -WindowStyle Minimized
    & $adb wait-for-device
    while ((& $adb shell getprop sys.boot_completed) -ne '1') { Start-Sleep 3 }
}
Write-Host 'Эмулятор: готов'

# 2. Сервер API :8010 на qa_test.db
$server = Join-Path $Root 'server'
$db = Join-Path $server 'qa_test.db'
if ($FreshDb -or -not (Test-Path $db)) { Copy-Item (Join-Path $server 'demo_phone.db') $db -Force }
if (-not (Wait-Url 'http://127.0.0.1:8010/v1/health' 1)) {
    $py = Join-Path $server '.venv\Scripts\python.exe'
    $cmd = "`$env:SATTI_CORS_ORIGINS='http://localhost:8091,http://127.0.0.1:8091'; `$env:DATABASE_URL='sqlite:///$($db -replace '\\','/')'; Set-Location '$server'; " +
        "& '$py' -m alembic upgrade head; & '$py' -m uvicorn app.main:app --host 127.0.0.1 --port 8010"
    Start-Process powershell -ArgumentList '-NoExit','-Command',$cmd -WindowStyle Minimized
    if (-not (Wait-Url 'http://127.0.0.1:8010/v1/health' 90)) { throw 'Сервер :8010 не поднялся' }
}
Write-Host 'Сервер :8010: готов'

# 3. Metro :8090. API для приложения — 10.0.2.2 (сеть эмулятора), Metro — через adb reverse.
$mobile = Join-Path $Root 'mobile'
if (-not (Wait-Url 'http://127.0.0.1:8090/status' 1)) {
    $cmd = "`$env:EXPO_PUBLIC_API_URL='http://10.0.2.2:8010/v1'; Remove-Item Env:CI -ErrorAction SilentlyContinue; " +
        "Set-Location '$mobile'; npx expo start --localhost --port 8090" + $(if ($Clear) { ' -c' } else { '' })
    Start-Process powershell -ArgumentList '-NoExit','-Command',$cmd -WindowStyle Minimized
    if (-not (Wait-Url 'http://127.0.0.1:8090/status' 180)) { throw 'Metro :8090 не поднялся' }
}
& $adb reverse tcp:8090 tcp:8090 | Out-Null
Write-Host 'Metro :8090: готов'

# 4. Expo Go в эмуляторе (ставит Expo CLI при первом открытии; здесь — только проверка)
if (-not ((& $adb shell pm list packages host.exp.exponent) -match 'host.exp.exponent')) {
    Write-Host 'Expo Go не установлен: в окне Metro нажмите a (Expo CLI поставит его сам)' -ForegroundColor Yellow
}

if ($Web) {
    $cmd = "`$env:EXPO_PUBLIC_API_URL='http://127.0.0.1:8010/v1'; Set-Location '$mobile'; npx expo start --web --port 8091"
    Start-Process powershell -ArgumentList '-NoExit','-Command',$cmd -WindowStyle Minimized
    Write-Host 'Expo web :8091 запускается (первая сборка ~40 с).'
}

Write-Host 'Открыть приложение: adb shell am start -a android.intent.action.VIEW -d exp://127.0.0.1:8090' -ForegroundColor Cyan
